"""Encrypted handoff for CoreMemory. Requires cryptography>=46.

Use private directories outside the repository. Run keygen on the recipient's
machine, then verify the public key fingerprint over an independent channel.
See COREMEMORY.md for usage. No private key is needed on the server.
"""
import argparse
import getpass
import hashlib
import os
import re
from pathlib import Path

from cryptography.hazmat.primitives import hashes, serialization as ser
from cryptography.hazmat.primitives.asymmetric import padding, rsa


def write_new(path, content):
    with open(path, "xb", opener=lambda p, flags: os.open(p, flags, 0o600)) as f:
        f.write(content)
        f.flush()
        os.fsync(f.fileno())


def fingerprint(key):
    der = key.public_bytes(ser.Encoding.DER, ser.PublicFormat.SubjectPublicKeyInfo)
    return hashlib.sha256(der).hexdigest()


def keygen(directory, password):
    if len(password) < 14:
        raise ValueError("Use a long passphrase")
    key = rsa.generate_private_key(public_exponent=65537, key_size=3072)
    directory.mkdir(mode=0o700)
    write_new(directory / "private.pem", key.private_bytes(
        ser.Encoding.PEM, ser.PrivateFormat.PKCS8, ser.BestAvailableEncryption(password)))
    public = key.public_key()
    write_new(directory / "public.pem", public.public_bytes(
        ser.Encoding.PEM, ser.PublicFormat.SubjectPublicKeyInfo))
    return fingerprint(public)


def oaep(tenant, role):
    label = f"CoreMemory:v1:{tenant}:{role}".encode("ascii")
    return padding.OAEP(mgf=padding.MGF1(hashes.SHA256()), algorithm=hashes.SHA256(), label=label)


def seal(directory, tenant, writer, reader, recipients):
    packages = {}
    for role, token, recipient in zip(("writer", "reader"), (writer, reader), recipients, strict=True):
        public_file, expected = recipient
        key = ser.load_pem_public_key(Path(public_file).read_bytes())
        if not isinstance(key, rsa.RSAPublicKey) or key.key_size < 3072:
            raise ValueError("RSA 3072+ required")
        if fingerprint(key) != expected.lower():
            raise ValueError("Incorrect recipient")
        packages[role] = key.encrypt(token.encode("ascii"), oaep(tenant, role))
    directory.mkdir(mode=0o700)
    for role, ciphertext in packages.items():
        write_new(directory / f"{tenant}.{role}.sealed", ciphertext)


def receive(private_file, password, package, tenant, role):
    key = ser.load_pem_private_key(private_file.read_bytes(), password)
    token = key.decrypt(package.read_bytes(), oaep(tenant, role)).decode("ascii")
    prefix = "cmw" if role == "writer" else "cmr"
    if not re.fullmatch(r"[a-z0-9-]{2,40}", tenant) or not re.fullmatch(
            rf"{prefix}_{tenant}_[0-9a-f]{{48}}", token):
        raise ValueError("Invalid package")
    return token


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    gen = sub.add_parser("keygen")
    gen.add_argument("directory", type=Path)
    read = sub.add_parser("receive")
    read.add_argument("private_key", type=Path)
    read.add_argument("package", type=Path)
    read.add_argument("tenant")
    read.add_argument("role", choices=["reader", "writer"])
    read.add_argument("output", type=Path, help="New private .env file, never overwrite")
    import sys
    if len(sys.argv) == 1:
        parser.print_help()
        return
    args = parser.parse_args()
    if not sys.stdin.isatty():
        raise SystemExit("Interactive terminal required.")
    password = getpass.getpass("Private key passphrase: ").encode()
    if args.action == "keygen":
        if password != getpass.getpass("Repeat passphrase: ").encode():
            raise SystemExit("Passphrases differ.")
        print("SHA256:", keygen(args.directory, password))
    else:
        token = receive(args.private_key, password, args.package, args.tenant, args.role)
        write_new(args.output, f"COREMEMORY_HUB_TOKEN={token}\n".encode())
        print("Token saved locally. Verify the Hub URL separately before use.")


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, TypeError):
        raise SystemExit("Handoff failed. Check key, passphrase, role and paths.") from None
