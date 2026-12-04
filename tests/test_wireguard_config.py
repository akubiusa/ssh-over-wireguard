import os
from pathlib import Path
import stat
import tempfile
import unittest

from helpers import fake_bin, run_step


FIXED_INTERFACE = "wgsowdeadbeef"
SETUP_ENV = {
    "WG_PRIVATE_KEY": "priv", "WG_ADDRESS": "10.0.0.2/24", "WG_DNS": "1.1.1.1",
    "WG_PEER_PUBLIC_KEY": "pub", "WG_PRESHARED_KEY": "", "WG_ENDPOINT": "198.51.100.1:51820",
    "WG_ALLOWED_IPS": "10.0.0.0/24",
}
EXPECTED_CONFIG = (
    "[Interface]\nPrivateKey = priv\nAddress = 10.0.0.2/24\nDNS = 1.1.1.1\n\n"
    "[Peer]\nPublicKey = pub\nEndpoint = 198.51.100.1:51820\nAllowedIPs = 10.0.0.0/24\n"
    "PersistentKeepalive = 25\n"
)


class WireGuardConfigTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.config_dir = self.root / "wireguard"
        self.wg_quick_log = self.root / "wg-quick.log"
        self.bin_dir = fake_bin(self.root, {
            "sudo": 'exec "$@"',
            "sysctl": '[ "$1" = "-n" ] && echo 1; exit 0',
            "od": 'echo " de ad be ef"',
            "wg-quick": 'printf "%s\\n" "$*" >> "$WG_QUICK_LOG"; [ -e "$2" ] && echo existed >> "$WG_QUICK_LOG"; exit 0',
        })
        self.env = {
            "PATH": f"{self.bin_dir}:{os.environ['PATH']}", "WG_QUICK_LOG": str(self.wg_quick_log),
            "WG_CONFIG_DIR": str(self.config_dir),
        }

    def setup_step(self, **overrides):
        return run_step("Setup WireGuard configuration", self.env | SETUP_ENV | overrides, self.root)

    def cleanup_step(self, **overrides):
        env = self.env | {
            "VALIDATION_OUTCOME": "success", "SSH_KEY_DIR": "", "SSH_KNOWN_HOST_ENTRY": "",
            "PREVIOUS_IP_FORWARD": "", "WG_CONFIG": "", "WG_STARTED": "",
        } | overrides
        return run_step("Cleanup", env, self.root)

    def test_config_is_private_and_uniquely_named_in_the_config_directory(self):
        result, outputs = self.setup_step()
        self.assertEqual(result.returncode, 0, result.stderr)
        config = self.config_dir / f"{FIXED_INTERFACE}.conf"
        self.assertEqual(outputs["wg-config"], str(config))
        self.assertEqual(outputs["wg-interface"], FIXED_INTERFACE)
        self.assertEqual(config.read_text(), EXPECTED_CONFIG)
        self.assertEqual(stat.S_IMODE(config.stat().st_mode), 0o600)
        self.assertEqual(stat.S_IMODE(self.config_dir.stat().st_mode), 0o700)

    def test_preshared_key_is_written_only_when_provided(self):
        result, outputs = self.setup_step(WG_PRESHARED_KEY="psk")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(
            Path(outputs["wg-config"]).read_text(),
            EXPECTED_CONFIG.replace("Endpoint", "PresharedKey = psk\nEndpoint"),
        )

    def test_setup_never_overwrites_an_existing_config(self):
        self.config_dir.mkdir()
        existing = self.config_dir / f"{FIXED_INTERFACE}.conf"
        existing.write_text("preexisting")
        result, outputs = self.setup_step()
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(existing.read_text(), "preexisting")
        self.assertNotIn("wg-config", outputs)

    def test_other_files_in_the_config_directory_survive_setup_and_cleanup(self):
        self.config_dir.mkdir()
        other = self.config_dir / "wg0.conf"
        other.write_text("keep me")
        _, outputs = self.setup_step()
        result, _ = self.cleanup_step(WG_CONFIG=outputs["wg-config"], WG_CONFIG_DIR=str(self.config_dir))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(other.read_text(), "keep me")
        self.assertFalse(Path(outputs["wg-config"]).exists())

    def test_cleanup_stops_the_interface_before_removing_its_config(self):
        _, outputs = self.setup_step()
        result, _ = self.cleanup_step(WG_CONFIG=outputs["wg-config"], WG_STARTED="true")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(
            self.wg_quick_log.read_text().splitlines(), [f"down {outputs['wg-config']}", "existed"],
        )
        self.assertFalse(Path(outputs["wg-config"]).exists())

    def test_cleanup_refuses_config_paths_it_would_not_have_created(self):
        self.config_dir.mkdir()
        outside = self.root / f"{FIXED_INTERFACE}.conf"
        for path in (self.config_dir / "wg0.conf", outside, self.config_dir / "wgsowDEADBEEF.conf"):
            with self.subTest(path=path.name):
                path.write_text("keep me")
                result, _ = self.cleanup_step(WG_CONFIG=str(path), WG_STARTED="true")
                self.assertEqual(result.returncode, 1)
                self.assertIn("refusing to use unexpected WireGuard config path", result.stderr)
                self.assertEqual(path.read_text(), "keep me")
                self.assertFalse(self.wg_quick_log.exists(), "wg-quick must not run for an unexpected path")


if __name__ == "__main__":
    unittest.main()
