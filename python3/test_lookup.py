import unittest
from common import print_times

from database import Database
from engine import Engine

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

if __name__ == '__main__':
  unittest.main()
  print_times()