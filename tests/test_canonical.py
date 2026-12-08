import csv
import json
import os
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FIX = os.path.join(ROOT, "tests", "data", "frozen-exp1")


class FrozenFixtureTest(unittest.TestCase):
    def test_counts(self):
        with open(os.path.join(FIX, "manifest.json")) as fh:
            manifest = json.load(fh)
        self.assertEqual(manifest["cells"], 88)
        self.assertEqual(manifest["windows"], 440)
        self.assertEqual(manifest["itl"], 48)
        self.assertEqual(manifest["decode"], 120)
        self.assertEqual(manifest["healthy"], 24)


if __name__ == "__main__":
    unittest.main()
