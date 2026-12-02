from pathlib import Path
import os
import tempfile
import unittest
from unittest import mock

from collectors import (
    ARC_SPM_EXEC,
    HardwareMonitor,
    HBA_PROBE_PATH,
    classify_hwmon_temperature,
    collect_hba,
    collect_hwmon,
    collect_nvme,
    parse_hba_probe_output,
    parse_nvme_temperature,
    parse_synodisk_enum,
    run_spm_exec,
)
from hba_mpi import decode_temperature


PROBE_SOURCE = Path(__file__).resolve().parents[1] / "tools/hardware-audit/hba_mpi_temp_probe.py"


class SynoThermalParserTests(unittest.TestCase):
    def test_synodisk_enum_parses_disk_blocks_and_ignores_unmapped_slot(self):
        sample = """
************ Disk Info ***************
>> Disk id: 1
>> Slot id: -1
>> Disk path: /dev/sata2
>> Disk model: WD20EFRX-68EUZN0
>> Total capacity: 1863.02 GB
>> Tempeture: 35 C
************ Disk Info ***************
>> Disk id: 9
>> Slot id: 7
>> Disk path: /dev/sata8
>> Disk model: WDC WUH721818ALE6L4
>> Total capacity: 16764.00 GB
>> Tempeture: 39 C
"""
        disks = parse_synodisk_enum(sample)
        self.assertEqual(len(disks), 2)
        self.assertEqual(disks[0]["path"], "/dev/sata2")
        self.assertEqual(disks[0]["temperature_c"], 35.0)
        self.assertIsNone(disks[0]["slot_id"])
        self.assertEqual(disks[1]["slot_id"], "7")
        self.assertEqual(disks[1]["model"], "WDC WUH721818ALE6L4")

    def test_nvme_temperature_parser(self):
        self.assertEqual(
            parse_nvme_temperature("temperature                         : 38 C\n"),
            38
        )
        self.assertIsNone(parse_nvme_temperature("temperature : 0 C\n"))

    def test_nvme_rejects_negative_sentinel_and_reads_decimal_composite(self):
        self.assertIsNone(parse_nvme_temperature("temperature : -1.00 C\n"))
        self.assertIsNone(parse_nvme_temperature("temperature : 0 C\n"))
        self.assertEqual(parse_nvme_temperature("temperature : 38.5 C\n"), 38.5)

    def test_nvme_controllers_are_polled_independently_through_spm_exec(self):
        def fake_read(path, default=""):
            if path.endswith("/model"):
                return "Intel Optane"
            return default

        with (
            mock.patch("collectors.glob.glob", return_value=["/dev/nvme0", "/dev/nvme1"]),
            mock.patch("collectors.find_trusted_executable", return_value="/sbin/nvme"),
            mock.patch(
                "collectors.run_spm_exec",
                side_effect=["temperature : 38 C\n", RuntimeError("Permission denied")]
            ) as execute,
            mock.patch("collectors.read_text", side_effect=fake_read),
        ):
            result = collect_nvme()

        self.assertTrue(result["found"])
        self.assertEqual(len(result["sensors"]), 2)
        self.assertEqual(result["sensors"][0]["value"], 38)
        self.assertEqual(result["sensors"][0]["status"], "valid")
        self.assertIsNone(result["sensors"][1]["value"])
        self.assertEqual(result["sensors"][1]["status"], "authorization_required")
        self.assertEqual(execute.call_count, 2)
        self.assertEqual(
            execute.call_args_list[0].args[0],
            ["/sbin/nvme", "smart-log", "/dev/nvme0"]
        )

    def test_hba_probe_parser_accepts_ioc_and_ignores_absent_board_temperature(self):
        output = """
========== HBA MPI TEMPERATURE ==========
IOC Temperature: 55 C
Board Temperature: Not present
"""
        sensors = parse_hba_probe_output(output)
        self.assertEqual(len(sensors), 1)
        self.assertEqual(sensors[0]["id"], "hba.host4.ioc")
        self.assertEqual(sensors[0]["value"], 55)

    def test_hba_uses_the_packaged_probe_via_spm_exec(self):
        output = "IOC Temperature: 55 C\nBoard Temperature: Not present\n"
        with (
            mock.patch("collectors.os.path.isdir", return_value=True),
            mock.patch("collectors.read_text", return_value="mpt2sas"),
            mock.patch("collectors.is_trusted_root_file", return_value=True),
            mock.patch("builtins.open", mock.mock_open(read_data=PROBE_SOURCE.read_bytes())),
            mock.patch("collectors.find_trusted_executable", return_value="/bin/python3"),
            mock.patch("collectors.run_spm_exec", return_value=output) as execute,
        ):
            result = collect_hba()

        self.assertTrue(result["found"])
        self.assertEqual(result["sensors"][0]["value"], 55)
        args = execute.call_args.args[0]
        self.assertEqual(args[:2], ["/bin/python3", "-I"])
        self.assertEqual(args[2], HBA_PROBE_PATH)

    def test_spm_exec_receives_only_absolute_trusted_argv_without_shell(self):
        completed = mock.Mock(returncode=0, stdout="temperature : 38 C\n", stderr="")
        with (
            mock.patch("collectors.is_trusted_root_file", return_value=True),
            mock.patch("collectors.subprocess.run", return_value=completed) as run,
        ):
            output = run_spm_exec(["/sbin/nvme", "smart-log", "/dev/nvme0"])

        self.assertIn("temperature : 38 C", output)
        self.assertEqual(
            run.call_args.args[0],
            [ARC_SPM_EXEC, "/sbin/nvme", "smart-log", "/dev/nvme0"]
        )
        self.assertFalse(run.call_args.kwargs.get("shell", False))

    def test_failed_nvme_authorization_preserves_last_success_as_stale(self):
        monitor = HardwareMonitor()
        last_success = "2026-12-03T03:00:00+08:00"
        monitor._cache["nvme"] = {
            "found": True,
            "errors": [],
            "sensors": [{
                "id": "nvme0.composite",
                "value": 38,
                "status": "valid",
                "last_success_at": last_success
            }]
        }
        monitor._source_status["nvme"] = {
            "status": "ok",
            "updated_at": last_success,
            "last_success_at": last_success,
            "error": None
        }

        monitor._poll("nvme", lambda: {
            "found": True,
            "errors": ["nvme0: Permission denied"],
            "sensors": [{
                "id": "nvme0.composite",
                "value": None,
                "status": "authorization_required",
                "error": "Permission denied"
            }]
        })

        sensor = monitor._cache["nvme"]["sensors"][0]
        self.assertEqual(sensor["status"], "stale")
        self.assertEqual(sensor["value"], 38)
        self.assertEqual(sensor["last_success_at"], last_success)
        self.assertEqual(monitor._source_status["nvme"]["status"], "authorization_required")

    def test_nct6798_suspicious_and_unverified_channels(self):
        self.assertEqual(classify_hwmon_temperature("nct6798", "SYSTIN", 25000), "unverified")
        self.assertEqual(classify_hwmon_temperature("nct6798", "AUXTIN1", 108000), "suspect")
        self.assertEqual(classify_hwmon_temperature("nct6798", "PCH_CHIP_TEMP", 0), "unavailable")
        self.assertEqual(classify_hwmon_temperature("coretemp", "Package id 0", 35000), "valid")

    def test_hwmon_discovery_uses_names_not_hwmon_indices(self):
        with tempfile.TemporaryDirectory() as root:
            device = os.path.join(root, "hwmon1")
            os.makedirs(device)
            with open(os.path.join(device, "name"), "w") as stream:
                stream.write("nct6798\n")
            fixtures = {
                "temp1_input": "25000\n",
                "temp1_label": "SYSTIN\n",
                "temp7_input": "34500\n",
                "temp7_label": "PECI Agent 0\n",
                "fan2_input": "2303\n",
                "pwm1": "153\n",
                "pwm1_enable": "1\n",
            }
            for name, value in fixtures.items():
                with open(os.path.join(device, name), "w") as stream:
                    stream.write(value)
            result = collect_hwmon(root)
            self.assertEqual(result["sensors"][0]["value"], 25.0)
            self.assertEqual(result["sensors"][0]["status"], "unverified")
            peci = next(sensor for sensor in result["sensors"] if sensor["label"] == "PECI Agent 0")
            self.assertEqual(peci["value"], 34.5)
            self.assertEqual(peci["group"], "cpu")
            self.assertEqual(peci["status"], "valid")
            self.assertEqual(result["fans"][0]["rpm"], 2303)
            self.assertEqual(result["pwms"][0]["raw"], 153)
            self.assertEqual(result["pwms"][0]["percent"], 60.0)

    def test_mpi_page_temperature_decoder(self):
        page = bytes.fromhex(
            "040a070000000802000000000c0100003700020100000000170000015144000001000001bd720200"
        )
        self.assertEqual(decode_temperature(page, 0x10), 55)
        self.assertIsNone(decode_temperature(page, 0x14))


if __name__ == "__main__":
    unittest.main()
