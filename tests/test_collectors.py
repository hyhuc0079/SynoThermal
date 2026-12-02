import os
import tempfile
import unittest

from collectors import (
    classify_hwmon_temperature,
    collect_hwmon,
    parse_nvme_temperature,
    parse_synodisk_enum,
)
from hba_mpi import decode_temperature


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
