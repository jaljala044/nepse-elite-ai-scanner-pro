import unittest
from datetime import date
from scripts.audit_issue20_listing_archive import classify, derive, build

from scripts.audit_issue20_listing_archive import archive_lineage

class LineageTests(unittest.TestCase):
    def test_identical(self):
        records=[{"symbol":"A","source_file_sha256":"a"*64} for _ in range(2)]
        self.assertEqual(archive_lineage(records),{"identical_archive_bytes":1})
        self.assertTrue(all(not r["source_independence_verified"] for r in records))
    def test_different(self):
        records=[{"symbol":"A","source_file_sha256":x*64} for x in ("a","b")]
        self.assertEqual(archive_lineage(records),{"different_bytes_independence_unverified":1})
    def test_missing(self):
        records=[{"symbol":"A","source_file_sha256":""}]
        self.assertEqual(archive_lineage(records),{"incomplete_source_evidence":1})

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
