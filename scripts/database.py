"""Back up a running Compose database or restore a trusted backup into an empty one."""

import argparse
import os
import re
import subprocess
import tempfile
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BACKUPS = ROOT / "backup"


def execute(project, *args, **kwargs):
    return subprocess.run(
        ["docker", "compose", "-p", project, "-f", "compose.yaml", "exec", "-T", "db", *args],
        cwd=ROOT,
        check=True,
        **kwargs,
    )


def check_archive(project, path):
    with path.open("rb") as archive:
        result = execute(project, "pg_restore", "--list", stdin=archive, capture_output=True)
    for table in (
        "relay_users",
        "relay_workspaces",
        "relay_memberships",
        "relay_shifts",
        "relay_events",
    ):
        if f"TABLE public {table} ".encode() not in result.stdout:
            raise SystemExit("The database does not contain the expected ShiftRelay schema.")


def backup(project):
    if BACKUPS.is_symlink():
        raise SystemExit("Use a private directory for backups.")
    BACKUPS.mkdir(mode=0o700, exist_ok=True)
    BACKUPS.chmod(0o700)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")  # noqa: UP017 - macOS Python 3.9
    destination = BACKUPS / f"{project}-{stamp}.dump"
    with tempfile.NamedTemporaryFile(dir=BACKUPS) as temp:
        execute(
            project,
            "pg_dump",
            "--format=custom",
            "--no-owner",
            "--no-acl",
            "--exclude-table-data=public.relay_sessions",
            "--exclude-table-data=public.relay_invitations",
            "-U",
            "shiftrelay",
            "-d",
            "shiftrelay",
            stdout=temp,
        )
        temp.flush()
        os.fsync(temp.fileno())
        check_archive(project, Path(temp.name))
        os.link(temp.name, destination)
    print(destination.relative_to(ROOT))


def restore(project, path):
    if not path.is_file():
        raise SystemExit("Choose a trusted ShiftRelay backup file.")
    result = execute(
        project,
        "psql",
        "-X",
        "-U",
        "shiftrelay",
        "-d",
        "shiftrelay",
        "-At",
        "-c",
        "SELECT count(*) FROM pg_tables WHERE schemaname='public'",
        capture_output=True,
    )
    if result.stdout.strip() != b"0":
        raise SystemExit("Restore stopped. Use an empty database in a separate Compose project.")
    check_archive(project, path)
    with path.open("rb") as archive:
        execute(
            project,
            "pg_restore",
            "--single-transaction",
            "--exit-on-error",
            "--no-owner",
            "--no-acl",
            "-U",
            "shiftrelay",
            "-d",
            "shiftrelay",
            stdin=archive,
        )
    print(f"Restored the database in {project}. Sign in again and generate any new invitations.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--project", default="shiftrelay", help="Compose project name, normally shiftrelay"
    )
    sub = parser.add_subparsers(dest="action", required=True)
    sub.add_parser("backup", help="Write a private PostgreSQL dump below backup/")
    load = sub.add_parser("restore", help="Restore a trusted dump into a running, empty database")
    load.add_argument("archive", type=Path)
    args = parser.parse_args()
    if not re.fullmatch("[a-z0-9][a-z0-9_-]*", args.project):
        parser.error("Use a valid Compose project name.")
    os.umask(0o077)
    if args.action == "backup":
        backup(args.project)
    else:
        restore(args.project, args.archive)


if __name__ == "__main__":
    main()
