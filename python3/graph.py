
import json
from typing import List, Set, cast
from common import Edge, measure
from database import Database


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

  list = db.query('''SELECT c.id FROM _grist_Tables_column c
              JOIN _grist_Tables t on t.id = c.parentId
              WHERE type like "RefList%"''').fetchall()

  multi = set(id for (id,) in list)

  def generic():
    # Generate a graph for each column dependency
    parts = [generate_edge(db, edge, multi) for edge in edges if edge.type == 't']
    # Now add direct and filter edges.
    parts += generate_direct_edges()
    parts += generate_filter_edges(db)

    # Create a graph for each table
    sql = "\n UNION ALL \n".join(parts)

    # Insert the graph into the database
    db.update(f'DROP VIEW IF EXISTS generic_graph')
    db.update(f'CREATE VIEW generic_graph AS {sql}')

  def to_invalidate():
    # Generate a graph for each column dependency
    parts = [generate_edge(db, edge, multi, True) for edge in edges if edge.type == 't']
    # Now add direct and filter edges.
    parts += generate_direct_edges(True)
    parts += generate_filter_edges(db, True)

    # Create a graph for each table
    sql = "\n UNION ALL \n".join(parts)

    # Insert the graph into the database
    db.update(f'DROP VIEW IF EXISTS to_invalidate')
    db.update(f'CREATE VIEW to_invalidate AS SELECT lColumn as colRef, lRow as rowId FROM ({sql}) p')
  
    db.query('SELECT * FROM to_invalidate LIMIT 1').fetchone()

  def can_invalidate():
    # Generate a graph for each column dependency
    parts = [generate_recalc_edge(db, edge, multi) for edge in edges if edge.type == 't']
    # Now add direct and filter edges.
    parts += generate_direct_recalc()
    parts += generate_direct_recalc_filter(db)

    sql = "\n UNION ALL \n".join(parts)

    sql = f'''select colRef, rowId from recalc except select colRef, rowId from ({sql}) r'''

    # Insert the graph into the database
    db.update(f'DROP VIEW IF EXISTS can_invalidate')
    db.update(f'CREATE VIEW can_invalidate AS {sql}')

    # Make sure that it works.
    db.query('SELECT * FROM can_invalidate LIMIT 1').fetchone()

  generic()
  to_invalidate()
  can_invalidate()

@measure
def parse_db_expression(rel):
  '''
  Converts a list representation of a relation into a tuple representation
  '''
  if rel in ('*', 'n') or type(rel) == int:
    return rel
  elif isinstance(rel, str):
    return parse_db_expression(json.loads(rel))
  elif len(rel) == 2:
    return (rel[0], parse_db_expression(rel[1])) # Relative
  elif len(rel) == 3:
    return (rel[0], rel[1], parse_db_expression(rel[2])) # Filter
  else:
    raise Exception(f'Invalid relation {rel}')


@measure
def get_trigger_relative_edges(db: Database) -> Set[Edge]:

  if db.cache.get("get_trigger_relative_edges"):
    return cast(Set[Edge], db.cache.get("get_trigger_relative_edges"))

  list = db.query('''
    SELECT type, lColumn, lRow, rColumn, rRow, filter FROM graph
    WHERE type = 't' and typeof(lRow) = 'text' and typeof(rRow) = 'text'
  ''').fetchall()
  list = set(read_edges(db, list))

  db.cache["get_trigger_relative_edges"] = list

  return list


@measure
def read_edges(db:Database, list):
  edges: List[Edge] = []
  for item in list:
    type = item[0]
    lColumn = item[1]
    lRow = item[2]
    rColumn = item[3]
    rRow = item[4]
    filter = item[5]

    if filter == '':
      filter = None if rRow == 0 else ''

    # rRow can be number, n, or *
    # but if there is a filter rRow is (rTable, id, rColumn, filter)
    if filter is None:
      rRow = (db.siblingRef(rColumn, 'id'), rColumn, filter)
    else:
      rRow = parse_db_expression(rRow)

    edge = Edge(lColumn, lRow, rColumn, rRow, type)

    edges.append(edge)
  return edges


