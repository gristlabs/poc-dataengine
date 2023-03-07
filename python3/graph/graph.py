
import json
from common import Edge, measure
from common.common import STATS
from database import Database
from .generic import generic_view
from .queue import queue_view
from .invalidate import invalidated_view
from .edges import get_edges

# This is a generic module to handle the graph generation.

# Everything depends on a simple function that can evaluate a cell.
# This function can be written as: (Table, Col, Row), which means, get the Col value from Row in Table.
# The row can be a number, or another expression that can be evaluated, like: (Table1, Col1, (Table2, Col2, Row))
# which means, get the value of Col1 from Row in Table1, where Row is the value of Col2 in Table2. We can nest
# as many times as we want.
# Instead of a row, we can use "n" value. "n" is replaced by the row number of cell in a context. This can be
# used to generate a relative expression based on a some row.
# For example we can say that a cell in T1 in C1, depends on another cell in T2 in C2, where the row number
# of the cell in T2 is the same as the row number of the cell in T1.
# This can be expressed as: T, A, * -> T, B, n. This means that the value of A in T depends on the value of B in T in
# the same row. This is equivalent to: T, A, * -> T, B, (T, id, n), which can be read as "The value of A in T depends
# on the value of B in T in the same table, where the row number is the value of id in T in the same row."
# 
# Other examples are:
# T, A, * -> T, B, (T, C, n) # The value of A in T depends on the value of B in T in the same table, where the row
#                            # number is the value of C in T in the same row.

# The tuple 3 parts representation is a shortcut for the full representation. The full representation is:
# (Table, ColumnToGet, ColumnToFilter, ValueToFilter)
# This means that "n" expression is equivalent to: (CurrentTable, id, id, n)
# For example if column A in T depends on column B in T in the same row, we can write:
# T, A, * -> T, B, n or T, A, * -> T, B, (T, id, n) or T, A, * -> T, B, (T, id, id, n)
# 
# The 4 part is useful for a lookup relationship.
# For example column A with a formula T2.lookupRecords(C=$B) produces this dependencies
# T, A, * -> T2, id, (T, A, n) # We depends on id column in the lookuped table (if it is removed, we need to recalculate)
# T, A, * -> T2, C, (T2, id, C, (T, B, n)) # We depend on column C in rows where column C is equal to value of B in T
#                                          # in the same row.
# 
# We also support absolute dependencies (that do not depend on the row number):
# T, A, 4 -> T, B, 5 # Depends on B in row 5
# T, A, 4 -> T, B, (T, id, B, "test") # Depends on B in row where B is equal to "test"
# And all to all mappings:
# T, A, * -> T, B, * # Every cell A depends on all values in column B
#
# Of course we don't use the full representation in the database, in database we store relative expressions,
# absolute expressions (T, A, 4 -> T, B, 5) and absolute filters (T, A, 4 -> T, B, (T, id, B, "test")).


@measure
def add_edge(db: Database, e: Edge):
  # We need to recompute views only if the edge is relative or if it is a cell filter for a new column. 
  regenerate = False
  if e.lRow == 'n':
    # Relative edge added to graph as it is.
    if has_edge(db, e):
      return
    else:
       rRow = e.rRow if e.rRow == 'n' else json.dumps(e.rRow)
       db.update('''
    INSERT OR IGNORE INTO graph (lColumn, rColumn, rRow)
    VALUES (?, ?, ?)
  ''', (e.lColumn, e.rColumn, rRow))
       
    regenerate = True
  elif isinstance(e.rRow, int):
    # Cell graph
    db.update('''
    INSERT OR IGNORE INTO cell_graph (lColumn, lRow, rColumn, rRow)
    VALUES (?, ?, ?, ?)
  ''', (e.lColumn, e.lRow, e.rColumn, e.rRow))
  else:
    # cell filter, lRow is tuple with a filter on rColumn
    assert isinstance(e.lRow, int) and isinstance(e.rRow, tuple) and len(e.rRow) == 3, f'Invalid edge {e}'
    filter = e.rRow[2]
    db.update('''
    INSERT OR IGNORE INTO filter_graph (lColumn, lRow, rColumn, filter)
    VALUES (?, ?, ?, ?)
  ''', (e.lColumn, e.lRow, e.rColumn, filter))
    
    new_value = db.query('select EXISTS(select 1 from filter_graph where lColumn = ? and rColumn = ?)', (e.lColumn, e.rColumn)).fetchone()[0]
    if not new_value:
      regenerate = True

  if regenerate:
    db.schema_cache.pop("get_trigger_relative_edges", None)
    generate_views(db)

  return


@measure
def has_edge(db: Database, e: Edge) -> bool:
  edges = get_edges(db)
  has = e in edges
  return has


@measure
def generate_views(db: Database):
  if STATS:
    print('Generating views...') 
  invalidated_view(db)
  queue_view(db)
  generic_view(db)
