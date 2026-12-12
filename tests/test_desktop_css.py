import pathlib
import re
import subprocess
import tarfile
import tempfile
import unittest


ROOT = pathlib.Path(__file__).resolve().parents[1]


class DesktopStylesTest(unittest.TestCase):
    def test_packaged_panel_is_isolated_from_dsm(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "test.spk"
            subprocess.run(["sh", ROOT / "scripts/build-spk.sh", path], check=True)
            with tarfile.open(path) as outer, tarfile.open(
                fileobj=outer.extractfile("package.tgz")
            ) as pkg:
                def read(name):
                    return pkg.extractfile(name).read().decode()

                desktop = read("ui/style.css")
                self.assertFalse(re.sub(r"/\*.*?\*/", "", desktop, flags=re.S).strip())
                self.assertIn('href="synothermal-panel.css?', read("ui/index.html"))
                self.assertIn('href="style.css?', read("www/index.html"))
                for directory in ("ui", "www"):
                    self.assertIn('class="synothermal-panel"', read(directory + "/index.html"))
                panel = read("ui/synothermal-panel.css")
                self.assertEqual(panel, read("www/style.css"))
                self.assertIn("html.synothermal-panel body {", panel)
                self.assertNotIn(":root {", panel)
