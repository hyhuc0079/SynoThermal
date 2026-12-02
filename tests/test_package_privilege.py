import json
import pathlib
import unittest


ROOT = pathlib.Path(__file__).resolve().parents[1]


class PackagePrivilegeTests(unittest.TestCase):
    def test_package_and_lifecycle_run_without_root_privileges(self):
        config = json.loads((ROOT / "packaging" / "conf" / "privilege").read_text())
        self.assertEqual(config["defaults"]["run-as"], "package")
        self.assertEqual(config["username"], "synothermal")
        self.assertEqual(config["groupname"], "synothermal")
        for action in config.get("ctrl-script", []):
            self.assertEqual(action.get("run-as", "package"), "package")

    def test_no_privileged_collector_is_packaged_or_referenced(self):
        self.assertFalse((ROOT / "src" / "privileged_collector.py").exists())
        build_script = (ROOT / "scripts" / "build-spk.sh").read_text()
        self.assertNotIn("privileged_collector.py", build_script)

    def test_lifecycle_does_not_switch_to_root(self):
        script = (ROOT / "packaging" / "scripts" / "start-stop-status").read_text()
        self.assertNotIn("su -", script)
        self.assertNotIn("chown root", script)


if __name__ == "__main__":
    unittest.main()