@measure
def generate_edge(db: Database, edge: Edge, multi: Set[int], change=False):
  join = relation_join(db, edge.rRow, multi, edge)
  where = relation_filter(db, edge.rRow, multi, edge, 2, 'id')

  if change:
    return f'''
      SELECT
        {edge.lColumn} AS lColumn,
        Tn.id AS lRow,
        {edge.rColumn} AS rColumn,
        T1.id AS rRow
      FROM changes AS c
      JOIN {db.tableId(edge.rColumn)} AS T1 ON c.rowId = T1.id 
      {join}
      WHERE c.colRef = {edge.rColumn} AND {where}
    '''

  sql = f'''
    SELECT
      {edge.lColumn} as lColumn,
      Tn.id as lRow,
      {edge.rColumn} as rColumn,
      T1.id as rRow
    FROM {db.tableId(edge.rColumn)} as T1
    {join}
    WHERE {where}
  '''

  return sql

def relation_join(db: Database, rel, multi: Set[int], root: Edge, depth=2):
  if rel == 'n':
    return f'JOIN {db.tableId(root.lColumn)} as Tn'
  else:
    if len(rel) == 2:
      rel = (rel[0], db.siblingRef(rel[0], 'id'), rel[1])

    tableId = db.tableId(rel[0])
    resultCol = db.colId(rel[0])
    filterCol = db.colId(rel[1])

    if rel[0] in multi:
      return f'''
      JOIN (
        SELECT List.value as `{resultCol}`, `{tableId}`.`{filterCol}`
        FROM `{tableId}` JOIN json_each(`{tableId}`.`{resultCol}`) as List
      ) as T{depth}
      {relation_join(db, rel[2], multi, root, depth+1)}
    '''

    return f'''
      JOIN (
        SELECT `{resultCol}`, `{filterCol}`
        FROM `{tableId}`
      ) as T{depth}
      {relation_join(db, rel[2], multi, root, depth+1)}
    '''

def relation_filter(db: Database, rel, multi: Set[int], root: Edge, depth=2, col: str = 'id'):
  if rel == 'n':
    return f'T{depth - 1}.`{col}` = Tn.id'
  else:
    if len(rel) == 2:
      rel = (rel[0], db.siblingRef(rel[0], 'id'), rel[1])
    resultCol = db.colId(rel[0])
    filterCol = db.colId(rel[1])
    return f'''
      T{depth - 1}.`{col}` = T{depth}.`{resultCol}`
      AND
      {relation_filter(db, rel[2], multi, root, depth+1, filterCol)}
    '''

def generate_direct_recalc():
  sql = f'''
    SELECT
      rl.colRef, rl.rowId
    FROM recalc rr
    JOIN graph as g on rr.colRef = g.rColumn and rr.rowId = g.rRow and g.type = 't'
    JOIN recalc rl on rl.colRef = g.lColumn and rl.rowId = g.lRow
  '''
  return [sql]

def generate_direct_edges(change = False):
  if change:
    return [f'''
      SELECT
        g.lColumn AS lColumn,
        g.lRow AS lRow,
        g.rColumn AS rColumn,
        g.rRow AS rRow
      FROM changes AS c
      JOIN graph AS g ON g.rRow = c.rowId AND c.colRef = g.rColumn
      WHERE g.type = 't' AND typeof(g.lRow) = 'integer' AND typeof(g.rRow) = 'integer'
    ''']

  sql = f'''
    SELECT
      g.lColumn as lColumn,
      g.lRow as lRow,
      g.rColumn as rColumn,
      g.rRow as rRow
    FROM graph as g
    WHERE g.type = 't' and typeof(g.lRow) = 'integer' and typeof(g.rRow) = 'integer'
  '''
  return [sql]


