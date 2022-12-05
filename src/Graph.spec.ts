import {MemoryGraph} from './Graph';
import {DbGraph, SqlDatabase} from './SqlDatabase';
import {CellExp, Column} from './types';

test("graph works for basic operations", () => {
  const db = new SqlDatabase();
  for (const graph of [new MemoryGraph(), new DbGraph(db)]) {
    graph.triggerBy(Column("T", "F"), Column("T", "A"), 'n');
    graph.triggerBy(Column("T", "F"), Column("T", "B"), CellExp("T", "A", "n"));
    expect(graph.columnListeners(Column("T", "A"))).toEqual([['T', 'F']]);
    expect(graph.columnListeners(Column("T", "B"))).toEqual([['T', 'F']]);
    expect(graph.triggerListeners(Column("T", "A"))).toEqual([{column: ['T', 'F'], relation: 'n'}]);
    expect(graph.triggerListeners(Column("T", "B"))).toEqual([{column: ['T', 'F'], relation: ['T', 'A', 'n']}]);
    expect(graph.dependencies(Column("T", "A"))).toEqual([]);
    expect(graph.dependencies(Column("T", "B"))).toEqual([]);
    expect(graph.dependencies(Column("T", "F"))).toEqual([
      {column: ['T', 'A'], relation: 'n'},
      {column: ['T', 'B'], relation: ['T', 'A', 'n']}
    ]);
    expect(graph.columnDependencies(Column("T", "F"))).toEqual([
      ['T', 'A'], ['T', 'B']
    ]);
  }
  db.close();
});
