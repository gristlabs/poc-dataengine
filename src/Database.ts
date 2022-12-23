import {Pipe} from './Queries';
import {Action, Cell, ColumnDef, TableData} from './types';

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
