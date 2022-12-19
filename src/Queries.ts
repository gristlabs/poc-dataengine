import {from} from 'fromit';

export interface Pipe {
  pipe(pipe: Pipe): Pipe;
  iterate(context: any): Iterable<any>;
  list(context: any): Iterable<any>;
  toString(): string;
}


class BasePipe implements Pipe {
  protected next: BasePipe[] = [];
  constructor() {

  }
  pipe(pipe: Pipe): Pipe {
    this.next.push(pipe as BasePipe);

    return this;
  }

  iterate(context: any): Iterable<any> {
    const all = [this, ...this.next]
    const result = all.reduce((rows, pipe) => pipe.transform(rows, context), null as any);
    return result;
  }
 
  *transform(rows: Iterable<any>|null, context: any): Iterable<any> {
    if (rows) {
      yield* rows;
    }
  }
  list(context: any): Iterable<any> {
    return from(this.iterate(context)).map(row => {
      const key = Object.keys(row)[0];
      return row[key];
    });
  }
}

export class From extends BasePipe {
  constructor(public table: string | Pipe, public alias?: string) {
    super();
  }
  *transform(rows: Iterable<any>|null, context: any): Iterable<any> {
    const self = this;
    const name = this.alias ?? (typeof this.table === 'string' ? this.table : 'def');
    function* iterate(): Iterable<any> {
      if (typeof self.table === 'string') {
        let start: any[] = context[self.table];
        if (!start) {
          start = context.db.table(self.table);
        }
        for (const row of start) {
          yield { [name] : row };
        }
      } else {
        yield* self.table.iterate(context);
      }
    }
    if (rows) {
      for (const row of rows) {
        for(const myRow of iterate()) {
          yield { ...row, ...myRow };
        }
      }
    } else {
      yield* iterate();
    }
  }

  sql(withFrom = true) {
    const name = this.alias ?? (typeof this.table === 'string' ? this.table : 'def');
    if (typeof this.table === 'string') {
      return `${withFrom ? 'FROM ' : ''}${this.table}${this.alias ? ` AS ${this.alias}` : ''}`;
    } else {
      return `${withFrom ? 'FROM ' : ''}(${(this.table as BasePipe).toString()}) AS ${name}`;
    }
  }

  iterate(context: any): Iterable<any> {
    const all = [this, ...this.next]
    const froms = all.filter(pipe => pipe instanceof From);
    const wheres  = all.filter(pipe => pipe instanceof Where);
    const selects = all.filter(pipe => pipe instanceof Select);
    const pipes = [...froms, ...wheres, ...selects];
    const result = pipes.reduce((rows, pipe) => pipe.transform(rows, context), null as any);
    return result;
  }

  toString(): string {
    const all = [this, ...this.next]
    const froms: From[] = all.filter(pipe => pipe instanceof From) as From[];
    const wheres  = all.filter(pipe => pipe instanceof Where);
    const selects = all.filter(pipe => pipe instanceof Select);
    const SELECT = selects.map(p => p.toString()).join(" ");
    const WHERE = wheres.map(p => p.toString()).join(" ");
    const FROM = froms.length ? [from(froms).first().sql(),...from(froms).skip(1).map(p => p.sql(false))].join(", ") : "";
    return [SELECT, FROM, WHERE].filter(s => s).join(" ");
  }

  static merge(...rest: From[]) {
    const result = rest.shift()!
    for (const from of rest) {
      result.pipe(from);
    }
    return result;
  }
}


function evalExpression(row: any, column: Expression, context: any): any {
  if (column instanceof Constant) {
    if (typeof column.value === 'string' && column.value.startsWith("{")) {
      return context[column.value.substr(1, column.value.length - 2)];
    }
    return column.value;
  }
  const exp = typeof column === 'string' ? column : column.name;
  let table = exp.includes(".") ? exp.split(".")[0] : 'def';
  const name = exp.includes(".") ? exp.split(".")[1] : exp;
  if (!(table in row)) {
    table = from(Object.keys(row)).first();
  }
  return row[table][name];
}


