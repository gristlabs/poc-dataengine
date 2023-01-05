import {Edge} from './Graph';
import {ColumnAlias, Constant, Equals, From, In, Pipe, Select, Union, UnionAll, Where} from './Queries';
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
    return new From(table)
      .pipe(new Where(filter('id', row)))
      .pipe(new Select(new ColumnAlias(column, 'id')));
  } else if (isFilterExp(exp)) {
    const [table, column, row] = exp;
    return new From(table)
      .pipe(new Where(filter(column, row)))
      .pipe(new Select('id'));
  } else if (exp === 'n') {
    return new Select(new Constant('{rowId}', 'id'));
  } else {
    return new Select(new Constant(exp, 'id'));
  }

  function filter(column: string, exp: Expression) {
    if (exp === 'n') {
      return new Equals(column, new Constant('{rowId}'));
    } else if (isConstant(exp)) {
      return new Equals(column, new Constant(exp));
    } else {
      return new In(column, convert(exp));
    }
  }
}


export function triggerGraph(edges: Edge[]) {
  return new UnionAll(...edges.filter(e => e.relation !== '*').map(triggerEdge));
}

export function listenerGraph(edges: Edge[]) {
  return new UnionAll(...edges.filter(e => e.relation !== '*').map(listenerEdge));
}

export function depsGraph(edges: Edge[]) {
  return new UnionAll(...edges.filter(e => e.relation !== '*').map(depsEdge));
}

export function orderGraph(edges: Edge[]) {
  return new UnionAll(...edges.map(orderEdge));
}

function listenerEdge(edge: Edge) {
  const left = edge.listener;
  const right = edge.column;
  const rel = edge.relation;
  const leftTable = left[0];
  const leftColumn = left[1];
  const rightTable = right[0];
  const rightColumn = right[1];

  const froms: From[] = [];
  const wheres: Where[] = [];
  // First add left and right tables.
  let aliasCount = 0;
  froms.push(new From(leftTable, `T${aliasCount++}`));
  froms.push(new From(rightTable, `T${aliasCount++}`));
  froms.push(new From('changes'));

  const leftAlias = `T${aliasCount - 2}`;
  const rightAlias = `T${aliasCount - 1}`;

  // Now lets filter relations.
  let current: Expression = rel;
  let lastAlias = rightAlias;
  let lastColumn = 'id';

  while (true) {
    if (current === 'n') {
      wheres.push(new Where(
        new Equals(`${lastAlias}.${lastColumn}`, `${leftAlias}.id`)
      ));
      break;
    } else if (isCellExp(current)) {
      // Add this table to froms with an alias.
      const alias = `T${aliasCount++}`;
      froms.push(new From(current[0], alias));
      // And filter last table by the column.
      wheres.push(new Where(
        new Equals(`${lastAlias}.${lastColumn}`, `${alias}.${current[1]}`)
      ));
      current = current[2];
      lastAlias = alias;
      lastColumn = 'id';
    } else if (isFilterExp(current)) {
      // Add this table to froms with an alias.
      const alias = `T${aliasCount++}`;
      froms.push(new From(current[0], alias));
      // And filter last table by the column.
      wheres.push(new Where(
        new Equals(`${lastAlias}.${lastColumn}`, `${alias}.id`)
      ));
      lastAlias = alias;
      lastColumn = current[1];
      current = current[2];
    } else {
      throw new Error("Unknown expression");
    }
  }

  // Now lets create a query.
  // First we need to merge wheres.
  const where = Where.merge(...wheres, new Where(
    // Filter everything by the changed rows.
    new Equals('changes.tableId', new Constant(rightTable)),
    new Equals('changes.colId', new Constant(rightColumn)),
    new Equals('changes.rowId', `${rightAlias}.id`),
  ));
  // Now we need to merge froms.
  const from = From.merge(...froms);
  // Now lets generate Select.
  const select = new Select(
    new Constant(leftTable, 'tableId'),
    new Constant(leftColumn, 'colId'),
    new ColumnAlias(`${leftAlias}.id`, 'rowId'),
  );

  // and create a query.
  const query = from.pipe(where).pipe(select);
  return query;
}

