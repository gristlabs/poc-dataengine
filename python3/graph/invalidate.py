
from typing import List, Set, cast
from database import Database
from common import Edge

from .edges import get_edges, relation_filter, relation_join


def invalidated_view(db: Database):
  '''
  This creates a view (like stored procedure) of all cells that are invalidated by changes in the database.

  Note about CROSS JOINS: We use CROSS JOIN instead of JOIN as we need to control the order of the tables in nested loops.
  Normal JOINS are controlled by the optimizer and dynamic analysis of the data. But through tests it turns out that
  sqlite is not very good at figuring out the proper order of the joins (??). So we use CROSS JOIN and control the order.
  This is important as we want to start from tables with the least amount of rows (like changes or recalc).
  '''

  # Get all edges that we have in database
  edges = get_edges(db)

  # We need to know which columns are RefLists
  list = db.query('''SELECT c.id FROM _grist_Tables_column c
              JOIN _grist_Tables t on t.id = c.parentId
              WHERE type like "RefList%"''').fetchall()
  multi = set(id for (id,) in list)

  # The hard part is to create a queries that have relative dependencies.
  parts = [relativeEdges(db, edge, multi) for edge in edges]
  # Now the easy part. Add cell level dependencies (those that are not relative and are static - they don't
  # need to be recomputed when a edge is changed)
  parts += directEdges()
  # Now add filter edges from the graph.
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
  '''
  Direct edges are a cell level dependencies (Cell A depends on Cell B)
  '''
  return [f'''
    SELECT
      g.lColumn AS lColumn,
      g.lRow AS lRow,
      g.rColumn AS rColumn,
      g.rRow AS rRow
    FROM changes AS c
    CROSS JOIN cell_graph AS g ON g.rRow = c.rowId AND c.colRef = g.rColumn
  ''']

def filterEdges(db: Database):
  '''
  Filter edges are a cell level dependencies but they depend on the value of the cell.
  For example CellA in row 2 depends on Column B in rows where ColumnB has a value 'filter'.
  This is used by lookups.
  '''
  nodes = db.query("select distinct lColumn, rColumn from filter_graph").fetchall()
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
      CROSS JOIN filter_graph g
         on g.lColumn = {node[0]}
        and g.rColumn = {node[1]}
      CROSS JOIN {db.tableId(node[0])} as T1 on T1.id = g.lRow
      WHERE
        T2.{db.colId(node[1])} = g.filter
    ''')
  return parts
