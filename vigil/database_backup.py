"""Take consistent SQLite snapshots and restore them to a new file."""

from contextlib import closing
import os
from pathlib import Path
import sqlite3
import tempfile
import time

from . import storage
from .destination import writable_destination


def verify(connection):
    app_id = connection.execute("PRAGMA application_id").fetchone()[0]
    version = connection.execute("PRAGMA user_version").fetchone()[0]
    if app_id != storage.APPLICATION_ID or not 1 <= version <= storage.SCHEMA_VERSION:
        raise ValueError("unsupported Vigil database or schema version")
    if connection.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
        raise ValueError("database failed integrity_check")
    if connection.execute("PRAGMA foreign_key_check").fetchone() is not None:
        raise ValueError("database failed foreign_key_check")
    return version


def copy_database(source, destination, *, restore=False):
    """Use SQLite's backup API, then verify and publish without overwriting."""
    source = Path(source).resolve(strict=True)
    if not source.is_file() or source.is_relative_to("/investigation"):
        raise ValueError("expected a regular Vigil database outside /investigation")
    destination = Path(destination)
    directory = writable_destination(destination.parent).path
    name = destination.name
    if not name or name in (".", ".."):
        raise ValueError("invalid database filename")
    parent = os.open(directory, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        writable_destination(directory, fd=parent)
        held_directory = Path(f"/proc/self/fd/{parent}")
        with tempfile.TemporaryDirectory(prefix=".vigil-db-", dir=held_directory) as work:
            staged = Path(work) / "database.sqlite"
            deadline = time.monotonic() + 60

            def check_deadline(status, remaining, total):
                if time.monotonic() > deadline:
                    raise TimeoutError("SQLite backup did not finish within 60 seconds")

            with closing(sqlite3.connect(source.as_uri() + "?mode=ro", uri=True)) as original:
                original.execute("PRAGMA trusted_schema = OFF")
                with closing(sqlite3.connect(staged)) as copy:
                    original.backup(copy, pages=128, progress=check_deadline)
                    copy.execute("PRAGMA trusted_schema = OFF")
                    version = verify(copy)
            if restore:
                # The staging path resolves through the held destination descriptor.
                with storage.database(staged):
                    pass
                with closing(sqlite3.connect(staged)) as copy:
                    copy.execute("PRAGMA trusted_schema = OFF")
                    version = verify(copy)
            with staged.open("rb") as stream:
                os.fsync(stream.fileno())
            os.link(staged, name, dst_dir_fd=parent, follow_symlinks=False)
            os.fsync(parent)
    finally:
        os.close(parent)
    return {"path": str(directory / name), "schema_version": version}
