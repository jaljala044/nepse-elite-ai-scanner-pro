import unittest
from datetime import date
from scripts.join_gap_keys_lifecycle_calendar import lifecycle_state


class LifecycleStateTests(unittest.TestCase):
    def test_states(self):
        d = date(2020, 1, 1)
        self.assertEqual(lifecycle_state("2019-01-01", "verified_primary_notice", d),
                         "within_verified_lifecycle")
        self.assertEqual(lifecycle_state("2021-01-01", "verified_secondary_notice", d),
                         "pre_listing")
        self.assertEqual(lifecycle_state("", "unverified", d), "unverified_lifecycle")
        self.assertEqual(lifecycle_state("2019-01-01", "unverified", d),
                         "unverified_lifecycle")
        self.assertEqual(lifecycle_state("", "verified_primary_notice", d),
                         "unverified_lifecycle")


if __name__ == "__main__":
    unittest.main()
