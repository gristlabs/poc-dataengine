'''
Functions to create a new or old engine and load a database into it.
'''

import os
import sys
import sys
from os.path import dirname, join

from database.sqldatabase import clear_db_state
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


def get_new(file = ":memory:"):
  db = database.Database(file)
  db.open()
  return n.Engine(db)

def get_old():
  eng = engine.Engine()
  eng.load_empty()
  eng.load_done()
  return eng


def load_old(file, calculate = True):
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
  if calculate:
    geng.load_done()
  sql.close()
 
  return geng


def load(file):
  return n.Engine(database.Database(file, False))

def load_new(file, calculate = True):
  file = os.path.abspath(file)
  random = str(time.time())
  copy = file + f".{random}.grist"
  os.unlink(copy) if os.path.exists(copy) else None
  clear_db_state(copy) if os.path.exists(copy) else None
  shutil.copy(file, copy)
  file = copy
  migrate(file)
  db = database.Database(file, False)
  db.open() # Ignore closing it for now.
  en = n.Engine(db)
  if calculate:
    en.apply(['Calculate'])
  return en

    