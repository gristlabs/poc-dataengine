import {SqlDatabase} from './SqlDatabase';
import {printStats, stopper as start} from './utils';
import {Engine} from './Engine';
import {from} from 'fromit';

// Number of records to add.
const count = process.argv[2] ? eval(process.argv[2]) : 1_000_000;

function taxSchema(engine: Engine) {
  engine.apply([
    ['AddTable', 'Orders'],
    ['AddColumn', 'Orders', 'Price'],
    ['AddColumn', 'Orders', 'Rate', 'Int', 'rec.Price + 1'],
    ['AddColumn', 'Orders', 'Total', 'Int', 'rec.Price * rec.Rate'],
  ]);
}

console.log(`Process pid: ${process.pid}`);

const db = new SqlDatabase("sample.db");
const engine = new Engine(db);
taxSchema(engine);
console.log('count', count);
engine.rawActions(['BulkAddRecord', 'Orders',
  from(count).map(() => null).toArray(),
  {
    Price: from(count).map(() => 2).toArray(),
    Rate: from(count).map(() => 1).toArray()
  }]);
const stop = start();
engine.recalculate();
stop();
db.close();
printStats();