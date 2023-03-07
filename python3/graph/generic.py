
from typing import List, Set, cast
from common import Edge, measure
from database import Database
from .edges import get_edges, relation_filter, relation_join

@measure
def generic_view(db: Database):
  # Get all edges that we have in database
  edges = get_edges(db)

  # We need to know which columns are RefLists

  list = db.query('''SELECT c.id FROM _grist_Tables_column c
              JOIN _grist_Tables t on t.id = c.parentId
              WHERE type like "RefList%"''').fetchall()

  multi = set(id for (id,) in list)

  # Generate a graph for each column dependency
  parts: List[str] = []
  # Now add direct and filter edges.
  parts += direct_edges()
  parts += filter_edges(db)
  parts += [relative_edge(db, edge, multi) for edge in edges]

  sql = "\n UNION ALL \n".join(parts)

  # Insert the graph into the database
  db.update(f'DROP VIEW IF EXISTS generic')
  db.update(f'CREATE VIEW generic AS {sql}')

  # Make sure that it works.
  db.query('SELECT * FROM generic LIMIT 1').fetchone()


def direct_edges():
  sql = f'''
    SELECT
      g.lColumn,
      g.lRow,
      g.rColumn,
      g.rRow
    FROM recalc rl
    CROSS JOIN cell_graph as g on rl.colRef = g.lColumn and rl.rowId = g.lRow
    CROSS JOIN recalc rr on rr.colRef = g.rColumn and rr.rowId = g.rRow
  '''
  return [sql]

@measure
def filter_edges(db: Database):
  nodes = db.query("select lColumn, rColumn from filter_graph group by lColumn, rColumn").fetchall()
  parts: List[str] = []
  for node in nodes:
    parts.append(f'''
      SELECT
        g.lColumn,
        g.lRow,
        g.rColumn,
        T1.id as rRow
      FROM recalc rl
      CROSS JOIN filter_graph g on rl.colRef = g.lColumn and rl.rowId = g.lRow
      CROSS JOIN {db.tableId(node[1])} as T1 on T1.{db.colId(node[1])} = g.filter
      CROSS JOIN recalc rr on rr.colRef = g.rColumn and rr.rowId = T1.id

    ''')
  return parts

@measure
def relative_edge(db: Database, edge: Edge, multi: Set[int]):
  join = relation_join(db, edge.rRow, multi, edge)
  where = relation_filter(db, edge.rRow, multi, edge, 2, 'id')

  sql = f'''
    SELECT
      {edge.lColumn} as lColumn,
      Tn.id as lRow,
      {edge.rColumn} as rColumn,
      T1.id as rRow
    FROM recalc rr
    CROSS JOIN {db.tableId(edge.rColumn)} as T1 on rr.colRef = {edge.rColumn} and rr.rowId = T1.id
    {join}
    CROSS JOIN recalc rl on rl.colRef = {edge.lColumn} and rl.rowId = Tn.id
    WHERE
      {where}
  '''

  return sql

