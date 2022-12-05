import assert from 'assert';
import {Cell, CellExp, $col, $row, $table, isCellExp, isFilterExp as isFilterExp, Expression, isConstant, CellFilter, RowExp, Column} from './types';

// Here is sample graph for a formula F = $A.B.C
// Here is how we store dependencies:
// (T, F, n) -> (T, A, n)
// (T, F, n) -> (T, B, *(T, A, n)) // *(T, A, n) is a cell expression, it means get value from A column in n row
// (T, F, n) -> (T, C, *(T, B, *(T, A, n)))

// Here is how we calculate listeners (a reversed graph):
// (T, A, n) -> (T, F, n)
// (T, B, n) -> (T, F, [T, A, n]) // [] means get all ids from T where A in n (where N can be array)
// (T, C, n) -> (T, F, [T, A, [T, B, n]])

export function depsQuery(column: Column, relation: Expression) {
  const [tableId, colId] = column;
  return new Select([
    new From(tableId),
    new Where(new In('id', convert(relation))),
    new Columns([new Alias(`"${tableId}.${colId}"`, 'column'), 'id', new Alias(colId, 'value')]),
  ]);
}

export function triggerQuery(column: Column, relation: Expression) {
  return depsQuery(column, revert(relation));
}

export function revert(exp: Expression, parents: RowExp[] = []): Expression {
  if (exp === 'n') {
    return 'n';
  } else if (typeof exp === 'number') {
    return exp;
  } else if (isCellExp(exp) || isFilterExp(exp)) {
    const [table, col, row] = exp;
    if (isCellExp(row) || isFilterExp(row)) {
      return revert(row, [exp, ...parents]);
    } else {

      function invert(exp: RowExp, parents: RowExp[]): RowExp {
        const row = parents.length ? invert(parents.shift()!, parents) : exp[2];
        if (isCellExp(exp)) {
          return [exp[0], exp[1], row];
        } else if (isFilterExp(exp)) {
          return [exp[0], exp[1], row, 'f'];
        } else throw new Error('Invalid expression');
      }
      if (parents.length !== 0) {
        parents[0] = [...parents[0]];
        parents[0][2] = row;
      }
      return invert(exp, parents);
    }
  } else {
    throw new Error('Invalid expression');
  }
}


export function convert(exp: Expression): Pipe {
  if (isCellExp(exp)) {
    const [table, column, row] = exp;
    return new Select([
      new From(table),
      new Where(filter('id', row)),
      new Columns([new Alias(column, 'id')]),
    ]);
  } else if (isFilterExp(exp)) {
    const [table, column, row] = exp;
    return new Select([
      new From(table),
      new Where(filter(column, row)),
      new Columns(['id']),
    ]);
  } else if (exp === 'n') {
    return new Select([
      new Columns([new Alias('{rowId}', 'id')])
    ]);
  } else {
    return new Select([
      new Columns([new Alias(new Constant(exp), 'id')])
    ]);
  }

  function filter(column: string, exp: Expression) {
    if (exp === 'n') {
      return new Equals(column, '{rowId}');
    } else if (isConstant(exp)) {
      return new Equals(column, new Constant(exp));
    } else {
      return new In(column, convert(exp));
    }
  }
}

export interface Pipe {
  pipe(input: Iterable<any>, context: any): Iterable<any>;
}

export class Select implements Pipe {
  constructor(public pipes: Pipe[]) {
  }

  pipe(input: Iterable<any>, context: any): Iterable<any> {
    if (this.pipes.length === 1) {
      // If input is empty, produce something.
      function *gen(){
        let has = false;
        for(const row of input){
          has = true;
          yield row;
        }
        if (!has) {
          yield {};
        }
      }
      return this.pipes[0].pipe(gen(), context);
    }
    return this.pipes.reduce((acc, pipe) => pipe.pipe(acc, context), input);
  }

  public toString(): string {
    // Find Row or Columns
    const row = this.pipes.find(p => (p instanceof Columns));
    const rest = this.pipes.filter(p => !(p instanceof Columns));
    return `${row} ${rest.join(' ')}`.trim();
  }
}

export class Dummy implements Pipe {
  constructor(public value: Iterable<any>) {
  }
  pipe(input: Iterable<any>, context: any): Iterable<any> {
    return this.value;
  }
}

