/**
 * Every icon in the application, inline.
 *
 * The paths are the ones drawn in the mock-ups (the last twelve are additions in
 * the same 24-unit, round-capped line style, for controls the mock-ups do not
 * draw). Icons take `currentColor`, so the surrounding text colour decides how
 * they look and no colour is written here.
 *
 * An icon is decoration unless it is given a `label`; then it is an image with
 * that name. A state is never shown by an icon without either a label or text
 * next to it.
 */
import type { ReactNode } from 'react';

import './Icon.css';

interface Glyph {
  body: ReactNode;
  /** Glyphs drawn on a different grid from the usual 24. */
  viewBox?: string;
  /** Solid glyphs. */
  filled?: boolean;
  strokeWidth?: number;
  /** Flat line ends, where the mock-up draws them that way. */
  butt?: boolean;
}

const GLYPHS = {
  /* Claim states */
  link: {
    body: (
      <>
        <path d="M10 13a5 5 0 0 0 7 0l3-3a5 5 0 0 0-7-7l-1 1" />
        <path d="M14 11a5 5 0 0 0-7 0l-3 3a5 5 0 0 0 7 7l1-1" />
      </>
    ),
  },
  recheck: {
    body: (
      <>
        <path d="M20 11a8 8 0 0 0-14.9-3M4 4v4h4" />
        <path d="M4 13a8 8 0 0 0 14.9 3M20 20v-4h-4" />
      </>
    ),
  },
  unsupported: {
    body: (
      <>
        <circle cx="12" cy="12" r="9" />
        <path d="M9.5 9.5a2.5 2.5 0 1 1 3.5 2.3c-.7.4-1 .9-1 1.7" />
        <path d="M12 17h.01" />
      </>
    ),
  },
  contradicted: {
    body: (
      <>
        <circle cx="12" cy="12" r="9" />
        <path d="M8 10h8M8 14h8M14.5 7.5l-5 9" />
      </>
    ),
  },
  unchecked: {
    body: <circle cx="12" cy="12" r="9" strokeDasharray="3 3.3" />,
  },

  /* Editor chrome */
  undo: {
    body: (
      <>
        <path d="M8 7L4 11l4 4" />
        <path d="M4 11h10a5 5 0 0 1 0 10h-3" />
      </>
    ),
  },
  redo: {
    body: (
      <>
        <path d="M16 7l4 4-4 4" />
        <path d="M20 11H10a5 5 0 0 0 0 10h3" />
      </>
    ),
  },

  /* Results and statuses */
  check: { body: <path d="M5 12.5l4.5 4.5L19 7.5" />, strokeWidth: 2.2 },
  'not-available': {
    body: (
      <>
        <circle cx="12" cy="12" r="9" />
        <path d="M8 12h8" />
      </>
    ),
  },
  'not-readable': {
    body: (
      <>
        <circle cx="12" cy="12" r="9" />
        <path d="M9 9l6 6M15 9l-6 6" />
      </>
    ),
  },
  upload: {
    body: (
      <>
        <path d="M12 16V4M7 9l5-5 5 5" />
        <path d="M4 16v3a1 1 0 0 0 1 1h14a1 1 0 0 0 1-1v-3" />
      </>
    ),
    strokeWidth: 1.6,
  },
  'dot-filled': { body: <circle cx="5" cy="5" r="5" />, viewBox: '0 0 10 10', filled: true },
  'dot-open': { body: <circle cx="5" cy="5" r="4" />, viewBox: '0 0 10 10', strokeWidth: 1.5 },
  'dot-cross': {
    body: <path d="M1 1l8 8M9 1L1 9" />,
    viewBox: '0 0 10 10',
    strokeWidth: 1.6,
    butt: true,
  },

  /* Additions */
  close: { body: <path d="M6 6l12 12M18 6L6 18" /> },
  info: {
    body: (
      <>
        <circle cx="12" cy="12" r="9" />
        <path d="M12 11v5M12 7.5h.01" />
      </>
    ),
  },
  warning: {
    body: (
      <>
        <path d="M12 4L2.8 19.5h18.4L12 4z" />
        <path d="M12 10v4.5M12 17h.01" />
      </>
    ),
  },
  eye: {
    body: (
      <>
        <path d="M2.5 12S6 5.5 12 5.5 21.5 12 21.5 12 18 18.5 12 18.5 2.5 12 2.5 12z" />
        <circle cx="12" cy="12" r="2.8" />
      </>
    ),
  },
  'eye-off': {
    body: (
      <>
        <path d="M2.5 12S6 5.5 12 5.5 21.5 12 21.5 12 18 18.5 12 18.5 2.5 12 2.5 12z" />
        <circle cx="12" cy="12" r="2.8" />
        <path d="M4 4l16 16" />
      </>
    ),
  },
  sun: {
    body: (
      <>
        <circle cx="12" cy="12" r="4" />
        <path d="M12 2.5v2M12 19.5v2M2.5 12h2M19.5 12h2M5.3 5.3l1.4 1.4M17.3 17.3l1.4 1.4M5.3 18.7l1.4-1.4M17.3 6.7l1.4-1.4" />
      </>
    ),
  },
  moon: {
    body: <path d="M20 14.5A8.5 8.5 0 0 1 9.5 4a8.5 8.5 0 1 0 10.5 10.5z" />,
  },
  comment: {
    body: <path d="M4 5.5A1.5 1.5 0 0 1 5.5 4h13A1.5 1.5 0 0 1 20 5.5v9a1.5 1.5 0 0 1-1.5 1.5H10l-4.5 4v-4h0A1.5 1.5 0 0 1 4 14.5z" />,
  },
  review: {
    body: (
      <>
        <path d="M6 3.5h8l4 4v13H6z" />
        <path d="M14 3.5v4h4M9 14l2 2 4-4.5" />
      </>
    ),
  },
  'panel-collapse': {
    body: (
      <>
        <rect x="3.5" y="4.5" width="17" height="15" rx="2" />
        <path d="M9 4.5v15M15.5 9.5l-2.5 2.5 2.5 2.5" />
      </>
    ),
  },
  'panel-expand': {
    body: (
      <>
        <rect x="3.5" y="4.5" width="17" height="15" rx="2" />
        <path d="M9 4.5v15M13 9.5l2.5 2.5-2.5 2.5" />
      </>
    ),
  },
  'arrow-up': { body: <path d="M12 19V5M6 11l6-6 6 6" /> },
  'arrow-down': { body: <path d="M12 5v14M6 13l6 6 6-6" /> },
} satisfies Record<string, Glyph>;

