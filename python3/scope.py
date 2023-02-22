import ast
import datetime
import imp
import inspect
import json
import textwrap
from typing import Any, Dict, List, Set
from common import DEBUG, Cell, Edge, Node, measure
from database import Database
from graph import addEdge
import functions
from make import make_formula_body

class Scope:
  def __init__(self):
    self.edges = dict()
    self.data = dict()
    self.tables = dict()
    self.node: Node
    self.db: Database
    self.colRef: int
    self.tableId: str
    self.colId: str
    self.cache = dict()

    self.context = dict()
    context = self.context
    context['table'] = SummaryTable
    for name, obj in inspect.getmembers(functions):
      if inspect.isfunction(obj):
        context[name] = obj
    

  @measure
  def addEdges(self, edges):
    self.edges.clear()
    for edge in edges:
      self.edges[edge] = True


  def addData(self, cell, value):
    self.data[cell] = value


  def addSchema(self, schema):
    self.tables = schema
    context = self.context
    for tableId in self.tables:
      context[tableId] = UserTable(tableId, self)

  def isResolved(self, edge):
    return edge in self.edges


  @measure
  def evaluate(self, node: Node, formula: str):
    db = self.db
    self.node = node
    self.colRef = node.colRef
    self.tableId = db.tableId(self.colRef)
    self.colId = db.colId(self.colRef)
    self.rowId = node.rowId

    # Dynamic lookup id for this formula (incremented for each formula)
    self.index = 1

    # Create a dynamic record
    rec = Rec(self, self.tableId, self.node.rowId, 'n')

    context = self.context
    context['rec'] = rec

    if DEBUG:
      print(f'Cell {self.node} Formula: {formula}')

    # Evaluate the formula

    code_obj = self.compile(formula)
    result = self.run_formula(code_obj)

    # If result is a rec, return its id
    if isinstance(result, (Rec, RecList, EmptyRec)):
      result = result.id
    elif isinstance(result, (datetime.datetime)):
      result = datetime.datetime.timestamp(result)

    return ['UpdateRecord', self.tableId, node.rowId, {self.colId: result}]
  

  @measure
  def compile(self, formula: str):
    code_obj: Any = cache.get(formula, None)
    if code_obj is None:
      body = make_formula_body(formula, '').get_text()
      body = 'def f():\n' + textwrap.indent(body, '  ')
      code_obj = compile(body, 'formula', 'exec')
      cache[formula] = code_obj
    return code_obj

  @measure
  def run_formula(self, code_obj):
    context = self.context
    exec(code_obj, context)
    return context['f']()

