
from typing import List, Set, cast
from common import Edge, measure
from database import Database
from .edges import get_trigger_relative_edges, relation_filter, relation_join

@measure
def queue_view(db: Database):
  # Get all edges that we have in database
  edges = get_trigger_relative_edges(db)

  # We need to know which columns are RefLists

  list = db.query('''SELECT c.id FROM _grist_Tables_column c
              JOIN _grist_Tables t on t.id = c.parentId
              WHERE type like "RefList%"''').fetchall()

  multi = set(id for (id,) in list)

  # Generate a graph for each column dependency
  parts = [relative_edge(db, edge, multi) for edge in edges if edge.type == 't']
  # Now add direct and filter edges.
  parts += direct_edges()
  parts += filter_edges(db)

  sql = "\n UNION ALL \n".join(parts)

  sql = f'''select colRef, rowId from recalc except select colRef, rowId from ({sql}) r'''

  # Insert the graph into the database
  db.update(f'DROP VIEW IF EXISTS queue')
  db.update(f'CREATE VIEW queue AS {sql}')

  # Make sure that it works.
  db.query('SELECT * FROM queue LIMIT 1').fetchone()


def direct_edges():
  sql = f'''
    SELECT
      rl.colRef, rl.rowId
    FROM recalc rr
    CROSS JOIN graph as g on rr.colRef = g.rColumn and rr.rowId = g.rRow and g.type = 't'
    CROSS JOIN recalc rl on rl.colRef = g.lColumn and rl.rowId = g.lRow
  '''
  return [sql]

@measure
def filter_edges(db: Database):
  nodes = db.query("select distinct lColumn, rColumn from graph where filter != '' and type = 't'").fetchall()
  parts: List[str] = []
  for node in nodes:
    parts.append(f'''
      SELECT
        rl.colRef, rl.rowId
      FROM recalc as rr
      CROSS JOIN graph g on g.rColumn = rr.colRef and g.type = 't' and g.rRow = 0
      CROSS JOIN recalc as rl on rl.colRef = g.lColumn and rl.rowId = g.lRow
      CROSS JOIN {db.tableId(node[0])} as T1 on T1.id = rr.rowId
      CROSS JOIN {db.tableId(node[1])} as T2 on T2.{db.colId(node[1])} = g.filter
    ''')
  return parts

@measure
def relative_edge(db: Database, edge: Edge, multi: Set[int]):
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

