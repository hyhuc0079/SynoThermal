import json
import pathlib
import unittest


ROOT = pathlib.Path(__file__).resolve().parents[1]


class PackagePrivilegeTests(unittest.TestCase):
    def test_service_runs_as_package_and_only_probe_hooks_run_as_root(self):
        config = json.loads((ROOT / "packaging" / "conf" / "privilege").read_text())
        self.assertEqual(config["defaults"]["run-as"], "package")
        self.assertEqual(config["username"], "synothermal")
        self.assertEqual(config["groupname"], "synothermal")
        actions = {item["action"]: item["run-as"] for item in config.get("ctrl-script", [])}
        self.assertEqual(actions, {"postinst": "root", "postupgrade": "root", "postuninst": "root"})

    def test_no_privileged_collector_is_packaged_or_referenced(self):
        self.assertFalse((ROOT / "src" / "privileged_collector.py").exists())
        build_script = (ROOT / "scripts" / "build-spk.sh").read_text()
        self.assertNotIn("privileged_collector.py", build_script)

    def test_arc_hba_probe_is_installed_outside_package_target_as_root_owned(self):
        probe = ROOT / "tools" / "hardware-audit" / "hba_mpi_temp_probe.py"
        build_script = (ROOT / "scripts" / "build-spk.sh").read_text()
        collector = (ROOT / "src" / "collectors.py").read_text()
        postinst = (ROOT / "packaging" / "scripts" / "postinst").read_text()
        postupgrade = (ROOT / "packaging" / "scripts" / "postupgrade").read_text()
        postuninst = (ROOT / "packaging" / "scripts" / "postuninst").read_text()
        self.assertTrue(probe.is_file())
        self.assertIn("hba_mpi_temp_probe.py", build_script)
        self.assertIn("sha256sum", build_script)
        self.assertIn("__HBA_PROBE_SHA256__", build_script)
        self.assertIn('HBA_PROBE_PATH = "/var/packages/SynoThermal/privileged/hba_mpi_temp_probe.py"', collector)
        for script in (postinst, postupgrade):
            self.assertIn("__HBA_PROBE_SHA256__", script)
            self.assertIn("install_hba_probe", script)
            self.assertIn("chown root:root", script)
            self.assertIn('PROBE_TARGET="${PRIV_DIR}/hba_mpi_temp_probe.py"', script)
        self.assertIn("hba_mpi_temp_probe.py", postuninst)

    def test_package_user_supervisor_restarts_http_service(self):
        supervisor = (ROOT / "src" / "supervisor.py").read_text()
        lifecycle = (ROOT / "packaging" / "scripts" / "start-stop-status").read_text()
        self.assertIn("supervisor.py", lifecycle)
        self.assertIn("subprocess.Popen", supervisor)
        self.assertIn("restarting in 5 seconds", supervisor)
        self.assertNotIn("shell=True", supervisor)

    def test_lifecycle_does_not_switch_to_root(self):
        script = (ROOT / "packaging" / "scripts" / "start-stop-status").read_text()
        self.assertNotIn("su -", script)
        self.assertNotIn("chown root", script)


if __name__ == "__main__":
    unittest.main()
