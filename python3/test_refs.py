import unittest

from database import Database
from engine import Engine

class RefTests(unittest.TestCase):
  def test_refcolumns(self):
    with Database("refs.db", True) as db:
      with Engine(db) as en:
        en.apply(["AddTable", "Orders"])
        en.apply(["AddTable", "Rates"])
        en.apply(["AddColumn", "Rates", "Value", {}])
        en.apply(["AddColumn", "Orders", "Price", {}])
        en.apply(["AddColumn", "Orders", "Count", {}])
        en.apply(["AddColumn", "Orders", "Rate", {"type": "Ref:Rates"}])
        en.apply(["AddColumn", "Orders", "RateValue", {"formula": "rec.Rate.Value if rec.Rate else 1", "isFormula": True}])
        en.apply(["AddColumn", "Orders", "Total", {"formula": "rec.Price * rec.Count * rec.RateValue", "isFormula": True}])
        en.apply(["AddRecord", "Rates", None, {"Value": 3}])
        en.apply(["AddRecord", "Orders", None, {"Price": 10, "Count": 2, "Rate": 1}])
        self.assertEqual(db.query("select Total from Orders").fetchone()[0], 60)
        en.apply(["UpdateRecord", "Rates", 1, {"Value": 2}])
        self.assertEqual(db.query("select Total from Orders").fetchone()[0], 40)

if __name__ == '__main__':
  unittest.main()