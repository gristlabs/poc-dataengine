import unittest

from database import Database
from eng import Engine

class LookupListTests(unittest.TestCase):
  @unittest.skip("Not implemented")
  def test_lookup_list_columns(self):
    with Database('lookup_list.db', True) as db:
      with Engine(db) as en:
        en.apply(["AddTable", "People", {}])
        en.apply(["AddColumn", "People", "Name", {"type": "Text"}])
        en.apply(["AddColumn", "People", "Adult", {"type": "Int"}])
        en.apply(["AddColumn", "People", "Parents", {"type": "RefList:People", "isFormula": True, "formula": "[] if $Adult else People.lookupRecords(Adult=1)"}])
        en.apply(["AddColumn", "People", "Count", {"type": "Int", "isFormula": True, "formula": "len(rec.Parents)"}])
        en.apply(["AddColumn", "People", "ParentNames", {"type": "Text", "isFormula": True, "formula": "','.join([p.Name for p in rec.Parents])"}])

        en.apply(["AddRecord", "People", None, {"Name": "John"}])
        en.apply(["AddRecord", "People", None, {"Name": "Mary"}])
        en.apply(["AddRecord", "People", None, {"Name": "Bob"}])

        self.assertEqual(db.query("select ParentNames from People where id = 3").fetchone()[0], "")

        # Set John and Mary as adults
        en.apply(["UpdateRecord", "People", 1, {"Adult": 1}])
        self.assertEqual(db.query("select ParentNames from People where id = 3").fetchone()[0], "John")
        en.apply(["UpdateRecord", "People", 2, {"Adult": 1}])
        # And check that the formula is updated
        self.assertEqual(db.query("select ParentNames from People where id = 3").fetchone()[0], "John,Mary")

        en.apply(["UpdateRecord", "People", 1, {"Adult": 0}])
        self.assertEqual(db.query("select ParentNames from People where id = 3").fetchone()[0], "Mary")


if __name__ == '__main__':
  unittest.main()


  