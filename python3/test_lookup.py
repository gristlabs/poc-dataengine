import unittest
from common import print_times

from database import Database
from eng import Engine

class LookupTests(unittest.TestCase):
  def test_lookups(self):
    with Database("lookup.db", True) as db:
      with Engine(db) as en:
        en.apply(["AddTable", "Users"])
        en.apply(["AddColumn", "Users", "Email", {"type": "Text"}])
        en.apply(["AddColumn", "Users", "Name", {"type": "Text"}])
        en.apply(["AddTable", "Logs"])
        en.apply(["AddColumn", "Logs", "Email", {"type": "Text"}])
        en.apply(["AddColumn", "Logs", "User", {"type": "Ref:Users", "formula": "Users.lookupOne(Email=$Email)", "isFormula": True}])
        en.apply(["AddColumn", "Logs", "UserName", {"type": "Text", "formula": "$User.Name if $User else None", "isFormula": True}])

        en.apply(["AddRecord", "Users", None, {"Email": "test@test.com", "Name": "Bob"}])
        en.apply(["AddRecord", "Logs", None, {"Email": "test@test.com"}])
        
        self.assertEqual(db.query("select UserName from Logs").fetchone()[0], "Bob")
        for i in range(10):
          en.apply(["UpdateRecord", "Users", 1, {"Name": "Test %d" % i}])
          self.assertEqual(db.query("select UserName from Logs").fetchone()[0], "Test %d" % i)

  @unittest.skip("Not implemented")
  def test_lookup_id(self):
    with Database("lookupid.db", True) as db:
      with Engine(db) as en:
        en.apply(["AddTable", "Log"])
        en.apply(["AddColumn", "Log", "Value", {"type": "Int"}])
        en.apply(["AddColumn", "Log", "Sum", {"type": "Int", "formula": '''(Log.lookupOne(id=($id-1)).Sum + $Value) if Log.lookupOne(id=($id-1)).id else $Value''', "isFormula": True}])

        en.apply(["AddRecord", "Log", None, {"Value": 1}])
        en.apply(["AddRecord", "Log", None, {"Value": 2}])
        en.apply(["AddRecord", "Log", None, {"Value": 3}])
        
        self.assertEqual(db.query("select Sum from Log where id = 3").fetchone()[0], 6)


        # Remove second record
        en.apply(["DeleteRecord", "Log", 2])

        self.assertEqual(db.query("select Sum from Log where id = 3").fetchone()[0], 3)

        en.apply(["AddRecord", "Log", None, {"Value": 4}])
        self.assertEqual(db.query("select Sum from Log where id = 4").fetchone()[0], 7)


if __name__ == '__main__':
  unittest.main()
  print_times()