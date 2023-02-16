import ast
import datetime
import imp
import inspect
import json
import textwrap
from typing import Any, List
from common import DEBUG, Cell, Column, DirectEdge, DirectFilter, Edge, Exp, RelativeEdge
from database import Database
from graph import addEdge
import functions
from make import make_formula_body

class Scope:
  def __init__(self):
    self.edges = dict()
    self.data = dict()
    self.tables = dict()
    self.cell: Cell
    self.db: Database

  def addEdges(self, edges):
    self.edges.clear()
    for edge in edges:
      self.edges[edge] = True


  def addData(self, cell, value):
    self.data[cell] = value


  def addSchema(self, schema):
    self.tables = schema

  def isResolved(self, edge):
    return edge in self.edges

  def hasHelperColumn(self, column: Column):
    return column.colId in self.tables[column.tableId]

  def resolve(self, cell: Cell):
    return self.db.resolve(cell)

  def evaluate(self, formula):
    if self.cell is None:
      raise Exception("Current cell not set")

    cell: Cell = self.cell

    # Before even start, make sure we depend on the id column
    edge = RelativeEdge(
        Column(cell.tableId, cell.colId),
        Column(cell.tableId, 'id'),
        'n')
    if edge not in self.edges:
      raise UnresolvedCellError(edge)

    # Dynamic lookup id for this formula (incremented for each formula)
    self.index = 1

    # Create a dynamic record
    rec = Rec(self, self.cell.tableId, self.cell.rowId, 'n')

    # Create all lookups for other tables
    context = dict()
    context['rec'] = rec
    context['table'] = Table

    for name, obj in inspect.getmembers(functions):
      if inspect.isfunction(obj):
        context[name] = obj

    for tableId in self.tables:
      context[tableId] = UserTable(tableId, self)

    # if DEBUG:
    print(f'Cell {self.cell} Formula: {formula}')

    # Evaluate the formula

    code_obj: Any = cache.get(formula, None)
    if code_obj is None:
      body = make_formula_body(formula, '').get_text()
      body = 'def f():\n' + textwrap.indent(body, '  ')
      code_obj = compile(body, 'formula', 'exec')
      cache[formula] = code_obj
   
    exec(code_obj, context)
    result = context["f"]()

    # If result is a rec, return its id
    if isinstance(result, (Rec, RecList)):
      result = result.id

    if isinstance(result, (datetime.datetime)):
      result = datetime.datetime.timestamp(result)

    return ['UpdateRecord', cell.tableId, cell.rowId, {cell.colId: result}]


class UserTable:
  def __init__(self, tableId: str, scope: Scope):
    self.tableId = tableId
    self.scope = scope
    self.cell = scope.cell

  def lookupRecords(self, **kwargs):
    # For now we don't support all operation.
    if len(kwargs) == 0:
      return []

    # Find the record that matches the lookup
    sql = f"SELECT id FROM `{self.tableId}` WHERE "
    sql += " AND ".join([f"`{k}` = ?" for k in kwargs])

    # Get the rowId of the record that matches the lookup
    rowIds = [x[0] for x in self.scope.db.query(sql, tuple(kwargs.values())).fetchall()]

    # Lookup dependencies in summary table group column are different as we have a place
    # to store them and they filters. So there is no need to store cell level dependencies for them.

    # formulaCell = self.scope.cell
    # formulaColumn = Column(formulaCell.tableId, formulaCell.colId)

    # if self.scope.cell.colId == 'group':
    #   # This cell depends on id column in rows that are stored in this cell
    #   byId = RelativeEdge(formulaColumn, Column(self.tableId, 'id'), 'n')
    #   addEdge(self.scope.db, byId)

    #   # And on all columns that satisfies the filter
    #   for k, v in kwargs.items():
    #     byFilter = RelativeEdge(formulaColumn, Column(self.tableId, k), v)
    #     addEdge(self.scope.db, byFilter)

    #   return RecList(self.scope, self.tableId, rowIds, None)

    for rowId in rowIds:
      for k, v in kwargs.items():
        # Now inform that we had a dependency on that record and that filters
        # And test if those were resolved before, unfortunately those are cell level direct dependencies
        byValue = DirectEdge(self.scope.cell, Cell(self.tableId, k, rowId))
        
        # Lookups are different, they are allowed to be recalculated 2 times as they don't report
        # a dependency upfront.
        addEdge(self.scope.db, byValue)

      # Now inform that we had a dependency on that record (for removals)
      byValue = DirectEdge(self.scope.cell, Cell(self.tableId, 'id', rowId))
      addEdge(self.scope.db, byValue)


    for k, v in kwargs.items():
      byFilter = DirectFilter(self.scope.cell, Column(self.tableId, k), v)
      addEdge(self.scope.db, byFilter)
    
    return RecList(self.scope, self.tableId, rowIds, None)

  def lookupOne(self, **kwargs):
    # For new we only support lookups for a single record
    if len(kwargs) == 0:
      return None

    # Find the record that matches the lookup
    sql = f"SELECT id FROM `{self.tableId}` WHERE "
    sql += " AND ".join([f"`{k}` = ?" for k in kwargs])

    # Get the rowId of the record that matches the lookup
    record = self.scope.db.query(sql, tuple(kwargs.values())).fetchone()
    rowId = record[0]

    for k, v in kwargs.items():
      # Now inform that we had a dependency on that record and that filters
      # And test if those were resolved before, unfortunately those are cell level direct dependencies
      byValue = DirectEdge(self.scope.cell, Cell(self.tableId, k, rowId))
      
      # Lookups are different, they are allowed to be recalculated 2 times as they don't report
      # a dependency upfront.
      addEdge(self.scope.db, byValue)

      byFilter = DirectFilter(self.scope.cell, Column(self.tableId, k), v)
      addEdge(self.scope.db, byFilter)

    # Now inform that we had a dependency on that record (for removals)
    byValue = DirectEdge(self.scope.cell, Cell(self.tableId, 'id', rowId))
    addEdge(self.scope.db, byValue)

    # Now create a new record
    return Rec(self.scope, self.tableId, rowId, None)

    
