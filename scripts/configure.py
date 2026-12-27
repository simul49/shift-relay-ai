"""Set local secrets without entering them in command history or chat. Python 3.9+."""

import argparse
import getpass
import os
import re
import secrets
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DIRECTORY = ROOT / ".secrets"


def store(name: str, value: str):
    # The private parent blocks other local users. Compose mounts only each selected file.
    with tempfile.NamedTemporaryFile(dir=DIRECTORY, mode="w", delete=False) as tmp:
        tmp.write(value + "\n")
    temp = Path(tmp.name)
    temp.chmod(0o644)
    temp.replace(DIRECTORY / name)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--deepseek", action="store_true", help="Set the server API key using hidden input"
    )
    parser.add_argument("--domain", help="Set the public DNS name for HTTPS")
    parser.add_argument("--disable-deepseek", action="store_true", help="Clear the key file")
    args = parser.parse_args()
    os.umask(0o077)
    if DIRECTORY.is_symlink():
        parser.error("Use a private directory for .secrets.")
    DIRECTORY.mkdir(mode=0o700, exist_ok=True)
    DIRECTORY.chmod(0o700)
    if args.deepseek and args.disable_deepseek:
        parser.error("Choose one DeepSeek option.")
    if args.domain:
        domain = args.domain.lower().rstrip(".")
        if len(domain) > 253 or not re.fullmatch(
            r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}", domain
        ):
            parser.error("Use a DNS name like relay.example.org, with no scheme, port or path.")
        store("site.env", "RELAY_DOMAIN=" + domain)
    for name in (
        "postgres_admin_password",
        "postgres_password",
        "mqtt_reader_password",
        "mqtt_writer_password",
    ):
        if not (DIRECTORY / name).exists():
            store(name, secrets.token_hex(32))
    if not (DIRECTORY / "deepseek_api_key").exists() or args.disable_deepseek:
        store("deepseek_api_key", "")
    if args.deepseek:
        if not sys.stdin.isatty():
            parser.error("Run --deepseek in a private interactive terminal.")
        key = getpass.getpass("DeepSeek API key (input hidden): ").strip()
        if not re.fullmatch(r"[a-zA-Z0-9_.-]{16,256}", key):
            parser.error("The key format is not valid. No key was changed.")
        store("deepseek_api_key", key)
        print(
            "DeepSeek key saved privately. Refresh the native app or recreate the Docker app container."
        )
    print(
        "Server configuration is ready in .secrets. Keep this directory private and back it up securely."
    )


if __name__ == "__main__":
    main()
