from pathlib import Path
import subprocess
import tempfile
import unittest

from helpers import require_tool, run_step


HOSTNAME = "host"
HOST_IP = "192.0.2.1"
OTHER_LINE = "other.example ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIOTHEROTHEROTHEROTHEROTHEROTHEROTHEROTHER"


class KnownHostsTest(unittest.TestCase):
    def setUp(self):
        self.keygen = require_tool(self, "ssh-keygen")
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        (self.home / "tmp").mkdir()
        subprocess.run([self.keygen, "-q", "-t", "ed25519", "-N", "", "-f", str(self.home / "hostkey")], check=True)
        self.host_key = " ".join((self.home / "hostkey.pub").read_text().split()[:2])
        self.known_hosts = self.home / ".ssh" / "known_hosts"

    def setup_env(self, port):
        return {
            "SSH_PRIVATE_KEY": "private", "SSH_HOSTNAME": HOSTNAME, "SSH_HOST_IP": HOST_IP,
            "SSH_HOST_KEY": self.host_key, "SSH_PORT": port, "TMPDIR": str(self.home / "tmp"),
        }

    def cleanup_env(self, outputs):
        return {
            "VALIDATION_OUTCOME": "success", "WG_STARTED": "", "WG_DIR": "", "WG_INTERFACE": "",
            "PREVIOUS_IP_FORWARD": "",
            "SSH_KEY_DIR": outputs["ssh-key-dir"],
            "SSH_KNOWN_HOST_ENTRY": outputs["known-hosts-entry"],
        }

    def lookup(self, name):
        return subprocess.run(
            [self.keygen, "-F", name, "-f", str(self.known_hosts)], capture_output=True, text=True,
        ).returncode

    def setup_ssh_key(self, port):
        result, outputs = run_step("Setup SSH key", self.setup_env(port), self.home)
        self.assertEqual(result.returncode, 0, result.stderr)
        return outputs

    def test_entry_is_port_qualified_except_for_port_22(self):
        for port, expected in [
            ("22", f"{HOSTNAME},{HOST_IP}"),
            ("0022", f"{HOSTNAME},{HOST_IP}"),
            ("2222", f"[{HOSTNAME}]:2222,[{HOST_IP}]:2222"),
            ("02222", f"[{HOSTNAME}]:2222,[{HOST_IP}]:2222"),
        ]:
            with self.subTest(port=port):
                self.known_hosts.unlink(missing_ok=True)
                outputs = self.setup_ssh_key(port)
                self.assertEqual(self.known_hosts.read_text(), f"{expected} {self.host_key}\n")
                self.assertEqual(outputs["known-hosts-entry"], f"{expected} {self.host_key}")

    def test_openssh_finds_the_entry_only_for_the_configured_port(self):
        self.setup_ssh_key("2222")
        self.assertEqual(self.lookup(f"[{HOST_IP}]:2222"), 0)
        self.assertEqual(self.lookup(f"[{HOSTNAME}]:2222"), 0)
        self.assertNotEqual(self.lookup(f"[{HOST_IP}]:2223"), 0)
        self.assertNotEqual(self.lookup(HOST_IP), 0)

        self.known_hosts.unlink()
        self.setup_ssh_key("22")
        self.assertEqual(self.lookup(HOST_IP), 0)
        self.assertEqual(self.lookup(HOSTNAME), 0)
        self.assertNotEqual(self.lookup(f"[{HOST_IP}]:2222"), 0)

    def test_entry_starts_on_its_own_line_when_file_lacks_trailing_newline(self):
        self.known_hosts.parent.mkdir(mode=0o700)
        self.known_hosts.write_text(OTHER_LINE)
        outputs = self.setup_ssh_key("2222")
        self.assertEqual(
            self.known_hosts.read_text().splitlines(), [OTHER_LINE, outputs["known-hosts-entry"]],
        )
        self.assertEqual(self.lookup(f"[{HOST_IP}]:2222"), 0)

    def test_cleanup_removes_only_the_last_matching_line(self):
        for port in ("22", "2222"):
            with self.subTest(port=port):
                self.known_hosts.unlink(missing_ok=True)
                outputs = self.setup_ssh_key(port)
                entry = outputs["known-hosts-entry"]
                self.known_hosts.write_text(f"{OTHER_LINE}\n{entry}\n{OTHER_LINE}\n{entry}\n")

                result, _ = run_step("Cleanup", self.cleanup_env(outputs), self.home)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(self.known_hosts.read_text(), f"{OTHER_LINE}\n{entry}\n{OTHER_LINE}\n")
                self.assertFalse(Path(outputs["ssh-key-dir"]).exists())

    def test_cleanup_without_an_entry_leaves_known_hosts_unchanged(self):
        outputs = self.setup_ssh_key("2222")
        before = self.known_hosts.read_bytes()
        env = self.cleanup_env(outputs) | {"SSH_KNOWN_HOST_ENTRY": ""}
        result, _ = run_step("Cleanup", env, self.home)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.known_hosts.read_bytes(), before)

    def test_ssh_config_enables_strict_host_key_checking(self):
        outputs = self.setup_ssh_key("2222")
        key_dir = outputs["ssh-key-dir"]
        result, _ = run_step("Setup SSH Configuration", {
            "SSH_HOSTNAME": HOSTNAME, "SSH_HOST_IP": HOST_IP, "SSH_USER": "user",
            "SSH_PORT": "2222", "SSH_KEY_DIR": key_dir,
        }, self.home)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(
            (Path(key_dir) / "ssh_config").read_text(),
            f"Host {HOSTNAME}\n  HostName {HOST_IP}\n  User user\n  Port 2222\n"
            f"  IdentityFile {key_dir}/id_rsa\n  StrictHostKeyChecking yes\n",
        )


if __name__ == "__main__":
    unittest.main()