class UserTable:
  __slots__ = ('scope', 'tableId')

  def __init__(self, tableId: str, scope: Scope):
    self.tableId = tableId
    self.scope = scope

  @measure
  def lookupRecords(self, **kwargs):
    # For now we don't support all operation.
    if len(kwargs) == 0:
      return []

    db = self.scope.db
    scope = self.scope

    # Find the record that matches the lookup
    sql = f"SELECT id FROM `{self.tableId}` WHERE "
    sql += " AND ".join([f"`{k}` = ?" for k in kwargs])

    # Get the rowId of the record that matches the lookup
    rowIds = [x[0] for x in self.scope.db.query(sql, tuple(kwargs.values())).fetchall()]

    # Lookup dependencies in summary table group column are different as we have a place
    # to store them and they filters. So there is no need to store cell level dependencies for them.


    if self.scope.colId == 'group':
      # This cell depends on id column in rows that are stored in this cell
      byId = Edge(
        scope.colRef, 'n',
        db.colRef(self.tableId, 'id'), # Depends on id column (for adding and removing)
        (scope.colRef, 'n')) # In rows that we store in the formula cell in current row
      
      addEdge(self.scope.db, byId)

      # And on all columns that satisfies the filter
      for filterCol, filterValue in kwargs.items():
        byFilter = Edge(
          scope.colRef, # Formula column
          'n', # In all rows
          db.colRef(self.tableId, filterCol), # depends on the column that we are testing
          (db.colRef(self.tableId, 'id'), # In rows (read from the id column)
            db.colRef(self.tableId, filterCol), # Where filterCol has a value
            (db.colRef(scope.tableId, filterCol), 'n') # That can be read from this table filterCol column in current row
          )
        )
        addEdge(self.scope.db, byFilter)

      # Row ids for each of the record, can be read from this cell
      relation = (scope.tableId, scope.colId, 'n')

      return RecList(self.scope, self.tableId, rowIds, relation)

    for rowId in rowIds:
      for filterCol, filterValue in kwargs.items():
        # Now inform that we had a dependency on that record and that filters
        # And test if those were resolved before, unfortunately those are cell level direct dependencies
        byValue = Edge(
          self.scope.colRef, self.scope.node.rowId,
          db.colRef(self.tableId, filterCol), rowId
        )
        
        # Lookups are different, they are allowed to be recalculated 2 times as they don't report
        # a dependency upfront.
        addEdge(self.scope.db, byValue)

      # Now inform that we had a dependency on that record (for removals)
      byId = Edge(
        self.scope.colRef, self.scope.node.rowId,
        db.colRef(self.tableId, 'id'), rowId
      )
      addEdge(self.scope.db, byId)


    for filterCol, filterValue in kwargs.items():
      byFilter = Edge(
        scope.colRef, scope.rowId, # Formula column in current row
        db.colRef(self.tableId, filterCol), # Depends on a lookup column in any row in this table
        (
          # Were we can find in the filterCol filterVal
          db.colRef(self.tableId, 'id'), db.colRef(self.tableId, filterCol), filterValue
        )
      )
      addEdge(self.scope.db, byFilter)
    
    return RecList(self.scope, self.tableId, rowIds, None)

  @measure
  def lookupOne(self, **kwargs):
    # For new we only support lookups for a single record
    if len(kwargs) == 0:
      return None

    db = self.scope.db

    # Find the record that matches the lookup
    sql = f"SELECT id FROM `{self.tableId}` WHERE "
    sql += " AND ".join([f"`{k}` = ?" for k in kwargs])

    # Ensure we have this index in the database
    db.query(f'''
      CREATE INDEX IF NOT EXISTS
        `{self.tableId}_lookup_{'_'.join(kwargs.keys())}`
        ON
        `{self.tableId}` ({','.join(f'"{x}"' for x in kwargs.keys())})''')

    # Get the rowId of the record that matches the lookup
    record = self.scope.db.query(sql, tuple(kwargs.values())).fetchone()
    rowId = record[0] if record else 0

    if rowId != 0:
      for k, v in kwargs.items():
        # Now inform that we had a dependency on that record and that filters
        # And test if those were resolved before, unfortunately those are cell level direct dependencies
        byValue = Edge(
          self.scope.colRef, self.scope.node.rowId,
          db.colRef(self.tableId, k), rowId
        )
        
        # Lookups are different, they are allowed to be recalculated 2 times as they don't report
        # a dependency upfront.
        addEdge(self.scope.db, byValue)

    for k, v in kwargs.items():
      byFilter = Edge(
        self.scope.colRef, self.scope.node.rowId,
        db.colRef(self.tableId, k), (db.colRef(self.tableId, 'id'), db.colRef(self.tableId, k), v)
      )
      addEdge(self.scope.db, byFilter)

    if rowId:
      # Now inform that we had a dependency on that record (for removals)
      byId = Edge(
        self.scope.colRef, self.scope.node.rowId,
        db.colRef(self.tableId, 'id'), rowId
      )
      addEdge(self.scope.db, byId)

    if not rowId:
      return EmptyRec(self.scope, self.tableId)

    # Now create a new record
    return Rec(self.scope, self.tableId, rowId, rowId)