export class From implements Pipe {
  constructor(public table: Pipe|string, public alias?: string) {
  }

  *pipe(input: Iterable<any>, context: any): Iterable<any> {
    if (typeof this.table === 'string') {
      yield* context.db.table(this.table);
      return;
    }
    yield* this.table.pipe(input, context);
  }

  toString(): string {
    if (this.table instanceof Select) {
      return `FROM (${this.table})` + (this.alias ? ` AS ${this.alias}` : '');
    }
    return `FROM ` + this.table.toString() + (this.alias ? ` AS ${this.alias}` : '');
  }
}

export class Join implements Pipe {
  constructor(public table: Pipe|string, public alias?: string) {
  }

  *pipe(input: Iterable<any>, context: any): Iterable<any> {
    if (typeof this.table === 'string') {
      return;
    }
    yield* this.table.pipe(input, context);
  }

  toString(): string {
    if (this.table instanceof Select) {
      return `JOIN (${this.table})` + (this.alias ? ` AS ${this.alias}` : '');
    }
    return `JOIN ` + this.table.toString() + (this.alias ? ` AS ${this.alias}` : '');
  }
}

export class Alias {
  constructor(public value: any, public column: string) {
  }

  toString(): string {
    let value = this.value;
    if (typeof value === 'string') {
      if (value.startsWith('"')) {
        value = `'${value.substring(1, value.length - 1)}'`;
      }
    }
    return `${value} AS ${this.column}`;
  }
}



function evalValue(row: any, context: any, exp: any) {
  if (exp instanceof Constant) {
    return exp.value;
  }

  exp = resolveParams(exp, context);
  if (typeof exp !== 'string') {
    return exp;
  }
  if (exp.startsWith('"')) {
    const param = exp.slice(1, -1);
    return param;
  }
  return row[exp];

  function resolveParams(exp: any, context: any) {
    if (typeof exp === 'string') {
      if (exp.startsWith('{') && exp.endsWith('}')) {
        const param = exp.slice(1, -1);
        return context[param];
      }
    }
    return exp;
  }
}

export class Columns implements Pipe {
  constructor(public columns: (string | Alias)[]) {

  }

  *pipe(input: Iterable<any>, context: any): Iterable<any> {
    for (const row of input) {
      const result: any = {};
      for (const column of this.columns) {
        if (column instanceof Alias) {
          result[column.column] = evalValue(row, context, column.value);
        } else if (column) {
          result[column] = row[column];
        } else {
          result[column] = row[column];
        }
      }
      yield result;
    }
  }

  toString(): string {
    return `SELECT ${this.columns.join(", ")}`;
  }
}

export class Where implements Pipe {
  constructor(public condition: Pipe) {
    
  }

  *pipe(input: Iterable<any>, context: any): Iterable<any> {
    yield* this.condition.pipe(input, context);
  }

  toString(): string {
    return `WHERE ${this.condition}`;
  }
}

export class In implements Pipe {
  constructor(public column: string, public right: Pipe) {

  }

  *pipe(input: Iterable<any>, context: any): Iterable<any> {
    const values = new Set();
    for (const row of this.right.pipe([], context)) {
      const column = Object.keys(row)[0];
      values.add(row[column]);
    }
    for (const row of input) {
      if (values.has(row[this.column])) {
        yield row;
      }
    }
  }

  toString(): string {
    return `${this.column} IN (${this.right})`;
  }
}

export class Constant {
  constructor(public value: any) {
  }

  toString(): string {
    if (typeof this.value === 'string') {
      return `'${this.value}'`;
    }
    return this.value.toString();
  }
}

export class Equals implements Pipe {
  constructor(public left: string, public right: any) {

  }

  *pipe(input: Iterable<any>, context: any): Iterable<any> {
    for (const row of input) {
      if (evalValue(row, context, this.left) === evalValue(row, context, this.right)) {
        yield row;
      }
    }
  }

  toString(): string {
    return `${this.left} = ${this.right}`;
  }
}

export class Union implements Pipe {
  constructor(public pipes: Pipe[]) {

  }
  *pipe(input: Iterable<any>, context: any): Iterable<any> {
    for (const pipe of this.pipes) {
      yield* pipe.pipe(input, context);
    }
  }

  toString(): string {
    return `${this.pipes.join(' UNION ')}`;
  }
}
