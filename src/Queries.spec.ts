import {from} from 'fromit';
import {Columns, Alias, Equals, Select, Where, From, In, Pipe, convert, revert, Union, Dummy} from './Queries';
import {SqlDatabase} from './SqlDatabase';
import {CellExp, CellFilter, Column} from './types';
import {trims} from './utils';

test("can query arrays using pipes", () => {
  let query = new Select([
    new Columns([new Alias(1, 'id')]),
  ]);
  expect(from(query.pipe([], {})).toArray()).toEqual([{id: 1}]);

  query = new Select([
    new Columns(['id']),
  ]);
  expect(from(query.pipe([{id: 1}], {})).toArray()).toEqual([{id: 1}]);

  query = new Select([
    new Where(new Equals('id', 1)),
    new Columns(['id']),
  ]);
  expect(from(query.pipe([{id: 1}], {})).toArray()).toEqual([{id: 1}]);

  query = new Union([new Select([
    new Where(new Equals('id', 1)),
    new Columns(['id']),
  ])]);
  expect(from(query.pipe([{id: 1}], {})).toArray()).toEqual([{id: 1}]);

  let select = new Select([
    new Where(new Equals('id', 1)),
    new Columns([new Alias('{rowId}', 'id')]),
  ]);
  query = new Union([select, select]);
  expect(from(query.pipe([{id: 1}], { rowId: 10})).toArray()).toEqual([{id: 10}, {id: 10}]);

  select = new Select([
    new From(new Dummy([{id: 1}])),
    new Where(new In('id', new Select([
      new Columns([new Alias(1, 'id')]),
    ]))),
    new Columns([new Alias('{rowId}', 'id')]),
  ]);
  expect(from(select.pipe([], { rowId: 10})).toArray()).toEqual([{id: 10}]);
});

test("can create sql statements from pipes", () => {
  let query = new Select([
    new Columns([new Alias(1, 'id')]),
  ]);
  expect(query.toString()).toEqual('SELECT 1 AS id');

  query = new Select([
    new Columns(['id']),
  ]);
  expect(query.toString()).toEqual('SELECT id');

  query = new Select([
    new Where(new Equals('id', 1)),
    new Columns(['id']),
  ]);
  expect(query.toString()).toEqual('SELECT id WHERE id = 1');

  query = new Select([
    new From(new Select([
      new From('Table1'),
      new Where(new In('A', new Select([
        new Columns([new Alias('{rowId}', 'id')])
      ]))),
      new Columns(['id']),
    ])),
    new Columns([new Alias("'Table1.F'", 'column'), 'id']),
  ]);
  expect(query.toString()).toEqual(
    `SELECT 'Table1.F' AS column, id FROM (SELECT id FROM Table1 WHERE A IN (SELECT {rowId} AS id))`
  );

  query = new Select([
    new From(new Select([
      new From('Table1'),
      new Where(new In('A', new Select([
        new From('Table2'),
        new Where(new In('B', new Select([
          new Columns([new Alias('{rowId}', 'id')])
        ]))),
        new Columns(["id"]),
      ]))),
      new Columns([`id`]),
    ])),
    new Columns([new Alias('"Table1.F"', 'column'), 'id']),
  ]);
  expect(query.toString()).toEqual(
    `SELECT 'Table1.F' AS column, id FROM (SELECT id FROM Table1 WHERE A IN (SELECT id FROM Table2 WHERE B IN (SELECT {rowId} AS id)))`
  );

  const aQuery = new Select([
    new From('Table1'),
    new Where(new Equals('id', '{rowId}')),
    new Columns([new Alias(`'Table1.A'`, 'column'), `id`, new Alias('A', 'value')]),
  ]);

  query = new Select([
    new From('Table2'),
    new Where(new In('id', new Select([
      new From(aQuery),
      new Columns(["id"]),
    ]))),
    new Columns([new Alias(`'Table2.B'`, 'column'), `id`, new Alias('B', 'value')]),
  ]);

  expect(query.toString()).toEqual(
    `SELECT 'Table2.B' AS column, id, B AS value FROM Table2 WHERE id IN (SELECT id FROM (SELECT 'Table1.A' AS column, id, A AS value FROM Table1 WHERE id = {rowId}))`
  );
});

function queryTest(a: any, text: string) {
  expect(trims(a.toString())).toEqual(trims(text));
}

test("design", () => {
  const db = new SqlDatabase();
  db.addTable("T1");
  db.addColumn("T1", "F");
  db.addColumn("T1", "A");
  db.addTable("T2");
  db.addColumn("T2", "B");
  db.apply(['AddRecord', 'T1', 1, {F: 1, A: 2}]);
  db.apply(['AddRecord', 'T2', 1, {B: 2}]);
  db.apply(['AddRecord', 'T2', 2, {B: 3}]);

  const listener = Column('T1', 'F');
  const data = Column('T2', 'B');
  const relation = CellExp('T1', 'A', 'n');

  let query = convert('n');
  let result = db.query(query, {rowId: 1});
  expect(result).toEqual([{id: 1}]);
  queryTest(query, `
    SELECT {rowId} AS id
  `);

  query = convert(relation);
  result = db.query(query, {rowId: 1});
  expect(result).toEqual([{id: 2}]);
  queryTest(query, trims`
    SELECT A AS id FROM T1 WHERE id = {rowId}
  `);

  query = convert(['T2', 'B', relation]);
  result = db.query(query, {rowId: 1});
  expect(result).toEqual([{id: 3}]);
  queryTest(query, trims`
    SELECT B AS id FROM T2 WHERE id IN (SELECT A AS id FROM T1 WHERE id = {rowId})
  `);

  expect(relation).toEqual(revert(revert(relation)));

  const query2: CellExp = ['T2', 'B', ['T1', 'A', 'n']];
  expect(query2).toEqual(revert(revert(query2)));

  expect(revert(['T2', 'B', ['T1', 'A', 'n']])).toEqual(['T1', 'A', ['T2', 'B', 'n', 'f'], 'f']);

  query = convert(['T2', 'B', relation]);
  result = db.query(query, {rowId: 1});
  expect(result).toEqual([{id: 3}]);
  queryTest(query, trims`
    SELECT B AS id FROM T2 WHERE id IN (SELECT A AS id FROM T1 WHERE id = {rowId})
  `);

  const reverted = revert(CellFilter('T', 'A', CellExp('T', 'F', 'n')));
  expect(reverted).toEqual(CellFilter('T', 'F', CellExp('T', 'A', 'n')));

  db.close();
});
