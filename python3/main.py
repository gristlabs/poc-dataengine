import os
from database import Database
import sys

from engine import Engine

def main(file):
  with Database(file, True) as db:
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
      # Now add some orders with the first rate
      en.apply(["AddRecord", "Orders", None, {"Price": 10, "Count": 2, "Rate": 1}])
      # Now change rate to 2
      en.apply(["UpdateRecord", "Rates", 1, {"Value": 2}])

if __name__ == "__main__":
  file = sys.argv[1] if len(sys.argv) >= 2 else "test.db"
  file = os.path.abspath(file)
  main(file)
