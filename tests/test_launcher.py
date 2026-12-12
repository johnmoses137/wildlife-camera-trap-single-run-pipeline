"""Check that first-run setup installs once and later runs reuse it."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import launch


class LauncherTests(unittest.TestCase):
    def test_first_run_installs_and_next_run_reuses_environment(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            env = root / ".venv"
            python = env / "bin" / "python"
            stamp = env / ".requirements-sha256"
            (root / "requirements.txt").write_text("example==1\n")

            def run(command, **kwargs):
                if command[1:3] == ["-m", "venv"]:
                    python.parent.mkdir(parents=True)
                    python.touch()

            with patch.multiple(launch, ROOT=root, ENV_DIR=env, ENV_PYTHON=python, STAMP=stamp), \
                 patch.object(launch.subprocess, "run", side_effect=run) as mock_run:
                launch.setup()
                self.assertEqual(mock_run.call_count, 3)
                self.assertTrue(stamp.is_file())
                mock_run.reset_mock()
                launch.setup()
                mock_run.assert_not_called()


if __name__ == "__main__":
    unittest.main()
