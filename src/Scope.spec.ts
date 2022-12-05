import {Formula, Scope, DynamicRec, Needs} from './Scope';
import {CellExp} from './types';


test("works for simple formulas", function() {
  const formula = new Formula("rec.A + rec.B");
  const scope = new Scope();
  const rec = new DynamicRec(scope, "Table1", 1);
  let result: Needs = formula.eval(rec);
  expect(result).toBeInstanceOf(Needs);
  expect(result).toStrictEqual(new Needs(CellExp("Table1", "A", "n")));
  // Add A.
  scope.resolveData([["Table1", "A", 1, 1]]);
  scope.resolveDeps([["Table1", "A", 'n']]);
  result = formula.eval(rec);
  expect(result).toBeInstanceOf(Needs);
  expect(result).toStrictEqual(new Needs(CellExp("Table1", "B", "n")));
  // Add B.
  scope.resolveData([["Table1", "B", 1, 2]]);
  scope.resolveDeps([["Table1", "B", 'n']]);

  result = formula.eval(rec);
  expect(result).toBe(3);
});

test("works for references formulas", function() {
  const formula = new Formula("rec.A + rec.B.C");
  const scope = new Scope();
  scope.refs.set(["Table1", "B"], "Table2");
  const rec = new DynamicRec(scope, "Table1", 1);
  let result: Needs = formula.eval(rec);
  expect(result).toBeInstanceOf(Needs);
  expect(result).toStrictEqual(new Needs(CellExp("Table1", "A", "n")));
  // Add A.
  scope.resolveData([["Table1", "A", 1, 1]]);
  scope.resolveDeps([["Table1", "A", 'n']]);
  result = formula.eval(rec);
  expect(result).toBeInstanceOf(Needs);
  expect(result).toStrictEqual(new Needs(CellExp("Table1", "B", "n")));
  // Add B.
  scope.resolveData([["Table1", "B", 1, 2]]);
  scope.resolveDeps([["Table1", "B", 'n']]);

  result = formula.eval(rec);
  expect(result).toBeInstanceOf(Needs);
  expect(result).toStrictEqual(new Needs(CellExp("Table2", "C", CellExp("Table1", "B", "n"))));
  // Fill C from Table2
  scope.resolveData([["Table2", "C", 2, 3]]);
  scope.resolveDeps([result.cell]);

  const value = formula.eval(rec);
  expect(value).toBe(4);
});