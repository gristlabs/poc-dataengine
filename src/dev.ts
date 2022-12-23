import {SqlDatabase} from './SqlDatabase';
import {printStats} from './utils';
import {Engine} from './Engine';
import {from} from 'fromit';

/**
 * Test file.
 */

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

const db = new SqlDatabase("sample.db", "a");
const engine = new Engine(db);
// taxSchema(engine);
const count = 1_000_000;
// console.log('count', count);
// engine.rawActions(['BulkAddRecord', 'Orders',
//   from(count).map(() => null).toArray(),
//   {
//     Price: from(count).map(() => 2).toArray(),
//     Rate: from(count).map(() => 1).toArray()
//   }]);

db.tran(() => {
  for (const index of from(1000).map(x => x + 1)) {
    console.log(index);
    engine.rawActions(['UpdateRecord', 'Orders', index, {
      Price: 2,
      Rate: 1
    }]);
  }
});
db.close();