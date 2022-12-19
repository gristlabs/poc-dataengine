import {FastEngine} from './FastEngine';
import {SqlDatabase} from './SqlDatabase';

test("parts of engine works individually", () => {
  const db = new SqlDatabase();
  const engine = new FastEngine(db);
  engine.apply([
    ['AddTable', 'Orders'],
    ['AddColumn', 'Orders', 'Price'],
    ['AddColumn', 'Orders', 'Rate'],
    ['AddColumn', 'Orders', 'Total', 'Int', 'rec.Price * rec.Rate'],
  ]);
  const result = engine.apply(['AddRecord', 'Orders', null, {Price: 2, Rate: 3}]);
  expect(result).toEqual([
    ['AddRecord', 'Orders', 1, {Price: 2, Rate: 3}],
    ['UpdateRecord', 'Orders', 1, {Total: 6}]
  ]);
});

test("same formula as above but with assembled data engine", () => {
  // This time use SqlDatabase.
  const db = new SqlDatabase();
  const engine = new FastEngine(db);
  engine.apply(['AddTable', 'Table1']);
  engine.apply(['AddColumn', 'Table1', 'A', 'Int']);
  engine.apply(['AddColumn', 'Table1', 'B', 'Int']);
  engine.apply(['AddColumn', 'Table1', 'C', 'Int', 'rec.A + rec.B']);
  engine.apply(['AddColumn', 'Table1', 'D', 'Int', 'rec.B + rec.B + rec.C']);
  let result = engine.apply(['AddRecord', 'Table1', null, {A: 1, B: 2}]);
  expect(result).toEqual([
    ['AddRecord', 'Table1', 1, {A: 1, B: 2}],
    ['UpdateRecord', 'Table1', 1, {C: 3}],
    ['UpdateRecord', 'Table1', 1, {D: 7}]
  ]);
  result = engine.apply(["UpdateRecord", "Table1", 1, {A: 2}]);
  expect(result).toEqual([
    ['UpdateRecord', 'Table1', 1, {A: 2}],
    ['UpdateRecord', 'Table1', 1, {C: 4}],
    ['UpdateRecord', 'Table1', 1, {D: 8}]
  ]);
  db.close();
});
