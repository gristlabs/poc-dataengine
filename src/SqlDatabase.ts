import {Pipe} from './Queries';
import BetterSqlite, {Statement} from 'better-sqlite3';
import {from} from 'fromit';
import {Action, AddRecord, BulkAddRecord, BulkUpdateRecord, Cell, Column, Expression, RemoveRecord, TableData, UpdateRecord} from './types';
import {cached, IDictionary, log, measureTime, RefLike} from './utils';
import {IDatabase} from './Database';
import {OutEdge, Graph, Edge} from './Graph';
import fs from "node:fs"
import {depsGraph as depsQuery, listenerGraph as invalidatedQuery, listenersOfAdded as invalidatedRecalcQuery, orderGraph, triggerGraph as triggerGraph} from './GraphQueries';

function del(file: string) {
  if (fs.existsSync(file)) fs.unlinkSync(file);
}

export class SqlDatabase implements IDatabase {
  private _sql: BetterSqlite.Database;

  constructor(public filename: string = ':memory:', mode = 'o') {
    if (mode === 'o') {
      del(filename);
      del(filename + '-shm');
      del(filename + '-wal');
      del(filename + '-journal');
    }
    this._sql = new BetterSqlite(filename);
    this._sql.prepare('PRAGMA encoding="UTF-8"').run();
    this._sql.prepare('PRAGMA journal_mode = WAL;').run();
    this._sql.prepare('PRAGMA synchronous = OFF;').run();
    this._sql.prepare('PRAGMA trusted_schema = OFF;').run();

    this.init();
  }

  private init() {
    this._sql.prepare("CREATE TABLE IF NOT EXISTS _grist_Tables (id INTEGER PRIMARY KEY, tableId TEXT)").run();
    this._sql.prepare("CREATE TABLE IF NOT EXISTS _grist_Tables_column (id INTEGER PRIMARY KEY, parentId INTEGER, colId TEXT, type TEXT, formula TEXT DEFAULT NULL)").run();
    this._sql.prepare("CREATE TABLE IF NOT EXISTS changes (id INTEGER PRIMARY KEY AUTOINCREMENT, tableId TEXT, colId TEXT, rowId INTEGER)").run();
    this._sql.prepare(`CREATE TABLE IF NOT EXISTS recalc (tableId TEXT, colId TEXT, rowId INTEGER, state TEXT, indegree INTEGER,
      PRIMARY KEY(tableId, colId, rowId)
      )`).run();
    this._sql.prepare(`
    CREATE UNIQUE INDEX IF NOT EXISTS "recalc_state" ON "recalc" (
      "state",
      "tableId"	ASC,
      "colId"	ASC,
      "rowId"	ASC
    )
    `).run();
    this._sql.prepare(`
    CREATE INDEX IF NOT EXISTS "recalc_indegree" ON "recalc" (
      "indegree"
    );
    `).run();

  }

  public addTable(tableId: string): void {
    this._sql.prepare("CREATE TABLE IF NOT EXISTS " + tableId + " (id INTEGER PRIMARY KEY)").run();
    this._sql.prepare("INSERT INTO _grist_Tables (tableId) VALUES (?)").run(tableId);
  }

  public addColumn(tableId: string, colId: string, type?: string | undefined, formula?: string | undefined): void {
    this._sql.prepare("ALTER TABLE " + tableId + " ADD COLUMN " + colId + ` ${mapType(type)}`).run();
    this._sql.prepare("INSERT INTO _grist_Tables_column (parentId, colId, type, formula) VALUES ((SELECT id FROM _grist_Tables WHERE tableId = ?), ?, ?, ?)").run(tableId, colId, type ?? 'Text', formula ?? '');
  }

  public columns(tableId: string) {
    const result = this.query(
      "SELECT * FROM _grist_Tables_column as columns JOIN _grist_Tables as tables on columns.parentId = tables.id where tables.tableId = ? order by columns.id",
      tableId
    ).map((row: any) => ({colId: row.colId, type: row.type, formula: row.formula, tableId}));
    return result;
  }

