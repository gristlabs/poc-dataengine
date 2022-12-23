import {Pipe} from './Queries';
import BetterSqlite from 'better-sqlite3';
import {from} from 'fromit';
import {Action, AddRecord, BulkAddRecord, BulkUpdateRecord, Cell, Column, Expression, RemoveRecord, TableData, UpdateRecord} from './types';
import {cached, IDictionary, log, measureTime, RefLike} from './utils';
import {IDatabase} from './Database';
import {OutEdge, Graph, Edge} from './Graph';
import fs from "node:fs"
import {orderGraph, virtualGraph as triggerGraph} from './GraphQueries';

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
    this._sql.prepare(`CREATE TABLE IF NOT EXISTS queue (tableId TEXT, colId TEXT, rowId INTEGER, state TEXT, indegree INTEGER,
      PRIMARY KEY(tableId, colId, rowId)
      )`).run();

  }

  public addTable(tableId: string): void {
    this._sql.prepare("CREATE TABLE IF NOT EXISTS " + tableId + " (id INTEGER)").run();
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

  public pipeQuery(query: Pipe | string, args: any = {}) {
    const sql = query.toString().replace(/{rowId}/g, args.rowId);
    if (!sql) return [];
    return this.query(sql);
  }

  @measureTime
  public query(query: string, ...args: any[]) {
    try {
      log(query);
      return this._sql.prepare(query).all(...args);
    } catch (err) {
      throw err;
    }
  }

  @measureTime
  public update(query: string, args: any[] = []) {
    log(query);
    return this._sql.prepare(query).run(args);
  }

  @measureTime
  public size(tableId: string): number {
    const result = this._sql.prepare("SELECT COUNT(*) as `cnt` FROM " + tableId).get().cnt ?? 0;
    return result;
  }

  public close() {
    this._sql.close();
  }

  @measureTime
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
    const insStmt = this._sql.prepare(intStmtSql);
    const changeStmt = this._sql.prepare(`INSERT INTO changes (tableId, colId, rowId) VALUES (?, ?, ?)`);
    this._sql.transaction(() => {
      for (let i = 0; i < rowIds.length; i++) {
        const rowId = rowIds[i];
        insStmt.run(...colIds.map(colId => columns[colId][i]), rowId);
        for (const colId of colIds) {
          changeStmt.run(tableId, colId, rowId);
        }
        changeStmt.run(tableId, 'id', rowId);
      }
    })();
    return rowIds;
  }


  public touch(tableId: string, rowId: number): void {
    this.makeChange([tableId, 'id', rowId]);
    for (const {colId} of this.columns(tableId)) {
      this.makeChange([tableId, colId, rowId]);
    }
  }

  public tran(action: () => void) {
    this._sql.transaction(action)();
  }

  private makeChange(cell: Cell) {
    this._sql.prepare("INSERT INTO changes (tableId, colId, rowId) VALUES (?, ?, ?)").run(...cell);
  }

  @measureTime
  public UpdateRecord(action: UpdateRecord) {
    // Convert the action to a BulkUpdateRecord.
    const tableId = action[1];
    const rowId = action[2];
    const values = action[3];
    const colIds = Object.keys(values);
    const bulkAction: BulkUpdateRecord = [
      'BulkUpdateRecord',
      tableId,
      [rowId],
      Object.fromEntries(colIds.map(colId => [colId, [values[colId]]]))
    ];
    this.BulkUpdateRecord(bulkAction);
    return rowId;
  }

  @measureTime
  public BulkUpdateRecord(action: BulkUpdateRecord) {
    const tableId = action[1];
    const rows = action[2]!;
    const values = action[3];
    const prevs = from(this._sql.prepare("SELECT * FROM " + tableId + " WHERE id IN (?)").all(rows)).lookup(x => x.id as number);
    const colNames = Object.keys(values);
    const sql = "UPDATE " + tableId + " SET " + colNames.map(colName => colName + " = ?").join(", ") + " WHERE id = ?";
    const up = this._sql.prepare(sql);
    for(const [i, row] of rows.entries()) {
      up.run(...colNames.map(colName => values[colName][i]), rows);
      const prev = prevs.get(row)![0];
      for (const colName of colNames) {
        if (prev[colName] !== values[colName][i]) {
          this.makeChange([tableId, colName, row]);
        }
      }
    }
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
    default:
      return 'INTEGER';
  }
}

