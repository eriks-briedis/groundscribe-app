import { renderHook } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';

import { claimsState, fakeSaving } from '@/test/claims';

import { useCheckpoint } from './useCheckpoint';

describe('useCheckpoint', () => {
  it('saves at once, keeps a version, and waits for the server', async () => {
    const saving = fakeSaving();
    const { result } = renderHook(() => useCheckpoint(saving, claimsState()));

    await result.current.checkpoint();

    expect(saving.saveNow).toHaveBeenCalled();
    expect(saving.saveBeforeLeaving).toHaveBeenCalled();
  });

  it('checks the claims where there are sources and a model connection', async () => {
    const claims = claimsState([], { canCheck: true });
    const { result } = renderHook(() => useCheckpoint(fakeSaving(), claims));

    await result.current.checkClaims();

    expect(claims.checkNow).toHaveBeenCalledTimes(1);
  });

  it('leaves the claims alone otherwise', async () => {
    const claims = claimsState([], { canCheck: false });
    const { result } = renderHook(() => useCheckpoint(fakeSaving(), claims));

    await result.current.checkClaims();

    expect(claims.checkNow).not.toHaveBeenCalled();
  });

  it('uses the newest saving and claims even though the functions it hands out are the same', async () => {
    const first = claimsState([], { canCheck: false });
    const second = claimsState([], { canCheck: true });
    const { result, rerender } = renderHook(({ claims }) => useCheckpoint(fakeSaving(), claims), { initialProps: { claims: first } });
    const { checkClaims } = result.current;

    rerender({ claims: second });
    await checkClaims();

    expect(second.checkNow).toHaveBeenCalledTimes(1);
    expect(vi.isMockFunction(first.checkNow)).toBe(true);
    expect(first.checkNow).not.toHaveBeenCalled();
  });
});
