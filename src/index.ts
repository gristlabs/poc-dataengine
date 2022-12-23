import {Engine} from './Engine';
import {SqlDatabase} from './SqlDatabase';

const db = new SqlDatabase(process.argv[2] || 'sample.db', "a");
const actions = process.argv[3] ? eval(process.argv[3]) : [];
const engine = new Engine(db);
const result = engine.apply(actions);
console.log(JSON.stringify(result, null, 2));
db.close();