function triggerEdge(edge: Edge) {
  const left = edge.listener;
  const right = edge.column;
  const rel = edge.relation;
  const leftTable = left[0];
  const leftColumn = left[1];
  const rightTable = right[0];
  const rightColumn = right[1];

  const froms: From[] = [];
  const wheres: Where[] = [];
  // First add left and right tables.
  let aliasCount = 0;
  froms.push(new From(leftTable, `T${aliasCount++}`));
  froms.push(new From(rightTable, `T${aliasCount++}`));

  const leftAlias = `T${aliasCount - 2}`;
  const rightAlias = `T${aliasCount - 1}`;

  // Now lets filter relations.
  let current: Expression = rel;
  let lastAlias = rightAlias;
  let lastColumn = 'id';

  while (true) {
    if (current === 'n') {
      wheres.push(new Where(
        new Equals(`${lastAlias}.${lastColumn}`, `${leftAlias}.id`)
      ));
      break;
    } else if (isCellExp(current)) {
      // Add this table to froms with an alias.
      const alias = `T${aliasCount++}`;
      froms.push(new From(current[0], alias));
      // And filter last table by the column.
      wheres.push(new Where(
        new Equals(`${lastAlias}.${lastColumn}`, `${alias}.${current[1]}`)
      ));
      current = current[2];
      lastAlias = alias;
      lastColumn = 'id';
    } else if (isFilterExp(current)) {
      // Add this table to froms with an alias.
      const alias = `T${aliasCount++}`;
      froms.push(new From(current[0], alias));
      // And filter last table by the column.
      wheres.push(new Where(
        new Equals(`${lastAlias}.${lastColumn}`, `${alias}.id`)
      ));
      lastAlias = alias;
      lastColumn = current[1];
      current = current[2];
    } else {
      throw new Error("Unknown expression");
    }
  }

  // Now lets create a query.
  // First we need to merge wheres.
  const where = Where.merge(...wheres);
  // Now we need to merge froms.
  const from = From.merge(...froms);
  // Now lets generate Select.
  const select = new Select(
    new Constant(leftTable, 'lTable'),
    new Constant(leftColumn, 'lColumn'),
    new ColumnAlias(`${leftAlias}.id`, 'lRow'),
    new Constant(rightTable, 'rTable'),
    new Constant(rightColumn, 'rColumn'),
    new ColumnAlias(`${rightAlias}.id`, 'rRow'),
    new ColumnAlias(`${rightAlias}.${rightColumn}`, 'value'),
    new Constant(JSON.stringify(rel), 'relation'),
  );

  // and create a query.
  const query = from.pipe(where).pipe(select);
  return query;
}

function orderEdge(edge: Edge) {
  const left = edge.listener;
  const right = edge.column;
  const rel = edge.relation;
  const leftTable = left[0];
  const leftColumn = left[1];
  const rightTable = right[0];
  const rightColumn = right[1];

  // Order only relation. Just return a cartesian product of things that
  // depends on each other in the recalc table.
  if (edge.relation === '*') {
    const from = From.merge(new From('recalc', 'leftRecalc'), new From('recalc', 'rightRecalc'));
    const select = new Select(
      new Constant(leftTable, 'lTable'),
      new Constant(leftColumn, 'lColumn'),
      new ColumnAlias(`leftRecalc.rowId`, 'lRow'),
      new Constant(rightTable, 'rTable'),
      new Constant(rightColumn, 'rColumn'),
      new ColumnAlias(`rightRecalc.rowId`, 'rRow'),
    );
    const where = Where.merge(new Where(
      new Equals(new Constant(`${leftColumn}`), `leftRecalc.colId`),
      new Equals(new Constant(`${leftTable}`), `leftRecalc.tableId`),
      // And right.
      new Equals(new Constant(`${rightColumn}`), `rightRecalc.colId`),
      new Equals(new Constant(`${rightTable}`), `rightRecalc.tableId`),
    ));
    const query = from.pipe(where).pipe(select);
    return query;
  }

  const froms: From[] = [];
  const wheres: Where[] = [];
  // First add left and right tables.
  let aliasCount = 0;
  froms.push(new From(leftTable, `T${aliasCount++}`));
  froms.push(new From(rightTable, `T${aliasCount++}`));

  const leftAlias = `T${aliasCount - 2}`;
  const rightAlias = `T${aliasCount - 1}`;

  // Now lets filter relations.
  let current: Expression = rel;
  let lastAlias = rightAlias;
  let lastColumn = 'id';

  while (true) {
    if (current === 'n') {
      wheres.push(new Where(
        new Equals(`${lastAlias}.${lastColumn}`, `${leftAlias}.id`)
      ));
      break;
    } else if (isCellExp(current)) {
      // Add this table to froms with an alias.
      const alias = `T${aliasCount++}`;
      froms.push(new From(current[0], alias));
      // And filter last table by the column.
      wheres.push(new Where(
        new Equals(`${lastAlias}.${lastColumn}`, `${alias}.${current[1]}`)
      ));
      current = current[2];
      lastAlias = alias;
      lastColumn = 'id';
    } else if (isFilterExp(current)) {
      // Add this table to froms with an alias.
      const alias = `T${aliasCount++}`;
      froms.push(new From(current[0], alias));
      // And filter last table by the column.
      wheres.push(new Where(
        new Equals(`${lastAlias}.${lastColumn}`, `${alias}.id`)
      ));
      lastAlias = alias;
      lastColumn = current[1];
      current = current[2];
    } else {
      throw new Error("Unknown expression");
    }
  }

  // Now lets create a query.
  // First we need to merge froms.
  const from = From.merge(...froms, new From('recalc', 'leftRecalc'), new From('recalc', 'rightRecalc'));
  // Then we need to merge wheres.
  const where = Where.merge(...wheres, new Where(
    new Equals(new Constant(`${leftColumn}`), `leftRecalc.colId`),
    new Equals(new Constant(`${leftTable}`), `leftRecalc.tableId`),
    new Equals(`${leftAlias}.id`, `leftRecalc.rowId`),
    // And right.
    new Equals(new Constant(`${rightColumn}`), `rightRecalc.colId`),
    new Equals(new Constant(`${rightTable}`), `rightRecalc.tableId`),
    new Equals(`${rightAlias}.id`, `rightRecalc.rowId`),
  ));
  // Now lets generate Select.
  const select = new Select(
    new Constant(leftTable, 'lTable'),
    new Constant(leftColumn, 'lColumn'),
    new ColumnAlias(`${leftAlias}.id`, 'lRow'),
    new Constant(rightTable, 'rTable'),
    new Constant(rightColumn, 'rColumn'),
    new ColumnAlias(`${rightAlias}.id`, 'rRow'),
  );
  // And create a query.
  const query = from.pipe(where).pipe(select);
  return query;
}