type Schema = {
  keys: {name: string, type: string}[],
  values: {name: string, type: string}[]
}

function escape(value: any) {
  if (typeof value === 'string') {
    return "'" + value.replace(/'/g, "''") + "'";
  }
  return value;
}

export class DbDict<K extends any[], V> implements IDictionary<K, V> {
  constructor(private db: SqlDatabase, private name: string, private schema: Schema) {
    const columns = from(schema.keys).concat(schema.values)
      .map(({name, type}) => `"${name}" ${mapType(type)}`).join(', ');
    const key = from(schema.keys).map(({name}) => `"${name}"`).join(', ');
    const query = `CREATE TABLE IF NOT EXISTS ${name} (${columns}, PRIMARY KEY(${key}))`;
    db.update(query);
  }
  @measureTime
  set(key: K, value: any): void {
    const keys = this.schema.keys.map(({name}) => name);
    const columns = this.schema.keys.concat(this.schema.values).map(({name}) => name).join(', ');
    const values = key.map(escape);
    for (const {name, type} of this.schema.values) {
      values.push(escape(value[name]));
    }
    const query = `INSERT INTO ${this.name} (${columns}) VALUES (${values.join(', ')})
    ON CONFLICT (${keys.join(', ')}) DO UPDATE SET
      ${from(this.schema.values).map(({name}) => `${name} = excluded.${name}`).join(', ')}
  `;
    this.db.update(query);
  }
  get(key: K): V | undefined;
  get(key: K, def: () => V): V;
  @measureTime
  get(key: K, def?: () => V): V | undefined {
    if (def) {
      const value = this.get(key);
      if (!value) {
        const result = def();
        this.set(key, result);
        return result;
      }
    } else {
      const values = this.schema.values.map(({name}) => name);
      const filter = this.schema.keys.map(({name}, i) => `${name} = ${escape(key[i])}`).join(' AND ');
      return this.db.pipeQuery(`SELECT ${values} FROM ${this.name} WHERE ${filter}`)[0];
    }
  }
  @measureTime
  has(key: K): boolean {
    const filter = this.schema.keys.map(({name}, i) => `${name} = ${escape(key[i])}`).join(' AND ');
    const query = `SELECT COUNT(1) as cnt FROM ${this.name} WHERE ${filter} LIMIT 1`;
    return this.db.pipeQuery(query)[0].cnt > 0;
  }
  @measureTime
  delete(key: K): void {
    const filter = this.schema.keys.map(({name}, i) => `${name} = ${escape(key[i])}`).join(' AND ');
    const query = `DELETE FROM ${this.name} WHERE ${filter}`;
    this.db.update(query);
  }
  @measureTime
  clear(): void {
    const query = `DELETE FROM ${this.name}`;
    this.db.update(query);
  }
  @measureTime
  keys(): Iterable<K> {
    const filter = this.schema.keys.map(({name}) => name).join(', ');
    const query = `SELECT ${filter} FROM ${this.name}`;
    return from(this.db.pipeQuery(query)).map(row => this.schema.keys.map(({name}) => row[name]) as any);
  }
  @measureTime
  values(): Iterable<V> {
    const filter = this.schema.values.map(({name}) => name).join(', ');
    const query = `SELECT ${filter} FROM ${this.name}`;
    return this.db.pipeQuery(query);
  }
  @measureTime
  size(): number {
    return this.db.size(this.name);
  }
  *[Symbol.iterator](): Iterator<[K, V]> {
    const query = `SELECT * FROM ${this.name}`;
    const rows = this.db.pipeQuery(query);
    for (const row of rows) {
      const key: any = this.schema.keys.map(({name}) => row[name]);
      const obj: any = {};
      this.schema.values.forEach(({name}) => obj[name] = row[name]);
      yield [key, obj];
    }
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


    // db.update(`

    // CREATE INDEX IF NOT EXISTS "left" ON "graph" (
    //   "lTable",
    //   "lColumn",
    //   "type"
    // )

    // `)

    // db.update(`

    // CREATE INDEX  IF NOT EXISTS  "right" ON "graph" (
    //   "rTable",
    //   "rColumn",
    //   "type"
    // )

    // `)

    // db.update(`

    // CREATE UNIQUE INDEX IF NOT EXISTS  "test" ON "queue" (
    //   "tableId",
    //   "colId",
    //   "rowId"
    // )

    // `)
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
  @cached
  triggerListeners(data: Column): OutEdge[] {
    const query = `SELECT DISTINCT lTable, lColumn, relation FROM graph WHERE rTable = ? AND rColumn = ? AND type = 't'`;
    return this.db.query(query, ...data).map((row) => ({column: [row.lTable, row.lColumn], relation: JSON.parse(row.relation)}));
  }
  @cached
  orderOnlyListeners(data: Column): Column[] {
    const query = `SELECT DISTINCT lTable, lColumn, relation FROM graph WHERE rTable = ? AND rColumn = ? AND type = 'o'`;
    return this.db.query(query, ...data).map((row) => [row.lTable, row.lColumn]);
  }
  @cached
  dependencies(listener: Column): OutEdge[] {
    const query = `SELECT DISTINCT rTable, rColumn, relation FROM graph WHERE lTable = ? AND lColumn = ? AND type = 't'`;
    return this.db.query(query, ...listener).map((row) => ({column: [row.rTable, row.rColumn], relation: JSON.parse(row.relation)}));
  }
  @cached
  orderDependencies(listener: Column): Column[] {
    const query = `SELECT DISTINCT rTable, rColumn, relation FROM graph WHERE lTable = ? AND lColumn = ? AND type = 'o'`;
    return this.db.query(query, ...listener).map((row) => [row.rTable, row.rColumn]);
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
    let query = triggerGraph(edges);
    // Create dependency graph.
    this.db.update(`DROP VIEW IF EXISTS vgraph`);
    this.db.update(`CREATE VIEW vgraph AS ${query.toString() || EMPTY_GRAPH}`);

    query = orderGraph(edges);
    // Create order graph.
    this.db.update(`DROP VIEW IF EXISTS ograph`);
    this.db.update(`CREATE VIEW ograph AS ${query.toString() || EMPTY_GRAPH}`);

    // Create next queue.
    this.db.update(`DROP VIEW IF EXISTS next`);
    this.db.update(`CREATE VIEW next AS
      -- Select all listeners that have no dependencies in queue
      SELECT queue.tableId, queue.colId, queue.rowId
      FROM queue AS queue
      LEFT JOIN ograph as r on r.lTable = queue.tableId AND r.lColumn = queue.colId AND queue.rowId = r.lRow
      WHERE r.lTable IS NULL
      ORDER BY queue.tableId, queue.colId, queue.rowId
      LIMIT 2000
    `);

    // Create deps view - all cells that we have.
    this.db.update(`DROP VIEW IF EXISTS deps`);
    this.db.update(`CREATE VIEW deps AS
      SELECT 
      g.rTable as tableId, g.rColumn as colId, g.rRow as rowId, g.value
      FROM next n
      join vgraph g on g.lTable = n.tableId AND g.lColumn = n.colId AND g.lRow = n.rowId 
    `);

    // Create resolved view - all cells that we resolved
    this.db.update(`DROP VIEW IF EXISTS resolved`);
    this.db.update(`CREATE VIEW resolved AS
      SELECT distinct
      g.*
      FROM next n
      join graph g on g.lTable = n.tableId AND g.lColumn = n.colId
    `);
  }
}

const EMPTY_GRAPH = 'SELECT 1 as lTable, 1 as lColumn, 1 as rTable, 1 as rColumn, 1 as lRow, 1 as rRow FROM (SELECT 1 WHERE 0)';