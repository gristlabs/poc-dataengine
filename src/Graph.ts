import assert from 'assert';
import {from} from 'fromit';
import {Column, Expression} from './types';
import {Dictionary, WithRef, Ref, ref} from './utils';

export interface OutEdge {
  column: Column;
  relation: Expression;
}

export interface Edge extends OutEdge {
  listener: Column;
  type: 't' | 'o';
}

export interface Graph {
  edges(): Edge[];
  triggerListeners(dataColumn: Column): OutEdge[];
  orderOnlyListeners(dataColumn: Column): Column[];
  orderDependencies(dataColumn: Column): Column[];
  dependencies(listener: Column): OutEdge[];
  addTriggerDep(listener: Column, dataColumn: Column, relation?: Expression): void;
  addOrderDep(listener: Column, dataColumn: Column): void;
  updateGraph(): void;
}

//////////////////////// In memory implementations, not important ////////////////////////
abstract class MemoryEdge<T> implements WithRef {
  constructor(public formula: Node<T>, public data: Node<T>, public rel: any = null) {

  }

  public refCode() {
    return `${this.formula.refCode()}:${this.data.refCode()}:${this.rel ? ref(this.rel) : 'n'}`;
  }

  public toString() {
    return `${this.formula} -> ${this.data}; ${this.rel}`;
  }
}

class OrderEdge<T> extends MemoryEdge<T> {
}

class TriggerEdge<T> extends MemoryEdge<T> {
}

class Node<T = any> implements WithRef {
  public listeners: MemoryEdge<T>[] = [];
  public deps: MemoryEdge<T>[] = [];
  constructor(public value: T) {
  }
  public refCode() {
    return ref(this.value);
  }
  public toString() {
    return `${this.value}`;
  }
}

export class MemoryGraph implements Graph {
  updateGraph(): void {
  }


  private nodes = new Dictionary<Ref, Node<Column>>();

  public edges(): Edge[] {
    const test = from(this.nodes.values()).map(node => {
      return node.deps.map(dep => ({
        listener: node.value,
        column: dep.data.value,
        relation: dep.rel,
        type: dep instanceof OrderEdge ? 'o' : 't'
      }) as Edge);
    })
    return test.flat().toArray();
  }

  public triggerListeners(node: Column): OutEdge[] {
    if (!this.nodes.has(ref(node))) return [];
    return this.nodes.get(ref(node))!.listeners
      .filter(x => x instanceof TriggerEdge).map(l => ({
        column: l.formula.value,
        relation: l.rel
      }));
  }

  public orderOnlyListeners(node: Column): Column[] {
    if (!this.nodes.has(ref(node))) return [];
    return this.nodes.get(ref(node))!.listeners
      .filter(x => x instanceof OrderEdge).map(l => l.formula.value);
  }

  public dependencies(node: Column): OutEdge[] {
    if (!this.nodes.has(ref(node))) return [];
    return this.nodes.get(ref(node))!.deps
      .filter(x => x instanceof TriggerEdge).map(l => ({
      column: l.data.value,
      relation: l.rel
    }));
  }

  public orderDependencies(node: Column): Column[] {
    if (!this.nodes.has(ref(node))) return [];
    return this.nodes.get(ref(node))!.deps
      .filter(x => x instanceof OrderEdge).map(l => l.data.value);
  }

  private node(n: Column) {
    if (!this.nodes.has(ref(n))) {
      this.nodes.set(ref(n), new Node(n));
    }
    return this.nodes.get(ref(n))!;
  }

  public addTriggerDep(listener: Column, data: Column, relation: Expression | null = null) {
    assert(listener);
    assert(data);
    relation ??= 'n';
    const listenerNode = this.node(listener);
    const toNode = this.node(data);
    const edge = new TriggerEdge(listenerNode, toNode, relation);
    if (listenerNode.deps.some((e) => e.refCode() === edge.refCode())) return;
    listenerNode.deps.push(edge);
    if (toNode.listeners.some((e) => e.refCode() === edge.refCode())) return;
    toNode.listeners.push(edge);
  }

  public addOrderDep(listener: Column, data: Column) {
    assert(listener);
    assert(data);
    const relation = '*';
    const listenerNode = this.node(listener);
    const toNode = this.node(data);
    const edge = new OrderEdge(listenerNode, toNode, relation);
    if (listenerNode.deps.some((e) => e.refCode() === edge.refCode())) return;
    listenerNode.deps.push(edge);
    if (toNode.listeners.some((e) => e.refCode() === edge.refCode())) return;
    toNode.listeners.push(edge);
  }

  public toString() {
    let result = ''; const write = (text: string) => result += text + '\n';
    for (const node of this.nodes.values()) {
      write(`${node}`);
      for (const dep of node.deps) {
        write(`${dep}`);
      }
    }
    return result.trim();
  }
}
