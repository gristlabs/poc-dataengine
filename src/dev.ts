import {Engine} from './Engine';
import {SqlDatabase} from './SqlDatabase';
import path from "node:path"
import fs from "node:fs"
import os from "node:os"
import {from} from 'fromit';

function taxSchema(engine: Engine) {
  engine.apply([
    ['AddTable', 'Tax'],
    ['AddColumn', 'Tax', 'Rate'],
    ['AddTable', 'Orders'],
    ['AddColumn', 'Orders', 'Price'],
    ['AddColumn', 'Orders', 'Tax', 'Ref:Tax'],
    ['AddColumn', 'Orders', 'Rate', 'Int', 'rec.Tax?.Rate ?? 1'],
    ['AddColumn', 'Orders', 'Total', 'Int', 'rec.Price * rec.Rate'],
  ]);
}

function fileName(name: string = 'sample') {
  // Generate random file name in /tmp using node path module
  return path.join(os.tmpdir(), `${name}.db`);
}

// Measure time of this program.
const start = Date.now();

const db = new SqlDatabase();
const engine = new Engine({db});
taxSchema(engine);
// Add 2 tax rates.
engine.apply(['BulkAddRecord', 'Tax', [null, null], {Rate: [2, 3]}]);
const count = 2000;
// Add 100_000 orders with tax rate 2.
engine.apply(['BulkAddRecord', 'Orders',
  from(count).map(() => null).toArray(),
  {
    Price: from(count).map(() => 2).toArray(),
    Tax: from(count).map(() => 1).toArray()
  }]);

db.close();
console.log(`Time: ${Date.now() - start}ms`);