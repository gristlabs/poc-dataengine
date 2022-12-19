import {IDatabase, InMemoryDatabase} from './Database';
import {Graph, MemoryGraph, OutEdge} from './Graph';
import {depsQuery, triggerQuery} from './GraphQueries';
import {DynamicRec as DynamicRow, Formula, Needs, ResolveResult, Scope, Update} from './Scope';
import {DbDict, DbGraph, SqlDatabase} from './SqlDatabase';
import {
  Action,
  AddColumn,
  AddRecord,
  AddTable,
  BulkAddRecord,
  Cell,
  CellExp,
  CellWithData,
  Column,
  Expression,
  RemoveRecord,
  sameCell,
  sameCol,
  UpdateRecord
} from './types';
import {Dictionary, IDictionary, measureTime, OrderedSet, ref} from './utils';
import assert from 'assert';
import {from} from 'fromit';
import {Constant, Equals, From, Select, Union, Where} from './Queries';

interface Options {
  db?: IDatabase;
  queue?: FormulaQueue;
  graph?: Graph;
}

/**
 * Main component that is responsible for applying actions and resolving formulas. But it can
 * work with changes done offline.
 */
export class Engine {
  private cellGraph: CellGraph;
  private formulas = new Dictionary<Column, string>();
  private refs = new Dictionary<Column, string>();
  private lookups = new Dictionary<Column, Column>();
  private db: IDatabase;
  private queue: FormulaQueue;
  private log: Action[] = [];

  constructor(public options?: Options) {
    // Wire up any injected dependencies. By default use in memory structures,
    // but if we have sql database, we can use it.
    this.db = options?.db ?? new InMemoryDatabase();
    const sqlDb = this.db instanceof SqlDatabase ? this.db : undefined;
    // By default use memory graph, but if we have sql database, we can use dbgraph.
    const graph = options?.graph ?? (sqlDb ? new DbGraph(sqlDb) : new MemoryGraph());
    this.cellGraph = new CellGraph(graph, this.db);
    // By default use memory queue, but for sql database we can use db queue.
    // TODO: this should be refactored.
    this.queue = options?.queue ?? new FormulaQueue(
      this.cellGraph,
      sqlDb ? new DbDict(sqlDb, "recalc", FormulaQueue.schema) : new Dictionary()
    );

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
    return this.log;
  }

  @measureTime
  public recalculate() {
    // Now invalidate everything.
    this.invalidate();
    // This is just a sanity check, the main validation is in the graph which detects a cycle.
    let max = 10_000_000;
    // Now bring everything up to date.
    while (max-- > 0) {
      // Get the next formula to invalidate.
      const formulaCell = this.queue.nextFormula();
      if (!formulaCell) {
        // Nothing to do.
        break;
      }
      const code = this.formulas.get(Column(...formulaCell));
      if (!code) {
        // This is not a formula column, skip it.
        this.queue.done(formulaCell);
        continue;
      };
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
        this.queue.invalidate(formulaCell);
        // console.log("Neeeds");
        continue;
      } else {
        const action: UpdateRecord = ['UpdateRecord', formulaCell[0], formulaCell[2], {[formulaCell[1]]: result}];
        // And apply the updates to the database.
        this.db.apply(action);
        // Mark cell as done.
        this.queue.done(formulaCell);
        // Remember actions (just to report them back).
        this.log.push(action);
        // And invalidate everything once again if we have changed something (update actions could be noop).
        this.invalidate();
        continue;
      }
    }

    // Sanity check for tests.
    if (max <= 0) {
      throw new Error('Too many iterations');
    }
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

  /**
   * Reads all changed cells from the database and marks all theirs listeners as dirty.
   */
  @measureTime
  private invalidate() {
    for (const listener of this.getListeners()) {
      this.queue.invalidate(listener);
    }
    this.db.clear();
  }

  @measureTime
  private getListeners() {
    const changes = this.db.changes();
    const self = this;
    function* allListeners() {
      for (const cell of changes) {
        yield* self.cellGraph.cellListeners(cell)
      }
    }
    const result = Array.from(allListeners());
    return result;
  }

  ///////////////////////////   Actions implementation  ///////////////////////////

  private AddTable(action: AddTable) {
    this.db.addTable(action[1]);
  }

