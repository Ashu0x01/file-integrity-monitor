"""Snapshot regular files and record complete scans in SQLite."""
import hashlib
import os
import sqlite3
import stat
from datetime import datetime, timezone
from pathlib import Path


def database():
    return Path(os.getenv("FIM_DB", "~/.fim/history.sqlite3")).expanduser().resolve()


def connect(readonly=False):
    path = database()
    if readonly:
        return sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    return sqlite3.connect(path)


def timestamp():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def snapshot(root):
    files = {}

    def walk(folder):
        with os.scandir(folder) as entries:
            for item in entries:
                path = Path(item.path)
                info = item.stat(follow_symlinks=False)
                if getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
                    continue
                if stat.S_ISDIR(info.st_mode):
                    walk(path)
                elif stat.S_ISREG(info.st_mode):
                    with path.open("rb") as stream:
                        before = os.fstat(stream.fileno())
                        if not os.path.samestat(info, before):
                            raise OSError(f"File replaced during scan: {path}")
                        digest = hashlib.file_digest(stream, "sha256").hexdigest()
                        after = os.fstat(stream.fileno())
                        if (before.st_size, before.st_mtime_ns) != (after.st_size, after.st_mtime_ns):
                            raise OSError(f"File changed during scan: {path}")
                    files[path.relative_to(root).as_posix()] = digest

    walk(root)
    return files


def differences(old, new):
    for path in sorted(old.keys() | new.keys()):
        if old.get(path) != new.get(path):
            kind = "created" if path not in old else "deleted" if path not in new else "modified"
            yield kind, path, old.get(path), new.get(path)


def initialize(folder):
    root = Path(folder).expanduser().resolve(strict=True)
    if not root.is_dir() or database().is_relative_to(root):
        raise ValueError("Choose a directory outside the database location. Keep FIM_DB outside it.")
    files = snapshot(root)
    db = connect()
    try:
        with db:
            db.execute("BEGIN IMMEDIATE")
            if db.execute("SELECT 1 FROM sqlite_master WHERE type='table'").fetchone():
                raise ValueError("Database already initialized or in use. Choose a new FIM_DB.")
            db.execute("CREATE TABLE monitor(root TEXT, started TEXT, checked TEXT)")
            db.execute("CREATE TABLE baseline(path TEXT PRIMARY KEY, digest TEXT)")
            db.execute("CREATE TABLE current_files(path TEXT PRIMARY KEY, digest TEXT)")
            db.execute("""CREATE TABLE events(id INTEGER PRIMARY KEY, time TEXT,
                       kind TEXT, path TEXT, previous TEXT, digest TEXT)""")
            now = timestamp()
            db.execute("INSERT INTO monitor VALUES(?,?,?)", (str(root), now, now))
            db.executemany("INSERT INTO baseline VALUES(?,?)", files.items())
            db.execute("INSERT INTO current_files SELECT * FROM baseline")
        return len(files)
    finally:
        db.close()


def monitored_root(db):
    row = db.execute("SELECT root FROM monitor").fetchone()
    if not row:
        raise ValueError("Missing monitor configuration")
    return Path(row[0])


def scan(db):
    with db:
        db.execute("BEGIN IMMEDIATE")
        root = monitored_root(db)
        if root.resolve(strict=True) != root or database().is_relative_to(root):
            raise ValueError("Monitor path changed or contains the database")
        current = snapshot(root)
        old = dict(db.execute("SELECT path,digest FROM current_files"))
        changes = list(differences(old, current))
        now = timestamp()
        db.executemany("INSERT INTO events(time,kind,path,previous,digest) VALUES(?,?,?,?,?)",
                       ((now, *change) for change in changes))
        if changes:
            db.execute("DELETE FROM current_files")
            db.executemany("INSERT INTO current_files VALUES(?,?)", current.items())
        db.execute("UPDATE monitor SET checked=?", (now,))
        return changes


def drift(db):
    return list(differences(dict(db.execute("SELECT path,digest FROM baseline")),
                            dict(db.execute("SELECT path,digest FROM current_files"))))