class EmptyRec:
  __slots__ = ('scope', 'tableId', 'rowId', 'relation', 'id')

  def __init__(self, scope: Scope, tableId: str):
    self.scope = scope
    self.tableId = tableId
    self.rowId = 0
    self.id = 0

  def __getattr__(self, name: str) -> Any:
    colType = self.scope.tables[self.tableId][name]['type'] if name != "id" else "Int"
    if colType.startswith('Ref'):
      return EmptyRec(self.scope, colType[4:])
    return None
    

class Rec:

  __slots__ = ('scope', 'tableId', 'rowId', 'relation', 'id')

  def __init__(self, scope: Scope, tableId: str, rowId: int, relation: Any):
    self.scope = scope
    self.tableId = tableId
    self.rowId = rowId
    self.relation: Cell | str | None = relation
    self.id = rowId

  @measure
  def __getattr__(self, name: str) -> Any:
    db = self.scope.db

    field = Cell(self.tableId, name, self.rowId)

    # First check if scope even knows about this requirement, that we need a column from a current row.
    fieldNode = Node(db.colRef(field.tableId, field.colId), self.relation)

    # Now check if we have this edge in our scope, this is a relative edge.
    
    left_rel = self.scope.rowId if type(self.relation) == int else 'n'

    edge = Edge(
      self.scope.colRef, left_rel,
      fieldNode.colRef, self.relation)

    if left_rel == 'n' and not edge in self.scope.edges:
      raise UnresolvedCellError(edge)
    
    addEdge(self.scope.db, edge)
    
    # We have this data, so we can get it from the scope using current row value.
    value = db.resolve(field)

    # Most of the time we will return just the value, but sometimes we need to create a dynamic
    # type, for example for reference columns
    colType = self.scope.tables[field.tableId][field.colId]['type'] if field.colId != "id" else "Int"

    # For reference list columns, we need to create a new record
    if colType.startswith('RefList'):
      refTable = colType[8:]
      # This new record is connected with the refTable and has id that is stored in the 'name' column.
      # We will also pass the relative path (relative expression) to our selves.
      return RecList(self.scope, refTable, value, fieldNode)

    # For reference columns, we need to create a new record
    if colType.startswith('Ref'):
      refTable = colType[4:]
      # If the record id is 0, return None (NOTE: this is not the same as in grist)
      if value == 0:
        return EmptyRec(self.scope, refTable)
      # This new record is connected with the refTable and has id that is stored in the 'name' column.
      # We will also pass the relative path (relative expression) to our selves.
      return Rec(self.scope, refTable, value, fieldNode)

    if colType == 'Date':
      value = datetime.date.fromtimestamp(value)
    elif colType.startswith("DateTime"):
      value = datetime.datetime.fromtimestamp(value, tz=datetime.timezone.utc)
    
    return value

class UnresolvedCellError(Exception):
  __slots__ = ('edge')

  def __init__(self, edge: Edge):
    self.edge = edge

class RecList:
  __slots__ = ('scope', 'tableId', 'rowId', 'relation', '_value', 'n')

  def __init__(self, scope: Scope, tableId: str, rowId: str|List[int], relation: Any):
    self.scope = scope
    self.tableId = tableId
    self.rowId = rowId
    self.relation: Cell | str | None = relation
    self._value = None

  def __getattr__(self, name: str) -> Any:
    if name == "id":
      self.parse()
      return self._value
    return [getattr(rec, name) for rec in self]

  def __len__(self):
    self.parse()
    return len(self._value) if self._value else 0

  def __iter__(self):
    self.parse()
    self.n = 0
    return self

  def __next__(self):
    value = self._value or []
    if self.n < len(value):
      rowId = value[self.n]
      result = Rec(self.scope, self.tableId, rowId, self.relation or rowId)
      self.n += 1
      return result
    else:
      raise StopIteration

  def parse(self):
    if self._value is not None:
      return self._value

    self._value = json.loads(self.rowId) if self.rowId and isinstance(self.rowId, str) else []
    self._value = self.rowId if self.rowId and isinstance(self.rowId, list) else self._value

    return self._value


cache = dict()

class SummaryTable:
  __slots__ = tuple()

  @staticmethod
  def getSummarySourceGroup(rec: Any):
    return rec.group