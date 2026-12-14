import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fim import alert, check
from integrity import connect, drift, initialize, scan


class MonitorTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        base = Path(temp.name)
        self.root = base / "files"
        self.root.mkdir()
        self.file = self.root / "note.txt"
        self.file.write_bytes(b"abc")
        env = patch.dict(os.environ, FIM_DB=str(base / "test.db"), FIM_SMTP_HOST="")
        env.start()
        self.addCleanup(env.stop)
        initialize(self.root)
        self.db = connect()
        self.addCleanup(self.db.close)

    def test_known_hash(self):
        self.assertEqual(self.db.execute("SELECT digest FROM baseline").fetchone()[0],
                         "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad")

    def test_same_size_edit_and_restore(self):
        self.file.write_bytes(b"xyz")
        self.assertEqual(scan(self.db)[0][0], "modified")
        self.assertEqual(scan(self.db), [])
        self.assertEqual(len(drift(self.db)), 1)
        self.file.write_bytes(b"abc")
        scan(self.db)
        self.assertEqual(drift(self.db), [])
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM events").fetchone()[0], 2)

    def test_nested_file(self):
        folder = self.root / "nested"
        folder.mkdir()
        f = folder / "empty file"
        f.touch()
        self.assertEqual(scan(self.db)[0][:2], ("created", "nested/empty file"))
        f.unlink()
        self.assertEqual(scan(self.db)[0][0], "deleted")

    def test_missing_folder(self):
        self.file.unlink()
        self.root.rmdir()
        with self.assertRaises(OSError):
            scan(self.db)
        self.assertEqual(drift(self.db), [])

    def test_read_failure(self):
        with patch("integrity.snapshot", side_effect=PermissionError):
            with self.assertRaises(PermissionError):
                scan(self.db)
        self.assertEqual(scan(self.db), [])

    def test_reinitialization(self):
        with self.assertRaises(ValueError):
            initialize(self.root)

    def test_database_inside_root(self):
        with patch.dict(os.environ, FIM_DB=str(self.root / "bad.db")):
            with self.assertRaises(ValueError):
                initialize(self.root)

    def test_symlink(self):
        try:
            (self.root / "link").symlink_to(self.file)
        except OSError:
            self.skipTest("Symlink creation unavailable")
        self.assertEqual(scan(self.db), [])

    @patch("fim.smtplib.SMTP_SSL")
    def test_email(self, smtp):
        self.file.unlink()
        changes = check(self.db)
        smtp.assert_not_called()
        with patch.dict(os.environ, FIM_SMTP_HOST="smtp.example.org", FIM_FROM="a@example.org",
                        FIM_TO="b@example.org", FIM_SMTP_USER="user", FIM_SMTP_PASSWORD="dummy"):
            alert(changes)
            client = smtp.return_value.__enter__.return_value
            message = client.send_message.call_args.args[0]
            self.assertIn("deleted 'note.txt'", message.get_content())
            self.assertNotIn("dummy", message.as_string())


if __name__ == "__main__":
    unittest.main()
