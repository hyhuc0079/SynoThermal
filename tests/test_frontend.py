import pathlib
import unittest


ROOT = pathlib.Path(__file__).resolve().parents[1]


class FrontendRegressionTests(unittest.TestCase):
    def test_valid_sensor_does_not_pass_empty_token_to_domtokenlist(self):
        source = (ROOT / "web" / "app.js").read_text()
        self.assertIn(
            'const state = sensor ? valueState(sensor) : "state-unavailable";',
            source
        )
        self.assertIn("if (state) node.classList.add(state);", source)
        self.assertNotIn("node.classList.add(valueState(sensor));", source)


if __name__ == "__main__":
    unittest.main()
