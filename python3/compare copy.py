import os


import sys
import sys
from os.path import dirname, join
sys.path.append(join(dirname(__file__), 'grist'))
    
import shutil
import time
from actions import TableData
from common.common import clear_times, print_times
import database
from database.database import migrate
import engine as engine
import sqlite3
import eng.engine as n
from useractions import from_repr



def old_engine(file):
  start = time.time()
  sql = sqlite3.connect(file)
  sql.row_factory = sqlite3.Row
  def read_table(table):
    cursor = sql.cursor()
    cursor.execute('SELECT * FROM ' + table)
    data = cursor.fetchall()
    rowIds = [row['id'] for row in data]
    columns = {}
    for row in data:
      for key in row.keys():
        if key != 'id':
          if key not in columns:
            columns[key] = []
          columns[key].append(row[key])
    return TableData(table, rowIds, columns)
  _grist_Tables = read_table('_grist_Tables')
  _grist_Tables_columns = read_table('_grist_Tables_column')
  geng = engine.Engine()
  geng.load_meta_tables(_grist_Tables, _grist_Tables_columns)
  for table in _grist_Tables.columns['tableId']:
    geng.load_table(read_table(table))
  geng.load_done()
  print("Old, Time: %fs %ims" % (time.time() - start, (time.time() - start) * 1000))
  sql.close()
  return geng


def calculate_new(file):
  # Work on a copy of this file
  file = os.path.abspath(file)

  copy = file + ".test.grist"
  os.unlink(copy) if os.path.exists(copy) else None
  os.unlink(copy + '-journal') if os.path.exists(copy + '-journal') else None
  shutil.copy(file, copy)
  file = copy

  migrate(file)

  with database.Database(file) as db:
    with n.Engine(db) as en:
      def run():
        start = time.time()
        en.apply(['Calculate'])
        end = time.time()
        print("New, Time: %fs %ims" % (end - start, (end - start) * 1000))
      db.tran(run)


def copy(file):
  file = os.path.abspath(file)
  copy = file + ".test.grist"
  os.unlink(copy) if os.path.exists(copy) else None
  os.unlink(copy + '-journal') if os.path.exists(copy + '-journal') else None
  shutil.copy(file, copy)
  return copy

# First compare how fast it is to load the database
# en_old = old_engine('s50.grist')

clear_times()

# Apply some actions on the Planets, this one calculates 24k records
# def old_apply(action_reprs):
#   en_old.apply_user_actions([from_repr(u) for u in action_reprs])


# print(en_old.fetch_table('Planets'))

start = time.time()
# old_apply([("UpdateRecord", "Planets", 1, {"RadiusMiles": 21212121})])
print(f"Old apply 2k {time.time() - start}")


# Create new engine, s50 is already migrated
db = database.Database(copy('s50.grist'), False)
db.open()
en_new = n.Engine(db)

start = time.time()
en_new.apply([["UpdateRecord", "Planets", 1, {"RadiusMiles": 21212121}]])
print(f"New apply 2k {time.time() - start}")


db.close()

print_times()
    