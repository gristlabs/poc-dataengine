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

  public shift() {
    const value = this._array.shift();
    if (value) this._set.delete(ref(value));
    return value;
  }
}

export class Dictionary<K, V> implements IDictionary<K, V> {
  private _values: Map<Ref, V> = new Map();
  private _keys: Map<Ref, K> = new Map();

  public set(key: K, value: V) {
    this._values.set(ref(key), value);
    this._keys.set(ref(key), key);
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


export function measureTime(target: any, prop: string, descriptor: PropertyDescriptor) {
  // if (!process.env.LOGS) return descriptor;
  const original = descriptor.value;
  descriptor.value = function (...args: any[]) {
    const start = Date.now();
    const result = original.apply(this, args);
    const end = Date.now();
    const took = end - start;
    if (took >= 100) {
      console.log(`Method ${prop} took ${took}ms`);
    }
    return result;
  };
  return descriptor;
}