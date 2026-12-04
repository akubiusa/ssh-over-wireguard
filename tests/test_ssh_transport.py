import getpass
import os
from pathlib import Path
import shutil
import socket
import subprocess
import tempfile
import time
import unittest

from helpers import require_tool, run_step


HOSTNAME = "sshtest"
HOST_IP = "127.0.0.1"


def free_port():
    with socket.socket() as sock:
        sock.bind((HOST_IP, 0))
        return sock.getsockname()[1]


def keygen(binary, path):
    subprocess.run([binary, "-q", "-t", "ed25519", "-N", "", "-f", str(path)], check=True)
    return " ".join(Path(f"{path}.pub").read_text().split()[:2])


class SshTransportTest(unittest.TestCase):
    """Runs the real step scripts against an unprivileged sshd with disposable keys."""

    @classmethod
    def setUpClass(cls):
        keygen_bin = require_tool(cls("run"), "ssh-keygen")
        sshd = require_tool(cls("run"), "sshd", extra_dirs=("/usr/sbin", "/usr/local/sbin"))
        cls.real_ssh = require_tool(cls("run"), "ssh")
        cls.real_scp = require_tool(cls("run"), "scp")
        user_known_hosts = Path.home() / ".ssh" / "known_hosts"
        cls.user_known_hosts_before = (
            user_known_hosts.read_bytes() if user_known_hosts.exists() else None
        )

        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.root = Path(tmp.name)
        cls.host_key = keygen(keygen_bin, cls.root / "host_key")
        cls.other_host_key = keygen(keygen_bin, cls.root / "other_host_key")
        keygen(keygen_bin, cls.root / "client_key")
        shutil.copy(cls.root / "client_key.pub", cls.root / "authorized_keys")
        cls.client_key = (cls.root / "client_key").read_text()
        cls.port = free_port()
        (cls.root / "sshd_config").write_text(
            f"ListenAddress {HOST_IP}\nPort {cls.port}\n"
            f"HostKey {cls.root / 'host_key'}\nAuthorizedKeysFile {cls.root / 'authorized_keys'}\n"
            f"PidFile {cls.root / 'sshd.pid'}\nStrictModes no\nUsePAM no\n"
            "PasswordAuthentication no\nPubkeyAuthentication yes\nSubsystem sftp internal-sftp\n"
        )
        log = (cls.root / "sshd.log").open("w")
        cls.addClassCleanup(log.close)
        cls.sshd = subprocess.Popen(
            [sshd, "-D", "-e", "-f", str(cls.root / "sshd_config")], stderr=log, stdout=log,
        )
        cls.addClassCleanup(cls.stop_sshd)
        cls.wait_for_sshd()

        # OpenSSH reads known_hosts from the passwd home, not $HOME, so route it
        # to the test HOME without touching the action scripts.
        cls.bin_dir = cls.root / "bin"
        cls.bin_dir.mkdir()
        for name, real in (("ssh", cls.real_ssh), ("scp", cls.real_scp)):
            wrapper = cls.bin_dir / name
            wrapper.write_text(
                f'#!/bin/bash\nexec "{real}" -o "UserKnownHostsFile=$HOME/.ssh/known_hosts" "$@"\n'
            )
            wrapper.chmod(0o755)

    @classmethod
    def stop_sshd(cls):
        cls.sshd.terminate()
        cls.sshd.wait(timeout=10)

    @classmethod
    def wait_for_sshd(cls):
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            if cls.sshd.poll() is not None:
                raise RuntimeError(f"sshd exited early:\n{(cls.root / 'sshd.log').read_text()}")
            try:
                socket.create_connection((HOST_IP, cls.port), timeout=0.5).close()
                return
            except OSError:
                time.sleep(0.1)
        raise RuntimeError(f"sshd did not accept connections:\n{(cls.root / 'sshd.log').read_text()}")

    @classmethod
    def tearDownClass(cls):
        user_known_hosts = Path.home() / ".ssh" / "known_hosts"
        after = user_known_hosts.read_bytes() if user_known_hosts.exists() else None
        assert after == cls.user_known_hosts_before, "the real ~/.ssh/known_hosts was modified"

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.work = self.home / "work"
        self.work.mkdir()

    def prepare(self, host_key):
        env = {
            "SSH_PRIVATE_KEY": self.client_key, "SSH_HOSTNAME": HOSTNAME, "SSH_HOST_IP": HOST_IP,
            "SSH_HOST_KEY": host_key, "SSH_PORT": str(self.port), "TMPDIR": str(self.work),
        }
        result, outputs = run_step("Setup SSH key", env, self.home)
        self.assertEqual(result.returncode, 0, result.stderr)
        result, _ = run_step("Setup SSH Configuration", env | {
            "SSH_USER": getpass.getuser(), "SSH_KEY_DIR": outputs["ssh-key-dir"],
        }, self.home)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.env = {
            "PATH": f"{self.bin_dir}:{os.environ['PATH']}", "SSH_HOSTNAME": HOSTNAME,
            "SSH_KEY_DIR": outputs["ssh-key-dir"],
        }

    def work_step(self, name, env):
        result, _ = run_step(name, self.env | env, self.home)
        return result

    def test_ssh_and_scp_succeed_with_the_supplied_host_key_on_a_non_default_port(self):
        self.prepare(self.host_key)
        marker = self.work / "marker"
        result = self.work_step("Execute SSH command", {"REMOTE_COMMAND": f"touch '{marker}'"})
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(marker.exists())

        uploaded = self.work / "uploaded"
        source = self.work / "source"
        source.write_text("upload payload")
        result = self.work_step("SCP Upload (Local to Remote)", {
            "SCP_SOURCE": str(source), "SCP_DESTINATION": str(uploaded),
        })
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(uploaded.read_text(), "upload payload")

        downloaded = self.work / "downloaded"
        result = self.work_step("SCP Download (Remote to Local)", {
            "SCP_SOURCE": str(uploaded), "SCP_DESTINATION": str(downloaded),
        })
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(downloaded.read_text(), "upload payload")

    def test_ssh_refuses_a_host_key_that_does_not_match(self):
        self.prepare(self.other_host_key)
        marker = self.work / "marker"
        result = self.work_step("Execute SSH command", {"REMOTE_COMMAND": f"touch '{marker}'"})
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Host key verification failed", result.stderr)
        self.assertFalse(marker.exists())


if __name__ == "__main__":
    unittest.main()
