import csv
import hashlib
import sys
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from extract_issue20_archive_boundaries import boundaries

class BoundaryTests(unittest.TestCase):
    def test_boundaries(self):
        data=b"date,open,high,low,close,volume\n2020-01-01,10,9,8,9,5\n2020-01-02,9,10,8,9,0\n2020-01-03,9,10,8,9,5\n"
        self.assertEqual(boundaries(data,hashlib.sha256(data).hexdigest()),{"first_raw_date":"2020-01-01","first_date":"2020-01-02","first_positive_volume_date":"2020-01-03"})
    def test_malformed_csv_is_rejected(self):
        data=b'date,open,high,low,close,volume\\n2020-01-01,"10,10,8,9,5\\n'
        with self.assertRaises(csv.Error):
            boundaries(data,hashlib.sha256(data).hexdigest())

    def test_hash(self):
        with self.assertRaises(ValueError):
            boundaries(b"x","0"*64)
    def test_zero_volume(self):
        data=b"date,open,high,low,close,volume\n2020-01-02,9,10,8,9,0\n"
        self.assertIsNone(boundaries(data,hashlib.sha256(data).hexdigest())["first_positive_volume_date"])
    def test_nonpositive_prices_are_not_valid_ohlcv(self):
        data=(b"date,open,high,low,close,volume\n"
              b"2020-01-01,10,10,0,9,5\n"
              b"2020-01-02,-1,10,-1,9,5\n"
              b"2020-01-03,9,10,8,9,0\n"
              b"2020-01-04,9,10,8,9,5\n")
        result=boundaries(data,hashlib.sha256(data).hexdigest())
        self.assertEqual(result,{"first_raw_date":"2020-01-01",
                                 "first_date":"2020-01-03",
                                 "first_positive_volume_date":"2020-01-04"})
