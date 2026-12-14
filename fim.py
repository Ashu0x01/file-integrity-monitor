"""Command line interface for the file integrity monitor."""
import argparse
import json
import os
import smtplib
import sqlite3
import ssl
import sys
import time
from contextlib import closing
from email.message import EmailMessage
from threading import Event

from integrity import connect, database, drift, initialize, monitored_root, scan


def alert(changes):
    if not changes or not os.getenv("FIM_SMTP_HOST"):
        return
    message = EmailMessage()
    message["Subject"] = f"FIM | {len(changes)} file changes"
    message["From"] = os.environ["FIM_FROM"]
    message["To"] = os.environ["FIM_TO"]
    message.set_content("\n".join(f"{kind} {ascii(path)}" for kind, path, *_ in changes[:50]))
    with smtplib.SMTP_SSL(os.environ["FIM_SMTP_HOST"], 465, timeout=10,
                          context=ssl.create_default_context()) as mail:
        mail.login(os.environ["FIM_SMTP_USER"], os.environ["FIM_SMTP_PASSWORD"])
        mail.send_message(message)


def check(db):
    changes = scan(db)
    for change in changes:
        print(json.dumps(change), flush=True)
    try:
        alert(changes)
    except (KeyError, ValueError, OSError, smtplib.SMTPException) as exc:
        print(f"Email failed ({type(exc).__name__}). Changes saved locally.", file=sys.stderr)
    return changes


def watch(db):
    from watchdog.events import FileSystemEventHandler
    from watchdog.observers import Observer

    pending = Event()

    class Handler(FileSystemEventHandler):
        def on_any_event(self, event):
            if event.event_type in {"created", "modified", "deleted", "moved"}:
                pending.set()

    observer = Observer()
    root = monitored_root(db)
    observer.schedule(Handler(), str(root), recursive=True)
    observer.start()
    print(f"Watching {ascii(str(root))}. Ctrl+C to stop.", flush=True)
    try:
        while True:
            pending.clear()
            try:
                check(db)
            except OSError as exc:
                print(f"Incomplete scan, will retry: {exc!r}", file=sys.stderr)
            if pending.wait(60):
                # Coalesce bursts while keeping the maximum delay bounded.
                time.sleep(0.4)
    finally:
        observer.stop()
        observer.join()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    commands.add_parser("init", help="Create a baseline").add_argument("folder")
    commands.add_parser("scan", help="Record changes and compare against the original baseline")
    commands.add_parser("watch", help="Continuously monitor files")
    commands.add_parser("history", help="Show the latest 100 events")
    args = parser.parse_args()
    if args.action == "init":
        print(f"Baseline saved for {initialize(args.folder)} files in {database()}")
        return 0
    if not database().is_file():
        parser.error("Run python fim.py init FOLDER first")
    with closing(connect(readonly=args.action == "history")) as db:
        if args.action == "watch":
            watch(db)
        elif args.action == "history":
            for row in db.execute("SELECT * FROM events ORDER BY id DESC LIMIT 100"):
                print(json.dumps(row))
        else:
            changes = check(db)
            diff = drift(db)
            print(f"{len(changes)} new events | {len(diff)} differences from baseline")
            for item in diff:
                print("baseline", json.dumps(item))
            return int(bool(diff))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        print("Stopped.")
    except (OSError, sqlite3.Error, ValueError, ImportError) as error:
        print(f"Monitor error: {error!r}", file=sys.stderr)
        sys.exit(2)
