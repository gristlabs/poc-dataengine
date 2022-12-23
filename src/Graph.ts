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
