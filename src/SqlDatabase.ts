import {Pipe} from './Queries';
import BetterSqlite from 'better-sqlite3';
import {from} from 'fromit';
import {AddRecord, Cell, Column, Expression, RemoveRecord, TableData, UpdateRecord} from './types';
import {IDictionary, RefLike} from './utils';
import {IDatabase} from './Database';
import {Edge, Graph} from './Graph';

export class SqlDatabase implements IDatabase {
  private _sql: BetterSqlite.Database;

  constructor(public filename: string = ':memory:', mode = 'o') {
    this._sql = new BetterSqlite(filename);
    this._sql.prepare('PRAGMA encoding="UTF-8"').run();
    this.init();
  }

  private init() {
    this._sql.prepare("CREATE TABLE IF NOT EXISTS tables (id INTEGER PRIMARY KEY, tableId TEXT)").run();
    this._sql.prepare("CREATE TABLE IF NOT EXISTS columns (id INTEGER PRIMARY KEY, parentId INTEGER, colId TEXT, type TEXT, formula TEXT DEFAULT NULL)").run();
    this._sql.prepare("CREATE TABLE IF NOT EXISTS changes (id INTEGER PRIMARY KEY AUTOINCREMENT, tableId TEXT, colId TEXT, rowId INTEGER)").run();
  }

  public addTable(tableId: string): void {
    this._sql.prepare("CREATE TABLE IF NOT EXISTS " + tableId + " (id INTEGER)").run();
    this._sql.prepare("INSERT INTO tables (tableId) VALUES (?)").run(tableId);
  }

  public addColumn(tableId: string, colId: string, type?: string | undefined, formula?: string | undefined): void {
    this._sql.prepare("ALTER TABLE " + tableId + " ADD COLUMN " + colId + ` ${mapType(type)}`).run();
    this._sql.prepare("INSERT INTO columns (parentId, colId, type, formula) VALUES ((SELECT id FROM tables WHERE tableId = ?), ?, ?, ?)").run(tableId, colId, type ?? 'Text', formula ?? '');
  }

  public columns(tableId: string) {
    const result = this._sql.prepare(
      "SELECT * FROM columns JOIN tables on columns.parentId = tables.id where tables.tableId = ? order by columns.id"
    ).all(tableId).map((row: any) => ({colId: row.colId, type: row.type, formula: row.formula, tableId}));
    return result;
  }

