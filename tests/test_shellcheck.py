from pathlib import Path
import subprocess
import tempfile
import unittest

from helpers import STEPS, require_tool


class ShellCheckTest(unittest.TestCase):
    def test_every_run_script_passes_shellcheck(self):
        shellcheck = require_tool(self, "shellcheck")
        with tempfile.TemporaryDirectory() as tmp:
            for index, (name, step) in enumerate(STEPS.items()):
                if "run" not in step:
                    continue
                with self.subTest(step=name):
                    script = Path(tmp) / f"step{index}.sh"
                    script.write_text(step["run"])
                    result = subprocess.run(
                        [shellcheck, "-s", "bash", "-f", "gcc", str(script)],
                        capture_output=True, text=True,
                    )
                    self.assertEqual(result.stdout, "")
                    self.assertEqual(result.returncode, 0)


if __name__ == "__main__":
    unittest.main()
