import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from streamlit.testing.v1 import AppTest


class IntegrationTests(unittest.TestCase):
    def test_watch_and_dashboard(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(
            os.environ, FIM_DB=str(Path(tmp) / "events.db"), FIM_SMTP_HOST=""
        ):
            folder = Path(tmp) / "demo"
            folder.mkdir()
            cli = [sys.executable, "fim.py"]
            subprocess.run(cli + ["init", str(folder)], check=True)
            with subprocess.Popen(cli + ["watch"], stdout=subprocess.PIPE, text=True) as proc:
                try:
                    self.assertIn("Watching", proc.stdout.readline())
                    file = folder / "test.txt"
                    for kind, content in [("created", "one"), ("modified", "two"), ("deleted", None)]:
                        if content is None:
                            file.unlink()
                        else:
                            file.write_text(content)
                        for _ in range(40):
                            time.sleep(0.2)
                            result = subprocess.check_output(cli + ["history"], text=True)
                            if kind in result:
                                break
                        self.assertIn(kind, result)
                    app = AppTest.from_file("dashboard.py", default_timeout=15).run()
                    self.assertFalse(app.exception)
                    self.assertEqual([m.value for m in app.metric], ["0", "0", "3"])
                    app.selectbox[0].select("modified").run()
                    self.assertEqual(len(app.dataframe[0].value), 1)
                finally:
                    proc.terminate()
                    proc.wait(timeout=10)
