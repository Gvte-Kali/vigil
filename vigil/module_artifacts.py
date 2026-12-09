"""Core-owned artifact references; files remain outside SQLite."""
import os
import re
import stat
from contextlib import contextmanager
from pathlib import Path
from uuid import uuid4

from . import storage
from .destination import writable_destination

ID = re.compile(r"[0-9a-f]{32}")


def relative_path(run_id, identifier):
    if not ID.fullmatch(run_id) or not ID.fullmatch(identifier):
        raise ValueError("invalid artifact identifier")
    return Path("module-artifacts") / run_id / identifier


@contextmanager
def artifact_directory(root, run_id, *, create=False):
    """Walk absolute case storage without following symlinks."""
    root = root.absolute()
    relative_path(run_id, "0" * 32)
    if root.is_relative_to("/investigation"):
        raise ValueError("invalid artifact destination")
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC
    fd = os.open("/", flags)
    try:
        for index, part in enumerate((*root.parts[1:], "module-artifacts", run_id)):
            if part in ("", ".", ".."):
                raise ValueError("invalid artifact directory")
            try:
                child = os.open(part, flags, dir_fd=fd)
            except FileNotFoundError:
                if not create or index < len(root.parts) - 3:
                    raise
                writable_destination(Path(f"/proc/self/fd/{fd}").resolve(), fd=fd)
                try:
                    os.mkdir(part, mode=0o700, dir_fd=fd)
                    os.fsync(fd)
                except FileExistsError:
                    pass
                child = os.open(part, flags, dir_fd=fd)
            os.close(fd)
            fd = child
        yield fd
    finally:
        os.close(fd)


def publish_artifact(state, case_id, run_id, operator, name, source, *, max_bytes):
    """Copy a Core-supplied binary stream into a new artifact, never a worker path.

    The caller must enforce worker isolation and its total resource budget.
    """
    if not isinstance(name, str) or not 1 <= len(name) <= 160 or not name.isprintable():
        raise ValueError("invalid artifact label")
    if type(max_bytes) is not int or not 0 <= max_bytes < 2**63:
        raise ValueError("invalid artifact budget")
    identifier = uuid4().hex
    relative = relative_path(run_id, identifier)
    root = storage.case_storage_directory(state, case_id)
    import hashlib
    size = 0
    digest = hashlib.sha256()
    published = False
    with artifact_directory(root, run_id, create=True) as parent:
        writable_destination(root / relative.parent, fd=parent)
        fd = os.open(identifier, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=parent)
        try:
            with os.fdopen(fd, "wb") as stream:
                while True:
                    data = source.read(min(1024 * 1024, max_bytes - size + 1))
                    if not isinstance(data, bytes):
                        raise ValueError("artifact stream must return bytes")
                    if not data:
                        break
                    size += len(data)
                    if size > max_bytes:
                        raise ValueError("artifact exceeds byte budget")
                    stream.write(data)
                    digest.update(data)
                stream.flush()
                os.fchmod(stream.fileno(), 0o400)
                os.fsync(stream.fileno())
            os.fsync(parent)
            with storage.database(state) as connection:
                storage.require_active_case(connection, case_id)
                if connection.execute(
                    "SELECT 1 FROM module_runs WHERE case_id = ? AND id = ? AND state = 'running'",
                    (case_id, run_id),
                ).fetchone() is None:
                    raise ValueError("module run is not writable")
                row = {"case_id": case_id, "run_id": run_id, "id": identifier,
                       "name": name, "size": size, "sha256": digest.hexdigest(),
                       "created_at": storage.utc_now()}
                connection.execute("INSERT INTO module_artifacts VALUES (?, ?, ?, ?, ?, ?, ?)",
                                   tuple(row.values()))
                storage.audit(connection, operator, case_id, "module.artifact.publish", row)
            published = True
        finally:
            if not published:
                os.unlink(identifier, dir_fd=parent)
                os.fsync(parent)
    return {**row, "relative_path": str(relative)}


def verify_artifact(state, case_id, identifier):
    with storage.database(state) as connection:
        storage.require_active_case(connection, case_id)
        row = connection.execute("SELECT * FROM module_artifacts WHERE case_id = ? AND id = ?",
                                 (case_id, identifier)).fetchone()
        if row is None:
            raise ValueError("unknown artifact in this case")
        row = dict(row)
        root = storage.case_storage_directory(state, case_id, connection=connection)
    relative = relative_path(row["run_id"], row["id"])
    with artifact_directory(root, row["run_id"]) as parent:
        flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC
        fd = os.open(identifier, flags, dir_fd=parent)
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_mode & 0o222:
            os.close(fd)
            raise ValueError("artifact is not a read-only regular file")
        size, digest = storage.fingerprint_descriptor(
            fd, lambda: os.stat(identifier, dir_fd=parent, follow_symlinks=False), None)
        if (size, digest) != (row["size"], row["sha256"]):
            raise ValueError("artifact failed integrity check")
    return {**row, "relative_path": str(relative)}
