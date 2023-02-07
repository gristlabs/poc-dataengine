import {Edge} from './Graph';
import {triggerGraph} from './GraphQueries';
import {ColumnAlias, Constant, Equals, From, Select, Union, Where} from './Queries';
import {DbGraph, SqlDatabase} from './SqlDatabase';
import {CellExp, CellFilter, Expression, isCellExp, isFilterExp} from './types';
import {trims} from './utils';

// Here is sample graph for a formula F = $A.B.C
// Here is how we store dependencies:
// (T, F, n) -> (T, A, n)
// (T, F, n) -> (T, B, *(T, A, n)) // *(T, A, n) is a cell expression, it means get value from A column in n row
// (T, F, n) -> (T, C, *(T, B, *(T, A, n)))

// Here is how we calculate listeners (a reversed graph):
// (T, A, n) -> (T, F, n)
// (T, B, n) -> (T, F, [T, A, n]) // [] means get all ids from T where A in n (where N can be array)
// (T, C, n) -> (T, F, [T, A, [T, B, n]])

test("simple expression works", () => {
  // Lets create some graph.
  const db = new SqlDatabase();
  const graph = new DbGraph(db);

  // Add 2 columns and formula that is sum of them.
  graph.addTriggerDep(['T', 'S'], ['T', 'A'], 'n');
  graph.addTriggerDep(['T', 'S'], ['T', 'B'], CellExp('T', 'A', 'n'));

  // Lets test the query.
  const query = triggerGraph(graph.edges());

  expect(query.toString()).toBe(trims`
  
  
  SELECT 'T' AS lTable, 'S' AS lColumn, T0.id AS lRow, 'T' AS rTable, 'A' AS rColumn, T1.id AS rRow, T1.A AS value, '"n"' AS relation FROM T AS T0, T AS T1 WHERE T1.id = T0.id UNION ALL SELECT 'T' AS lTable, 'S' AS lColumn, T0.id AS lRow, 'T' AS rTable, 'B' AS rColumn, T1.id AS rRow, T1.B AS value, '["T","A","n"]' AS relation
   FROM T AS T0, T AS T1, T AS T2 WHERE T1.id = T2.A AND T2.id = T0.id

  `);

  // Lets create this query as a view.
  graph.updateGraph();

  // Lets add some data, and see if it works.
  db.addTable("T");
  db.addColumn("T", "A");
  db.addColumn("T", "B");
  db.addColumn("T", "S");

  // Lets add some record.
  db.apply(['AddRecord', 'T', null, {A: 1, B: 2}]);

  // Lets see if it works.
  const deps = db.query(`SELECT * FROM generic_graph`);
  expect(deps).toEqual([ { lColumn: 'S',
  lRow: 1,
  lTable: 'T',
  rColumn: 'A',
  rRow: 1,
  rTable: 'T',
  relation: '"n"',
  value: 1 },
{ lColumn: 'S',
  lRow: 1,
  lTable: 'T',
  rColumn: 'B',
  rRow: 1,
  rTable: 'T',
  relation: '["T","A","n"]',
  value: 2 } ]);

  db.close();
});

test("simple filter expression works", () => {
  // Lets create some graph.
  const db = new SqlDatabase();
  const graph = new DbGraph(db);

  // Add 2 columns and formula that is sum of them.
  graph.addTriggerDep(['T', 'S'], ['T', 'A'], 'n');
  graph.addTriggerDep(['T', 'S'], ['T', 'B'], CellFilter('T', 'A', 'n'));

  // Lets test the query.
  const query = triggerGraph(graph.edges());

  expect(query.toString()).toBe(trims`

  SELECT 'T' AS lTable, 'S' AS lColumn, T0.id AS lRow, 'T' AS rTable, 'A' AS rColumn, T1.id AS rRow, T1.A AS value, '"n"' AS relation FROM T AS T0, T AS T1 WHERE T1.id = T0.id UNION ALL SELECT 'T' AS lTable, 'S' AS lColumn, T0.id AS lRow, 'T' AS rTable, 'B' AS rColumn, T1.id AS rRow, T1.B AS value, '["T","A","n","f"]' AS relation FROM T AS T0, T AS T1, T AS T2 WHERE T1.id = T2.id AND T2.A = T0.id


  `);

  db.close();
});


test("more complex queries", () => {
  // Lets create some graph.
  const db = new SqlDatabase();
  const graph = new DbGraph(db);

  // Add 2 columns and formula that is sum of them.
  graph.addTriggerDep(['T', 'S'], ['T', 'A'], 'n');
  graph.addTriggerDep(['T', 'S'], ['T', 'B'], CellExp('T', 'A', 'n'));
  graph.addTriggerDep(['T', 'S'], ['T', 'C'], CellExp('T', 'B', CellExp('T', 'A', 'n')));

  // Lets test the query.
  const query = triggerGraph(graph.edges());

  expect(query.toString()).toBe(trims`

  SELECT 'T' AS lTable, 'S' AS lColumn, T0.id AS lRow, 'T' AS rTable, 'A' AS rColumn, T1.id AS rRow, T1.A AS value, '"n"' AS relation FROM T AS T0, T AS T1 WHERE T1.id = T0.id UNION ALL SELECT 'T' AS lTable, 'S' AS lColumn, T0.id AS lRow, 'T' AS rTable, 'B' AS rColumn, T1.id AS rRow, T1.B AS value, '["T","A","n"]' AS relation FROM T AS T0, T AS T1, T AS T2 WHERE T1.id = T2.A AND T2.id = T0.id UNION ALL SELECT 'T' AS lTable, 'S' AS lColumn, T0.id AS lRow, 'T' AS rTable, 'C' AS rColumn, T1.id AS rRow, T1.C AS value, '["T","B",["T","A","n"]]' AS relation FROM T AS T0, T AS T1, T AS T2, T AS T3 WHERE T1.id = T2.B AND T2.id = T3.A AND T3.id = T0.id

  `);

  db.close();
});