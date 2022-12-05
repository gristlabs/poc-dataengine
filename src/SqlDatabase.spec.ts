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