  public tables() {
    return this.query("SELECT tableId FROM _grist_Tables").map((row: any) => row.tableId);
  }

  public getTableData(tableId: string): TableData {
    const data = this._sql.prepare("SELECT * FROM " + tableId).all();
    const columns = this.columns(tableId);
    const result: TableData = [
      tableId,
      [...data.map((row: any) => Number(row.id))],
      Object.fromEntries(
        from(columns)
          .map(c => c.colId)
          .filter(colId => colId !== 'id')
          .map(colId => [colId.toString(), data.map((row: any) => row[colId] ?? null)])
          .toArray()
      )
    ];
    return result;
  }

  public clear(): void {
    this.update("DELETE FROM changes");
  }

  public changes(): Cell[] {
    const result = this.query("SELECT * FROM changes").map((row: any) => [row.tableId, row.colId, row.rowId]);
    return result as Cell[];
  }

  private _map: Map<string, Statement> = new Map();
  @measureTime
  private create(query: string): Statement {
    const prev = this._map.get(query);
    if (prev) {
      return prev;
    }
    const stmt = this._sql.prepare(query);
    this._map.set(query, stmt);
    return stmt;
  }

  @measureTime
  public query(query: string, ...args: any[]) {
    try {
      log(query);
      return this.create(query).all(...args);
    } catch (err) {
      throw err;
    }
  }

  // Same method as above, but for measuring performance of the two methods separately.
  // Primarily used by methods that are measured themselves.
  @measureTime
  public rawQuery(query: string, ...args: any[]) {
    try {
      return this.create(query).all(...args);
    } catch (err) {
      throw err;
    }
  }

  @measureTime
  public update(query: string, args: any[] = []) {
    log(query);
    return this.create(query).run(args);
  }

  // Same method as above, but with different name to make it easier to measure
  // performance of the two methods separately.
  @measureTime
  public rawUpdate(query: string, args: any[] = []) {
    return this.create(query).run(args);
  }

  @measureTime
  public size(tableId: string): number {
    const result = this._sql.prepare("SELECT COUNT(*) as `cnt` FROM " + tableId).get().cnt ?? 0;
    return result;
  }

  public close() {
    this._sql.close();
  }

  public apply(action: Action) {
    return (this as any)[action[0]](action);
  }

  public AddRecord(action: AddRecord) {
    const ids = this.BulkAddRecord([
      'BulkAddRecord',
      action[1],
      [action[2]],
      Object.fromEntries(Object.entries(action[3]).map(([colId, v]) => [colId, [v]]))
    ]);
    return ids[0];
  }

  public BulkAddRecord(action: BulkAddRecord) {
    const tableId = action[1];
    const rowIds = action[2];
    const columns = action[3];
    if (rowIds.length === 0) return [];
    // If the first rowId is null, we'll generate new rowIds.
    if (rowIds[0] === null) {
      const firstId = this.size(tableId);
      for (let i = 0; i < rowIds.length; i++) {
        rowIds[i] = firstId + i + 1
      }
    }
    const colIds = Object.keys(columns);
    const intStmtSql = `INSERT INTO ${tableId} (${colIds.map(x => x + ", ").join('')} id) VALUES (${colIds.map(x => '?, ').join('')}?)`;
    const insStmt = this.create(intStmtSql);
    const changeStmt = this.create(`INSERT INTO changes (tableId, colId, rowId) VALUES (?, ?, ?)`);
    this.tran(() => {
      for (let i = 0; i < rowIds.length; i++) {
        const rowId = rowIds[i];
        insStmt.run(...colIds.map(colId => columns[colId][i]), rowId);
        for (const colId of colIds) {
          changeStmt.run(tableId, colId, rowId);
        }
        changeStmt.run(tableId, 'id', rowId);
      }
    });
    return rowIds;
  }

  private _inTransaction = false;

