import assert from 'assert';

export function sameCol(a: ColumnLike, b: ColumnLike) {
  return a[0] === b[0] && a[1] === b[1];
}

export function sameCell(a: CellLike, b: CellLike) {
  return sameCol(a, b) && sameRow(a, b);
}

export function sameRow(a: CellLike, b: CellLike) {
  return a[0] === b[0] && a[2] === b[2];
}

export function $table(cell: ColumnLike) {
  return cell[0];
}

export function $col(cell: ColumnLike) {
  return cell[1];
}

export function $row(cell: CellLike | CellExp) {
  if (!cell || cell.length < 3) {
    throw new Error(`Invalid cell ${cell}`);
  }
  return cell[2];
}

export type N = 'n';
export type Expression = N | CellExp | CellFilter | number | '*';
export type RowExp = CellExp | CellFilter;
export type CellExp = [string, string, Expression];
export type CellFilter = [string, string, Expression, 'f'];
export type Cell = [string, string, number];
export type Column = [string, string];
export type ColumnLike = [string, string, ...any];
export type CellLike = [...Cell, ...any];
export type CellWithData = [...Cell, any];
export function CellExp(tableId: string, colId: string, rowExp: Expression = 'n', ..._: any[]): CellExp {
  assert(tableId && colId, 'CellExp: tableId and colId must be defined');
  return [tableId, colId, rowExp];
}
export function CellFilter(tableId: string, colId: string, rowExp: Expression, ..._: any[]): CellFilter {
  assert(tableId && colId, 'CellExp: tableId and colId must be defined');
  return [tableId, colId, rowExp, 'f'];
}
export function Column(tableId: string, colId: string, ..._: any[]): [string, string] {
  assert(tableId && colId, 'CellExp: tableId and colId must be defined');
  return [tableId, colId];
}
export function Cell(tableId: string, colId: string, rowId: number, ..._: any[]): [string, string, number] {
  assert(tableId && colId, 'CellExp: tableId and colId must be defined');
  return [tableId, colId, rowId];
}

export function isCellExp(exp: Expression): exp is CellExp {
  return Array.isArray(exp) && exp.length === 3;
}

export function isConstant(exp: Expression): exp is number {
  return (typeof exp === 'string' || typeof exp === 'number') && exp !== 'n';
}

export function isFilterExp(exp: Expression): exp is CellFilter {
  return Array.isArray(exp) && exp.length === 4 && exp[3] === 'f';
}

export type AddTable = ['AddTable', string];
export type AddColumn = ['AddColumn', string, string, string?, string?];
export type AddRecord = ["AddRecord", string, number | null, any];
export type BulkAddRecord = ["BulkAddRecord", string, (number | null)[], {[colId: string]: any[]}];
export type BulkUpdateRecord = ["BulkUpdateRecord", string, (number)[], {[colId: string]: any[]}];
export type UpdateRecord = ["UpdateRecord", string, number, any];
export type RemoveRecord = ["RemoveRecord", string, number];
export type TableData = [string, number[], {[colId: string]: any[]}];

export type Action = AddRecord | UpdateRecord | RemoveRecord
  | AddTable | AddColumn | BulkAddRecord;

export interface ColumnDef {
  colId: string;
  tableId: string;
  type: string;
  formula: string;
}
