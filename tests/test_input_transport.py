from pathlib import Path
import tempfile
import unittest

from helpers import run_step


PAYLOAD_TEMPLATE = "$(touch {pwn}); `touch {pwn}`; \"' && touch {pwn} #"


class InputTransportTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.pwn = self.home / "PWNED"
        self.args_file = self.home / "args"
        bin_dir = self.home / "bin"
        bin_dir.mkdir()
        for name in ("ssh", "scp"):
            script = bin_dir / name
            script.write_text('#!/bin/bash\nprintf "%s\\0" "$@" > "$ARGS_FILE"\n')
            script.chmod(0o755)
        self.bin_dir = bin_dir
        self.payload = PAYLOAD_TEMPLATE.format(pwn=self.pwn)

    def run_work_step(self, name, env):
        import os
        result, _ = run_step(name, {
            "PATH": f"{self.bin_dir}:{os.environ['PATH']}", "ARGS_FILE": str(self.args_file),
            "SSH_HOSTNAME": "host", "SSH_KEY_DIR": "/keys", **env,
        }, self.home)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse(self.pwn.exists(), "payload was executed by the local shell")
        return self.args_file.read_text().split("\0")[:-1]

    def test_ssh_command_is_one_literal_argument(self):
        args = self.run_work_step("Execute SSH command", {"REMOTE_COMMAND": self.payload})
        self.assertEqual(args, ["-F", "/keys/ssh_config", "--", "host", self.payload])

    def test_scp_upload_paths_are_literal_arguments(self):
        args = self.run_work_step("SCP Upload (Local to Remote)", {
            "SCP_SOURCE": self.payload, "SCP_DESTINATION": self.payload,
        })
        self.assertEqual(args, ["-F", "/keys/ssh_config", "--", self.payload, f"host:{self.payload}"])

    def test_scp_download_paths_are_literal_arguments(self):
        args = self.run_work_step("SCP Download (Remote to Local)", {
            "SCP_SOURCE": self.payload, "SCP_DESTINATION": self.payload,
        })
        self.assertEqual(args, ["-F", "/keys/ssh_config", "--", f"host:{self.payload}", self.payload])


if __name__ == "__main__":
    unittest.main()
