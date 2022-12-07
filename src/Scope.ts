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


export class Formula {
  constructor(public code: string) {

  }
  public eval(record: DynamicRec): any {
    record.scope.log = [];
    try {
      // Leave rec in the scope, so that eval can see it.
      const rec = record.compile();
      let result: any;
      result = eval(this.code) ?? null;

      const scope = record.scope;
      const cell = record.scope.cell;
      // Lookup formulas are different, they resolve only filters, and the actual value
      // is looked up. Filter is stored in a separate cell called <column>_filter and it is used
      // only for dependency tracking.
      if (cell && scope.lookups.has(Column(...cell))) {
        // Make sure we have dependencies
        // First one is a filter dependency on the column.
        const external = scope.lookups.get(Column(...cell))!;
        const filter = result;
        const depsByFilter = CellExp(external[0], external[1], CellFilter(external[0], external[1], filter));
        const depsByResolved = CellExp(external[0], external[1], CellExp(scope.cell[0], scope.cell[1], record.rowExp));
        // If we weren't resolved, throw those dependencies.
        if (!scope.resolved.has(depsByFilter)) {
          throw new Needs(depsByFilter);
        }
        if (!scope.resolved.has(depsByResolved)) {
          throw new Needs(depsByResolved);
        }
        // We have everything, we can now resolve the actual value.
        const actions: Action[] = [];
        // Action to update filter.
        actions.push(['UpdateRecord', cell[0], cell[2], {[cell[1] + '_filter']: result}]);
        let found = false;
        // And now find the actual value in the loaded data.
        for (const [dataCell, value] of scope.data) {
          if (sameCol(dataCell, external) && value === result) {
            actions.push(['UpdateRecord', cell[0], cell[2], {[cell[1]]: dataCell[2]}]);
            found = true;
            break; // For now we have lookupOne.
          }
        }
        if (!found) {
          actions.push(['UpdateRecord', cell[0], cell[2], {[cell[1]]: 0}]);
        }
        return new Update(actions);
      }
      if (cell) {
        return new Update([['UpdateRecord', cell[0], cell[2], {[cell[1]]: result}]]);
      } else {
        return result;
      }

    } catch (e) {
      if (e instanceof Needs) {
        return e;
      }
      throw e;
    }
  }
}