function depsEdge(edge: Edge) {
  const left = edge.listener;
  const right = edge.column;
  const rel = edge.relation;
  const leftTable = left[0];
  const leftColumn = left[1];
  const rightTable = right[0];
  const rightColumn = right[1];

  const froms: From[] = [];
  const wheres: Where[] = [];
  // First add left and right tables.
  let aliasCount = 0;
  froms.push(new From(leftTable, `T${aliasCount++}`));
  froms.push(new From(rightTable, `T${aliasCount++}`));
  froms.push(new From('recalc'));

  const leftAlias = `T${aliasCount - 2}`;
  const rightAlias = `T${aliasCount - 1}`;

  // Now lets filter relations.
  let current: Expression = rel;
  let lastAlias = rightAlias;
  let lastColumn = 'id';

  while (true) {
    if (current === 'n') {
      wheres.push(new Where(
        new Equals(`${lastAlias}.${lastColumn}`, `${leftAlias}.id`)
      ));
      break;
    } else if (isCellExp(current)) {
      // Add this table to froms with an alias.
      const alias = `T${aliasCount++}`;
      froms.push(new From(current[0], alias));
      // And filter last table by the column.
      wheres.push(new Where(
        new Equals(`${lastAlias}.${lastColumn}`, `${alias}.${current[1]}`)
      ));
      current = current[2];
      lastAlias = alias;
      lastColumn = 'id';
    } else if (isFilterExp(current)) {
      // Add this table to froms with an alias.
      const alias = `T${aliasCount++}`;
      froms.push(new From(current[0], alias));
      // And filter last table by the column.
      wheres.push(new Where(
        new Equals(`${lastAlias}.${lastColumn}`, `${alias}.id`)
      ));
      lastAlias = alias;
      lastColumn = current[1];
      current = current[2];
    } else {
      throw new Error("Unknown expression");
    }
  }

  // Now lets create a query.
  // First we need to merge wheres.
  const where = Where.merge(...wheres, new Where(
    // Filter everything by the recalc rows.
    new Equals('recalc.tableId', new Constant(leftTable)),
    new Equals('recalc.colId', new Constant(leftColumn)),
    new Equals('recalc.rowId', `${leftAlias}.id`),
    new Equals('recalc.state', new Constant('inprogress')),
  ));
  // Now we need to merge froms.
  const from = From.merge(...froms);
  // Now lets generate Select.
  const select = new Select(
    new Constant(rightTable, 'tableId'),
    new Constant(rightColumn, 'colId'),
    new ColumnAlias(`${rightAlias}.id`, 'rowId'),
    new ColumnAlias(`${rightAlias}.${rightColumn}`, 'value'),
  );

  // and create a query.
  const query = from.pipe(where).pipe(select);
  return query;
}

