import { renderHook } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { fakeBackend } from '@/test/backend';
import { claimsState, fakeSaving } from '@/test/claims';
import { ARTICLE } from '@/test/projects';

import { useCheckpoint } from './useCheckpoint';

afterEach(() => vi.unstubAllGlobals());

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

  describe('naming the saved version', () => {
    const named = { ordinal: 7, name: 'Before revision' };

    it('saves, then names the revision the save left, as the saver says it is now and not as the render did', async () => {
      const backend = fakeBackend({ '/projects/p-1/articles/a-1/revisions/7': named });
      const saving = fakeSaving({ revision: 3, now: vi.fn(() => ({ ...fakeSaving().now(), revision: 7 })) });
      const { result } = renderHook(() => useCheckpoint(saving, claimsState()));

      await expect(result.current.nameSaved(ARTICLE, 'Before revision')).resolves.toBe(true);

      expect(saving.saveNow).toHaveBeenCalled();
      expect(backend.commands[0]).toMatchObject({ method: 'PATCH', path: '/projects/p-1/articles/a-1/revisions/7', body: { name: 'Before revision' } });
    });

    it('names nothing when the text could not be saved', async () => {
      const backend = fakeBackend({});
      const saving = fakeSaving({ now: vi.fn(() => ({ ...fakeSaving().now(), status: 'offline' as const })) });
      const { result } = renderHook(() => useCheckpoint(saving, claimsState()));

      await expect(result.current.nameSaved(ARTICLE, 'Before revision')).resolves.toBe(false);
      expect(backend.commands).toEqual([]);
    });
  });
});
