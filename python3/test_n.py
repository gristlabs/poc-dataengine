import unittest
from common import print_times

from database import Database
from eng import Engine

class BasicTest(unittest.TestCase):
  def test_formulas(self):
    with Database("n.db", True) as db:
      with Engine(db) as en:
        en.apply(["AddTable", "Orders"])
        en.apply(["AddColumn", "Orders", "Price", {}])
        en.apply(["AddColumn", "Orders", "Count", {}])
        en.apply(["AddColumn", "Orders", "Total", {"formula": "rec.Price * rec.Count", "isFormula": True}])
        en.apply(["BulkAddRecord", "Orders", [None], {"Price": [10], "Count": [2]}])
        self.assertEqual(db.query("select Total from Orders").fetchone()[0], 20)
        en.apply(["UpdateRecord", "Orders", 1, {"Count": 6, "Price": 5}])
        self.assertEqual(db.query("select Total from Orders").fetchone()[0], 30)

if __name__ == '__main__':
  try:
    unittest.main()
  finally:
    print_times()
