import { describe, expect, it } from 'vitest';

import { call } from '@/test/traces';

import { callName, callTree } from './callTree';

describe('the calls as a timeline', () => {
  it('lists first attempts in the order they were made and hangs each retry under the call it retries', () => {
    const tree = callTree([
      call({ id: 'a' }),
      call({ id: 'a2', parent_call_id: 'a', retry_type: 'network' }),
      call({ id: 'a3', parent_call_id: 'a2', retry_type: 'invalid_schema' }),
      call({ id: 'b' }),
    ]);

    expect(tree.map((node) => node.call.id)).toEqual(['a', 'b']);
    expect(tree[0]?.retries.map((node) => node.call.id)).toEqual(['a2']);
    expect(tree[0]?.retries[0]?.retries.map((node) => node.call.id)).toEqual(['a3']);
  });

  it('numbers every call by its place in the whole operation, retries included', () => {
    const tree = callTree([call({ id: 'a' }), call({ id: 'a2', parent_call_id: 'a' }), call({ id: 'b' })]);

    expect([tree[0]?.number, tree[0]?.retries[0]?.number, tree[1]?.number]).toEqual([1, 2, 3]);
    expect(callName(2)).toBe('Call 2');
  });

  it('puts a call whose parent is not among them on a line of its own', () => {
    expect(callTree([call({ id: 'a', parent_call_id: 'gone' })]).map((node) => node.call.id)).toEqual(['a']);
  });

  it('is empty for an operation with no calls', () => {
    expect(callTree([])).toEqual([]);
  });
});