class Rec:
  def __init__(self, scope: Scope, tableId: str, rowId: int, relation: Any):
    self.scope = scope
    self.tableId = tableId
    self.rowId = rowId
    self.relation: Cell | str | None = relation

  def __getattr__(self, name: str) -> Any:
    # It turns out we need some field from the current record.
    cell = Cell(self.tableId, name, self.rowId)

    # First check if scope even knows about this requirement, that we need a column from a current row.
    relative = Cell(self.tableId, name, self.relation)

    formulaCell = self.scope.cell

    # Now check if we have this edge in our scope, this is a relative edge.
    if self.relation:
      edge = RelativeEdge(
        Column(formulaCell.tableId, formulaCell.colId),
        Column(relative.tableId, relative.colId),
        self.relation)
      if edge not in self.scope.edges:
        raise UnresolvedCellError(edge)
    else:
      # If we don't have a relation, this is a direct edge
      edge = DirectEdge(formulaCell, cell)
      addEdge(self.scope.db, edge)
    
    # We have this data, so we can get it from the scope using current row value.
    cellValue = self.scope.resolve(cell)

    # Most of the time we will return just the value, but sometimes we need to create a dynamic
    # type, for example for reference columns
    colType = self.scope.tables[cell.tableId][cell.colId]['type'] if cell.colId != "id" else "Int"

    # For reference list columns, we need to create a new record
    if colType.startswith('RefList'):
      refTable = colType[8:]
      # This new record is connected with the refTable and has id that is stored in the 'name' column.
      # We will also pass the relative path (relative expression) to our selves.
      return RecList(self.scope, refTable, cellValue, relative)

    # For reference columns, we need to create a new record
    if colType.startswith('Ref'):
      refTable = colType[4:]
      # If the record id is 0, return None (NOTE: this is not the same as in grist)
      if cellValue == 0:
        return None
      # This new record is connected with the refTable and has id that is stored in the 'name' column.
      # We will also pass the relative path (relative expression) to our selves.
      return Rec(self.scope, refTable, cellValue, relative)

    # TODO: handle other types (like RefLists, Lookups, Dates so on, for now we pretend they are just Any)

    # For regular column, we just return the value
    value = self.scope.resolve(cell)

    if colType == 'Date':
      value = datetime.date.fromtimestamp(value)
    elif colType.startswith("DateTime"):
      value = datetime.datetime.fromtimestamp(value, tz=datetime.timezone.utc)
    
    return value


class UnresolvedCellError(Exception):
  def __init__(self, edge: Edge):
    self.edge = edge

class RecList:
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
      result = Rec(self.scope, self.tableId, value[self.n], self.relation)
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


def multiline_eval(expr, context={}):
  "Evaluate several lines of input, returning the result of the last line"
  tree = ast.parse(expr)
  eval_exprs = []
  exec_exprs = []
  for module in tree.body:
      if isinstance(module, ast.Expr):
          eval_exprs.append(module.value)
      else:
          exec_exprs.append(module)
  exec_expr = ast.Module(exec_exprs, type_ignores=[])
  exec(compile(exec_expr, 'file', 'exec'), context)
  results = []
  for eval_expr in eval_exprs:
      results.append(eval(compile(ast.Expression((eval_expr)), 'file', 'eval'), context))
  return '\n'.join([str(r) for r in results])


cache = dict()

class Table:
  @staticmethod
  def getSummarySourceGroup(rec: Any):
    return rec.group