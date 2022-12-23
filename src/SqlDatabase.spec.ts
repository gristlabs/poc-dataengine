import {SqlDatabase} from './SqlDatabase';

test("works", () => {
  const db = new SqlDatabase();
  db.addTable("Users");
  db.addColumn("Users", "A", "Int");
  db.addColumn("Users", "B", "Int");
  db.addColumn("Users", "C", "Int", "rec.A + rec.B");
  db.close();
});

test("updates data", () => {
  const db = new SqlDatabase();
  db.addTable("Users");
  db.addColumn("Users", "Name");

  db.apply(["AddRecord", "Users", null, {Name: "Bob"}]);
  db.apply(["AddRecord", "Users", null, {Name: "Alice"}]);
  db.apply(["UpdateRecord", "Users", 1, {Name: "Bob"}]);
  db.apply(["UpdateRecord", "Users", 1, {Name: "Robert"}]);
  expect(db.getTableData("Users")).toEqual(['Users', [1, 2], {Name: ["Robert", "Alice"]}]);
  db.apply(['RemoveRecord', 'Users', 1]);
  expect(db.getTableData("Users")).toEqual(['Users', [2], {Name: ["Alice"]}]);
  db.apply(['RemoveRecord', 'Users', 2]);
  expect(db.getTableData("Users")).toEqual(['Users', [], {Name: []}]);
  db.close();
});

test("works complicated", () => {
  const db = new SqlDatabase();
  db.addTable("VatRate")
  db.addColumn("VatRate", "Rate");

  db.addTable("Orders")
  db.addColumn("Orders", "Amount")
  db.addColumn("Orders", "Nr", "Int")
  db.addColumn("Orders", "PreviousNr", "Int", "rec.Nr - 1")
  db.addColumn("Orders", "Previous", "Any", "tables.Orders.lookupOne('Nr', rec.PreviousNr)")
  db.addColumn("Orders", "Vat", "Ref:VatRate")
  db.addColumn("Orders", "Cumulative", "Int", "(rec.Amount + (rec.Previous ? rec.Previous.Cumulative : 0)) * rec.Vat.Rate");

  db.apply(['AddRecord', 'VatRate', null, {Rate: 10}]);
  db.apply(['AddRecord', 'VatRate', null, {Rate: 8}]);
  db.apply(['AddRecord', 'Orders', null, {Amount: 10, Vat: 2, Nr: 1}]);
  expect(db.getTableData("Orders")).toEqual(['Orders',
    [1],
    {
      Amount: [10],
      Cumulative: [null],
      Nr: [1],
      Previous: [null],
      PreviousNr: [null],
      Vat: [2]
    }]
  );
});

test("tracks changes", () => {
  const db = new SqlDatabase();
  db.addTable("Users");
  db.addColumn("Users", "Name");
  db.apply(["AddRecord", "Users", 1, {Name: "Bob"}]);
  db.apply(["AddRecord", "Users", 2, {Name: "Alice"}]);
  expect(db.changes()).toEqual([
    ['Users', 'Name', 1],
    ['Users', 'id', 1],
    ['Users', 'Name', 2],
    ['Users', 'id', 2]
  ]);
  db.apply(['RemoveRecord', 'Users', 1]);
  expect(db.changes()).toEqual([
    ['Users', 'Name', 1],
    ['Users', 'id', 1],
    ['Users', 'Name', 2],
    ['Users', 'id', 2]
  ]);
});
