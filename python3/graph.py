
import json
from typing import List, Set
from common import Column, Edge
from database import Database


# This is a generic module to handle the graph generation.

def generate_graphs(db: Database):
  # Get all edges that we have in database
  edges = get_edges(db)

  # We need to know which columns are RefLists

  list = db.query('''SELECT tableId, colId FROM _grist_Tables_column c
              JOIN _grist_Tables t on t.id = c.parentId
              WHERE type like "RefList%"''').fetchall()

  multi = set(Column(x[0], x[1]) for x in list)

  # Generate a graph for each column dependency
  parts = [generate_edge(edge, multi) for edge in edges if edge.trigger]
  # Now add direct and filter edges.
  parts += generate_direct_edges()
  parts += generate_filter_edges(db, multi)

  # Create a graph for each table
  sql = " UNION ALL ".join(parts)

  # Insert the graph into the database
  db.update(f'DROP VIEW generic_graph')
  db.update(f'CREATE VIEW generic_graph AS {sql}')


def read_relation(rel):
  '''
  Converts a list representation of a relation into a tuple representation
  '''
  if not rel:
    return None
  if rel == 'n':
    return rel
  elif len(rel) == 3:
    return (rel[0], rel[1], read_relation(rel[2])) # Relative
  elif len(rel) == 4:
    return (rel[0], rel[1], read_relation(rel[2]), 'f') # Filter
  else:
    raise Exception('Invalid relation')

def get_edges(db):
  list = db.query('''
    SELECT trigger, type, lTable, lColumn, lRow, rTable, rColumn, rRow, relation, filter FROM graph
    WHERE type = 'n'
  ''').fetchall()
  return read_edges(list)

def read_edges(list):
  edges: List[Edge] = []
  for item in list:
    edges.append(Edge(
      True if item[0] else False, # trigger
      item[1], # type
      item[2], # lTable
      item[3], # lColumn
      item[4], # lRow
      item[5], # rTable
      item[6], # rColumn
      item[7], # rRow
      read_relation(json.loads(item[8])), # relation
      item[9] # filter
    ))
  return edges


def relation_filter(rel, multi: Set[Column], root: Edge):
  assert rel == 'n' or isinstance(rel, tuple)
  if rel == 'n':
    lColumn = Column(root.lTable, root.lColumn)
    if lColumn in multi:
      return f'SELECT List.value FROM {root.rTable}, json_each({root.rColumn}) as List WHERE id = T1.id'
    return f'VALUES (T1.id)'
  else:
    lColumn = Column(rel[0], rel[1])
    if lColumn in multi:
      return f'SELECT List.value FROM {rel[0]} as T, json_each({rel[1]}) as List WHERE T.id IN ({relation_filter(rel[2], multi, root)})'
    return f'SELECT {rel[1]} FROM {rel[0]} as T WHERE T.id IN ({relation_filter(rel[2], multi, root)})'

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
    WHERE g.type = 'd'
  '''
  return [sql]

def generate_filter_edges(db: Database, multi: Set[Column] = set()):
  filters = db.query('select distinct lTable, lColumn, rTable, rColumn from graph where type = "f"').fetchall()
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


def generate_edge(edge: Edge, multi: Set[Column]):
  relation = relation_filter(edge.relation, multi, edge)

  sql = f'''
    SELECT
      '{edge.lTable}' as lTable,
      '{edge.lColumn}' as lColumn,
      T1.id as lRow,
      '{edge.rTable}' as rTable,
      '{edge.rColumn}' as rColumn,
      T2.id as rRow
    FROM {edge.lTable} as T1, {edge.rTable} as T2
    WHERE (T2.id in ({relation}))'''

  return sql

def addEdge(db, e: Edge):
  db.update('''
    INSERT OR IGNORE INTO graph (trigger, type, lTable, lColumn, lRow, rTable, rColumn, rRow, relation, filter)
    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
  ''', (e.trigger, e.type, e.lTable, e.lColumn, e.lRow, e.rTable, e.rColumn, e.rRow, json.dumps(e.relation), e.filter))
  generate_graphs(db)
