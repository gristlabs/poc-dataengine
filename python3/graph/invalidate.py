
from typing import List, Set, cast
from database import Database
from common import Edge

from .edges import get_trigger_relative_edges, relation_filter, relation_join


def invalidated_view(db: Database):
  # Get all edges that we have in database
  edges = get_trigger_relative_edges(db)

  # We need to know which columns are RefLists
  list = db.query('''SELECT c.id FROM _grist_Tables_column c
              JOIN _grist_Tables t on t.id = c.parentId
              WHERE type like "RefList%"''').fetchall()
  multi = set(id for (id,) in list)

  # Generate a graph for each column dependency
  parts = [relativeEdges(db, edge, multi) for edge in edges]
  # Now add direct and filter edges.
  parts += directEdges()
  parts += filterEdges(db)

  # Create a graph for each table
  sql = "\n UNION ALL \n".join(parts)

  # Insert the graph into the database
  db.update(f'DROP VIEW IF EXISTS invalidated')
  db.update(f'CREATE VIEW invalidated AS SELECT lColumn as colRef, lRow as rowId FROM ({sql}) p')

  db.query('SELECT * FROM invalidated LIMIT 1').fetchone()


def relativeEdges(db: Database, edge: Edge, multi: Set[int]):
  join = relation_join(db, edge.rRow, multi, edge)
  where = relation_filter(db, edge.rRow, multi, edge, 2, 'id')
  return f'''
    SELECT
      {edge.lColumn} AS lColumn,
      Tn.id AS lRow,
      {edge.rColumn} AS rColumn,
      T1.id AS rRow
    FROM changes AS c
    CROSS JOIN {db.tableId(edge.rColumn)} AS T1 ON c.rowId = T1.id 
    {join}
    WHERE c.colRef = {edge.rColumn} AND {where}
  '''


def directEdges():
  return [f'''
    SELECT
      g.lColumn AS lColumn,
      g.lRow AS lRow,
      g.rColumn AS rColumn,
      g.rRow AS rRow
    FROM changes AS c
    CROSS JOIN graph AS g ON g.rRow = c.rowId AND c.colRef = g.rColumn
    WHERE g.type = 't' AND typeof(g.lRow) = 'integer' AND typeof(g.rRow) = 'integer'
  ''']

def filterEdges(db: Database):
  nodes = db.query("select distinct lColumn, rColumn from graph where filter != '' and type = 't'").fetchall()
  parts: List[str] = []
  for node in nodes:
    parts.append(f'''
      SELECT
        {(node[0])} as lColumn,
        T1.id as lRow,
        {node[1]} as rColumn,
        T2.id as rRow
      FROM changes as c
      CROSS JOIN {db.tableId(node[1])} as T2 on c.rowId = T2.id and c.colRef = {node[1]}
      CROSS JOIN graph g
         on g.lColumn = {node[0]}
        and g.rColumn = {node[1]}
        and g.type = 't'
      CROSS JOIN {db.tableId(node[0])} as T1 on T1.id = g.lRow
      WHERE
        T2.{db.colId(node[1])} = g.filter
    ''')
  return parts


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