  public tables() {
    return this._sql.prepare("SELECT tableId FROM tables").all().map((row: any) => row.tableId);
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
          .map(colId => [colId.toString(), data.map((row: any) => row[colId].toString())])
          .toArray()
      )
    ];
    return result;
  }

  public clear(): void {
    this._sql.prepare("DELETE FROM changes").run();
  }

  public changes(): Cell[] {
    const result = this._sql.prepare("SELECT * FROM changes").all().map((row: any) => [row.tableId, row.colId, row.rowId]);
    return result as Cell[];
  }

  public query(query: Pipe | string, args: any = {}) {
    const sql = query.toString().replace(/{rowId}/g, args.rowId);
    if (!sql) return [];
    return this.all(sql);
  }

  public all(query: string, args: any[] = []) {
    try {
      return this._sql.prepare(query).all(...args);
    } catch (err) {
      throw err;
    }
  }

  public sql(query: string, args: any[] = []) {
    return this._sql.prepare(query).run(args);
  }

  public size(tableId: string): number {
    const result = this._sql.prepare("SELECT COUNT(*) as `cnt` FROM " + tableId).get().cnt ?? 0;
    return result;
  }

  public close() {
    this._sql.close();
  }

  public apply(action: any) {
    return (this as any)[action[0]](action);
  }

  public AddRecord(action: AddRecord) {
    const tableId = action[1];
    const rowId = action[2] ?? this.size(tableId) + 1;
    const values = action[3];
    this._sql.prepare("INSERT INTO " + tableId + " (id) VALUES (?)").run(rowId);
    for (const colId in values) {
      this._sql.prepare("UPDATE " + tableId + " SET " + colId + " = ? WHERE id = ?").run(values[colId], rowId);
      this.makeChange([tableId, colId, rowId]);
    }
    for (const {colId} of this.columns(tableId)) {
      if (colId in values || colId === 'id') continue;
      this._sql.prepare("UPDATE " + tableId + " SET " + colId + " = NULL WHERE id = ?").run(rowId);
      this.makeChange([tableId, colId, rowId]);
    }
    return rowId;
  }

  private makeChange(cell: Cell) {
    this._sql.prepare("INSERT INTO changes (tableId, colId, rowId) VALUES (?, ?, ?)").run(...cell);
  }

  public UpdateRecord(action: UpdateRecord) {
    const tableId = action[1];
    const rowId = action[2]!;
    const values = action[3];
    for (const colId in values) {
      const prev = this._sql.prepare("SELECT " + colId + " FROM " + tableId + " WHERE id = ?").get(rowId)[colId];
      this._sql.prepare("UPDATE " + tableId + " SET " + colId + " = ? WHERE id = ?").run(values[colId], rowId);
      if (prev !== values[colId]) {
        this.makeChange([tableId, colId, rowId]);
      }
    }
    return rowId;
  }

  public RemoveRecord(action: RemoveRecord) {
    const tableId = action[1];
    const rowId = action[2];
    this._sql.prepare("DELETE FROM " + tableId + " WHERE id = ?").run(rowId);
    for (const {colId} of this.columns(tableId)) {
      this.makeChange([tableId, colId, rowId]);
    }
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
    db.sql(query);
  }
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
    this.db.sql(query);
  }
  get(key: K): V | undefined;
  get(key: K, def: () => V): V;
  get(key: K, def?: () => V): V | undefined {
    if (!this.has(key)) {
      if (def) {
        const value = def();
        this.set(key, value);
        return value;
      }
      return undefined;
    } else {
      const values = this.schema.values.map(({name}) => name);
      const filter = this.schema.keys.map(({name}, i) => `${name} = ${escape(key[i])}`).join(' AND ');
      return this.db.query(`SELECT ${values} FROM ${this.name} WHERE ${filter}`)[0];
    }
  }
  has(key: K): boolean {
    const filter = this.schema.keys.map(({name}, i) => `${name} = ${escape(key[i])}`).join(' AND ');
    const query = `SELECT COUNT(1) as cnt FROM ${this.name} WHERE ${filter} LIMIT 1`;
    return this.db.query(query)[0].cnt > 0;
  }
  delete(key: K): void {
    const filter = this.schema.keys.map(({name}, i) => `${name} = ${escape(key[i])}`).join(' AND ');
    const query = `DELETE FROM ${this.name} WHERE ${filter}`;
    this.db.sql(query);
  }
  clear(): void {
    const query = `DELETE FROM ${this.name}`;
    this.db.sql(query);
  }
  keys(): Iterable<K> {
    const filter = this.schema.keys.map(({name}) => name).join(', ');
    const query = `SELECT ${filter} FROM ${this.name}`;
    return from(this.db.query(query)).map(row => this.schema.keys.map(({name}) => row[name]) as any);
  }
  values(): Iterable<V> {
    const filter = this.schema.values.map(({name}) => name).join(', ');
    const query = `SELECT ${filter} FROM ${this.name}`;
    return this.db.query(query);
  }
  size(): number {
    return this.db.size(this.name);
  }
  *[Symbol.iterator](): Iterator<[K, V]> {
    const query = `SELECT * FROM ${this.name}`;
    const rows = this.db.query(query);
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
      dTable TEXT,
      dColumn TEXT,
      relation Text,
      type TEXT DEFAULT 't'
      , PRIMARY KEY(lTable, lColumn, dTable, dColumn, relation, type))`;
    db.sql(query);
  }
  triggerListeners(data: Column): Edge[] {
    const query = `SELECT DISTINCT lTable, lColumn, relation FROM graph WHERE dTable = ? AND dColumn = ? AND type = 't'`;
    return this.db.all(query, data).map((row) => ({column: [row.lTable, row.lColumn], relation: JSON.parse(row.relation)}));
  }
  orderOnlyListeners(data: Column): Column[] {
    const query = `SELECT DISTINCT lTable, lColumn, relation FROM graph WHERE dTable = ? AND dColumn = ? AND type = 'o'`;
    return this.db.all(query, data).map((row) => [row.lTable, row.lColumn]);
  }
  dependencies(listener: Column): Edge[] {
    const query = `SELECT DISTINCT dTable, dColumn, relation FROM graph WHERE lTable = ? AND lColumn = ? AND type = 't'`;
    return this.db.all(query, listener).map((row) => ({column: [row.dTable, row.dColumn], relation: JSON.parse(row.relation)}));
  }
  orderDependencies(listener: Column): Column[] {
    const query = `SELECT DISTINCT dTable, dColumn, relation FROM graph WHERE lTable = ? AND lColumn = ? AND type = 'o'`;
    return this.db.all(query, listener).map((row) => [row.dTable, row.dColumn]);
  }
  addTriggerDep(listener: Column, data: Column, relation?: any): void {
    relation ??= 'n';
    relation = JSON.stringify(relation);
    const query = `INSERT OR IGNORE INTO graph (lTable, lColumn, dTable, dColumn, relation, type) VALUES (
      ?, ?, ?, ?, ?, 't'
    )`;
    this.db.sql(query, [listener[0], listener[1], data[0], data[1], relation]);
  }
  addOrderDep(listener: Column, data: Column): void {
    const relation = JSON.stringify('*');
    const query = `INSERT OR IGNORE INTO graph (lTable, lColumn, dTable, dColumn, relation, type) VALUES (
      ?, ?, ?, ?, ?, 'o'
    )`;
    this.db.sql(query, [listener[0], listener[1], data[0], data[1], relation]);
  }
}