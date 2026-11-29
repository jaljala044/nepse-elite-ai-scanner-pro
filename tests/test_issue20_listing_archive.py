import unittest
from datetime import date
from scripts.audit_issue20_listing_archive import classify, derive, build

class ListingAuditTests(unittest.TestCase):
    def test_prelisting(self):
        self.assertEqual(classify(date(2020,1,2),"2020-01-01",30)[0],"date_suspect")
    def test_late(self):
        self.assertEqual(classify(date(2020,1,1),"2020-02-01",30)[0],"archive_boundary_unresolved")
    def test_consistent(self):
        self.assertEqual(classify(date(2020,1,1),"2020-01-02",30)[0],"date_consistent_with_archive")
    def test_missing(self):
        self.assertEqual(classify(date(2020,1,1),"",30)[0],"no_archive_coverage")
    def test_calendar(self):
        sessions=[date(2020,1,2),date(2020,1,5)]
        self.assertEqual(derive(date(2020,1,3),sessions),"2020-01-05")
        self.assertEqual(derive(date(2020,1,1),sessions),"")
        self.assertEqual(derive(date(2020,1,6),sessions),"")
    def test_incomplete_population(self):
        with self.assertRaises(ValueError):
            build([],[],[],{})
    def test_invalid_threshold(self):
        with self.assertRaises(ValueError):
            build([],[],[],{},-1)

if __name__ == "__main__":
    unittest.main()
