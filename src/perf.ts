import {SqlDatabase} from './SqlDatabase';
import {printStats} from './utils';
import {Engine} from './Engine';
import {from} from 'fromit';

function taxSchema(engine: Engine) {
  engine.apply([
    ['AddTable', 'Orders'],
    ['AddColumn', 'Orders', 'Price'],
    ['AddColumn', 'Orders', 'Rate', 'Int', 'rec.Price + 1'],
    ['AddColumn', 'Orders', 'Total', 'Int', 'rec.Price * rec.Rate'],
  ]);
}

// Measure time of this program.

const start = Date.now();
const db = new SqlDatabase();
const engine = new Engine(db);
taxSchema(engine);
const count = 100_000;
console.log('count', count);
engine.apply(['BulkAddRecord', 'Orders',
  from(count).map(() => null).toArray(),
  {
    Price: from(count).map(() => 2).toArray(),
    Rate: from(count).map(() => 1).toArray()
  }]);
db.close();
console.log(`Time: ${Date.now() - start}ms`);
console.log(`Time: ${(Date.now() - start) / 1000}s`);
console.log(`Time: ${(Date.now() - start) / 1000 / 60}m`);
printStats();