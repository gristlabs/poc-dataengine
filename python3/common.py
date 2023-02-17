from collections import namedtuple
from ctypes import Union
import time
from typing import Any, Dict, List, NamedTuple, NotRequired, TypedDict

DEBUG = True
STATS = False

Cell = namedtuple('Cell', 'tableId colId rowId')
Node = namedtuple('Node', 'colRef rowId')
class Edge(NamedTuple):
  lColumn: int
  lRow: Any
  rColumn: int
  rRow: Any
  type: str = 't'

Summary = namedtuple('Summary', 'tableId sourceId columns')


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

class Frame:
  def __init__(self, name: str, parent):
    self.total: float = 0
    self.name = name
    self.parent = parent
    self.count: int = 0
    self.kids: Dict[str, Frame] = {}

current: Frame = Frame('root', None)


def cache(func):
  def wrapper(self, *args, **kwargs):
    cache = getattr(self, '_cache', None)
    if cache is None:
      cache = self._cache = {}
    key = (args, tuple(kwargs.items()))
    if key in cache:
      return cache[key]
    result = func(*args, **kwargs)
    cache[key] = result
    return result
  return wrapper


def clear_cache(rec):
  if hasattr(rec, '_cache'):
    delattr(rec, '_cache')


def measure(func):
  if not STATS:
    return func
  name = func.__name__
  def wrapper(*args, **kwargs):
    global current
    start = time.time()
    my = current.kids.get(name)
    if not my:
      my = Frame(name, current)
      current.kids[name] = my
    current = my    
    try:
      return func(*args, **kwargs)
    finally:
      elapsed = time.time() - start
      current.total += elapsed
      current.count += 1
      current = current.parent
  return wrapper


def print_times(frames: List[Frame]|None = None, indent: int = 0):
  frames = list(current.kids.values()) if frames is None else frames
  for frame in sorted(frames, key=lambda x: x.total, reverse=True):
    total = frame.total
    if total > 0.1:
      count = frame.count
      name = frame.name
      avg = total / count
      tabs = " " * (indent)
      print(tabs + f'{name}: {count} calls, {total:.3f} total, {avg:.3f} avg')
    print_times(list(frame.kids.values()), indent + 1)
