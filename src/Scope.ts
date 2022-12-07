import assert from 'assert';
import {from} from 'fromit';
import {CellExp, Cell, Column, CellWithData, Expression, CellFilter, sameCol, Action} from './types';
import {Dictionary, OrderedSet} from './utils';

export class Needs {
  public cell: CellExp;
  constructor(token: CellExp) {
    this.cell = token;
  }
}

export class Uses extends Needs {

}

export class Update {
  constructor(public actions: Action[]) {
  }
}

export class Scope {
  public data = new Dictionary<Cell, any>();
  public refs = new Dictionary<Column, string>();
  public lookups = new Dictionary<Column, Column>();
  public log: CellExp[] = [];
  public cell!: Cell;
  public resolved = new OrderedSet<CellExp>();

  public populate(data: ResolveResult) {
    from(data.values).forEach(c => this.data.set(Cell(...c), c[3]));
    from(data.cells).forEach(c => this.resolved.add(c));
  }

  public resolveData(cells: Iterable<CellWithData>) {
    from(cells).forEach(c => this.data.set(Cell(...c), c[3]));
  }

  public resolveDeps(cells: Iterable<CellExp>) {
    from(cells).forEach(c => this.resolved.add(c));
  }
}

export interface ResolveResult {
  cells: CellExp[];
  values: CellWithData[];
}

export class DynamicRec {
  constructor(
    public scope: Scope,
    public tableId: string,
    public rowId: number,
    public rowExp: Expression = 'n') {
    assert(tableId);
    assert(scope);
  }
  public compile(): any {
    return new Proxy(this, {
      get: (target, prop) => {
        // We have a dependency on this prop.
        const propDep = CellExp(this.tableId, prop.toString(), this.rowExp);
        if (!this.scope.resolved.has(propDep)) {
          throw new Needs(propDep);
        }
        this.scope.log.push(CellExp(this.tableId, prop.toString(), this.rowExp));
        const cell: Cell = [this.tableId, prop.toString(), this.rowId];
        const value = this.scope.data.get(cell);
        // If this is a reference column, create new dynamic record.
        const col: Column = [this.tableId, prop.toString()];
        if (this.scope.refs.has(col)) {
          if (!value) {
            return null;
          }
          const refTableId = this.scope.refs.get(col)!;
          assert(refTableId);
          return new DynamicRec(this.scope, refTableId, value, CellExp(this.tableId, prop.toString(), this.rowExp)).compile();
        }
        if (this.scope.lookups.has(col)) {
          if (!value) {
            return null;
          }
          const column = this.scope.lookups.get(col)!;
          assert(column);
          return new DynamicRec(this.scope, column[0], value, CellExp(this.tableId, prop.toString(), this.rowExp)).compile();
        }
        return value;
      }
    });
  }
}

function tableProxy(record: DynamicRec) {
  return new Proxy({}, {
    get: (target, table: string) => {
      // We only support one operation for now lookupOne.
      return {
        lookupOne: (column: string, filter: string) => {
          const scope = record.scope;
          // We are executed in the context of a cell.
          const [myTable, myColumn] = scope.cell;
          // We are searching for a cell in the 'table' in a column 'column' with a value 'filter'.
          const lookedUpColumn: Column = [table, column];
          // Report dependencies that we need.
          // First one is the dependency on all cells that we will look up
          // that have value 'filter' in column 'column'.
          const depsByFilter = CellExp(...lookedUpColumn, // Dependency on the external column
            CellFilter(...lookedUpColumn, // In row where the external column has a value
              CellExp(myTable, myColumn + '_filter', record.rowExp) // that can be read from _filter column in my row.
            )
          );
          // Second one is a dependency on a cell that we found previously and stored in current row in current column.
          const depsByResolved = CellExp(lookedUpColumn[0], lookedUpColumn[1], CellExp(myTable, myColumn, record.rowExp));
          // If those dependency weren't resolved, throw the Needs exception.
          if (!scope.resolved.has(depsByFilter)) {
            throw new Needs(depsByFilter);
          } else if (!scope.resolved.has(depsByResolved)) {
            throw new Needs(depsByResolved);
          }
          // They were resolved. So now it is safe to find the row id using the filter (filter is passed by the
          // formula and was read from the _filter column).
          for (const [dataCell, value] of scope.data) {
            if (sameCol(dataCell, lookedUpColumn) && value === filter) {
              return dataCell[2];
            }
          }
          // No lack, return 0.
          return 0;
        }
      }
    }
  });
}


export class Formula {
  constructor(public code: string) {

  }
  public eval(record: DynamicRec): any {
    record.scope.log = [];
    try {
      // Leave rec and table in scope, so that eval can use them.
      const rec = record.compile();
      const table = tableProxy(record);
      const result = eval(this.code) ?? null;
      return result;
    } catch (e) {
      if (e instanceof Needs) {
        return e;
      }
      throw e;
    }
  }
}
