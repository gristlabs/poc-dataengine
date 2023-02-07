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
import {Dictionary, log, measureTime, OrderedSet, ref} from './utils';

export class Engine {
  private graph: DbGraph;
  private formulas = new Dictionary<Column, string>();
  private refs = new Dictionary<Column, string>();
  private lookups = new Dictionary<Column, Column>();
  private log: Action[] = [];
  private scope = new Scope();

  constructor(private db: SqlDatabase) {
    this.graph = new DbGraph(this.db);
    this.graph.updateGraph();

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
    this.log = [];
    this.rawActions(actions);
    this.recalculate();
    return this.log;
  }

  public rawActions(actions: Action | Action[]) {
    this.db.tran(() => {
      let actionList: Action[] = [];
      if (!Array.isArray(actions[0]) && actions.length) {
        actionList = [actions as Action];
      } else {
        actionList = actions as Action[];
      }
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
    });
  }

  @measureTime
  public recalculate(max = 0) {
    let count = 0;
    // Buffer recalculated cells. We will remove them from the recalc table at the end of a batch.
    while (this.recalculateBatch()) {
      if (process.env.STATS) {
        const length = this.db.query("select count(*) as cnt from recalc")[0].cnt;
        console.log("Query length: " + length);
      }
      count++;
      if (max > 0 && count >= max) {
        break;
      }
    }
  }

  @measureTime
  private recalculateBatch() {
    let result = false
    this.db.tran(() => {
      const cells = new OrderedSet<Cell>();
      // First invalidate all the cells that are affected by the changes.
      this.invalidate();
      // Now get all cells that don't have dependencies in recalc table.
      const nextCells = this.getNextCells();
      if (nextCells.length === 0) {
        // Make sure we don't have recalc records at all.
        const recalcCount = this.db.query("select count(*) as cnt from recalc")[0].cnt;
        if (recalcCount > 0) {
          throw new Error("Recalc table is not empty");
        }
        result = false;
        return;
      }
      // Next the scope (with all the dependencies) for all cells read. This method checks internally
      // what cells were read.
      this.prepareScope();

      // Now recalculate them together with all their dependencies.
      for (const cell of nextCells) {
        this.fillScope(cell);
        const result = this.recalculateCell(cell);
        // If we have a new dependency, restart the batch as the graph was changed.
        if (result === 'retry') {
          break;
        }
        // We don't have dependencies, so we can update the cell. We don't need to invalidate
        // its listener just yet.
        this.db.apply(result as UpdateRecord);
        if (!process.env.STATS) {
          // Save this message as result only in normal flow,
          // for performance test we don't need it and it takes memory.
          this.log.push(result);
        }
        // We also don't need to remove this cell from the recalc table just yet.
        cells.add(cell);
      }
      // If we have some cells that were recalculated remove them from the recalc table.
      this.removeFromRecalc(cells);
      result = true;
    });
    return result;
  }

  private removeFromRecalc(cells: OrderedSet<Cell>) {
    this.db.tran(() => {
      for (const cell of cells) {
        this.db.update('DELETE FROM recalc WHERE tableId = ? AND colId = ? AND rowId = ?', cell);
      }
    });
  }

  @measureTime
  private prepareScope() {
    // Create a new scope.
    this.scope = new Scope();
    // Load all the edges we know about and inform the scope that we have loaded data for them.
    const resolved = this.graph.edges();
    for (const row of resolved) {
      const listenerColumn = row.listener;
      const dependencyColumn = row.column;
      const relation = row.relation;
      this.scope.resolved.add([listenerColumn, CellExp(...dependencyColumn, relation)]);
    }
    return this.scope;
  }

  @measureTime
  private fillScope(cell: Cell) {
    // Load all cells that are needed for formulas that are ready to be calculated.
    const deps = this.db.query(`
      SELECT
        t.rTable as tableId,
        t.rColumn as colId,
        t.rRow as rowId,
        t.value 
      from generic_graph t
      where t.lTable = ? AND t.lColumn = ? AND t.lRow = ?
    `, ...cell);
    for (const row of deps) {
      const dependency: Cell = [row.tableId, row.colId, row.rowId];
      const value = row.value;
      this.scope.data.set(dependency, value);
    }
  }

  @measureTime
  private recalculateCell(formulaCell: Cell) {
    const code = this.formulas.get(Column(...formulaCell))!;
    const result = this.evaluateFormula(code, formulaCell);
    if (result instanceof Needs) {
      const listener: Column = Column(...formulaCell)
      const dependency: Column = Column(...result.cell);
      const relation = result.cell[2];
      this.graph.addTriggerDep(listener, dependency, relation);
      return 'retry';
    } else {
      const action: UpdateRecord = ['UpdateRecord', formulaCell[0], formulaCell[2], {[formulaCell[1]]: result}];
      return action;
    }
  }

  @measureTime
  public invalidate() {
    this.db.tran(() => {
      this.addListeners();
      // Clear changes.
      this.db.clear();
    });
  }

  @measureTime
  private addListeners() {
    this.db.update(`
      INSERT OR IGNORE INTO recalc (tableId, colId, rowId)
      SELECT lTable as tableId, lColumn as colId, lRow as rowId
      FROM generic_graph
      JOIN changes ON changes.tableId = generic_graph.rTable AND changes.colId = generic_graph.rColumn AND changes.rowId = generic_graph.rRow
    `);
  }

  private getNextCells() {
    return this.fetchNextCells();
  }

  @measureTime
  private fetchNextCells() {
    // Tha index used here is is sorted.
    return this.db.query(`
      select r1.tableId, r1.colId, r1.rowId from recalc r1
      where not exists (
        select 1 from recalc r2
        join order_graph o on o.rTable = r2.tableId and o.rColumn = r2.colId and o.rRow = r2.rowId
        where o.lTable = r1.tableId and o.lColumn = r1.colId and o.lRow = r1.rowId
      )
      limit 5000
    `)
      .map(({tableId, colId, rowId}) => [tableId, colId, rowId] as Cell);;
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

      this.graph.addTriggerDep([tableId, columnId], [tableId, columnId + '_filter'], 'n');
      // This is lookup, it's filter column has also an order-dependency on all looked up columns.
      this.graph.addOrderDep([tableId, columnId], [table, column]);
    }

    if (formula) {
      this.formulas.set([tableId, columnId], formula ?? '');
    }
    // If this is ref remember it
    // TODO, schema should be handled differently.

    this.db.addColumn(tableId, columnId, type, formula);
    if (type && type.startsWith("Ref")) {
      const table = type.split(':')[1];
      this.refs.set([tableId, columnId], table);
    }
    // If this is a formula column, it depends on the id column.
    if (formula) {
      this.graph.addTriggerDep([tableId, columnId], [tableId, 'id'], 'n');
    }

    this.graph.updateGraph();
  }
}
