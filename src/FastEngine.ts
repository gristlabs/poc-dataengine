import {DynamicRec as DynamicRow, Formula, Needs, Scope} from './Scope';
import {DbGraph, SqlDatabase} from './SqlDatabase';
import {
  Action,
  AddColumn,
  AddTable,
  Cell,
  Column,
  RemoveRecord,
  UpdateRecord
} from './types';
import {Dictionary, measureTime} from './utils';
import {from} from 'fromit';
import {CellGraph} from './Engine';

/**
 * Main component that is responsible for applying actions and resolving formulas. But it can
 * work with changes done offline.
 */
export class FastEngine {
  private cellGraph: CellGraph;
  private formulas = new Dictionary<Column, string>();
  private refs = new Dictionary<Column, string>();
  private lookups = new Dictionary<Column, Column>();
  private log: Action[] = [];

  constructor(private db: SqlDatabase) {
    const sqlDb = this.db;
    const graph = new DbGraph(sqlDb);
    this.cellGraph = new CellGraph(graph, this.db);
    this.cellGraph.updateGraph();

    // Read schema from db.
    for (const table of this.db.tables()) {
      for (const column of this.db.columns(table)) {
        if (column.formula) {
          this.formulas.set([table, column.colId], column.formula);
        }
        if (column?.type.startsWith("Ref")) {
          const otherTable = column.type.split(':')[1];
          this.refs.set([table, column.colId], otherTable);
        }
        if (column?.type.startsWith("Lookup")) {
          const otherTable = column.type.split(':')[1];
          const otherColumn = column.type.split(':')[2];
          this.lookups.set([table, column.colId], [otherTable, otherColumn]);
        }
      }
    }
  }

  public apply(actions: Action | Action[]) {
    let actionList: Action[] = [];
    if (!Array.isArray(actions[0]) && actions.length) {
      actionList = [actions as Action];
    } else {
      actionList = actions as Action[];
    }
    this.log = [];
    // console.log("Applying...");
    for (const action of actionList) {
      const actionName = action[0];
      let rows: any = null;
      if (actionName in this) {
        rows = (this as any)[action[0]](action);
      } else {
        rows = this.db.apply(action);
      }
      if (actionName === 'AddRecord') {
        const clone = [...action];
        clone[2] = rows;
        this.log.push(clone as any);
      } else if (actionName === 'BulkAddRecord') {
        const clone = [...action];
        clone[2] = rows;
        this.log.push(clone as any);
      } else {
        this.log.push(action);
      }
    }

    this.db.tran(() => this.recalculate());
    // this.recalculate();
    return this.log;
  }

  @measureTime
  public recalculate() {
    // First we will move all changed rows to the queue.
    this.invalidate();
    // First invalidate all the cells that are affected by the changes.
    this.sortQueue();

    start: while (true) {
      // Now get all cells that have indegree = 0;
      const nextCells = this.getNextCells();
      if (nextCells.length === 0) {
        break;
      }
      const byColumn = from(nextCells).groupBy(x => x[1]).toArray();
      for (const colGroup of byColumn) {
        // Now recalculate them together with all their dependencies.
        for (const cell of colGroup) {
          const result = this.recalculateCell(cell);
          if (result === 'retry') {
            this.sortQueue();
            continue start;
          }
          this.db.update('DELETE FROM queue WHERE tableId = ? AND colId = ? AND rowId = ?', [cell[0], cell[1], cell[2]]);
        }
        this.invalidate();
      }

      // We recalculated all cells, now invalidate the listeners and repeat.
      // First invalidate all the cells that are affected by the changes.
      this.sortQueue();
    }
  }

  @measureTime
  private recalculateCell(formulaCell: Cell) {
    const code = this.formulas.get(Column(...formulaCell));
    // Prepare the "engine" where we will evaluate the formula.
    // First is an evaluator.
    const result = this.evaluateFormula(code, formulaCell);
    if (result instanceof Needs) {
      const listener: Column = Column(...formulaCell)
      const dependency: Column = Column(...result.cell);
      const relation = result.cell[2];
      // Update the graph.
      this.cellGraph.addTriggerDep(listener, dependency, relation);
      // And mark this cell as not resolved.
      return 'retry';
    } else {
      const action: UpdateRecord = ['UpdateRecord', formulaCell[0], formulaCell[2], {[formulaCell[1]]: result}];
      // And apply the updates to the database.
      this.db.apply(action);
      // Remember actions (just to report them back).
      this.log.push(action);
      return 'ok'
    }
  }

