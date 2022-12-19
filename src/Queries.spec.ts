import {Select, From, Pipe, Where, Equals, Constant, In, Union, execute} from './Queries';

test("can query arrays using pipes", () => {
  let pipe: Pipe = new From('test')
    .pipe(new Select('a', 'b'));
  let result = execute(pipe, {test: [{a: 1, b: 2}, {a: 3, b: 4}]});
  expect([...result]).toEqual([{a: 1, b: 2}, {a: 3, b: 4}]);
});

test("can join with multiple froms", () => {
  let pipe: Pipe = new From('test1')
    .pipe(new From('test2'))
    .pipe(new Select('test1.a', 'b'));
  let result = execute(pipe, {
    test1: [{a: 1, b: 2}, {a: 3, b: 4}],
    test2: [{a: 1, b: 2}, {a: 3, b: 4}]
  });
  expect([...result]).toEqual([
    {a: 1, b: 2},
    {a: 1, b: 2},
    {a: 3, b: 4},
    {a: 3, b: 4},
  ]);
});

test("can filter", () => {
  let pipe: Pipe = new From('test1')
    .pipe(new Select('a'))
    .pipe(new Where(
      new Equals('a', new Constant(1)),
      new Equals('b', new Constant(2)),
    ))
  let result = execute(pipe, {
    test1: [{a: 1, b: 2}, {a: 1, b: 3}],
  });
  expect([...result]).toEqual([
    {a: 1}
  ]);
});

test("can filter by in", () => {
  let pipe: Pipe = new From('test1')
    .pipe(new Select('a'))
    .pipe(new Where(new In('a', new From('test2').pipe(new Select('a')))))
  let result = execute(pipe, {
    test1: [{a: 1}, {a: 2}, {a: 3}],
    test2: [{a: 1}],
  });
  expect([...result]).toEqual([
    {a: 1}
  ]);
  expect(pipe.toString()).toEqual("SELECT a FROM test1 WHERE a IN (SELECT a FROM test2)");
});

test("empty select returns something", () => {
  let pipe: Pipe = new Select(new Constant(1, "id"));
  let result = execute(pipe, {
    test1: [{a: 1}, {a: 2}, {a: 3}],
    test2: [{a: 1}],
  });
  expect([...result]).toEqual([
    {id: 1}
  ]);
});

test("works with union", () => {
  let pipe: Pipe = new Union(
    new From("test1").pipe(new Select("a")),
    new From("test2").pipe(new Select("a")),
  );
  let result =  execute(pipe, {
    test1: [{a: 1}],
    test2: [{a: 2}],
  });
  expect([...result]).toEqual([
    {a: 1},
    {a: 2},
  ]);
  expect(pipe.toString()).toEqual("SELECT a FROM test1 UNION SELECT a FROM test2");
});

test("creates sql", () => {
  expect(new Select(new Constant(1, "id")).toString()).toEqual("SELECT 1 AS id");
  expect(new From("choices").pipe(new Select(new Constant(1, "id"))).toString()).toEqual("SELECT 1 AS id FROM choices");
  expect(
    new From("choices")
      .pipe(new From("test"))
      .pipe(new Select(new Constant(1, "id")))
      .toString()
  ).toEqual("SELECT 1 AS id FROM choices, test");
});