  public tran(action: () => void) {
    // return action();
    if (!this._inTransaction) {
      this._inTransaction = true;
      try {
        this._sql.transaction(action)();
      } finally {
        this._inTransaction = false;
      }
    } else {
      action();
    }
  }

  @measureTime
  private makeChange(cell: Cell) {
    this.create("INSERT INTO changes (tableId, colId, rowId) VALUES (?, ?, ?)").run(...cell);
  }

  @measureTime
  public UpdateRecord(action: UpdateRecord) {
    // Convert the action to a BulkUpdateRecord.
    const tableId = action[1];
    const rowId = action[2];
    const values = action[3];
    const colIds = Object.keys(values);
    const prevStmt = this.create("SELECT " + colIds.join(", ") +" FROM " + tableId + " WHERE id = ?");
    const upStmt = this.create("UPDATE " + tableId + " SET " + colIds.map(c => c + " = ?").join(", ") + " WHERE id = ?");
    this.tran(() => {
      const record = prevStmt.get(rowId);
      // Make the update in database.
      upStmt.run(...colIds.map(colName => values[colName]), rowId);
      // Record the changes.
      for (const colId of colIds) {
        if (record[colId] !== values[colId]) {
          this.makeChange([tableId, colId, rowId]);
        }
      }
    });
  }

  @measureTime
  public BulkUpdateRecord(action: BulkUpdateRecord) {
    const tableId = action[1];
    const rows = action[2]!;
    const values = action[3];
    this.tran(() => {
      const previousList = from(this._sql.prepare("SELECT * FROM " + tableId + " WHERE id IN (?)").all(rows)).lookup(x => x.id as number);
      const colNames = Object.keys(values);
      const sql = "UPDATE " + tableId + " SET " + colNames.map(colName => colName + " = ?").join(", ") + " WHERE id = ?";
      const statement = this._sql.prepare(sql);
      for (const [i, row] of rows.entries()) {
        statement.run(...colNames.map(colName => values[colName][i]), row);
        const prev = previousList.get(row)![0];
        for (const colName of colNames) {
          if (prev[colName] !== values[colName][i]) {
            this.makeChange([tableId, colName, row]);
          }
        }
      }
    });
    return rows;
  }

  public RemoveRecord(action: RemoveRecord) {
    const tableId = action[1];
    const rowId = action[2];
    this._sql.prepare("DELETE FROM " + tableId + " WHERE id = ?").run(rowId);
    return rowId;
  }
}

function mapType(type?: string | undefined) {
  switch (type) {
    case 'string':
    case 'Text':
      return 'TEXT';
    default: // For simplicity, we'll just assume everything else is an integer.
      return 'INTEGER';
  }
}

