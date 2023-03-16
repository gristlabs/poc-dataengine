import unittest

from database import Database
from eng import Engine

class RefListTests(unittest.TestCase):
  @unittest.skip("Not implemented")
  def test_reflist_columns(self):
    with Database("reflist.db", True) as db:
      with Engine(db) as en:
        en.apply(["AddTable", "People", {}])
        en.apply(["AddColumn", "People", "Name", {}])
        en.apply(["AddColumn", "People", "Parents", {"type": "RefList:People"}])
        en.apply(["AddColumn", "People", "Count", {"type": "Int", "isFormula": True, "formula": "len(rec.Parents)"}])
        en.apply(["AddColumn", "People", "ParentNames", {"type": "Text", "isFormula": True, "formula": "','.join([p.Name for p in rec.Parents])"}])


        en.apply(["AddRecord", "People", None, {"Name": "John"}])
        en.apply(["AddRecord", "People", None, {"Name": "Mary"}])
        en.apply(["AddRecord", "People", None, {"Name": "Bob", "Parents": [1, 2]}])

        self.assertEqual(db.query("select ParentNames from People where id = 3").fetchone()[0], "John,Mary")

        # Modify John's name
        en.apply(["UpdateRecord", "People", 1, {"Name": "Johnathan"}])
        # And check that the formula is updated
        self.assertEqual(db.query("select ParentNames from People where id = 3").fetchone()[0], "Johnathan,Mary")

if __name__ == '__main__':
  unittest.main()


  