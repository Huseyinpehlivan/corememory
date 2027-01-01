"""Interactive, zero-echo VPS token pairing and initial sync utility for Windows/macOS/Linux.

Fetches the `antigravity` writer token over interactive SSH (allowing SSH password or
key passphrase prompts without printing the token to screen or chat logs), writes it
to local `.env`, and runs an immediate verification `sync-push` to the remote Hub.

Author: Hüseyin Pehlivan (Pehlivan Core — https://pehlivancore.com | https://huseyinpehlivan.com)
GitHub: https://github.com/Huseyinpehlivan
License: MIT
"""

from __future__ import annotations

import argparse
import getpass
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from corememory.store import BrainStore  # noqa: E402
from corememory.sync_client import HybridSyncClient  # noqa: E402

HEX64_RE = re.compile(r"^[0-9a-f]{64}$")


def fetch_token_over_ssh(ssh_target: str) -> str:
    """Fetch antigravity writer token via SSH while keeping stdin/stderr interactive for SSH auth."""
    remote_cmd = (
        "sed -n 's/^COREMEMORY_WRITER_TOKENS=//p' /home/hermes/agent-work/corememory/.env "
        "| tr ',' '\\n' | sed -n 's/^antigravity://p' | tr -d '\\r\\n'"
    )
    print(f"[1/3] Baglaniliyor: {ssh_target} (SSH parolasi veya anahtar parolasi istenirse girin)...")
    proc = subprocess.run(
        ["ssh", ssh_target, remote_cmd],
        stdout=subprocess.PIPE,
        text=True,
        check=False,
    )
    return (proc.stdout or "").strip()


def write_local_env(env_path: Path, hub_url: str, token: str) -> None:
    db_posix = (ROOT / "data" / "corememory.db").as_posix()
    lines = [
        "# Local Monster PC configuration (gitignored - never committed to Git)",
        f"COREMEMORY_DB={db_posix}",
        f"COREMEMORY_HUB_URL={hub_url}",
        f"COREMEMORY_HUB_TOKEN={token}",
    ]
    env_path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description="Pair local CoreMemory .env with remote VPS Hub")
    parser.add_argument("--host", default="memory.pehlivancore.com")
    parser.add_argument("--user", default="hermes", help="SSH username (default: hermes, or root)")
    parser.add_argument("--url", default="https://memory.pehlivancore.com")
    parser.add_argument("--manual", action="store_true", help="Paste token manually with hidden input")
    args = parser.parse_args()

    token = ""
    if not args.manual:
        token = fetch_token_over_ssh(f"{args.user}@{args.host}")

    if not HEX64_RE.fullmatch(token):
        print("SSH uzerinden otomatik okunamadi; gizli yapistirma moduna geciliyor (yazdiginiz gorunmez).")
        token = getpass.getpass("64 haneli antigravity tokenini yapistirip Enter'a basin: ").strip()

    if not HEX64_RE.fullmatch(token):
        print(f"Hata: Gecersiz token formati (beklenen 64 hex karakter, gelen uzunluk={len(token)}).")
        return 1

    env_path = ROOT / ".env"
    write_local_env(env_path, args.url, token)
    print(f"[2/3] Basarili: 64 haneli token {env_path} dosyasina ekrana basilmadan kaydedildi.")

    print("[3/3] Yerel projeler https://memory.pehlivancore.com ile esitleniyor...")
    client = HybridSyncClient(hub_url=args.url, token=token)
    with BrainStore(ROOT / "data" / "corememory.db") as store:
        rows = store.conn.execute("SELECT project_id FROM projects ORDER BY project_id").fetchall()
        for row in rows:
            pid = row["project_id"]
            res = client.push_pending(store, project_id=pid, include_skeleton=True)
            print(f"  -> {pid}: {res['status']} (outbox={res['pushed_outbox_rows']})")

    print("Tamamlandi! Monster PC ve memory.pehlivancore.com artik tam senkron calisiyor.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
