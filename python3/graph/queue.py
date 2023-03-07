
from typing import List, Set, cast
from common import Edge, measure
from database import Database
from .edges import get_edges, relation_filter, relation_join

@measure
def queue_view(db: Database):
  '''
  This creates a view (like stored procedure) of all cells in recalc table that can be recomputed.
  Cell can be recomputed if it doesn't have any dependencies in the recalc table, in other words, it won't
  read a dirty cell (a cell that will be recomputed).

  This is done by getting all cells from recalc table and then subtracting those that have some dependencies.
  '''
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

  sql = "\n AND \n".join(parts)

  sql = f'''select colRef, rowId from recalc rl where ({sql})'''

  # Insert the graph into the database
  db.update(f'DROP VIEW IF EXISTS queue')
  db.update(f'CREATE VIEW queue AS {sql}')

  # Make sure that it works.
  db.query('SELECT * FROM queue LIMIT 1').fetchone()


def direct_edges():
  sql = f'''
    NOT EXISTS (
      SELECT
        rl.colRef, rl.rowId
      FROM cell_graph as g
      CROSS JOIN recalc rr on
        rr.colRef = g.rColumn and rr.rowId = g.rRow and
        rl.colRef = g.lColumn and rl.rowId = g.lRow
    )
  '''
  return [sql]

@measure
def filter_edges(db: Database):
  nodes = db.query("select lColumn, rColumn from filter_graph group by lColumn, rColumn").fetchall()
  parts: List[str] = []
  for node in nodes:
    parts.append(f'''
    NOT EXISTS (
      SELECT
        rl.colRef, rl.rowId
      FROM filter_graph g
      CROSS JOIN {db.tableId(node[1])} as T2 on T2.{db.colId(node[1])} = g.filter
      CROSS JOIN recalc rr on T2.id = rr.rowId and rr.colRef = g.rColumn
      WHERE rl.colRef = g.lColumn and rl.rowId = g.lRow
    )
    ''')
  return parts

@measure
def relative_edge(db: Database, edge: Edge, multi: Set[int]):
  join = relation_join(db, edge.rRow, multi, edge)
  where = relation_filter(db, edge.rRow, multi, edge, 2, 'id')

  sql = f'''
    NOT EXISTS (
    SELECT
      rl.colRef, rl.rowId
    FROM recalc rr
    CROSS JOIN {db.tableId(edge.rColumn)} as T1 on rr.rowId = T1.id and rr.colRef = {edge.rColumn}
    {join}
    WHERE
      Tn.id = rl.rowId AND rl.colRef = {edge.lColumn}
      AND
      {where}
    )
  '''

  return sql

