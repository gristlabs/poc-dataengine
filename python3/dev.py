import math
import os
import random
import time
from common import print_times
from database import Database, migrate
import sys
import shutil

from engine import Engine

def main(file):
  # Work on a copy of this file
  file = os.path.abspath(file)

  MAKE_COPY = False

  if MAKE_COPY:
    copy = file + ".test.grist"
    os.unlink(copy) if os.path.exists(copy) else None
    os.unlink(copy + '-journal') if os.path.exists(copy + '-journal') else None
    shutil.copy(file, file + ".test.grist")
    file = file + ".test.grist"

  # migrate(file)

  with Database(file) as db:
    radius = random.randint(1, 1000)
    print(f'Radius: {radius}')
    prev = db.query("select count(*),  PlanetRadiusMiles from SalesRecords group by PlanetRadiusMiles").fetchall()
    with Engine(db) as en:
      def start():
        en.apply(["UpdateRecord", "Planets", 1, {"RadiusMiles": radius}])
      db.tran(start)
    
    after = db.query("select count(*),  PlanetRadiusMiles from SalesRecords group by PlanetRadiusMiles").fetchall()

    print(prev)
    print(after)


if __name__ == "__main__":
  file = sys.argv[1] if len(sys.argv) >= 2 else "./s50.grist"
  # file = sys.argv[1] if len(sys.argv) >= 2 else "./s25000.grist"
  # file = sys.argv[1] if len(sys.argv) >= 2 else "./retry.grist"
  # file = sys.argv[1] if len(sys.argv) >= 2 else "./crm.db"
  # file = sys.argv[1] if len(sys.argv) >= 2 else "./invest.db"
  file = os.path.abspath(file)
  main(file)
  print_times()
