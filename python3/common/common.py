from collections import namedtuple
from ctypes import Union
import time
from typing import Any, Dict, List, NamedTuple, TypedDict

DEBUG = False
STATS = False and not DEBUG

Cell = namedtuple('Cell', 'tableId colId rowId')
Node = namedtuple('Node', 'colRef rowId')
class Edge(NamedTuple):
  lColumn: int
  lRow: Any
  rColumn: int
  rRow: Any

Summary = namedtuple('Summary', 'tableId sourceId columns')


def esc(name: str):
  return f'`{name}`'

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
  __slots__ = ['total', 'name', 'parent', 'count', 'kids', 'max', 'min']
  def __init__(self, name: str, parent):
    self.total: float = 0
    self.name = name
    self.parent = parent
    self.count: int = 0
    self.kids: Dict[str, Frame] = {}
    self.max = 0.0
    self.min = 100000.0

current: Frame = Frame('root', None)



def measure(func):
  if not STATS:
    return func
  name = func.__name__
  def wrapper(*args, **kwargs):
    global current
    my = current.kids.get(name)
    if not my:
      my = Frame(name, current)
      current.kids[name] = my
    current = my    
    start = time.time()
    try:
      return func(*args, **kwargs)
    finally:
      elapsed = time.time() - start
      my.total += elapsed
      my.count += 1
      my.max = max(current.max, elapsed)
      my.min = min(current.min, elapsed)
      current = my.parent
      if elapsed > 0.5:
        print(f'{name}: {elapsed:.2f}s')
  return wrapper


def clear_times():
  global current
  current = Frame('root', None)

def print_times(frames= None, indent: int = 0):
  frames = list(current.kids.values()) if frames is None else frames
  for frame in sorted(frames, key=lambda x: x.total, reverse=True):
    total = frame.total
    if total > 0.05:
      count = frame.count
      name = frame.name
      avg = (total / count) * 1000
      tabs = " " * (indent)
      print(tabs + f'{name}: {count} calls, {total:.2f}s total, {avg:.6f}ms avg, max {frame.max*1000:.6f}ms, min {frame.min*1000:.6f}ms')
    print_times(list(frame.kids.values()), indent + 1)


class Mem:
  __slots__ = ['cache', 'size']

  def __init__(self, size: int = 1):
    self.cache = dict()
    self.size = size
  
  def __getitem__(self, name: Any) -> Any:
    if self.size > 1 and not name in self.cache:
      mem = Mem(self.size - 1)
      self.cache[name] = mem
      return mem
    return self.cache.get(name, None)

  def __contains__(self, name: Any) -> bool:
    return name in self.cache

  def __setitem__(self, name: Any, value: Any):
    assert self.size == 1
    self.cache[name] = value

  def remove(self, name: Any):
    if name in self.cache:
      del self.cache[name]


def start():
  started_at = time.time()
  def format(arg=None) -> float:
    return time.time() - started_at
  return format



from collections import defaultdict
_cache = defaultdict(dict)

def cache(func):
  def wrapper(*args, **kwargs):
    this = args[0] if '.' in func.__qualname__ else func
    key = (args, tuple(kwargs.items()))
    if key not in _cache[this]:
      _cache[this][key] = func(*args, **kwargs)
    return _cache[this][key]
  return wrapper


def clear_self_cache(obj):
  _cache.pop(obj, None)