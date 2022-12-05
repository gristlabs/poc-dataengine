import {from} from 'fromit';
import {Memory, set, get, size, rows, length} from './Memory';

test("basic operations", () => {
  const mem: Memory = new Map();
  // Basic operations
  set(mem, ["users", "id", 1], 1);
  set(mem, ["users", "id", 2], 2);
  expect(get(mem, ["users", "id", 1])).toBe(1);
  expect(get(mem, ["users", "id", 3])).toBeUndefined();
  expect(from(rows(mem, "users")).toArray()).toStrictEqual([1, 2]);
});

test("sizing", () => {
  const mem: Memory = new Map();
  set(mem, ["users", "id", 1], 1);
  set(mem, ["users", "id", 2], 2);
  expect(size(mem, "users")).toBe(2);
  expect(length(mem, "users")).toBe(2);
  set(mem, ["users", "id", 2], undefined);
  expect(size(mem, "users")).toBe(2);
  expect(length(mem, "users")).toBe(1);
});