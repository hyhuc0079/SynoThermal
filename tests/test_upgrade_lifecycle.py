import pathlib
import unittest


ROOT = pathlib.Path(__file__).resolve().parents[1]


class UpgradeLifecycleTests(unittest.TestCase):
    def test_upgrade_hooks_are_included_in_spk(self):
        build = (ROOT / "scripts" / "build-spk.sh").read_text()
        workflow = (ROOT / ".github" / "workflows" / "build-spk.yml").read_text()
        self.assertIn('preupgrade" "$SPK_DIR/scripts/preupgrade"', build)
        self.assertIn('postupgrade" > "$SPK_DIR/scripts/postupgrade"', build)
        self.assertIn('grep -Fx "scripts/preupgrade"', workflow)
        self.assertIn('grep -Fx "scripts/postupgrade"', workflow)

    def test_preupgrade_is_read_only(self):
        script = (ROOT / "packaging" / "scripts" / "preupgrade").read_text()
        for forbidden in ("rm ", "rm-", "mv ", "cp ", "mkdir ", "chmod ", "touch "):
            self.assertNotIn(forbidden, script)

    def test_postupgrade_validates_payload_and_preserves_state(self):
        script = (ROOT / "packaging" / "scripts" / "postupgrade").read_text()
        self.assertIn('server.py supervisor.py', script)
        self.assertIn('"$VAR_DIR/config"', script)
        self.assertIn('"$VAR_DIR/data"', script)
        self.assertNotIn('rm -rf "$VAR_DIR', script)
        self.assertNotIn('rm -rf "$PKG_BASE', script)
        self.assertIn('rm -f "$tmp"', script)
        self.assertIn('cp "$PROBE_SOURCE" "$tmp"', script)
        self.assertIn('mv -f "$tmp" "$PROBE_TARGET"', script)

    def test_old_postuninst_never_wipes_persistent_var(self):
        script = (ROOT / "packaging" / "scripts" / "postuninst").read_text()
        self.assertIn("/var/packages/SynoThermal/var/run/server.pid", script)
        self.assertNotIn("rm -rf", script)
        self.assertNotIn("rm -r", script)

    def test_release_version_is_bumped(self):
        info = (ROOT / "packaging" / "INFO").read_text()
        self.assertIn('version="0.1.0-0008"', info)


if __name__ == "__main__":
    unittest.main()
