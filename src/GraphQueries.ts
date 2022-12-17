import {ColumnAlias, Constant, Equals, From, In, Pipe, Select, Where} from './Queries';
import {isCellExp, isFilterExp as isFilterExp, Expression, isConstant, RowExp, Column} from './types';

// Here is sample graph for a formula F = $A.B.C
// Here is how we store dependencies:
// (T, F, n) -> (T, A, n)
// (T, F, n) -> (T, B, *(T, A, n)) // *(T, A, n) is a cell expression, it means get value from A column in n row
// (T, F, n) -> (T, C, *(T, B, *(T, A, n)))

// Here is how we calculate listeners (a reversed graph):
// (T, A, n) -> (T, F, n)
// (T, B, n) -> (T, F, [T, A, n]) // [] means get all ids from T where A in n (where N can be array)
// (T, C, n) -> (T, F, [T, A, [T, B, n]])

export function depsQuery(column: Column, relation: Expression, value = true) {
  const [tableId, colId] = column;
  // return new Select([
  //   new From(tableId),
  //   new Where(new In('id', convert(relation))),
  //   new Columns([
  //     new Alias(`"${tableId}.${colId}"`, 'column'),
  //     'id',
  //     value ? new Alias(colId, 'value') : null
  //   ]),
  // ]);
  return new From(tableId)
    .pipe(new Where(new In('id', convert(relation))))
    .pipe(new Select(
      new Constant(`${tableId}.${colId}`, 'column'),
      'id',
      value ? new ColumnAlias(colId, 'value') : null
    ));
}

export function triggerQuery(column: Column, relation: Expression) {
  return depsQuery(column, revert(relation), false);
}

export function revert(exp: Expression, parents: RowExp[] = []): Expression {
  if (exp === 'n') {
    return 'n';
  } else if (isCellExp(exp) || isFilterExp(exp)) {
    const [table, col, row] = exp;
    if (isCellExp(row) || isFilterExp(row)) {
      return revert(row, [exp, ...parents]);
    } else {
      function invert(exp: RowExp, parents: RowExp[]): RowExp {
        const row = parents.length ? invert(parents[0], parents.slice(1)) : 'n';
        if (isCellExp(exp)) {
          return [exp[0], exp[1], row, 'f'];
        } else if (isFilterExp(exp)) {
          return [exp[0], exp[1], row];
        } else throw new Error('Invalid expression');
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
    // return new Select([
    //   new From(table),
    //   new Where(filter('id', row)),
    //   new Columns([new Alias(column, 'id')]),
    // ]);
    return new From(table)
      .pipe(new Where(filter('id', row)))
      .pipe(new Select(new ColumnAlias(column, 'id')));
  } else if (isFilterExp(exp)) {
    const [table, column, row] = exp;
    // return new Select([
    //   new From(table),
    //   new Where(filter(column, row)),
    //   new Columns(['id']),
    // ]);
    return new From(table)
      .pipe(new Where(filter(column, row)))
      .pipe(new Select('id'));
  } else if (exp === 'n') {
    // return new Select([
    //   new Columns([new Alias('{rowId}', 'id')])
    // ]);
    return new Select(new Constant('{rowId}', 'id'));
  } else {
    // return new Select([
    //   new Columns([new Alias(new Constant(exp), 'id')])
    // ]);
    return new Select(new Constant(exp, 'id'));
  }

  function filter(column: string, exp: Expression) {
    if (exp === 'n') {
      // return new Equals(column, '{rowId}');
      return new Equals(column, new Constant('{rowId}'));
    } else if (isConstant(exp)) {
      return new Equals(column, new Constant(exp));
    } else {
      return new In(column, convert(exp));
    }
  }
}
