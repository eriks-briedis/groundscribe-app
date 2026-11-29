import { render, screen } from '@testing-library/react';
import { useRef } from 'react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { MARGIN_FITS_PX, MARGIN_PX, SHEET_MIN_PX, useMarginRoom } from './useMarginRoom';

afterEach(() => vi.unstubAllGlobals());

function Probe() {
  const area = useRef<HTMLDivElement>(null);
  const room = useMarginRoom(area);
  return <div ref={area}>{room ? 'room' : 'no room'}</div>;
}

/** Reports `width` for whatever is observed. */
function observingWidth(width: number) {
  const disconnect = vi.fn();
  vi.stubGlobal(
    'ResizeObserver',
    class {
      constructor(private readonly callback: ResizeObserverCallback) {}
      observe(target: Element) {
        this.callback([{ target, contentRect: { width } as DOMRectReadOnly } as ResizeObserverEntry], this as unknown as ResizeObserver);
      }
      disconnect = disconnect;
    },
  );
  return disconnect;
}

describe('useMarginRoom', () => {
  it('asks for the sheet, the margin, their gap and the canvas padding, so the number is not guessed twice', () => {
    expect(MARGIN_FITS_PX).toBeGreaterThan(SHEET_MIN_PX + MARGIN_PX);
    expect(MARGIN_FITS_PX).toBe(1008);
  });

  it('says there is room from the width at which everything fits', () => {
    observingWidth(MARGIN_FITS_PX);
    render(<Probe />);
    expect(screen.getByText('room')).toBeInTheDocument();
  });

  it('says there is none below it', () => {
    observingWidth(MARGIN_FITS_PX - 1);
    render(<Probe />);
    expect(screen.getByText('no room')).toBeInTheDocument();
  });

  it('says there is none where nothing can be measured, and stops watching when the page goes', () => {
    vi.stubGlobal('ResizeObserver', undefined);
    const { unmount } = render(<Probe />);
    expect(screen.getByText('no room')).toBeInTheDocument();
    unmount();

    const disconnect = observingWidth(2000);
    render(<Probe />).unmount();
    expect(disconnect).toHaveBeenCalled();
  });
});
