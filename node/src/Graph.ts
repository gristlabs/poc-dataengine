import {Column, Expression} from './types';

export interface OutEdge {
  column: Column;
  relation: Expression;
}

export interface Edge extends OutEdge {
  listener: Column;
  type: 't' | 'o'; // trigger or order-only
}

export interface Graph {
  edges(): Edge[];
  addTriggerDep(listener: Column, dataColumn: Column, relation?: Expression): void;
  addOrderDep(listener: Column, dataColumn: Column): void;
}
