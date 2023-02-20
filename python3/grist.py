import os
from common import print_times
from database import Database, migrate
import sys
import shutil

from engine import Engine

def main(file):
  # Work on a copy of this file
  file = os.path.abspath(file)
  copy = file + ".test.db"

  os.unlink(copy) if os.path.exists(copy) else None
  os.unlink(copy + '-journal') if os.path.exists(copy + '-journal') else None


  # Make a copy
  shutil.copy(file, file + ".test.db")
  file = file + ".test.db"

  migrate(file)

  with Database(file) as db:
    with Engine(db) as en:
      en.apply(['Calculate'])
      # en.apply(["UpdateRecord", "Table1", 1, {"A": 99}])

if __name__ == "__main__":
  # file = sys.argv[1] if len(sys.argv) >= 2 else "./crm.db"
  file = sys.argv[1] if len(sys.argv) >= 2 else "./invest.db"
  file = os.path.abspath(file)
  main(file)
  print_times()
