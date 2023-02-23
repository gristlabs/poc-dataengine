
import json
from typing import List, Set, cast
from common import Edge, measure
from database import Database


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
      rRow = (0, rColumn, filter)
    else:
      rRow = parse_db_expression(rRow)

    edge = Edge(lColumn, lRow, rColumn, rRow, type)

    edges.append(edge)
  return edges


def relation_join(db: Database, rel, multi: Set[int], root: Edge, depth=2):
  if rel == 'n':
    return f'CROSS JOIN {db.tableId(root.lColumn)} as Tn'
  else:
    if len(rel) == 2:
      rel = (rel[0], 0, rel[1])

    tableId = db.tableId(rel[0] if rel[0] != 0 else rel[1])
    resultCol = 'id' if rel[0] == 0 else db.colId(rel[0])
    filterCol = 'id' if rel[1] == 0 else db.colId(rel[1])

    if rel[0] in multi:
      return f'''
      CROSS JOIN (
        SELECT List.value as `{resultCol}`, `{tableId}`.`{filterCol}`
        FROM `{tableId}` JOIN json_each(`{tableId}`.`{resultCol}`) as List
      ) as T{depth}
      {relation_join(db, rel[2], multi, root, depth+1)}
    '''

    return f'''
      CROSS JOIN (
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
      rel = (rel[0], 0, rel[1])
    resultCol = 'id' if rel[0] == 0 else db.colId(rel[0])
    filterCol = 'id' if rel[1] == 0 else db.colId(rel[1])
    return f'''
      T{depth - 1}.`{col}` = T{depth}.`{resultCol}`
      AND
      {relation_filter(db, rel[2], multi, root, depth+1, filterCol)}
    '''
