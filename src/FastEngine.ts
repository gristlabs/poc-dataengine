import {DynamicRec as DynamicRow, Formula, Needs, Scope} from './Scope';
import {DbGraph, SqlDatabase} from './SqlDatabase';
import {
  Action,
  AddColumn,
  AddTable,
  Cell,
  CellExp,
  Column,
  RemoveRecord,
  UpdateRecord
} from './types';
import {Dictionary, measureTime, OrderedSet, ref} from './utils';
import {CellGraph} from './Engine';

export class FastEngine {
  private cellGraph: CellGraph;
  private formulas = new Dictionary<Column, string>();
  private refs = new Dictionary<Column, string>();
  private lookups = new Dictionary<Column, Column>();
  private log: Action[] = [];
  private scope = new Scope();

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
    const cells = new OrderedSet<Cell>();
    start: while (true) {
      this.invalidate();
      for (const cell of cells) {
        this.db.update('DELETE FROM queue WHERE tableId = ? AND colId = ? AND rowId = ?', cell);
      }
      cells.clear();
      // First invalidate all the cells that are affected by the changes.
      // this.sortQueue();
      // Now get all cells that have indegree = 0;
      const nextCells = this.getNextCells();
      if (nextCells.length === 0) {
        break;
      }
      // Next the scope (with all the dependencies).
      this.scope = this.fillScope();

      // Now recalculate them together with all their dependencies.
      for (const cell of nextCells) {
        const result = this.recalculateCell(cell);
        if (result === 'retry') {
          // this.sortQueue();
          continue start;
        }
        cells.add(cell);
      }
    }
    for (const cell of cells) {
      this.db.update('DELETE FROM queue WHERE tableId = ? AND colId = ? AND rowId = ?', cell);
    }
  }

  private fillScope() {
    this.scope = new Scope();
    const deps = this.db.query(`select * from deps`);
    const resolved = this.db.query(`select * from resolved`);

    for (const row of deps) {
      const dependency: Cell = [row.tableId, row.colId, row.rowId];
      const value = row.value;
      this.scope.data.set(dependency, value);
    }
    for (const row of resolved) {
      const listenerColumn = Column(row.lTable, row.lColumn);
      const dependencyColumn = Column(row.dTable, row.dColumn);
      const relation = JSON.parse(row.relation);
      this.scope.resolved.add([listenerColumn, CellExp(...dependencyColumn, relation)]);
    }

    return this.scope;
  }

  @measureTime
  private recalculateCell(formulaCell: Cell) {
    const code = this.formulas.get(Column(...formulaCell))!;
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
      SELECT distinct lTable, lColumn, lRow from vgraph
      join changes on vgraph.rTable = changes.tableId and vgraph.rColumn = changes.colId and vgraph.rRow = changes.rowId
    `);
    // Clear changes.
    this.db.clear();
  }

  @measureTime
  private getNextCells() {
    const result = this.db.query(`select tableId, colId, rowId from next`)
      .map(({tableId, colId, rowId}) => [tableId, colId, rowId] as Cell);
    return result;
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
      join vgraph listener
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
    const scope = this.scope;

    scope.cell = formulaCell;
    // Copy schema (TODO: it should just read from the database).
    scope.refs = this.refs;
    scope.lookups = this.lookups;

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

    this.cellGraph.updateGraph();
  }
}

