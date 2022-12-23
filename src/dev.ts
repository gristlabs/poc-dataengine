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

const db = new SqlDatabase("sample.db");
const engine = new Engine(db);
taxSchema(engine);
// Add 2 tax rates.
const count = 100;
console.log('count', count);
// Add 100_000 orders with tax rate 2.
engine.apply(['BulkAddRecord', 'Orders',
  from(count).map(() => null).toArray(),
  {
    Price: from(count).map(() => 2).toArray(),
    Rate: from(count).map(() => 1).toArray()
  }]);
engine.rawActions(['BulkAddRecord', 'Orders',
  from(count).map(() => null).toArray(),
  {
    Price: from(count).map(() => 2).toArray(),
    Rate: from(count).map(() => 1).toArray()
  }]);
engine.invalidate();
db.close();
console.log(`Time: ${Date.now() - start}ms`);
printStats();