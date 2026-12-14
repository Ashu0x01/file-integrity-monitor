# File Integrity Monitor

Track changes to a local folder on Windows or Linux. The monitor hashes regular files with SHA-256, records changes in SQLite, and shows how the latest successful scan differs from the original baseline.

## Quick start

Use Python 3.11 or newer. Open a terminal in the project directory. Create a virtual environment and install the dependencies.

**Windows PowerShell**

```powershell
py -3 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

**Kali Linux**

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

If Kali reports that venv is missing, install the python3-venv package first.

### Try the monitor

Run these commands in the activated environment on either platform.

```sh
mkdir demo
echo original > demo/note.txt
python fim.py init demo
python fim.py watch
```

In a second terminal, open the same project directory, activate the same environment and run

```sh
echo changed > demo/note.txt
python -m streamlit run dashboard.py --server.address 127.0.0.1
```

Open [the local dashboard](http://127.0.0.1:8501). Expect one modified file. Restore the original contents to clear the difference. Both events remain in history. Stop the monitor and dashboard with Ctrl+C in each terminal.

## Commands

| Command | Effect |
| --- | --- |
| `python fim.py init FOLDER` | Save an initial snapshot of a known-good folder. Refuses to overwrite an existing baseline. |
| `python fim.py scan` | Record changes once and print differences from the original snapshot. Exit code 0 means a match, 1 means differences, 2 means an error. |
| `python fim.py watch` | Scan on startup, after filesystem events and after 60 seconds of inactivity. |
| `python fim.py history` | Print the last 100 events as JSON arrays in descending order. |
| `python -m unittest -v` | Run unit tests and a live watcher and dashboard test in temporary directories. |

Each history row contains an ID, UTC time, event type, relative path, previous hash and current hash. A missing hash is represented by null.

## Switching folders

Each database tracks one folder. The default database is `~/.fim/history.sqlite3`. To move from the demo to a different folder, stop the processes and set **FIM_DB** to a fresh filename outside the monitored folder in each terminal.

- PowerShell — `$env:FIM_DB = "$HOME/.fim/documents.sqlite3"`
- Bash — `export FIM_DB="$HOME/.fim/documents.sqlite3"`

Run init once for the new folder, then restart watch and the dashboard. Keep the original database if you need the earlier history. Protect the database from modification and keep a separate trusted copy.

## Optional email notifications

Email is disabled by default. To enable it, set these environment variables only for the monitor process using a local secret manager or private shell session.

| Variable | Value |
| --- | --- |
| FIM_SMTP_HOST | SMTP host supporting implicit TLS on port 465 |
| FIM_SMTP_USER | SMTP login |
| FIM_SMTP_PASSWORD | SMTP password or provider app password |
| FIM_FROM | Sender address |
| FIM_TO | Recipient address |

Each changed scan sends a count and up to 50 relative file paths. These names may be sensitive. No file contents are sent. Delivery failures print a warning and do not roll back history. There is no retry queue. Never commit credentials or monitoring data.

## How it works and where it stops

- The original baseline stays fixed. Each successful scan also updates a separate snapshot for detecting new events without repeating old alerts.
- Watchdog triggers a full rescan after a short delay to group related writes. A rename appears as deletion and creation. Short-lived changes between scans may be missed. Large folders can be expensive to hash.
- A read error aborts the scan and preserves the previous snapshot. Check the last successful scan time on the dashboard, which refreshes every five seconds and reads the latest 500 events.
- Only regular file contents are compared. Empty directories, permissions, symlinks inside the tree, Windows reparse points and special files are excluded.
- Use a stable local folder under your control and run without elevated privileges. This tool cannot prevent changes, identify who made them, protect its own database or guarantee a consistent snapshot during concurrent writes. Restart the watcher if the root folder is moved or replaced.
