"""The version of the next release."""

import importlib.util
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent.parent / "packaging" / "next_version.py"
spec = importlib.util.spec_from_file_location("next_version", SCRIPT)
release = importlib.util.module_from_spec(spec)
spec.loader.exec_module(release)


class Release(unittest.TestCase):
    def test_the_highest_tag_counts_and_other_tags_do_not(self):
        self.assertEqual(release.released(["v0.5.9", "v0.5.10", "v0.4.99", "test", "v9", "v1.0.0-beta"]), (0, 5, 10))
        self.assertIsNone(release.released([]))

    def test_the_last_number_goes_up(self):
        self.assertEqual(release.next_version((0, 5, 2), (0, 5, 2)), (0, 5, 3))
        self.assertEqual(release.next_version((0, 5, 2), (0, 5, 9)), (0, 5, 10))

    def test_a_version_raised_by_hand_stays(self):
        self.assertEqual(release.next_version((0, 6, 0), (0, 5, 9)), (0, 6, 0))
        self.assertEqual(release.next_version((0, 5, 2), None), (0, 5, 2))

    def test_the_version_line_is_found(self):
        self.assertTrue(release.LINE.search(release.FILE.read_text(encoding="utf-8")))


if __name__ == "__main__":
    unittest.main()
