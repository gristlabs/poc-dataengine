import sqlite3
import os
from typing import Any
from common import DEBUG

class SqlDatabase:
  def __init__(self, filename = ':memory:', overwrite = False):
    self.filename = filename
    self.cursor = None
    print(f'Using file {filename} for database')
    if overwrite and filename != ':memory:':
      os.unlink(filename) if os.path.exists(filename) else None
      os.unlink(filename + "-shm") if os.path.exists(filename + "-shm") else None
      os.unlink(filename + "-wal") if os.path.exists(filename + "-wal") else None
      os.unlink(filename + "-journal") if os.path.exists(filename + "-journal") else None
    
    self.cache = dict()


  def update(self, sql, arg: Any=None):
    try:
      runner = self.cursor if self.cursor else self._sql
      if arg is None:
        return runner.execute(sql)
      else:
        return runner.execute(sql, arg)
    except sqlite3.OperationalError as error:
      print(sql)
      print(error)
      raise error


  def updateMany(self, sql, arg):
    try:
      runner = self.cursor if self.cursor else self._sql
      return runner.executemany(sql, arg)
    except sqlite3.OperationalError as error:
      print(sql)
      print(error)
      raise error


  def query(self, sql, arg=None):
    try:
      runner = self.cursor if self.cursor else self._sql
      return runner.execute(sql, arg) if arg else runner.execute(sql)
    except BaseException as error:
      print("Error in query: " + sql)
      raise error


  def tran(self, action):
    if DEBUG:
      return action()
    if self.cursor:
      return action()
    else:
      self.cursor = self._sql.cursor()
      try:
        self.cursor.execute("begin")
        result = action()
        self.cursor.execute("commit")
        return result
      except BaseException as error:
        print(error)
        self.cursor.execute("rollback")
        raise error
      finally:
        self.cursor.close()
        self.cursor = None


  def prepare(self):
    self._configure()
    self._create_schema()


  def _create_schema(self):
    self._sql.execute('CREATE TABLE IF NOT EXISTS changes (tableId TEXT, colId TEXT, rowId INTEGER, PRIMARY KEY(tableId, colId, rowId))')
    self._sql.execute('CREATE TABLE IF NOT EXISTS recalc (tableId TEXT, colId TEXT, rowId INTEGER, PRIMARY KEY(tableId, colId, rowId))')
    self._sql.execute('CREATE TABLE IF NOT EXISTS _grist_Tables (id INTEGER PRIMARY KEY, tableId TEXT, summarySourceTable INTEGER DEFAULT 0)')
    self._sql.execute('''
      CREATE TABLE IF NOT EXISTS _grist_Tables_column
        (id INTEGER PRIMARY KEY, parentId INTEGER, colId TEXT, type TEXT, formula TEXT, isFormula BOOL, summarySourceCol INTEGER DEFAULT 0)
    ''')
    self._sql.execute('CREATE INDEX IF NOT EXISTS recalc_auto ON "recalc" ("tableId" ASC, "colId"	ASC)')

    # Schema for graph
    self._sql.execute('''
      CREATE TABLE IF NOT EXISTS graph (
      type TEXT default 't',
      lTable TEXT,
      lColumn TEXT,
      lRow INTEGER,
      rTable TEXT,
      rColumn TEXT,
      rRow INTEGER,
      filter BLOB DEFAULT '',
      PRIMARY KEY(type, lTable, lColumn, lRow, rTable, rColumn, rRow, filter))
    ''')

    self._sql.execute('''
      CREATE INDEX IF NOT EXISTS "_grist_Tables_column_parent" ON "_grist_Tables_column" (
        "parentId",
        "type"
      )
    ''')

    self._sql.execute('''
      CREATE INDEX IF NOT EXISTS graph_direct ON graph (
        type, typeof(lRow), typeof(rRow)
      )
    ''')

    self._sql.execute('''
      CREATE INDEX IF NOT EXISTS graph_filter ON graph (
        type, filter is not null
      )
    ''')

    
    EMPTY_GRAPH = 'SELECT 1 as lTable, 1 as lColumn, 1 as rTable, 1 as rColumn, 1 as lRow, 1 as rRow, NULL as value FROM (SELECT 1 WHERE 0)'

    self._sql.execute(f'CREATE VIEW IF NOT EXISTS generic_graph AS {EMPTY_GRAPH}')
    self._sql.execute(f'CREATE VIEW IF NOT EXISTS order_graph AS {EMPTY_GRAPH}')


  def _configure(self):
    self._sql.isolation_level = None
    if not DEBUG:
      self._sql.execute('PRAGMA encoding="UTF-8"')
      self._sql.execute('PRAGMA journal_mode = WAL;')
      self._sql.execute('PRAGMA synchronous = OFF;')
      self._sql.execute('PRAGMA trusted_schema = OFF;')

  def open(self):
    self._sql = sqlite3.connect(self.filename, cached_statements=0)
    self.prepare()

  def close(self):
    self._sql.close()

  def __enter__(self):
    self.open()
    return self

  def __exit__(self, type, value, traceback):
    self.close()
