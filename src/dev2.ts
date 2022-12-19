import {Engine, IEngine} from './Engine';
import {SqlDatabase} from './SqlDatabase';
import path from "node:path"
import fs from "node:fs"
import os from "node:os"
import {from} from 'fromit';
import {InMemoryDatabase} from './Database';
import {printStats} from './utils';
import {FastEngine} from './FastEngine';

function taxSchema(engine: IEngine) {
  engine.apply([
    ['AddTable', 'Tax'],
    ['AddColumn', 'Tax', 'Rate'],
    ['AddTable', 'Orders'],
    ['AddColumn', 'Orders', 'Price'],
    ['AddColumn', 'Orders', 'Rate', 'Int', 'rec.Price + 1'],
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
const engine = new FastEngine(db);
taxSchema(engine);
// Add 2 tax rates.
engine.apply(['BulkAddRecord', 'Tax', [null, null], {Rate: [2, 3]}]);
const count = 10000;
console.log('count', count);
// Add 100_000 orders with tax rate 2.
engine.apply(['BulkAddRecord', 'Orders',
  from(count).map(() => null).toArray(),
  {
    Price: from(count).map(() => 2).toArray(),
    Rate: from(count).map(() => 1).toArray()
  }]);
db.close();
console.log(`Time: ${Date.now() - start}ms`);
printStats();