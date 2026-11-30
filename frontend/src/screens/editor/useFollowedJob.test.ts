import { act, renderHook } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { fakeEventSource } from '@/test/backend';

import { useFollowedJob } from './useFollowedJob';

afterEach(() => vi.unstubAllGlobals());

function mount(progressEvent?: string) {
  const stream = fakeEventSource();
  const onFrame = vi.fn();
  const onEnd = vi.fn();
  const hook = renderHook(() => useFollowedJob({ progressEvent, onFrame, onEnd }));
  return { stream, onFrame, onEnd, ...hook };
}

const progress = (done: number, total: number) => ({ event: 'edits.progress', data: { payload: { done, total } } });
const finished = (status: string, error_message: string | null = null) => ({ event: 'job.status', data: { status, terminal: true, error_message } });

describe('following a job', () => {
  it('is not running until a job is followed, and then listens to that job', () => {
    const { result, stream } = mount('edits.progress');
    expect(result.current.running).toBe(false);

    act(() => result.current.follow('job-1'));

    expect(result.current.running).toBe(true);
    expect(stream.url()).toMatch(/\/jobs\/job-1\/events$/);
  });

  it('names the job it follows, and still does once the job is over', () => {
    const { result, stream } = mount();
    expect(result.current.jobId).toBeNull();

    act(() => result.current.follow('job-1'));
    expect(result.current.jobId).toBe('job-1');
    act(() => stream.emit(finished('succeeded')));

    expect(result.current.running).toBe(false);
    expect(result.current.jobId).toBe('job-1');
  });

  it('reports how far it is, and hands the frame on', () => {
    const { result, stream, onFrame } = mount('edits.progress');
    act(() => result.current.follow('job-1'));

    act(() => stream.emit(progress(2, 5)));

    expect(result.current.progress).toEqual({ done: 2, total: 5 });
    expect(onFrame).toHaveBeenCalledWith({ event: 'edits.progress', payload: { done: 2, total: 5 } });
  });

  it('reports no progress for a job that names no progress frame', () => {
    const { result, stream, onFrame } = mount();
    act(() => result.current.follow('job-1'));

    act(() => stream.emit(progress(2, 5)));

    expect(result.current.progress).toBeNull();
    expect(onFrame).toHaveBeenCalledTimes(1);
  });

  it('hands on the frames of the job, read from their payload, and keeps running', () => {
    const { result, stream, onFrame } = mount('edits.progress');
    act(() => result.current.follow('job-1'));

    act(() => stream.emit({ event: 'edits.done', data: { payload: { proposed: 1 } } }));
    act(() => stream.emit({ event: 'edits.proposed', data: {} }));

    expect(onFrame).toHaveBeenNthCalledWith(1, { event: 'edits.done', payload: { proposed: 1 } });
    expect(onFrame).toHaveBeenNthCalledWith(2, { event: 'edits.proposed', payload: {} });
    expect(result.current.running).toBe(true);
  });

  it('ends when the job does, once, with its status and sentence, and lets the stream go', () => {
    const { result, stream, onEnd } = mount('edits.progress');
    act(() => result.current.follow('job-1'));
    act(() => stream.emit(progress(1, 1)));

    act(() => stream.emit(finished('failed', 'Your model endpoint refused the request.')));

    expect(result.current.running).toBe(false);
    expect(result.current.progress).toBeNull();
    expect(onEnd).toHaveBeenCalledTimes(1);
    expect(onEnd).toHaveBeenCalledWith({ status: 'failed', message: 'Your model endpoint refused the request.' });
    expect(stream.closed()).toBe(true);
  });

  it('has no sentence for a job that gave none', () => {
    const { result, stream, onEnd } = mount('edits.progress');
    act(() => result.current.follow('job-1'));

    act(() => stream.emit(finished('succeeded')));

    expect(onEnd).toHaveBeenCalledWith({ status: 'succeeded', message: null });
  });

  it('does not take a status frame that is not final for the end', () => {
    const { result, stream, onEnd } = mount('edits.progress');
    act(() => result.current.follow('job-1'));

    act(() => stream.emit({ event: 'job.status', data: { status: 'running', terminal: false } }));

    expect(onEnd).not.toHaveBeenCalled();
    expect(result.current.running).toBe(true);
  });

  it('says nothing of a job that was let go, even if frames were on their way', () => {
    const { result, stream, onFrame, onEnd } = mount('edits.progress');
    act(() => result.current.follow('job-1'));

    act(() => result.current.release());
    act(() => stream.emit(progress(1, 2)));
    act(() => stream.emit(finished('succeeded')));

    expect(result.current.running).toBe(false);
    expect(onFrame).not.toHaveBeenCalled();
    expect(onEnd).not.toHaveBeenCalled();
    expect(stream.closed()).toBe(true);
  });

  it('closes the stream when it goes away', () => {
    const { result, stream, unmount } = mount('edits.progress');
    act(() => result.current.follow('job-1'));

    unmount();

    expect(stream.closed()).toBe(true);
  });
});
