import { act, renderHook } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { fakeEventSource } from '@/test/backend';
import { editProgress, editsDone, editsProposed } from '@/test/comments';

import { useEditJob } from './useEditJob';

afterEach(() => vi.unstubAllGlobals());

function mount() {
  const stream = fakeEventSource();
  const onChange = vi.fn();
  const onEnd = vi.fn();
  const hook = renderHook(() => useEditJob({ onChange, onEnd }));
  return { stream, onChange, onEnd, ...hook };
}

const finished = (status: string, error_message: string | null = null) => ({ event: 'job.status', data: { status, terminal: true, error_message } });

describe('following a run of edits', () => {
  it('is not running until a job is followed, and then listens to that job', () => {
    const { result, stream } = mount();
    expect(result.current.running).toBe(false);

    act(() => result.current.follow('job-1'));

    expect(result.current.running).toBe(true);
    expect(stream.url()).toMatch(/\/jobs\/job-1\/events$/);
  });

  it('reports how far it is, and that the list has changed', () => {
    const { result, stream, onChange } = mount();
    act(() => result.current.follow('job-1'));

    act(() => stream.emit(editProgress(2, 5)));

    expect(result.current.progress).toEqual({ done: 2, total: 5 });
    expect(onChange).toHaveBeenCalledTimes(1);
  });

  it('says the list has changed when edits arrive and when the run is done', () => {
    const { result, stream, onChange } = mount();
    act(() => result.current.follow('job-1'));

    act(() => stream.emit(editsProposed(['x-1'], ['m-1'])));
    act(() => stream.emit(editsDone()));

    expect(onChange).toHaveBeenCalledTimes(2);
    expect(result.current.running).toBe(true);
  });

  it('ends when the job does, once, and lets the stream go', () => {
    const { result, stream, onEnd } = mount();
    act(() => result.current.follow('job-1'));
    act(() => stream.emit(editProgress(1, 1)));

    act(() => stream.emit(finished('succeeded')));

    expect(result.current.running).toBe(false);
    expect(result.current.progress).toBeNull();
    expect(result.current.error).toBeNull();
    expect(onEnd).toHaveBeenCalledTimes(1);
    expect(stream.closed()).toBe(true);
  });

  it('keeps the sentence of a run that failed', () => {
    const { result, stream } = mount();
    act(() => result.current.follow('job-1'));

    act(() => stream.emit(finished('failed', 'Your model endpoint refused the request.')));

    expect(result.current.error).toBe('Your model endpoint refused the request.');
  });

  it('has a sentence of its own for a run that failed without one', () => {
    const { result, stream } = mount();
    act(() => result.current.follow('job-1'));

    act(() => stream.emit(finished('failed')));

    expect(result.current.error).toBe('The run stopped.');
  });

  it('does not call a run that was stopped a failure', () => {
    const { result, stream } = mount();
    act(() => result.current.follow('job-1'));

    act(() => stream.emit(finished('cancelled')));

    expect(result.current.error).toBeNull();
  });

  it('closes the stream when it goes away', () => {
    const { result, stream, unmount } = mount();
    act(() => result.current.follow('job-1'));

    unmount();

    expect(stream.closed()).toBe(true);
  });
});