export function listenersOfAdded(edges: Edge[]) {
  return new UnionAll(...edges.map(listenersOfAddedEdge));
}

function listenersOfAddedEdge(edge: Edge) {
  const left = edge.listener;
  const right = edge.column;
  const rel = edge.relation;
  const leftTable = left[0];
  const leftColumn = left[1];
  const rightTable = right[0];
  const rightColumn = right[1];

  // Order only relation. Just return a cartesian product of things that
  // depends on each other in the recalc table.
  if (edge.relation === '*') {
    const from = From.merge(new From('recalc', 'leftRecalc'), new From('recalc', 'rightRecalc'));
    const select = new Select(
      new Constant(leftTable, 'tableId'),
      new Constant(leftColumn, 'colId'),
      new ColumnAlias(`leftRecalc.rowId`, 'rowId'),
    );
    const where = Where.merge(new Where(
      new Equals(new Constant(`${leftColumn}`), `leftRecalc.colId`),
      new Equals(new Constant(`${leftTable}`), `leftRecalc.tableId`),
      // And right.
      new Equals(new Constant(`${rightColumn}`), `rightRecalc.colId`),
      new Equals(new Constant(`${rightTable}`), `rightRecalc.tableId`),
      new Equals(`rightRecalc.state`, new Constant('added')),
      new Equals(`leftRecalc.state`, new Constant('invalidated')),
    ));
    const query = from.pipe(where).pipe(select);
    return query;
  }

  const froms: From[] = [];
  const wheres: Where[] = [];
  // First add left and right tables.
  let aliasCount = 0;
  froms.push(new From(leftTable, `T${aliasCount++}`));
  froms.push(new From(rightTable, `T${aliasCount++}`));

  const leftAlias = `T${aliasCount - 2}`;
  const rightAlias = `T${aliasCount - 1}`;

  // Now lets filter relations.
  let current: Expression = rel;
  let lastAlias = rightAlias;
  let lastColumn = 'id';

  while (true) {
    if (current === 'n') {
      wheres.push(new Where(
        new Equals(`${lastAlias}.${lastColumn}`, `${leftAlias}.id`)
      ));
      break;
    } else if (isCellExp(current)) {
      // Add this table to froms with an alias.
      const alias = `T${aliasCount++}`;
      froms.push(new From(current[0], alias));
      // And filter last table by the column.
      wheres.push(new Where(
        new Equals(`${lastAlias}.${lastColumn}`, `${alias}.${current[1]}`)
      ));
      current = current[2];
      lastAlias = alias;
      lastColumn = 'id';
    } else if (isFilterExp(current)) {
      // Add this table to froms with an alias.
      const alias = `T${aliasCount++}`;
      froms.push(new From(current[0], alias));
      // And filter last table by the column.
      wheres.push(new Where(
        new Equals(`${lastAlias}.${lastColumn}`, `${alias}.id`)
      ));
      lastAlias = alias;
      lastColumn = current[1];
      current = current[2];
    } else {
      throw new Error("Unknown expression");
    }
  }

  // Now lets create a query.
  // First we need to merge froms.
  const from = From.merge(...froms, new From('recalc', 'leftRecalc'), new From('recalc', 'rightRecalc'));
  // Then we need to merge wheres.
  const where = Where.merge(...wheres, new Where(
    new Equals(new Constant(`${leftColumn}`), `leftRecalc.colId`),
    new Equals(new Constant(`${leftTable}`), `leftRecalc.tableId`),
    new Equals(`${leftAlias}.id`, `leftRecalc.rowId`),
    // And right.
    new Equals(new Constant(`${rightColumn}`), `rightRecalc.colId`),
    new Equals(new Constant(`${rightTable}`), `rightRecalc.tableId`),
    new Equals(`${rightAlias}.id`, `rightRecalc.rowId`),
    new Equals(`leftRecalc.state`, new Constant('invalidated')),
    new Equals(`rightRecalc.state`, new Constant('added')),
  ));
  // Now lets generate Select.
  const select = new Select(
    new Constant(leftTable, 'tableId'),
    new Constant(leftColumn, 'colId'),
    new ColumnAlias(`${leftAlias}.id`, 'rowId'),
  );
  // And create a query.
  const query = from.pipe(where).pipe(select);
  return query;
}
