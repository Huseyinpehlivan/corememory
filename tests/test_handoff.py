"""End-to-end tests with throwaway recipients and a disposable registry."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys

import pytest

pytest.importorskip("cryptography")
from tools import handoff as delivery

ADMIN = Path(__file__).resolve().parents[1] / "tools" / "tenant_admin.py"


def test_encrypted_delivery(tmp_path):
    password = b"only a test passphrase"
    keys = [tmp_path / role for role in ("writer", "reader")]
    recipients = []
    for key in keys:
        fp = delivery.keygen(key, password)
        recipients.extend([str(key / "public.pem"), fp])
    out = tmp_path / "packages"
    data = tmp_path / "data"
    cmd = [sys.executable, str(ADMIN), "--data-dir", str(data), "create",
           "example", "--delivery", str(out), *recipients]

    def run(argv):
        return subprocess.run(argv, capture_output=True, text=True, encoding="utf-8")

    assert run(cmd[:-1] + ["0" * 64]).returncode != 0
    assert not out.exists() and not (data / "tenants/registry.json").exists()
    out.mkdir()
    assert run(cmd).returncode != 0
    assert not (data / "tenants/example.db").exists()
    out.rmdir()
    result = run(cmd)
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout) == {
        "status": "tenant_created", "tenant_id": "example", "delivery": "encrypted_files_ready"}
    registry = data / "tenants/registry.json"
    original = registry.read_text(encoding="utf-8")
    hashes = json.loads(original)["tenants"]["example"]["tokens"]
    for i, role in enumerate(("writer", "reader")):
        package = out / f"example.{role}.sealed"
        private = keys[i] / "private.pem"
        token = delivery.receive(private, password, package, "example", role)
        expected = next(row for row in hashes if row["can_write"] == (role == "writer"))
        assert hashlib.sha256(token.encode()).hexdigest() == expected["token_sha256"]
        assert token not in original + result.stdout + result.stderr
        assert token.encode() not in package.read_bytes()
        with pytest.raises(ValueError):
            delivery.receive(keys[1-i] / "private.pem", password, package, "example", role)
        with pytest.raises(ValueError):
            delivery.receive(private, password, package, "different", role)
        with pytest.raises(ValueError):
            delivery.receive(private, password, package, "example", ("reader", "writer")[i])
        with pytest.raises(FileExistsError):
            delivery.write_new(package, b"overwrite")
    assert run(cmd).returncode != 0
    assert registry.read_text(encoding="utf-8") == original
