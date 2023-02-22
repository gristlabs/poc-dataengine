import os
import time
from common import print_times
from database import Database, migrate
import sys
import shutil

from engine import Engine

def main(file):
  # Work on a copy of this file
  file = os.path.abspath(file)

  MAKE_COPY = True

  if MAKE_COPY:
    copy = file + ".test.grist"
    os.unlink(copy) if os.path.exists(copy) else None
    os.unlink(copy + '-journal') if os.path.exists(copy + '-journal') else None
    shutil.copy(file, file + ".test.grist")
    file = file + ".test.grist"

  migrate(file)

  with Database(file) as db:
    with Engine(db) as en:
      def run():
        start = time.time()
        en.apply(['Calculate'])
        end = time.time()
        print("Time: %fs %ims" % (end - start, (end - start) * 1000))
      db.tran(run)

if __name__ == "__main__":
  file = sys.argv[1] if len(sys.argv) >= 2 else "./s50.grist"
  # file = sys.argv[1] if len(sys.argv) >= 2 else "./s25000.grist"
  # file = sys.argv[1] if len(sys.argv) >= 2 else "./1m.grist"
  # file = sys.argv[1] if len(sys.argv) >= 2 else "./retry.grist"
  # file = sys.argv[1] if len(sys.argv) >= 2 else "./crm.db"
  # file = sys.argv[1] if len(sys.argv) >= 2 else "./invest.db"
  file = os.path.abspath(file)
  main(file)
  print_times()