  private RemoveRecord(action: RemoveRecord) {
    // Before removing, we need to invalidate all listeners of this row.
    const [_, tableId, rowId] = action;
    // Mark whole row as changed.
    this.db.touch(tableId, rowId);
    // Invalidate all listeners
    this.invalidate();
    // Mark all things as done in this row (we won't be updating it).
    this.queue.removeRow(tableId, rowId);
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


interface State {
  indegree: number | null;
  status: 'invalidated' | 'inprogress';
}

/**
 * Recalc table. A live queue of all cells formulas that need to be recalculated.
 */
export class FormulaQueue {
  private cache = new Dictionary<Cell, State>();
  private inprogress: Cell | null = null;
  private zeroIndegree: OrderedSet<Cell> | null = null;
  constructor(
    private graph: CellGraph,
    private data: IDictionary<Cell, State> = new Dictionary()) {
    this.cache = new Dictionary<Cell, State>(this.data);
  }

  /**
   * Invalidates a single formula cell and all its direct listeners.
   */
  public invalidate(cell: Cell) {
    const state = this.state(cell);
    // If we are already invalidated, nothing to do.
    if (state === 'invalidated') return;

    // If we are in progress, we don't update the indegree of our listeners.
    const wasInProgress = state === 'inprogress';

    // Calculate indegree of this cell, use only cells that we have in the queue.
    // We will also use order-only deps.
    const indegree = this.dependenciesInRecalc(cell).count();
    this.update(cell, {indegree, status: 'invalidated'});
    if (wasInProgress) {
      return;
    }
    // Increase indegree of all cells that listen to changes from this cell.
    for (const c of this.listenersInRecalc(cell)) {
      const s = this.cache.get(c)!;
      // If the cell is not invalidated, do nothing. It will be invalidated when this cell
      // will be processed (or not if the data won't change).
      if (s.status !== 'invalidated') continue;
      // But if the cell is queued, we need to update its indegree.
      s.indegree = (s.indegree ?? 0) + 1;
      this.update(c, s);
    }
  }

  private otherCells(cell: Cell) {
    return from(this.cache.keys()).filter(c => ref(c) !== ref(cell));
  }

  @measureTime
  public nextFormula() {
    if (!this.zeroIndegree) {
      this.zeroIndegree = new OrderedSet(from(this.cache).filter(([_, v]) => v.indegree === 0).map(([cell, _]) => cell));
      this.inprogress = from(this.cache).filter(([_, v]) => v.status === 'inprogress').map(([cell, _]) => cell).first();
    }
    if (this.inprogress) {return this.inprogress;}
    if (this.zeroIndegree?.length) {
      const cell = from(this.zeroIndegree).first();
      const state = this.cache.get(cell)!;
      state.status = 'inprogress';
      this.update(cell, state);
      return cell;
    }

    // If we don't have any things yet return undefined.
    if (this.cache.size() === 0) return undefined;

    // Return cell that has inprogress status.
    const cell = from(this.cache).filter(([cell, state]) => state.status === 'inprogress').map(([cell, _]) => cell).first();
    if (cell) {return cell;}

    // Return first cell that has indegree 0 and is invalidated.
    const next = from(this.cache).filter(([_, v]) => v.status === 'invalidated' && v.indegree === 0).first();
    if (next) {
      const [cell, state] = next;
      state.status = 'inprogress';
      this.update(cell, state);
      return cell;
    }

    throw new Error('Cycle detected');
  }

  private update(cell: Cell, state: State) {
    if (state.indegree === 0 && state.status === 'invalidated') {
      this.zeroIndegree = this.zeroIndegree ?? new OrderedSet();
      this.zeroIndegree.add(cell);
    } else {
      this.zeroIndegree?.delete(cell);
    }
    if (state.status === 'inprogress') {
      this.inprogress = cell;
    } else if (this.inprogress && ref(this.inprogress) === ref(cell)) {
      this.inprogress = null;
    }
    this.data.set(cell, state);
    this.cache.set(cell, state);
  }

  private remove(cell: Cell) {
    this.zeroIndegree?.delete(cell);
    if (this.inprogress && ref(this.inprogress) === ref(cell)) {
      this.inprogress = null;
    }
    this.data.delete(cell);
    this.cache.delete(cell);
  }

  public done(cell: Cell) {
    this.cache = new Dictionary<Cell, State>(this.data);
    for (const c of this.listenersInRecalc(cell)) {
      const s = this.cache.get(c)!;
      if (s.status !== 'invalidated') continue;
      s.indegree = Math.max(0, (s.indegree ?? 0) - 1);
      this.update(c, s);
    }
    this.remove(cell);
  }

  public listenersInRecalc(cell: Cell) {
    const cellListeners = new OrderedSet(from(this.graph.cellListeners(cell)));
    const orderListeners = new OrderedSet(this.graph.orderOnlyListeners(Column(...cell)));
    if (cellListeners.length === 0 && orderListeners.length === 0) return from([]);
    const listenersInRecalc = this.otherCells(cell).filter(
      otherCell => cellListeners.has(otherCell) || orderListeners.has(Column(...otherCell))
    );
    return listenersInRecalc;
  }

  public dependenciesInRecalc(cell: Cell) {
    const cellDeps = new OrderedSet<Cell>(from(this.graph.cellDependencies(cell)).map(c => Cell(...c)));
    const orderOnly = new OrderedSet(this.graph.orderDependencies(Column(...cell)));
    if (cellDeps.length === 0 && orderOnly.length === 0) return from([]);
    const list = this.otherCells(cell).filter(other => cellDeps.has(other) || orderOnly.has(Column(...cell)));
    return list;
  }

  public removeRow(tableId: string, rowId: number) {
    from(this.cache.keys())
      .filter(([t, _, r]) => t === tableId && r === rowId).forEach(c => this.done(c));
  }

  /////////////////////// Not important stuff ///////////////////////
  public static schema = {
    keys: [{name: 'tableId', type: 'string'}, {name: 'columnId', type: 'string'}, {name: 'rowId', type: 'number'}],
    values: [{name: 'indegree', type: 'number'}, {name: 'status', type: 'string'}],
  }

  private state(cell: Cell) {
    return this.cache.get(cell)?.status;
  }

  public toString() {
    return from(this.cache).map(([c, s]) => `${c} ${s.indegree} ${s.status}`).join('\n');
  }
}

/**
 * Wrapper for the Graph object, that reads concrete rowIds from the database.
 */
export class CellGraph implements Graph {
  constructor(private inner: Graph = new MemoryGraph(), private db: IDatabase) {
  }


  /////////////////// Graph implementation ///////////////////////

  orderOnlyListeners(dataColumn: Column): Column[] {
    return this.inner.orderOnlyListeners(dataColumn);
  }
  @measureTime
  addOrderDep(listener: Column, dataColumn: Column): void {
    this.inner.addOrderDep(listener, dataColumn);
    this.updateGraph();
  }
  triggerListeners(data: Column): OutEdge[] {
    return this.inner.triggerListeners(data);
  }
  dependencies(listener: Column): OutEdge[] {
    return this.inner.dependencies(listener);
  }
  orderDependencies(listener: Column): Column[] {
    return this.inner.orderDependencies(listener);
  }
  edges() {
    return this.inner.edges();
  }
  @measureTime
  addTriggerDep(listener: Column, data: Column, relation?: Expression | undefined): void {
    this.inner.addTriggerDep(listener, data, relation);
    this.updateGraph();
  }
  updateGraph(): void {
    this.inner.updateGraph();
  }
  /////////////////// Extra methods ///////////////////////

  /**
   * Converts trigger column dependents (columns that should be invalidated) to cells, using
   * UserTables.
   */
  public *cellListeners(cell: Cell): Iterable<Cell> {
    // const self = this;
    // function* queries() {
    //   for (const listener of self.inner.triggerListeners(Column(...cell))) {
    //     const query = triggerQuery(listener.column, listener.relation);
    //     yield query;
    //   }
    // }
    // const query = new Union(...Array.from(queries()));
    // if (!query.pipes.length) return;
    // const sql = query.toString();
    // const result = this.db.pipeQuery(query, {rowId: cell[2]});
    // for (const row of result) {
    //   const column = row['column'];
    //   if (!column) throw new Error('No column in row');
    //   const id = row['id'];
    //   if (!id) throw new Error('No column in row');
    //   const tableId = column.split('.')[0];
    //   const colId = column.split('.')[1];
    //   yield [tableId, colId, id];
    // }

    const query = new From("deps")
      .pipe(new Where(
        new Equals("rTable", new Constant(cell[0])),
        new Equals("rColumn", new Constant(cell[1])),
        new Equals("rRow", new Constant(cell[2]))
      ))
      .pipe(new Select("lTable", "lColumn", "lRow"));

    const sql = query.toString();
    const result = this.db.pipeQuery(query, {});

    for (const row of result) {
      const tableId = row['lTable'];
      const colId = row['lColumn'];
      const id = row['lRow'];
      yield [tableId, colId, id];
    }
  }

  /**
   * Returns all relations that we need to evaluate a formula. Returns just the expression, not the actual cells.
   * We need this to know if the data for a formula is resolved already.
   */
  public *dependenciesRelations(cell: Cell): Iterable<CellExp> {
    for (const listener of this.inner.dependencies(Column(...cell))) {
      const relCel = CellExp(listener.column[0], listener.column[1], listener.relation);
      yield relCel;
    }
  }

  /**
   * Converts trigger column dependencies (columns that we use in a formula) to cells, using
   * UserTables.
   */
  public *cellDependencies(cell: Cell): Iterable<CellWithData> {
    const queries = from(this.inner.dependencies(Column(...cell))).map(dep => {
      return depsQuery(dep.column, dep.relation);
    });
    const query = new Union(...queries);
    if (!query.pipes.length) return;
    const str = query.toString();
    const result = this.db.pipeQuery(query, {rowId: cell[2]});
    for (const row of result) {
      const column = row['column'];
      const id = row['id'];
      if (!column || !id) throw new Error('No column or id in row');
      if (!column.includes('.')) throw new Error('Column should be in format table.column');
      const tableId = column.split('.')[0];
      const colId = column.split('.')[1];
      const value = row['value'];
      yield [tableId, colId, id, value];
    }
  }

  /**
   * Before evaluating a formula we need to have access to all data it would need. This method
   * returns list of dependencies that the formula has and all data that we have for them. It is
   * used primarily to fill up the scope (the model where we evaluate the formula).
   */
  @measureTime
  public resolve(cell: Cell): ResolveResult {
    const cells = Array.from(this.dependenciesRelations(cell));
    const values = Array.from(this.cellDependencies(cell));
    return {
      cells,
      values,
    }
  }
}
