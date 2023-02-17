
import json
from typing import List, Set, cast
from common import Column, Edge, measure
from database import Database
from sqldatabase import SqlDatabase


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
def generate_graphs(db: Database):
  # Get all edges that we have in database
  edges = get_trigger_relative_edges(db)

  # We need to know which columns are RefLists

  list = db.query('''SELECT tableId, colId FROM _grist_Tables_column c
              JOIN _grist_Tables t on t.id = c.parentId
              WHERE type like "RefList%"''').fetchall()

  multi = set(Column(x[0], x[1]) for x in list)

  # Generate a graph for each column dependency
  parts = [generate_edge(edge, multi) for edge in edges if edge.type == 't']
  # Now add direct and filter edges.
  parts += generate_direct_edges()
  parts += generate_filter_edges(db, multi)

  # Create a graph for each table
  sql = " UNION ".join(parts)

  # Insert the graph into the database
  db.update(f'DROP VIEW generic_graph')
  db.update(f'CREATE VIEW generic_graph AS {sql}')

  # Make sure that it works.
  db.query('SELECT * FROM generic_graph LIMIT 1').fetchone()


@measure
def parse_db_expression(rel):
  '''
  Converts a list representation of a relation into a tuple representation
  '''
  if rel in ('*', 'n') or type(rel) == int:
    return rel
  elif isinstance(rel, str):
    return parse_db_expression(json.loads(rel))
  elif len(rel) == 3:
    return (rel[0], rel[1], parse_db_expression(rel[2])) # Relative
  elif len(rel) == 4:
    return (rel[0], rel[1], rel[2], parse_db_expression(rel[3])) # Filter
  else:
    raise Exception(f'Invalid relation {rel}')


@measure
def get_trigger_relative_edges(db: SqlDatabase) -> List[Edge]:

  if db.cache.get("get_trigger_relative_edges"):
    return cast(List[Edge], db.cache.get("get_trigger_relative_edges"))

  list = db.query('''
    SELECT type, lTable, lColumn, lRow, rTable, rColumn, rRow, filter FROM graph
    WHERE type = 't' and typeof(lRow) = 'text' and typeof(rRow) = 'text'
  ''').fetchall()
  list = read_edges(list)

  db.cache["get_trigger_relative_edges"] = list

  return list


@measure
def read_edges(list):
  edges: List[Edge] = []
  for item in list:
    type = item[0]
    lTable = item[1]
    lColumn = item[2]
    lRow = item[3]
    rTable = item[4]
    rColumn = item[5]
    rRow = item[6]
    filter = item[7]

    if filter == '':
      filter = None if rRow == 0 else ''

    # rRow can be number, n, or *
    # but if there is a filter rRow is (rTable, id, rColumn, filter)
    if filter is None:
      rRow = (rTable, 'id', rColumn, filter)
    else:
      rRow = parse_db_expression(rRow)

    edge = Edge(Column(lTable, lColumn), lRow, Column(rTable, rColumn), rRow, type)

    edges.append(edge)
  return edges


@measure
def relation_filter(rel, multi: Set[Column], root: Edge):
  assert rel == 'n' or isinstance(rel, tuple), f'Invalid relation {rel}'
  if rel == 'n':
    return f'VALUES (T1.id)'
  else:
    if len(rel) == 3:
      rel = (rel[0], rel[1], 'id', rel[2])
    returnCol = Column(rel[0], rel[1])
    filterCol = rel[2]
    filterVal = rel[3]
    if returnCol in multi:
      return f'SELECT List.value FROM `{returnCol.tableId}` as T, json_each(`{returnCol.colId}`) as List WHERE T.`{filterCol}` IN ({relation_filter(filterVal, multi, root)})'
    return f'SELECT `{returnCol.colId}` FROM `{returnCol.tableId}` as T WHERE T.`{filterCol}` IN ({relation_filter(filterVal, multi, root)})'


def generate_direct_edges():
  sql = f'''
    SELECT
      g.lTable as lTable,
      g.lColumn as lColumn,
      g.lRow as lRow,
      g.rTable as rTable,
      g.rColumn as rColumn,
      g.rRow as rRow
    FROM graph as g
    WHERE g.type = 't' and typeof(g.lRow) = 'integer' and typeof(g.rRow) = 'integer'
  '''
  return [sql]


@measure
def generate_filter_edges(db: Database, multi: Set[Column] = set()):
  filters = db.query("select distinct lTable, lColumn, rTable, rColumn from graph where filter != '' and type = 't'").fetchall()
  parts: List[str] = []
  for filter in filters:
    parts.append(f'''
      SELECT
        '{filter[0]}' as lTable,
        '{filter[1]}' as lColumn,
        T1.id as lRow,
        '{filter[2]}' as rTable,
        '{filter[3]}' as rColumn,
        T2.id as rRow
      FROM {filter[0]} as T1, {filter[2]} as T2
      JOIN graph g on T1.id = g.lRow and g.lTable = '{filter[0]}' and g.lColumn = '{filter[1]}' and g.rTable = '{filter[2]}' and g.rColumn = '{filter[3]}'
      WHERE T2.{filter[3]} = g.filter
    ''')
  return parts


@measure
def generate_edge(edge: Edge, multi: Set[Column]):
  relation = relation_filter(edge.rRow, multi, edge)

  sql = f'''
    SELECT
      '{edge.lColumn.tableId}' as lTable,
      '{edge.lColumn.colId}' as lColumn,
      T1.id as lRow,
      '{edge.rColumn.tableId}' as rTable,
      '{edge.rColumn.colId}' as rColumn,
      T2.id as rRow
    FROM {edge.lColumn.tableId} as T1, {edge.rColumn.tableId} as T2
    WHERE (T2.id in ({relation}))'''

  return sql

@measure
def addEdge(db: Database, e: Edge):
  trigger = e.type
  lTable = e.lColumn.tableId
  lColumn = e.lColumn.colId
  lRow = e.lRow
  rTable = e.rColumn.tableId
  rColumn = e.rColumn.colId
  rRow = e.rRow
  filter = ''

  if type(lRow) == int and isinstance(e.rRow, tuple) and len(rRow) == 4: # Filter
    filter = rRow[3]
    rRow = '*' if filter else 0
  else:
    if rRow == 'n' or rRow == '*' or type(rRow) == int:
      rRow = rRow
    else:
      rRow = json.dumps(rRow)

  db.update('''
    INSERT OR IGNORE INTO graph (type, lTable, lColumn, lRow, rTable, rColumn, rRow, filter)
    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
  ''', (trigger, lTable, lColumn, lRow, rTable, rColumn, rRow, filter))


  if type(lRow) == str and type(rRow) == str and trigger == 't':
    db.cache.pop("get_trigger_relative_edges", None)

  # We don't need to generate a graph for direct edges, it is already there
  if type(lRow) == int and type(rRow) == int:
    return

  # TODO: detect if we need to generate a graph for filter edges
  
  generate_graphs(db)
