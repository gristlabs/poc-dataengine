import {SqlDatabase} from './SqlDatabase';
import {printStats} from './utils';
import {Engine} from './Engine';
import {from} from 'fromit';

const db = new SqlDatabase("sample.db");
const engine = new Engine(db);

test2();


function test2() {
  engine.apply(['AddTable', 'Table1']);
  engine.apply(['AddColumn', 'Table1', 'A', 'Number']);
  engine.apply(['AddColumn', 'Table1', 'B', 'Number']);
  engine.apply(['AddColumn', 'Table1', 'C', 'Number', 'rec.A + rec.B']);

  // Add a user record.
  const result = engine.apply(['AddRecord', 'Table1', null, {A: 1, B: 2}]);
}



function test1() {
  engine.apply(['AddTable', 'Users']);
  engine.apply(['AddColumn', 'Users', 'Name', 'Text']);
  engine.apply(['AddColumn', 'Users', 'Email', 'Text', 'rec.Name + "@example.com"']);

  // Add another table Logs with an users email, and a lookup to Users table by email, and a formula
  // column that retrieves user's name.
  engine.apply(['AddTable', 'Logs']);
  engine.apply(['AddColumn', 'Logs', 'Email', 'Text']);
  engine.apply(['AddColumn', 'Logs', 'User_filter', 'Text', 'rec.Email']);
  engine.apply(['AddColumn', 'Logs', 'User', 'Lookup:Users:Email']);
  engine.apply(['AddColumn', 'Logs', 'UserName', 'Text', 'rec.User?.Name ?? ""']);

  // Add a user record.
  (engine.apply(['AddRecord', 'Users', null, {Name: 'alice'}]));
  // Add a log record with an invalid email.
  (engine.apply(['AddRecord', 'Logs', null, {Email: 'alice@example.com'}]))

  let result = engine.apply([
    ['UpdateRecord', 'Logs', 1, {Email: 'bob@example.com'}],
    ['UpdateRecord', 'Users', 1, {Name: 'bob'}],
  ]);
}