export class Select extends BasePipe {
  public columns: Expression[] = [];
  constructor(...rest: (Expression|null)[]) {
    super();
    this.columns = [...rest.filter(Boolean)] as any;
  }
  *transform(rows: Iterable<any>|null, context: any): Iterable<any> {
    if (!rows) {
      rows = [1];
    }
    for (const row of rows) {
      const result: any = {};
      for (const column of this.columns) {
        if (column instanceof Constant) {
          result[column.alias ?? 'def'] = evalExpression(row, column, context);
        } else {
          const exp = typeof column === 'string' ? column : column.name;
          const name = exp.includes(".") ? exp.split(".")[1] : exp;
          const alias = typeof column === 'string' ? name : (column.alias ?? name);
          result[alias] = evalExpression(row, column, context);
        }
      }
      yield { def: result };
    }
  }

  toString() {
    return `SELECT ${this.columns.map(column => {
      return column.toString();
    }).join(", ")}`;
  }
}

export type ColumnType = ColumnAlias | string;

export class ColumnAlias {
  constructor(public name: string, public alias?: string) {
  }

  toString() {
    return this.alias ? `${this.name} AS ${this.alias}` : this.name;
  }
}

interface Condition {
  match(row: any, context: any): boolean;
}

export class Where extends BasePipe {
  public conditions: Condition[] = [];
  constructor(...conditions: Condition[]) {
    super();
    this.conditions = [...conditions];
  }
  *transform(rows: Iterable<any>, context: any): Iterable<any> {
    for (const row of rows) {
      if (this.evaluate(row, context)) {
        yield row;
      }
    }
  }
  evaluate(row: any, context: any): boolean {
    return this.conditions.every(condition => condition.match(row, context));
  }
  toString() {
    return `WHERE ${this.conditions.map(condition => condition.toString()).join(" AND ")}`;
  }
  static merge(...wheres: Where[]): Where {
    const conditions = wheres.map(w => w.conditions).reduce((a, b) => [...a, ...b], []);
    return new Where(...conditions);
  }
}

export class Constant {
  constructor(public value: any, public alias?: string) {
  }

  toString() {
    let value = typeof this.value === 'string' ? `'${this.value}'` : this.value;
    if (typeof value === 'string' && this.value.startsWith("{")) {
      value = this.value;
    }
    return this.alias ? `${value} AS ${this.alias}` : value;
  }
}

type Expression = ColumnType | Constant;

export class Equals implements Condition {
  constructor(public left: Expression, public right: Expression) {
  }
  match(row: any, context: any): boolean {
    const left = this.evaluate(this.left, row, context);
    const right = this.evaluate(this.right, row, context);
    return left === right;
  }
  evaluate(column: Expression, row: any, context: any): any {
    if (column instanceof Constant) {
      return column.value;
    } else {
      return evalExpression(row, column, context);
    }
  }
  toString() {
    return `${this.left} = ${this.right}`;
  }
}

export class In implements Condition {
  constructor(public left: ColumnType, public right: Pipe) {
  }
  match(row: any, context: any): boolean {
    const left = evalExpression(row, this.left, context);
    const right = from(this.right.list(context)).map(row => row[Object.keys(row)[0]]);
    return from(right).includes(left);
  }
  toString() {
    return `${this.left} IN (${this.right})`;
  }
}

export class Union extends BasePipe {
  public pipes: BasePipe[] = [];
  constructor(...pipes: Pipe[]) {
    super();
    this.pipes = [...pipes] as any;
  }
  *transform(rows: Iterable<any>, context: any): Iterable<any> {
    for(const pipe of this.pipes) {
      yield* pipe.transform(rows, context);
    }
  }
  toString() {
    return this.pipes.map(pipe => pipe.toString()).join(" UNION ");
  }
}