@measure
def generate_filter_edges(db: Database, change = False):
  nodes = db.query("select distinct lColumn, rColumn from graph where filter != '' and type = 't'").fetchall()
  parts: List[str] = []
  for node in nodes:
    if change:
      parts.append(f'''
        SELECT
          {(node[0])} as lColumn,
          T1.id as lRow,
          {node[1]} as rColumn,
          T2.id as rRow
        FROM changes as c
        JOIN {db.tableId(node[1])} as T2 on c.rowId = T2.id and c.colRef = {node[1]}
        JOIN graph g
           on g.lColumn = {node[0]}
          and g.rColumn = {node[1]}
          and g.type = 't'
        JOIN {db.tableId(node[0])} as T1 on T1.id = g.lRow
        WHERE
          T2.{db.colId(node[1])} = g.filter
      ''')
    else:
      parts.append(f'''
        SELECT
          {(node[0])} as lColumn,
          T1.id as lRow,
          {node[1]} as rColumn,
          T2.id as rRow
        FROM {db.tableId(node[0])} as T1, {db.tableId(node[1])} as T2
        JOIN graph g on T1.id = g.lRow
          and g.lColumn = {node[0]}
          and g.rColumn = {node[1]}
        WHERE T2.{db.colId(node[1])} = g.filter
      ''')
  return parts


@measure
def generate_direct_recalc_filter(db: Database):
  nodes = db.query("select distinct lColumn, rColumn from graph where filter != '' and type = 't'").fetchall()
  parts: List[str] = []
  for node in nodes:
    parts.append(f'''
      SELECT
        rl.colRef, rl.rowId
      FROM recalc as rr
      JOIN graph g on g.rColumn = rr.colRef and g.type = 't' and g.rRow = 0
      JOIN recalc as rl on rl.colRef = g.lColumn and rl.rowId = g.lRow
      JOIN {db.tableId(node[0])} as T1 on T1.id = rr.rowId
      JOIN {db.tableId(node[1])} as T2 on T2.{db.colId(node[1])} = g.filter
    ''')
  return parts


@measure
def addEdge(db: Database, e: Edge):

  # check if we have this edge already
  if e.lRow == 'n':
    edges = get_trigger_relative_edges(db)
    if e in edges:
      return

  trigger = e.type

  assert type(e.lColumn) == int and type(e.rColumn) == int, f'Invalid edge {e}'

  lColumn = e.lColumn
  lRow = e.lRow
  rColumn = e.rColumn
  rRow = e.rRow
  filter = ''

  if type(lRow) == int and isinstance(e.rRow, tuple) and len(rRow) == 3: # Filter
    filter = rRow[2]
    rRow = '*' if filter else 0
  else:
    if rRow == 'n' or rRow == '*' or type(rRow) == int:
      rRow = rRow
    else:
      rRow = json.dumps(rRow)

  db.update('''
    INSERT OR IGNORE INTO graph (type,  lColumn, lRow, rColumn, rRow, filter)
    VALUES (?, ?, ?, ?, ?, ?)
  ''', (trigger, lColumn, lRow, rColumn, rRow, filter))


  if type(lRow) == str and type(rRow) == str and trigger == 't':
    db.cache.pop("get_trigger_relative_edges", None)

  # We don't need to generate a graph for direct edges, it is already there
  if type(lRow) == int:
    return

  # TODO: detect if we need to generate a graph for filter edges
  
  print(f'Generating graph for {e}')
  generate_graphs(db)



@measure
def generate_recalc_edge(db: Database, edge: Edge, multi: Set[int]):
  join = relation_join(db, edge.rRow, multi, edge)
  where = relation_filter(db, edge.rRow, multi, edge, 2, 'id')

  sql = f'''
    SELECT
      rl.colRef, rl.rowId
    FROM recalc rr
    JOIN {db.tableId(edge.rColumn)} as T1 on rr.rowId = T1.id and rr.colRef = {edge.rColumn}
    {join}
    JOIN recalc rl ON Tn.id = rl.rowId AND rl.colRef = {edge.lColumn}
    WHERE
      {where}
  '''

  return sql