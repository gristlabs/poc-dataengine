import unittest

from database import Database
from engine import Engine

class SummariesTest(unittest.TestCase):
  def test_lookup_list_columns(self):
    with Database('sums.db', True) as db:
      with Engine(db) as en:
        en.apply(["AddTable", "Orders", {}])
        en.apply(["AddColumn", "Orders", "Status", {"type": "Int"}])
        en.apply(["AddColumn", "Orders", "Value", {"type": "Int"}])

        en.apply(["AddRecord", "Orders", None, {"Status": 1, "Value": 100}])
        en.apply(["AddRecord", "Orders", None, {"Status": 1, "Value": 200}])
        en.apply(["AddRecord", "Orders", None, {"Status": 2, "Value": 300}])
        en.apply(["AddRecord", "Orders", None, {"Status": 2, "Value": 400}])

        en.apply(["AddSummary", "Report", "Orders", ["Status"]])
        # Add first summary column
        en.apply(["AddColumn", "Report", "Sum", {"type": "Int", "isFormula": True, "formula": "sum($group.Value)"}])

        # Check that it works
        self.assertEqual(db.query("select Sum from Report where Status = 1").fetchone()[0], 300)
        self.assertEqual(db.query("select Sum from Report where Status = 2").fetchone()[0], 700)

        # Modify values
        en.apply(["UpdateRecord", "Orders", 1, {"Value": 600}])
        self.assertEqual(db.query("select Sum from Report where Status = 1").fetchone()[0], 800)
        self.assertEqual(db.query("select Sum from Report where Status = 2").fetchone()[0], 700)

        # Add second summary column
        en.apply(["AddColumn", "Report", "Count", {"type": "Int", "isFormula": True, "formula": "len($group)"}])
        self.assertEqual(db.query("select Count from Report where Status = 1").fetchone()[0], 2)
        self.assertEqual(db.query("select Count from Report where Status = 2").fetchone()[0], 2)

        # Add new record with status 1
        en.apply(["AddRecord", "Orders", None, {"Status": 1, "Value": 700}])
        self.assertEqual(db.query("select Count from Report where Status = 1").fetchone()[0], 3)
        self.assertEqual(db.query("select Sum from Report where Status = 1").fetchone()[0], 1500)



if __name__ == '__main__':
  unittest.main()


  