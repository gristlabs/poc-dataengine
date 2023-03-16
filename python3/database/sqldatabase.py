'''
Basic database abstraction layer for sqlite3. This also creates a structure or the new engine
and is able to migrate old database formats to the new one (mainly converting blobs to json).
'''


import sqlite3
import os
from typing import Any
from common import DEBUG, measure


def clear_db_state(filename):
  os.unlink(filename + "-shm") if os.path.exists(filename + "-shm") else None
  os.unlink(filename + "-wal") if os.path.exists(filename + "-wal") else None
  os.unlink(filename + "-journal") if os.path.exists(filename + "-journal") else None


class SqlDatabase:
  def __init__(self, filename=None, overwrite = False):
    filename = filename or ':memory:'
    self.filename = filename
    self.cursor = None
    if overwrite and filename != ':memory:':
      os.unlink(filename) if os.path.exists(filename) else None
      clear_db_state(filename) if os.path.exists(filename) else None
    
    self.schema_cache = dict() # schema cache, cleared after every schema action
    self.open()


  def execute(self, sql, args):
    runner = self.cursor if self.cursor else self._sql
    return runner.execute(sql, args)


  @measure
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


  def commit(self):
    if self.cursor:
      self.cursor.execute("commit")
      self.cursor = None
    else:
      self._sql.commit()


  def begin(self):
    self.cursor = self._sql.cursor()
    self.cursor.execute("begin")


  @measure
  def updateMany(self, sql, arg):
    try:
      runner = self.cursor if self.cursor else self._sql
      return runner.executemany(sql, arg)
    except sqlite3.OperationalError as error:
      if DEBUG:
        print(sql)
        print(error)
      raise error

  @measure
  def all(self, sql, arg=None):
    try:
      runner = self.cursor if self.cursor else self._sql
      return runner.execute(sql, arg).fetchall() if arg else runner.execute(sql).fetchall()
    except BaseException as error:
      if DEBUG:
        print("Error in query: " + sql)
      raise error

  @measure
  def query(self, sql, arg=None):
    try:
      runner = self.cursor if self.cursor else self._sql
      return runner.execute(sql, arg) if arg else runner.execute(sql)
    except BaseException as error:
      if DEBUG:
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
    self._sql.execute('''
      CREATE TABLE IF NOT EXISTS changes (
        colRef INTEGER,
        rowId INTEGER,
        value BLOB,
        PRIMARY KEY(colRef, rowId)
      )''')
    self._sql.execute('CREATE TABLE IF NOT EXISTS recalc (colRef Integer, rowId INTEGER, seq INTEGER DEFAULT NULL, PRIMARY KEY(colRef, rowId))')
    self._sql.execute('CREATE TABLE IF NOT EXISTS _grist_Tables (id INTEGER PRIMARY KEY, tableId TEXT, summarySourceTable INTEGER DEFAULT 0)')
    self._sql.execute('''
      CREATE TABLE IF NOT EXISTS _grist_Tables_column
        (id INTEGER PRIMARY KEY, parentId INTEGER, colId TEXT, type TEXT, formula TEXT, isFormula BOOL, summarySourceCol INTEGER DEFAULT 0)
    ''')
    self._sql.execute('CREATE UNIQUE INDEX IF NOT EXISTS recalc_auto ON "recalc" ("colRef", "rowId")')
    self._sql.execute('CREATE UNIQUE INDEX IF NOT EXISTS recalc_seq ON "recalc" ("seq", "colRef", "rowId")')

    # Schema for graph
    self._sql.execute('''
    CREATE UNIQUE INDEX IF NOT EXISTS "changes_auto" ON "changes" (
      "colRef",
      "rowId"
    )
    ''')

    self._sql.execute('''
      CREATE INDEX IF NOT EXISTS "_grist_Tables_column_parent" ON "_grist_Tables_column" (
        "parentId",
        "type"
      )
    ''')

    self._sql.execute('''
      CREATE TABLE IF NOT EXISTS cell_graph (
      lColumn INTEGER,
      lRow INTEGER,
      rColumn INTEGER,
      rRow INTEGER,
      PRIMARY KEY(lColumn, lRow, rColumn, rRow))
    ''')

    self._sql.execute('''
      CREATE TABLE IF NOT EXISTS filter_graph (
      lColumn INTEGER,
      lRow INTEGER,
      rColumn INTEGER,
      filter INTEGER,
      PRIMARY KEY(lColumn, lRow, rColumn, filter))
    ''')


    self._sql.execute('''
      CREATE INDEX IF NOT EXISTS graph_1 ON cell_graph (
        lColumn, rColumn
      )
    ''')


    self._sql.execute('''
      CREATE INDEX IF NOT EXISTS graph_2 ON filter_graph (
        lColumn, rColumn
      )
    ''')

    self._sql.execute('''
      CREATE INDEX IF NOT EXISTS graph_3 ON cell_graph (
        rColumn, rRow
      )
    ''')

    self._sql.execute(f'''CREATE VIEW IF NOT EXISTS debug_recalc AS
      select 
        lt.tableId as tableId,
        l.colId as colId,
        l.id as colRef,
        c.rowId as rowId
      from recalc c
      join _grist_Tables_column as l on l.id = c.colRef
      join _grist_Tables as lt on lt.id = l.parentId
    ''')

    self._sql.execute(f'''CREATE VIEW IF NOT EXISTS debug_changes AS
      select 
        lt.tableId as tableId,
        l.colId as colId,
        l.id as colRef,
        c.rowId as rowId
      from changes c
      join _grist_Tables_column as l on l.id = c.colRef
      join _grist_Tables as lt on lt.id = l.parentId
    ''')

    self._sql.executescript('''
    CREATE UNIQUE INDEX IF NOT EXISTS "cell_graph_l" ON "cell_graph" (
      "lColumn",
      "lRow",
      "rColumn",
      "rRow"
    );
    CREATE INDEX IF NOT EXISTS "cell_graph_i1" ON "cell_graph" (
      "lColumn",
      "lRow",
      "rColumn"
    );
    CREATE INDEX IF NOT EXISTS "cell_graph_i2" ON "cell_graph" (
      "rRow",
      "rColumn",
      "lColumn",
      "lRow"
    );
    CREATE INDEX IF NOT EXISTS "cell_graph_i3" ON "cell_graph" (
      "rColumn",
      "lRow",
      "lColumn"
    );
    CREATE INDEX IF NOT EXISTS "formulas" ON "_grist_Tables_column" (
      "parentId",
      "formula",
      "isFormula"
    );
    CREATE INDEX IF NOT EXISTS "tableId" ON "_grist_Tables" (
      "tableId"
    );
    CREATE INDEX IF NOT EXISTS "filter_1" ON "filter_graph" (
      "lColumn",
      "lRow",
      "rColumn",
      "filter"
    );
    CREATE UNIQUE INDEX IF NOT EXISTS "colId" ON "_grist_Tables_column" (
      "colId",
      "parentId"
    );
    CREATE INDEX IF NOT EXISTS "filter_2" ON "filter_graph" (
      "rColumn",
      "filter",
      "lColumn",
      "lRow"
    );
    CREATE INDEX IF NOT EXISTS "changes_value" ON "changes" (
      "colRef",
      "value"
    );
    ''')


  def _configure(self):
    self._sql.isolation_level = None
    if not DEBUG:
      self._sql.execute('PRAGMA encoding="UTF-8"')
      # self._sql.execute('PRAGMA journal_mode = DELETE;')
      self._sql.execute('PRAGMA journal_mode = WAL;')
      self._sql.execute('PRAGMA synchronous = OFF;')
      self._sql.execute('PRAGMA trusted_schema = OFF;')

  def open(self):
    self._sql = sqlite3.connect(self.filename)
    self.prepare()

  def close(self):
    self._sql.close()

  def __enter__(self):
    return self

  def __exit__(self, type, value, traceback):
    self.close()
