import {Engine} from './Engine';
import {SqlDatabase} from './SqlDatabase';
import path from "node:path"
import fs from "node:fs"
import os from "node:os"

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

test("1_000_000 rows tax example", () => {
  const db = new SqlDatabase();
  const engine = new Engine({db});
  taxSchema(engine);
  // Add 2 tax rates.
  engine.apply(['BulkAddRecord', 'Tax', [null, null], {Rate: [2,3]}]);
  // Add 100_000 orders with tax rate 2.
  
  db.close();
});