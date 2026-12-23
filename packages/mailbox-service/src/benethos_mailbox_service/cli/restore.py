"""``restore FILE``: the database replaced with a backup, the previous
file kept beside it. On a database server the backup goes into the
empty schema of the role."""

from __future__ import annotations

import argparse
from pathlib import Path

from benethos_mailbox_common.times import stamps

from ..common.clock import parse_iso
from ..config import load_settings
from .common import Commands, UsageError, master_key, read_recovery_key, say, stored


def add(commands: Commands, option: argparse.ArgumentParser) -> None:
    restore = commands.add_parser(
        "restore",
        help="replace the database with a backup, on a server fill an empty"
        " schema. Stop the service first.",
        parents=[option],
    )
    restore.add_argument("source", type=Path)
    restore.add_argument(
        "--recovery-key",
        action="store_true",
        help="ask for the recovery key at a hidden prompt, or read it from "
        "stdin when piped, and store it in the key provider",
    )
    restore.add_argument(
        "--replace-master-key",
        action="store_true",
        help="with --recovery-key: overwrite another master key the key "
        "provider holds. The database it opens is lost without its recovery key.",
    )


def run(args: argparse.Namespace) -> None:
    from ..assembly import key_provider, opened_vault, server_of
    from ..data.backup import restore_backup, restore_on_server
    from ..domain.activity import HOST, ActivityLog, system

    if args.replace_master_key and not args.recovery_key:
        raise UsageError("--replace-master-key goes with --recovery-key")
    settings = stored(load_settings(args.env_file), "restores")
    master = read_recovery_key() if args.recovery_key else master_key(settings)
    provider = key_provider(settings)
    held = provider.load() if args.recovery_key else master
    if held != master and not provider.stores:
        # Before anything is written: the restored database would stand
        # without the key it opens with.
        raise UsageError(
            f"{provider.describe()} does not hold this recovery key, and the "
            "service cannot write it there. Nothing was restored: set "
            "MAILBOX_SERVICE_MASTER_KEY to the recovery key and run it again"
        )
    if held is not None and held != master and not args.replace_master_key:
        # Checked before the restore: afterwards the kept database would
        # open with the key held now alone.
        raise UsageError(
            f"{provider.describe()} holds another master key. The database it "
            "opens now would be lost with it: note its recovery key, then pass "
            "--replace-master-key"
        )
    server = server_of(settings)
    if server is not None:
        manifest = restore_on_server(args.source, master, server)
        kept = "It went into the empty schema of the database."
    else:
        restored = restore_backup(args.source, master, settings.database_path)
        manifest = restored.manifest
        kept = (
            f"The previous database was kept as {restored.kept.name}."
            if restored.kept is not None
            else "There was no database before."
        )
    if held != master:
        with opened_vault(settings) as (vault, _):
            vault.import_master_key(master, replace=args.replace_master_key)
    ActivityLog().record(
        system.BackupRestored(
            by=HOST,
            file=str(args.source),
            schema=manifest.schema_version,
            made=stamps.to_log(parse_iso(manifest.created_at)),
            format=manifest.format,
        )
    )
    say(
        f"Restored the backup of {stamps.to_log(parse_iso(manifest.created_at))}. "
        f"It is of format {manifest.format}. {kept} Accounts whose OAuth "
        "tokens changed since then need reconnecting."
    )