export class DbGraph implements Graph {
  constructor(private db: SqlDatabase) {
    const query = `CREATE TABLE IF NOT EXISTS graph (
      lTable TEXT,
      lColumn TEXT,
      rTable TEXT,
      rColumn TEXT,
      relation Text,
      type TEXT DEFAULT 't'
      , PRIMARY KEY(lTable, lColumn, rTable, rColumn, relation, type))`;
    db.update(query);

    // Create empty graphs, they will be regenerated each time we see something new.
    this.db.update(`CREATE VIEW IF NOT EXISTS generic_graph AS ${EMPTY_GRAPH}`);
    this.db.update(`CREATE VIEW IF NOT EXISTS order_graph AS ${EMPTY_GRAPH}`);

    // Create empty queries, they will be regenerated each time we update graphs.
    this.db.update(`CREATE VIEW IF NOT EXISTS invalidated AS ${EMPTY_LIST}`);
    this.db.update(`CREATE VIEW IF NOT EXISTS invalidated_from_recalc AS ${EMPTY_LIST}`);
    this.db.update(`CREATE VIEW IF NOT EXISTS dependencies AS ${EMPTY_LIST_AND_VALUE}`);
  }
  @cached
  edges(): Edge[] {
    const query = `SELECT * FROM graph`;
    return this.db.query(query).map((row) => {
      return {
        column: [row.rTable, row.rColumn],
        listener: [row.lTable, row.lColumn],
        relation: JSON.parse(row.relation),
        type: row.type,
      };
    });
  }
  @measureTime
  addTriggerDep(listener: Column, data: Column, relation?: any): void {
    relation ??= 'n';
    relation = JSON.stringify(relation);
    const query = `INSERT OR IGNORE INTO graph (lTable, lColumn, rTable, rColumn, relation, type) VALUES (
      ?, ?, ?, ?, ?, 't'
    )`;
    this.db.update(query, [listener[0], listener[1], data[0], data[1], relation]);
    this.clearCache();
    this.updateGraph();
  }
  @measureTime
  addOrderDep(listener: Column, data: Column): void {
    const relation = JSON.stringify('*');
    const query = `INSERT OR IGNORE INTO graph (lTable, lColumn, rTable, rColumn, relation, type) VALUES (
      ?, ?, ?, ?, ?, 'o'
    )`;
    this.db.update(query, [listener[0], listener[1], data[0], data[1], relation]);
    this.clearCache();
    this.updateGraph();
  }
  private clearCache() {
    for (const key in (this as any)) {
      if (key.endsWith('_cache')) {
        delete (this as any)[key];
      }
    }
  }
  public updateGraph() {
    const edges = this.edges();
    this.db.tran(() => {
      // Create dependency graph, a generic query that shows which cells should be invalidated when other cells
      // are updated. We won't be using this much as sqlite3 is not very good at filtering this view as it is
      // using nested selects with UNION. Other engines are much better at this, and can properly use indexes.
      // Instead of this we will prepare a dedicated queries with this graph inlined and filtered.
      let query = triggerGraph(edges);
      this.db.update(`DROP VIEW IF EXISTS generic_graph`);
      this.db.update(`CREATE VIEW generic_graph AS ${query.toString() || EMPTY_GRAPH}`);

      // Create another graph that is filtered by the recalc table and has order only dependencies.
      query = orderGraph(edges);
      this.db.update(`DROP VIEW IF EXISTS order_graph`);
      this.db.update(`CREATE VIEW order_graph AS ${query.toString() || EMPTY_GRAPH}`);

      // Now create queries with those two graphs inlined, they could be written much simpler using those two graphs above.

      // Create list of invalidated cells (cells that should be added to the recalc table based on the cells
      // that were changed)
      query = invalidatedQuery(edges);
      this.db.update(`DROP VIEW IF EXISTS invalidated`);
      this.db.update(`CREATE VIEW invalidated AS ${query.toString() || EMPTY_LIST}`);

      // Create a dependencies list (all cells that are needed to recalculate all cells that are in progress)
      query = depsQuery(edges);
      this.db.update(`DROP VIEW IF EXISTS dependencies`);
      this.db.update(`CREATE VIEW dependencies AS ${query.toString() || EMPTY_LIST_AND_VALUE}`);

      // Create a query for all listeners of added cells to the recalc table.
      query = invalidatedRecalcQuery(edges);
      this.db.update(`DROP VIEW IF EXISTS invalidated_from_recalc`);
      this.db.update(`CREATE VIEW invalidated_from_recalc AS ${query.toString() || EMPTY_LIST}`);
    });
  }
}

const EMPTY_GRAPH = 'SELECT 1 as lTable, 1 as lColumn, 1 as rTable, 1 as rColumn, 1 as lRow, 1 as rRow FROM (SELECT 1 WHERE 0)';
const EMPTY_LIST = 'SELECT 1 as tableId, 1 as colId, 1 as rowId FROM (SELECT 1 WHERE 0)';
const EMPTY_LIST_AND_VALUE = 'SELECT 1 as tableId, 1 as colId, 1 as rowId, 1 as value FROM (SELECT 1 WHERE 0)';