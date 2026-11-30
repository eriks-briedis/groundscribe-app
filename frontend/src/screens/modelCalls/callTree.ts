import type { TraceCall } from '@/api/traces';

export interface CallNode {
  call: TraceCall;
  /** Where the call stands among all of the operation's, in the order they were made, counted from 1. */
  number: number;
  /** The calls made because this one failed. */
  retries: CallNode[];
}

/**
 * The calls as a timeline: the first attempts in the order they were made, and under each the calls that retry or repair it.
 * A call whose parent is not among them stands on its own line.
 */
export function callTree(calls: readonly TraceCall[]): CallNode[] {
  const nodes = new Map(calls.map((call, index): [string, CallNode] => [call.id, { call, number: index + 1, retries: [] }]));
  const roots: CallNode[] = [];
  for (const node of nodes.values()) {
    const parent = node.call.parent_call_id === null ? undefined : nodes.get(node.call.parent_call_id);
    (parent?.retries ?? roots).push(node);
  }
  return roots;
}

/** What a call is named by: its place in the operation. */
export function callName(number: number): string {
  return `Call ${number}`;
}