  @measureTime
  private invalidate() {
    this.db.update(`
      INSERT OR IGNORE INTO queue (tableId, colId, rowId)
      SELECT distinct lTable, lColumn, lRow from deps
      join changes on deps.rTable = changes.tableId and deps.rColumn = changes.colId and deps.rRow = changes.rowId
    `);
    // Clear changes.
    this.db.clear();
  }

  @measureTime
  private getNextCells() {
    return this.db.query(`select tableId, colId, rowId from queue where indegree = 0`)
      .map(({tableId, colId, rowId}) => [tableId, colId, rowId] as Cell);
  }

  @measureTime
  private sortQueue() {
    this.db.update('update queue set indegree = 0');
    // Now update indegree of all cells in the queue.
    this.db.update(`
      insert
        or replace into queue (tableId, colId, rowId, indegree)
      select
        q.tableId,
        q.colId,
        q.rowId,
        count(*) - 1 as counter
      from queue q
      join deps listener
        on q.tableId = listener.lTable
        and q.colId = listener.lColumn
        and q.rowId = listener.lRow
      join queue dependency
        on dependency.tableId = listener.rTable
        and dependency.colId   = listener.rColumn
        and dependency.rowId   = listener.rRow
      group by
        q.tableId,
        q.colId,
        q.rowId
    `);
  }

  @measureTime
  private evaluateFormula(code: string, formulaCell: Cell) {
    const formulaC = new Formula(code);
    // Next the scope (with all the dependencies).
    const scope = new Scope();
    scope.cell = formulaCell;
    // Copy schema (TODO: it should just read from the database).
    scope.refs = this.refs;
    scope.lookups = this.lookups;
    // Fill up all dependencies and mark relations as resolved. We hope that there are no
    // more dependencies. // TODO: clear dependencies.
    scope.populate(this.cellGraph.resolve(formulaCell));
    // Create a row representation (the rec in the formula).
    const rec = new DynamicRow(scope, formulaCell[0], formulaCell[2]);
    // Evaluate the formula, result is either a value or an information that we need to
    // resolve some dependencies.
    const result = formulaC.eval(rec);
    return result;
  }


  ///////////////////////////   Actions implementation  ///////////////////////////

  private AddTable(action: AddTable) {
    this.db.addTable(action[1]);
  }

  private RemoveRecord(action: RemoveRecord) {
    // Now remove the row.
    this.db.apply(action);
  }

  private AddColumn(action: AddColumn) {
    const [_, tableId, columnId, type, formulaArg] = action;
    let formula = formulaArg;
    if (type && type.startsWith("Lookup")) {
      const table = type.split(':')[1];
      const column = type.split(':')[2];
      this.lookups.set([tableId, columnId], [table, column]);
      // Create a default formula, this is basically dummy formula, as we don't need
      // to evaluate it in the engine, but we need a dependency in a graph on _filter column.
      formula = `table.${table}.lookupOne("${column}", rec.${columnId}_filter)`;

      this.cellGraph.addTriggerDep([tableId, columnId], [tableId, columnId + '_filter'], 'n');
      // This is lookup, it's filter column has also an order-dependency on all looked up columns.
      this.cellGraph.addOrderDep([tableId, columnId], [table, column]);
    }

    if (formula) {
      this.formulas.set([tableId, columnId], formula ?? '');
    }
    // If this is ref remember it
    // TODO, schema should be handled differently.
    if (type && type.startsWith("Ref")) {
      const table = type.split(':')[1];
      this.refs.set([tableId, columnId], table);
    }
    this.db.addColumn(tableId, columnId, type, formula);
    // If this is a formula column, it depends on the id column.
    if (formula) {
      this.cellGraph.addTriggerDep([tableId, columnId], [tableId, 'id'], 'n');
    }
  }
}

