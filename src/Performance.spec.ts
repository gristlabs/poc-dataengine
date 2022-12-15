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
  ]);
}

function fileName(name: string = 'sample') {
  // Generate random file name in /tmp using node path module
  return path.join(os.tmpdir(), `${name}.db`);
}

test("1_000_000 rows tax example", () => {
  // const db = new SqlDatabase(fileName("1_000_000"));
  // const engine = new Engine({db});
  // taxSchema(engine);
  // db.close();
});