import os
from database import Database
import sys

from engine import Engine

def main(file):
  with Database(file) as db:
    with Engine(db) as en:
      en.apply(['Calculate'])
      # en.apply(["UpdateRecord", "Table1", 1, {"A": 99}])

if __name__ == "__main__":
  # file = sys.argv[1] if len(sys.argv) >= 2 else "./crm.db"
  file = sys.argv[1] if len(sys.argv) >= 2 else "./invest.db"
  file = os.path.abspath(file)
  main(file)
