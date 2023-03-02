import math
import os
import random
import time
from common import print_times
from common.common import measure
from database import Database, migrate
import sys
import shutil

from eng import Engine

total = 0


with Database("speed.db") as db:
  with Engine(db) as en:
    start = time.time()

    @measure
    def raw():
      db.all("select colRef, rowId from recalc")

    for i in range(10_000):
      # print(i) if i % 1000 == 0 else None
      db.update("insert into changes (colRef, rowId) values (?, ?)", (random.randint(0, 100), random.randint(0, 100)))
      en.invalidate()
      en.clear_changes()
      en.getNextCells()
      raw()


print(f"Time: {time.time() - start}")
print(f"Total: {total}")
print_times()
