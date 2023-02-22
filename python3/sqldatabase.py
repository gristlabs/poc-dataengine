import sqlite3
import os
from typing import Any
from common import DEBUG, measure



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
    
    self.cache = dict() # schema cache, cleared after every schema action

  @measure
  def update(self, sql, arg: Any=None):
    try:
      runner = self.cursor if self.cursor else self._sql
      if arg is None:
        return runner.execute(sql)
      else:
        return runner.execute(sql, arg)
    except sqlite3.OperationalError as error:
      if DEBUG:
        print(sql)
        print(error)
      raise error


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
        PRIMARY KEY(colRef, rowId)
      )''')
    self._sql.execute('CREATE TABLE IF NOT EXISTS recalc (colRef Integer, rowId INTEGER, PRIMARY KEY(colRef, rowId))')
    self._sql.execute('CREATE TABLE IF NOT EXISTS _grist_Tables (id INTEGER PRIMARY KEY, tableId TEXT, summarySourceTable INTEGER DEFAULT 0)')
    self._sql.execute('''
      CREATE TABLE IF NOT EXISTS _grist_Tables_column
        (id INTEGER PRIMARY KEY, parentId INTEGER, colId TEXT, type TEXT, formula TEXT, isFormula BOOL, summarySourceCol INTEGER DEFAULT 0)
    ''')
    self._sql.execute('CREATE UNIQUE INDEX IF NOT EXISTS recalc_auto ON "recalc" ("colRef", "rowId")')



    # Schema for graph
    self._sql.execute('''
    CREATE UNIQUE INDEX IF NOT EXISTS "changes_auto" ON "changes" (
      "colRef",
      "rowId"
    )
    ''')

    # Schema for graph
    self._sql.execute('''
      CREATE TABLE IF NOT EXISTS graph (
      type TEXT default 't',
      lColumn INTEGER,
      lRow INTEGER,
      rColumn INTEGER,
      rRow INTEGER,
      filter BLOB DEFAULT '',
      PRIMARY KEY(type, lColumn, lRow, rColumn, rRow, filter))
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
      CREATE INDEX IF NOT EXISTS graph_type ON graph (
        type
      )
    ''')

    self._sql.execute('''
      CREATE INDEX IF NOT EXISTS graph_filter ON graph (
        type, filter != ''
      )
    ''')

    
    EMPTY_GRAPH = 'SELECT 1 as lColumn, 1 as lRow, 1 as rColumn, 1 as rRow FROM (SELECT 1 WHERE 0)'

    self._sql.execute(f'CREATE VIEW IF NOT EXISTS generic_graph AS {EMPTY_GRAPH}')
    self._sql.execute(f'CREATE VIEW IF NOT EXISTS order_graph AS {EMPTY_GRAPH}')
    self._sql.execute(f'CREATE VIEW IF NOT EXISTS to_invalidate AS select 1 colRef, 2 rowId where 1!=1')
    self._sql.execute(f'CREATE VIEW IF NOT EXISTS can_invalidate AS select colRef, rowId from recalc')

    self._sql.execute(f'''CREATE VIEW IF NOT EXISTS debug_generic AS

      select
        lt.tableId as l_tableId,
        l.colId as l_colId,
        l.id as l_colRef,
        g.lRow as l_rowId,

        rt.tableId as r_tableId,
        r.colId as r_colId,
        r.id as r_colRef,
        g.rRow as r_rowId
      from generic_graph g
      join _grist_Tables_column as l on l.id = lColumn
      join _grist_Tables_column as r on r.id = rColumn
      join _grist_Tables as lt on lt.id = l.parentId
      join _grist_Tables as rt on rt.id = r.parentId
    
    ''')


    self._sql.execute(f'''CREATE VIEW IF NOT EXISTS debug_graph AS

      select
        lt.tableId as l_tableId,
        l.colId as l_colId,
        l.id as l_colRef,
        g.lRow as l_rowId,

        rt.tableId as r_tableId,
        r.colId as r_colId,
        r.id as r_colRef,
        g.rRow as r_rowId
      from graph g
      join _grist_Tables_column as l on l.id = lColumn
      join _grist_Tables_column as r on r.id = rColumn
      join _grist_Tables as lt on lt.id = l.parentId
      join _grist_Tables as rt on rt.id = r.parentId
    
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
