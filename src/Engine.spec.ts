import {InMemoryDatabase} from './Database';
import {CellGraph, Engine, FormulaQueue} from './Engine';
import {FastEngine} from './FastEngine';
import {MemoryGraph} from './Graph';
import {DynamicRec, Formula, Needs, Scope} from './Scope';
import {DbGraph, SqlDatabase} from './SqlDatabase';
import {CellExp} from './types';

test("parts of engine works individually", () => {
  const db = new SqlDatabase();
  db.addTable("Table1");
  db.addColumn("Table1", "A", "Int");
  db.addColumn("Table1", "B", "Int");
  db.addColumn("Table1", "C", "Int", "rec.A + rec.B");
  db.addColumn("Table1", "D", "Int", "rec.B + rec.B + rec.C");
  db.apply(["AddRecord", "Table1", 1, {A: 1, B: 2}]);

  // Create a graph - a central point to organize everything.
  const graph = new CellGraph(new DbGraph(db), db);
  graph.updateGraph();

  // Create a queue where all invalidated formulas will wait.
  const queue = new FormulaQueue(graph);

  // Invalidate what we have currently (no-op for now)
  const invalidate = () => {
    for (const cell of db.changes()) {
      for (const listener of graph.cellListeners(cell)) {
        queue.invalidate(listener);
      }
    }
    db.clear();
  };
  invalidate();

  // We don't have any info, so next cell will be undefined.
  expect(queue.nextFormula()).toBeUndefined();

  // Inform that this cells still needs to be calculated.
  queue.invalidate(['Table1', 'C', 1]);
  queue.invalidate(['Table1', 'D', 1]);

  // Now we have some info, next cell will be C1.
  expect(queue.nextFormula()).toStrictEqual(['Table1', 'C', 1]);

  // Eval C formula so that we get some listeners.
  const formulaC = new Formula("rec.A + rec.B");
  let scope = new Scope();
  let rec = new DynamicRec(scope, "Table1", 1);
  let result: Needs = formulaC.eval(rec);
  expect(result).toStrictEqual(new Needs(CellExp('Table1', 'A', 'n')));

  // Add listeners to the graph.
  graph.addTriggerDep(['Table1', 'C'], ['Table1', 'A'], 'n');

  // Now we have some info, next cell will be C1.
  expect(queue.nextFormula()).toStrictEqual(['Table1', 'C', 1]);

  // Try to evaluate it once again, but this time we have some info, to fill up the scope.
  scope.populate(graph.resolve(['Table1', 'C', 1]));

  result = formulaC.eval(rec);
  // This time we need B.
  expect(result).toStrictEqual(new Needs(CellExp('Table1', 'B', 'n')));
  graph.addTriggerDep(['Table1', 'C'], ['Table1', 'B'], 'n');

  // Fill once more
  scope.populate(graph.resolve(['Table1', 'C', 1]));

  // And now eval, we have everything now, so we should receive a value.
  result = formulaC.eval(rec);
  expect(result).toStrictEqual(3);

  // Confirm that we recalculated formula in the queue.
  queue.done(['Table1', 'C', 1]);

  // Set new Value to column C.
  db.apply(["UpdateRecord", "Table1", 1, {C: 3}]);

  // Inform the queue, that we need an invalidation.
  invalidate();

  // And see if we have some more work to be done.
  expect(queue.nextFormula()).toStrictEqual(['Table1', 'D', 1]);

  // Try to calculate this formula in column D.
  const formulaD = new Formula("rec.B + rec.B + rec.C");
  scope = new Scope();
  rec = new DynamicRec(scope, "Table1", 1);
  result = formulaD.eval(rec);
  expect(result).toStrictEqual(new Needs(CellExp('Table1', 'B', 'n')));
  // We will skip ahead and add listeners to the graph.
  graph.addTriggerDep(['Table1', 'D'], ['Table1', 'B'], 'n');
  graph.addTriggerDep(['Table1', 'D'], ['Table1', 'C'], 'n');

  // Lets fill up the scope.
  scope.populate(graph.resolve(['Table1', 'D', 1]));

  // And see if we now have a value.
  expect(formulaD.eval(rec)).toStrictEqual(7);
  queue.done(['Table1', 'D', 1]);
  db.apply(["UpdateRecord", "Table1", 1, {D: 7}]);
  invalidate();
  expect(queue.nextFormula()).toBeUndefined();

  // Now we have everything in place, lets see if it works.
  // Lets update A.
  db.apply(["UpdateRecord", "Table1", 1, {A: 2}]);
  invalidate();

  // Lets see what we need to calculate. First is C as expected.
  expect(queue.nextFormula()).toStrictEqual(['Table1', 'C', 1]);

  // Lets prepare everything.
  scope = new Scope();
  scope.populate(graph.resolve(['Table1', 'C', 1]));

  rec = new DynamicRec(scope, "Table1", 1);
  expect(formulaC.eval(rec)).toStrictEqual(4);
  queue.done(['Table1', 'C', 1]);
  db.apply(["UpdateRecord", "Table1", 1, {C: 4}]);
  invalidate();

  // And now D.
  expect(queue.nextFormula()).toStrictEqual(['Table1', 'D', 1]);
  scope = new Scope();
  scope.populate(graph.resolve(['Table1', 'D', 1]));
  rec = new DynamicRec(scope, "Table1", 1);
  expect(formulaD.eval(rec)).toStrictEqual(8);
  queue.done(['Table1', 'D', 1]);
  db.apply(["UpdateRecord", "Table1", 1, {D: 8}]);
  invalidate();

  // And now we don't have anything to do.
  expect(queue.nextFormula()).toBeUndefined();

  db.close();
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


test("engine works for simple formulas", () => {
  const db = new SqlDatabase();
  const engine = new FastEngine(db);

  engine.apply(['AddTable', 'Table1']);
  engine.apply(['AddColumn', 'Table1', 'A', 'Int']);
  engine.apply(['AddColumn', 'Table1', 'B', 'Int']);
  engine.apply(['AddColumn', 'Table1', 'C', 'Int', 'rec.A + rec.B']);

  let result = engine.apply(['AddRecord', 'Table1', null, {A: 1, B: 2}]);
  expect(result).toEqual([
    ['AddRecord', 'Table1', 1, {A: 1, B: 2}],
    ['UpdateRecord', 'Table1', 1, {C: 3}]
  ]);
  result = engine.apply(['AddRecord', 'Table1', null, {A: 1, B: 2}]);
  expect(result).toEqual([
    ['AddRecord', 'Table1', 2, {A: 1, B: 2}],
    ['UpdateRecord', 'Table1', 2, {C: 3}]
  ]);
  result = engine.apply(['UpdateRecord', 'Table1', 1, {A: 3}]);
  expect(result).toEqual([
    ['UpdateRecord', 'Table1', 1, {A: 3}],
    ['UpdateRecord', 'Table1', 1, {C: 5}]
  ]);

  db.close();
});

test("engine works for reference formulas", () => {
  const db = new SqlDatabase();
  const engine = new FastEngine(db);

  engine.apply(['AddTable', 'Table1']);
  engine.apply(['AddColumn', 'Table1', 'A', 'Int']);

  engine.apply(['AddTable', 'Table2']);
  engine.apply(['AddColumn', 'Table2', 'A', 'Ref:Table1']);
  engine.apply(['AddColumn', 'Table2', 'B', 'Int', 'rec.A.A + 2']);

  let result = engine.apply(['AddRecord', 'Table1', null, {A: 1}]);
  expect(result).toEqual([
    ['AddRecord', 'Table1', 1, {A: 1}]
  ]);
  result = engine.apply(['AddRecord', 'Table2', null, {A: 1}]);
  expect(result).toEqual([
    ['AddRecord', 'Table2', 1, {A: 1}],
    ['UpdateRecord', 'Table2', 1, {B: 3}]
  ]);

  db.close();
});

test("engine works for lookups formulas", () => {
  const db = new SqlDatabase();
  const engine = new Engine(db);

  engine.apply(['AddTable', 'Users']);
  engine.apply(['AddColumn', 'Users', 'Name', 'Text']);
  engine.apply(['AddColumn', 'Users', 'Email', 'Text']);
  engine.apply(['AddTable', 'Logs']);
  engine.apply(['AddColumn', 'Logs', 'Email', 'Text']);
  engine.apply(['AddColumn', 'Logs', 'UserName', 'Text', 'rec.User?.Name']);
  // This is a default formula for lookups, it will be autogenerated.
  engine.apply(['AddColumn', 'Logs', 'User', 'Lookup:Users:Email', 'table.Users.lookup("Email", rec.User_filter)']);
  engine.apply(['AddColumn', 'Logs', 'User_filter', 'Text', 'rec.Email']); // helper column, should be created automatically.

  let result = engine.apply(['AddRecord', 'Users', null, {Name: 'jarek', Email: 'jarek@getgrist.com'}]);
  result = engine.apply(['AddRecord', 'Logs', null, {Email: 'jarek@getgrist.com'}]);
  expect(result).toEqual([
    ['AddRecord', 'Logs', 1, {Email: 'jarek@getgrist.com'}],
    ['UpdateRecord', 'Logs', 1, {User_filter: 'jarek@getgrist.com'}],
    ['UpdateRecord', 'Logs', 1, {User: 1}],
    ['UpdateRecord', 'Logs', 1, {UserName: 'jarek'}]
  ]);

  db.close();
});

test("engine works for advance lookups formulas", () => {
  const db = new SqlDatabase();
  let engine = new Engine(db);

  engine.apply(['AddTable', 'Users']);
  engine.apply(['AddColumn', 'Users', 'Name', 'Text']);
  engine.apply(['AddColumn', 'Users', 'Email', 'Text']);
  engine.apply(['AddTable', 'Logs']);
  engine.apply(['AddColumn', 'Logs', 'Email', 'Text']);
  engine.apply(['AddColumn', 'Logs', 'UserName', 'Text', 'rec.Look?.Name']);
  engine.apply(['AddColumn', 'Logs', 'Look', 'Lookup:Users:Email', 'rec.Email']);
  engine.apply(['AddColumn', 'Logs', 'Look_filter', 'Text', 'rec.Email']); // helper column, should be created automatically.

  let result = engine.apply(['AddRecord', 'Users', null, {Name: 'jarek', Email: 'jarek@getgrist.com'}]);
  result = engine.apply(['AddRecord', 'Logs', null, {Email: 'jarek@getgrist.com'}]);
  expect(result).toEqual([
    ['AddRecord', 'Logs', 1, {Email: 'jarek@getgrist.com'}],
    ['UpdateRecord', 'Logs', 1, {Look_filter: 'jarek@getgrist.com'}],
    ['UpdateRecord', 'Logs', 1, {Look: 1}],
    ['UpdateRecord', 'Logs', 1, {UserName: 'jarek'}]
  ]);

  result = engine.apply(['UpdateRecord', 'Users', 1, {Name: 'Jarek'}]);
  expect(result).toEqual([
    ['UpdateRecord', 'Users', 1, {Name: 'Jarek'}],
    ['UpdateRecord', 'Logs', 1, {UserName: 'Jarek'}]
  ]);

  result = engine.apply(['UpdateRecord', 'Logs', 1, {Email: 'bob@example.com'}]);
  expect(result).toEqual([
    ['UpdateRecord', 'Logs', 1, {Email: 'bob@example.com'}],
    ['UpdateRecord', 'Logs', 1, {Look_filter: 'bob@example.com'}],
    ['UpdateRecord', 'Logs', 1, {Look: 0}],
    ['UpdateRecord', 'Logs', 1, {UserName: null}],
  ]);

  result = engine.apply(['AddRecord', 'Users', null, {Name: 'Bob', Email: 'bob@example.com'}]);
  expect(result).toEqual([
    ['AddRecord', 'Users', 2, {Email: 'bob@example.com', Name: 'Bob'}],
    ['UpdateRecord', 'Logs', 1, {Look: 2}],
    ['UpdateRecord', 'Logs', 1, {UserName: 'Bob'}]
  ]);

  result = engine.apply(['UpdateRecord', 'Users', 2, {Email: 'bob2@example.com'}]);
  expect(result).toEqual([
    ['UpdateRecord', 'Users', 2, {Email: 'bob2@example.com'}],
    ['UpdateRecord', 'Logs', 1, {Look: 0}],
    ['UpdateRecord', 'Logs', 1, {UserName: null}]
  ]);

  // Now recreate everything and test that it works after a reload.
  engine = new Engine(db);

  result = engine.apply(['UpdateRecord', 'Users', 2, {Name: 'Bob', Email: 'bob@example.com'}]);
  expect(result).toEqual([
    ['UpdateRecord', 'Users', 2, {Email: 'bob@example.com', Name: 'Bob'}],
    ['UpdateRecord', 'Logs', 1, {Look: 2}],
    ['UpdateRecord', 'Logs', 1, {UserName: 'Bob'}]
  ]);

  db.close();
});


test("engine works for parent formula", () => {
  const db = new SqlDatabase();
  const engine = new Engine(db);

  engine.apply(['AddTable', 'Expenses']);
  engine.apply(['AddColumn', 'Expenses', 'Day', 'Numeric']);
  engine.apply(['AddColumn', 'Expenses', 'Amount', 'Numeric']);
  engine.apply(['AddColumn', 'Expenses', 'Previous', 'Lookup:Expenses:Day']);
  engine.apply(['AddColumn', 'Expenses', 'Previous_filter', 'Numeric', 'rec.Day - 1']);
  engine.apply(['AddColumn', 'Expenses', 'Cumulative', 'Numeric', 'rec.Previous ? (rec.Previous.Cumulative + rec.Amount) : rec.Amount']);
  let result = engine.apply(['AddRecord', 'Expenses', null, {Day: 1, Amount: 10}]);
  expect(result).toEqual([
    ['AddRecord', 'Expenses', 1, {Amount: 10, Day: 1}],
    ['UpdateRecord', 'Expenses', 1, {Previous_filter: 0}],
    ['UpdateRecord', 'Expenses', 1, {Previous: 0}],
    ['UpdateRecord', 'Expenses', 1, {Cumulative: 10}]
  ]);
  result = engine.apply(['AddRecord', 'Expenses', null, {Day: 2, Amount: 30}]);
  expect(result).toEqual([
    ['AddRecord', 'Expenses', 2, {Amount: 30, Day: 2}],
    ['UpdateRecord', 'Expenses', 2, {Previous_filter: 1}],
    ['UpdateRecord', 'Expenses', 2, {Previous: 1}],
    ['UpdateRecord', 'Expenses', 2, {Cumulative: 40}],
  ]);
  result = engine.apply(['UpdateRecord', 'Expenses', 1, {Amount: 100}]);
  expect(result).toEqual([
    ['UpdateRecord', 'Expenses', 1, {Amount: 100}],
    ['UpdateRecord', 'Expenses', 1, {Cumulative: 100}],
    ['UpdateRecord', 'Expenses', 2, {Cumulative: 130}]
  ]);
  result = engine.apply(['RemoveRecord', 'Expenses', 1]);
  expect(result).toEqual([
    ['RemoveRecord', 'Expenses', 1],
    ['UpdateRecord', 'Expenses', 2, {Previous: 0}],
    ['UpdateRecord', 'Expenses', 2, {Cumulative: 30}]
  ]);
  result = engine.apply(['AddRecord', 'Expenses', 1, {Day: 1, Amount: 30}]);
  expect(result).toEqual([
    ['AddRecord', 'Expenses', 1, {Amount: 30, Day: 1}],
    ['UpdateRecord', 'Expenses', 2, {Previous: 1}],
    ['UpdateRecord', 'Expenses', 1, {Previous_filter: 0}],
    ['UpdateRecord', 'Expenses', 1, {Previous: 0}],
    ['UpdateRecord', 'Expenses', 1, {Cumulative: 30}],
    ['UpdateRecord', 'Expenses', 2, {Cumulative: 60}]
  ]);
  db.close();
});

test("engine works for order only dependencies", () => {
  const db = new SqlDatabase();
  const engine = new Engine(db);

  engine.apply(['AddTable', 'Users']);
  engine.apply(['AddColumn', 'Users', 'Name', 'Text']);
  // Email will be a formula column, so that we can test order only dependencies.
  engine.apply(['AddColumn', 'Users', 'Email', 'Text', 'rec.Name + "@example.com"']);

  // Add another table Logs with an users email, and a lookup to Users table by email, and a formula
  // column that retrieves user's name.
  engine.apply(['AddTable', 'Logs']);
  engine.apply(['AddColumn', 'Logs', 'Email', 'Text']);
  engine.apply(['AddColumn', 'Logs', 'User', 'Lookup:Users:Email']);
  engine.apply(['AddColumn', 'Logs', 'User_filter', 'Text', 'rec.Email']);
  engine.apply(['AddColumn', 'Logs', 'UserName', 'Text', 'rec.User?.Name ?? ""']);

  // Add a user record.
  expect(engine.apply(['AddRecord', 'Users', null, {Name: 'alice'}])).toEqual([
    ['AddRecord', 'Users', 1, {Name: 'alice'}],
    ['UpdateRecord', 'Users', 1, {Email: 'alice@example.com'}]
  ]);
  // Add a log record with an invalid email.
  expect(engine.apply(['AddRecord', 'Logs', null, {Email: 'alice@example.com'}])).toEqual([
    ['AddRecord', 'Logs', 1, {Email: 'alice@example.com'}],
    ['UpdateRecord', 'Logs', 1, {User_filter: 'alice@example.com'}],
    ['UpdateRecord', 'Logs', 1, {User: 1}],
    ['UpdateRecord', 'Logs', 1, {UserName: 'alice'}]
  ]);

  // Now the trick, we will update Name of a user and email in the log record. First we update Logs.Email so that it is
  // added first to the queue, and then email (by name change) in the user's table (so that it is added as second).
  // This way we will test if a lookup sees a changed value. Without an order-only dependency it would not.
  const result = engine.apply([
    ['UpdateRecord', 'Logs', 1, {Email: 'bob@example.com'}],
    ['UpdateRecord', 'Users', 1, {Name: 'bob'}],
  ]);

  expect(result).toEqual([
    ['UpdateRecord', 'Logs', 1, {Email: 'bob@example.com'}],
    ['UpdateRecord', 'Users', 1, {Name: 'bob'}],
    ['UpdateRecord', 'Logs', 1, {User_filter: 'bob@example.com'}],
    ['UpdateRecord', 'Users', 1, {Email: 'bob@example.com'}],
    ['UpdateRecord', 'Logs', 1, {User: 1}], // This would work, if we have an order only dependency.
    ['UpdateRecord', 'Logs', 1, {UserName: 'bob'}]
  ]);

  db.close();
});


test("engine works for multiple rows", () => {
  const db = new SqlDatabase();
  const engine = new Engine(db);
  engine.apply([
    ['AddTable', 'Tax'],
    ['AddColumn', 'Tax', 'Rate'],

    ['AddTable', 'Orders'],
    ['AddColumn', 'Orders', 'Price'],
    ['AddColumn', 'Orders', 'Tax', 'Ref:Tax'],
    ['AddColumn', 'Orders', 'Rate', 'Int', 'rec.Tax?.Rate ?? 1'],
    ['AddColumn', 'Orders', 'Total', 'Int', 'rec.Price * rec.Rate'],
  ])
  engine.apply(['BulkAddRecord', 'Tax', [null, null], {Rate: [2, 3]}]);
  const result = engine.apply(['BulkAddRecord', 'Orders', [null, null], {
    Price: [2, 2],
    Tax: [1, 2]
  }]);
  expect(result).toEqual([
    ['BulkAddRecord', 'Orders', [1, 2],
      {Price: [2, 2], Tax: [1, 2]}],
    ['UpdateRecord', 'Orders', 1, {Rate: 2}],
    ['UpdateRecord', 'Orders', 1, {Total: 4}],
    ['UpdateRecord', 'Orders', 2, {Rate: 3}],
    ['UpdateRecord', 'Orders', 2, {Total: 6}]
  ]);

  db.close();
});