export type IconName = keyof typeof GLYPHS;

export const ICON_NAMES = Object.keys(GLYPHS) as IconName[];

export interface IconProps {
  name: IconName;
  /** Width and height in CSS pixels. */
  size?: number;
  /** Names the icon for assistive technology. Without it the icon is hidden from them. */
  label?: string;
  strokeWidth?: number;
  className?: string;
}

export function Icon({ name, size = 16, label, strokeWidth, className }: IconProps) {
  const glyph: Glyph = GLYPHS[name];
  const classes = ['icon', className].filter(Boolean).join(' ');
  const accessibility = label
    ? ({ role: 'img', 'aria-label': label } as const)
    : ({ 'aria-hidden': true } as const);

  return (
    <svg
      className={classes}
      data-icon={name}
      width={size}
      height={size}
      viewBox={glyph.viewBox ?? '0 0 24 24'}
      fill={glyph.filled ? 'currentColor' : 'none'}
      stroke={glyph.filled ? 'none' : 'currentColor'}
      strokeWidth={strokeWidth ?? glyph.strokeWidth ?? 2}
      strokeLinecap={glyph.butt ? undefined : 'round'}
      strokeLinejoin="round"
      focusable="false"
      {...accessibility}
    >
      {glyph.body}
    </svg>
  );
}

export interface LogoMarkProps {
  size?: number;
  /** For use on the brand panel: a light tile with pine strokes. */
  inverse?: boolean;
}

/** The GroundScribe mark: two lines of text and the point they rest on. */
export function LogoMark({ size = 22, inverse = false }: LogoMarkProps) {
  return (
    <svg
      className={inverse ? 'logo-mark logo-mark--inverse' : 'logo-mark'}
      width={size}
      height={size}
      viewBox="0 0 22 22"
      aria-hidden="true"
      focusable="false"
    >
      <rect className="logo-mark__tile" width="22" height="22" rx="5" />
      <path className="logo-mark__lines" d="M6 8h10M6 12h6" strokeWidth="1.8" strokeLinecap="round" fill="none" />
      <circle className="logo-mark__dot" cx="15.5" cy="14.5" r="1.8" />
    </svg>
  );
}
