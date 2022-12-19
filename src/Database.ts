import {from} from 'fromit';
import {execute, Pipe} from './Queries';
import {Action, AddRecord, BulkAddRecord, Cell, ColumnDef, RemoveRecord, TableData, UpdateRecord} from './types';
import {Memory, size, set, get, rows} from './Memory';
import {OrderedSet} from './utils';

/**
 * General interface for the database. It primarily is responsible for applying actions
 * and keeping track of cells that were changed.
 */
export interface IDatabase {
  /**
   * Shortcut for AddTable action.
   */
  addTable(tableId: string): void;
  /**
   * Shortcut for AddColumn action.
   */
  addColumn(tableId: string, colId: string, type?: string, formula?: string): void;
  /**
   * Performs the action on the database, returns a rowId of the affected row (if applicable).
   */
  apply(action: Action): number|undefined;
  /**
   * Reads all data from the table.
   */
  getTableData(tableId: string): TableData;
  /**
   * Clears any information about changed cells.
   */
  clear(): void;
  /**
   * Returns a list of cells that were changed since the last call to clear().
   */
  changes(): Cell[];
  /**
   * Marks whole row as changed. Useful for removes and adds.
   */
  touch(tableId: string, rowId: number): void;
  /**
   * Performs a query on the database. Args is a an object for the Pipe abstraction, it primary use now
   * is to hold the {rowId} parameter.
   */
  pipeQuery(query: Pipe, args: any): any[];
  /**
   * Reads all tableIds from the database.
   */
  tables(): string[];
  /**
   * Reads all column information from the database.
   */
  columns(tableId: string): ColumnDef[];
  /**
   * Closes any underlying resources.
   */
  close(): void;

  tran(action: () => void): void;
}

/////////////////////// For tests, in-memory implementation ///////////////////////

export class InMemoryDatabase implements IDatabase {
  public close() {
    // noop
  }
  private _tables: Map<string, InMemoryTable> = new Map();
  public data: Memory = new Map();
  public addTable(tableId: string) {
    const table = new InMemoryTable(tableId);
    this._tables.set(tableId, table);
    this.addColumn(tableId, "id", "Int");
  }

  public tran(action: () => void) {
    action();
  }

  public addColumn(tableId: string, colId: string, type?: string, formula?: string) {
    const table = this._tables.get(tableId);
    table?.addColumn(colId!, type, formula);
  }

  public tables() {
    return Array.from(this._tables.keys());
  }

  public columns(tableId: string): ColumnDef[] {
    return Array.from(this._tables.get(tableId)!.columns.values()).map(col => ({
      colId: col.colId,
      tableId: tableId,
      type: col.type,
      formula: col.formula
    }))
  }

  public apply(action: any) {
    return (this as any)[action[0]](action);
  }

  public AddRecord(action: AddRecord) {
    const tableId = action[1];
    const rowId = action[2] ?? size(this.data, action[1]) + 1;
    const values = action[3];
    set(this.data, [tableId, 'id', rowId], rowId);
    for (const colId in values) {
      set(this.data, [tableId, colId, rowId], values[colId]);
      this._changes.push([tableId, colId, rowId]);
    }
    for (const other of this._tables.get(tableId)!.columns.keys()) {
      if (other in values || other === 'id') continue;
      set(this.data, [tableId, other, rowId], null);
      this._changes.push([tableId, other, rowId]);
    }
    this._changes.push([tableId, 'id', rowId]);
    return rowId;
  }

  public touch(tableId: string, rowId: number) {
    this._changes.push([tableId, 'id', rowId]);
    for (const colId of this._tables.get(tableId)!.columns.keys()) {
      this._changes.push([tableId, colId, rowId]);
    }
  }

  public BulkAddRecord(action: BulkAddRecord) {
    const tableId = action[1];
    const columns = action[3];
    const result: number[] = [];
    for(const [index, row] of action[2].entries()) {
      const data = Object.fromEntries(Object.keys(columns).map(col => [col, columns[col][index]]));
      result.push(this.AddRecord(['AddRecord', tableId, row, data]));
    }
    return result;
  }


  public UpdateRecord(action: UpdateRecord) {
    const tableId = action[1];
    const rowId = action[2] ?? size(this.data, action[1]) + 1;
    const values = action[3];
    set(this.data, [tableId, 'id', rowId], rowId);
    for (const colId in values) {
      const prev = get(this.data, [tableId, colId, rowId]);
      set(this.data, [tableId, colId, rowId], values[colId]);
      if (prev !== values[colId]) {
        this._changes.push([tableId, colId, rowId]);
      }
    }
    return rowId;
  }

  public RemoveRecord(action: RemoveRecord) {
    const tableId = action[1];
    const rowId = action[2];
    for (const colId of this._tables.get(tableId)!.columns.keys()) {
      set(this.data, [tableId, colId, rowId], undefined);
    }
    return rowId;
  }

  public addRecord(tableId: string, values: any) {
    this.apply(['AddRecord', tableId, null, values]);
  }


  public pipeQuery(query: Pipe, args: any): any {
    return execute(query, {...args, db: this});
  }

  public table(tableId: string): any[] {
    const data = this.getTableData(tableId);
    return data[1].map((rowId, index) => {
      const row: any = {id: rowId};
      for (const colId in data[2]) {
        row[colId] = data[2][colId][index];
      }
      return row;
    });
  }

  public getTableData(tableId: string): TableData {
    const rowIds = from(rows(this.data, tableId)).toArray();
    return [
      tableId,
      rowIds,
      Object.fromEntries(
        from(this.columns(tableId))
          .map(col => col.colId)
          .filter(colId => colId !== 'id')
          .map(colId => [colId, this.getColumnData(tableId, colId).toArray()])
          .toArray()
      )
    ]
  }

  public getColumnData(tableId: string, colId: string): any {
    const column = this._tables.get(tableId)!.columns.get(colId);
    if (!column) throw new Error(`Column ${colId} does not exist`);
    const table = this.data.get(tableId)!;
    const columnData = table.get(colId)!;
    return from(rows(this.data, tableId)).map(rowId => columnData.get(rowId));
  }

  private _changes = new OrderedSet<Cell>();

  public changes(): Cell[] {
    return from(this._changes).toArray();
  }

  public clear() {
    this._changes.clear();
  }
}

class InMemoryColumn{
  public colId: string;
  public type: string;
  public formula = '';
  public tableId: string;
  constructor(id: string, type: string, tableId: string) {
    this.colId = id;
    this.type = type;
    this.tableId = tableId;
  }
}

class InMemoryTable {
  public columns: Map<string, InMemoryColumn> = new Map();
  constructor(public tableId: string) {

  }
  public addColumn(colId: string, type: string = 'Integer', formula = '') {
    const column = new InMemoryColumn(colId, type, this.tableId);
    column.formula = formula;
    this.columns.set(colId, column);
    return this;
  }
}

