import {from} from 'fromit';
import {Cell} from './types';

export type Memory = Map<string, Map<string, Map<number, any>>>;

export function size(memory: Memory, tableId: string) {
  const table = memory.get(tableId);
  if (!table) return 0;
  const row = table.get("id");
  if (!row) return 0;
  return row.size;
}

export function length(memory: Memory, tableId: string) {
  return from(rows(memory, tableId)).count();
}

export function* rows(memory: Memory, tableId: string) {
  const table = memory.get(tableId);
  if (!table) yield* [];
  const idColumn = table!.get("id");
  if (!idColumn) yield* [];
  for (const [key, value] of idColumn!) {
    if (value === undefined) continue;
    yield key;
  }
}

export function set(memory: Memory, cell: Cell, value: any) {
  const [tableId, colId, rowId] = cell;
  let table = memory.get(tableId);
  if (!table) {
    table = new Map();
    memory.set(tableId, table);
  }
  let row = table.get(colId);
  if (!row) {
    row = new Map();
    table.set(colId, row);
  }
  row.set(rowId, value);
}

export function get(memory: Memory, cell: Cell) {
  const [tableId, colId, rowId] = cell;
  const table = memory.get(tableId);
  if (!table) return undefined;
  const row = table.get(colId);
  if (!row) return undefined;
  return row.get(rowId);
}
