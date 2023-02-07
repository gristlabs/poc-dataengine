import {from} from 'fromit';

export function ref(element: any): Ref {
  if (element === null) throw new Error('Cannot create ref from null');
  if (element === undefined) throw new Error('Cannot create ref from undefined');
  if (typeof element === 'string') {return element;}
  if (typeof element === 'number') {return element;}
  const refLike = element as WithRef;
  if (refLike.refCode as any) {
    return element.refCode();
  }
  return JSON.stringify(element);
}

export type Ref = string | number;

export interface WithRef {
  refCode(): Ref;
}

export type RefLike<T = WithRef> = Ref | T;

export class OrderedSet<T> {
  private _set: Set<Ref> = new Set();
  private _array: T[] = [];

  constructor(values?: Iterable<T>) {
    if (values) {
      this.push(...values);
    }
  }

  public add(value: T) {
    const key = ref(value);
    if (this._set.has(key)) return;
    this._set.add(key);
    this._array.push(value);
  }

  public push(...value: T[]) {
    for (const v of value) {
      this.add(v);
    }
  }

  [Symbol.iterator]() {
    return this._array[Symbol.iterator]();
  }

  public has(value: RefLike<T>) {
    return this._set.has(ref(value));
  }

  public clear() {
    this._set.clear();
    this._array = [];
  }

  public get values() {
    return this._array;
  }

  public get length() {
    return this._array.length;
  }

  public delete(value: RefLike<T>) {
    const key = ref(value);
    if (!this._set.has(key)) return;
    this._set.delete(key);
    this._array = this._array.filter(v => ref(v) !== key);
  }

  public shift() {
    const value = this._array.shift();
    if (value) this._set.delete(ref(value));
    return value;
  }
}

export class Dictionary<K, V> implements IDictionary<K, V> {
  private _values: Map<Ref, V> = new Map();
  private _keys: Map<Ref, K> = new Map();

  constructor(values?: Iterable<[K, V]>) {
    if (values) {
      for (const [key, value] of values) {
        this.set(key, value);
      }
    }
  }

  public set(key: K, value: V) {
    const _key = ref(key);
    this._values.set(_key, value);
    this._keys.set(_key, key);
  }

  public get(key: K): V | undefined
  public get(key: K, def: () => V): V;
  public get(key: K, def?: () => V) {
    if (!this._values.has(ref(key))) {
      if (def) {
        const value = def();
        this.set(key, value);
        return value;
      }
      return undefined;
    }
    return this._values.get(ref(key));
  }

  public has(key: K) {
    return this._values.has(ref(key));
  }

  public delete(key: K) {
    this._values.delete(ref(key));
    this._keys.delete(ref(key));
  }

  public clear() {
    this._values.clear();
    this._keys.clear();
  }

  public keys() {
    return this._keys.values();
  }

  public values() {
    return this._values.values();
  }

  public size() {
    return this._values.size;
  }

  public *[Symbol.iterator](): IterableIterator<[K, V]> {
    for (const key of this.keys()) {
      yield [key, this.get(key)!];
    }
  }
}

export interface IDictionary<K, V> extends Iterable<[K, V]> {
  set(key: K, value: V): void;
  get(key: K): V | undefined;
  get(key: K, def: () => V): V;
  has(key: K): boolean;
  delete(key: K): void;
  clear(): void;
  keys(): Iterable<K>;
  values(): Iterable<V>;
  size(): number;
}
/**
 * Simple util that removes whitespace from a string. Useful for comparing queries.
 */
export function trims(str: any) {
  return (Array.isArray(str) ? str.join('') : str).replace(/[\s\n\r]+/g, ' ')
    .replace(/\([\s\n\r]+/g, '(')
    .replace(/\)[\s\n\r]+/g, ')')
    .trim();
}


export function log(...args: any[]) {
  if (process.env.LOGS) {
    console.log(...args);
  }
}

interface Stat {
  count: number;
  total: number;
  min: number;
  max: number;
  avg: number;
  args: string;
  nodes: Map<string, Stat>;
}

const root = new Map<string, Stat>();
const reported = new Set<string>();

const stack: Stat[] = [];

export function measureTime(target: any, prop: string, descriptor: PropertyDescriptor) {
  if (!process.env.STATS) return descriptor;
  const original = descriptor.value;
  const name = target.constructor?.name;
  const key = `${name}.${prop}`;
  descriptor.value = function(...args: any[]) {
    const current = stack[stack.length - 1]?.nodes ?? root;
    const myStat = current.get(key) || {count: 0, total: 0, min: -1, max: 0, avg: 0, args: '', nodes: new Map()};
    const start = Date.now();
    let result: any;
    try {
      stack.push(myStat);
      result = original.apply(this, args);
    } finally {
      stack.pop();
    }
    const end = Date.now();
    const took = end - start;
    if (took >= 100 && !reported.has(key)) {
      console.log(`Method ${key} took ${took}ms`, args);
      reported.add(key);
    }
    myStat.count++;
    myStat.total += took;
    myStat.min = myStat.min === -1 ? took : Math.min(myStat.min, took);
    myStat.max = Math.max(myStat.max, took);
    myStat.avg = myStat.total / myStat.count;
    // myStat.args = took === myStat.max ? JSON.stringify(args) : myStat.args;
    current.set(key, myStat);
    return result;
  };
  return descriptor;
}

export function printStats(nodes: Map<string, Stat> = root, indent = 0) {
  let tabs = from(indent).map(x => '  ').join('');
  for (const [key, stat] of from(nodes).orderBy(x => x[1].total).reverse()) {
    console.log(`${tabs} ${key}: ${stat.total}ms total, ${stat.count} calls, ${stat.min}ms min, ${stat.max}ms max, ${stat.avg}ms avg`);
    if (stat.nodes.size) {
      printStats(stat.nodes, indent + 1);
    }
  }
  // for (const [key, stat] of from(stats).orderBy(x => x[1].total).reverse()) {
  //   if (stat.args && stat.args.length < 200)
  //   console.log(`${key}: Max: ${stat.args}`);
  // }
}

export function stopper(name: string = 'Test') {
  const start = Date.now();
  return () => {
    const ms = Date.now() - start;
    const s = ms / 1000;
    const m = s / 60;
    console.log(`${name} took ${ms}ms ${s}s ${m}m`);
  };
}


export function cached(target: any, propertyKey: string, descriptor: PropertyDescriptor) {
  const method = descriptor.value;
  descriptor.value = function(this: any, ...args: any[]) {
    if (!this[`${propertyKey}_cache`]) {
      this[`${propertyKey}_cache`] = new Map();
    }
    const cache = this[`${propertyKey}_cache`];
    let key: string;
    if (args.length === 1 && typeof args[0] !== 'object') {
      key = args[0];
    } else if (args.length === 0) {
      key = '';
    } else {
      key = JSON.stringify(args);
    }
    if (!cache.has(key)) {
      cache.set(key, method.apply(this, args));
    }
    return cache.get(key);
  };
}