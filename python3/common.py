from collections import namedtuple
from ctypes import Union
from typing import Any, NamedTuple, NotRequired, TypedDict

DEBUG = False

Cell = namedtuple('Cell', 'tableId colId rowId')
Exp = namedtuple('Cell', 'tableId colId rowId type')
Column = namedtuple('Column', 'tableId colId')
Edge = namedtuple('Edge', 'trigger type lTable lColumn lRow rTable rColumn rRow relation filter')

Summary = namedtuple('Summary', 'tableId sourceId columns')

def RelativeEdge(lColumn: Column, rColumn: Column, relation: Any = 'n'):
  assert len(lColumn) == 2
  assert len(rColumn) == 2
  assert isinstance(relation, str) or isinstance(relation, tuple)
  edge = Edge(True, 'n', lColumn.tableId, lColumn.colId, 0, rColumn.tableId, rColumn.colId, 0, relation, None)
  return edge

def DirectEdge(lCell: Cell, rCell: Cell):
  assert len(lCell) == 3
  assert len(rCell) == 3
  edge = Edge(True, 'd', *lCell, *rCell, None, None)
  assert edge.relation is None
  return edge

def DirectFilter(lCell: Cell, rColumn: Column, filter: Any):
  assert len(lCell) == 3
  assert len(rColumn) == 2
  edge = Edge(True, 'f', *lCell, *rColumn, 0, None, filter)
  assert edge.relation is None
  return edge

# Actions

import marshal

def decode(value):
  t = type(value)
  if t == bytes:
    return decode_object(marshal.loads(value))
  else:
    return value

def decode_object(value):
  try:
    if not isinstance(value, (list, tuple)):
      return value
    code = value[0]
    args = value[1:]
    if code == 'L':
      return [decode_object(item) for item in args]
    raise KeyError("Unknown object type code %r" % code)
  except Exception as e:
    raise e

def rel(*args):
  return args
