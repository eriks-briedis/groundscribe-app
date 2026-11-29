import type { LocatorKind, Segment } from '@/api/sources';

/** A size as a person reads it: bytes up to a kilobyte, then one decimal. */
export function formatSize(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  const units = ['KB', 'MB', 'GB'];
  let value = bytes / 1024;
  let unit = 0;
  while (value >= 1024 && unit < units.length - 1) {
    value /= 1024;
    unit += 1;
  }
  return `${value.toFixed(1).replace(/\.0$/, '')} ${units[unit]}`;
}

const ADDRESSED_BY: Record<LocatorKind, string> = {
  line: 'Ready, addressable by line',
  page: 'Ready, addressable by page',
  paragraph: 'Ready, addressable by paragraph',
  row: 'Ready, addressable by row',
  none: 'Ready',
};

/** What "ready" means for the file: how a passage of it can be pointed to. */
export function readyText(kind: LocatorKind): string {
  return ADDRESSED_BY[kind];
}

export function passageCount(count: number): string {
  return count === 1 ? '1 passage' : `${count} passages`;
}

/** Where a passage is, as the left gutter of the viewer writes it: `12`, `12–14`, `p. 3`, `¶ 7`, `row 5`, `header`. */
export function locatorLabel(locator: Segment['locator']): string {
  if ('line_start' in locator) {
    return locator.line_start === locator.line_end ? `${locator.line_start}` : `${locator.line_start}–${locator.line_end}`;
  }
  if ('row' in locator) return locator.row === 0 ? 'header' : `row ${locator.row}`;
  if ('page' in locator) return `p. ${locator.page}`;
  return `¶ ${locator.paragraph}`;
}

/** Where a passage is, in words for a sentence: `line 14`, `lines 12–14`, `page 3`, `paragraph 7`, `row 5`. A link to a whole file has no locator. */
export function locatorInWords(locator: Segment['locator'] | null): string {
  if (locator === null) return 'whole file';
  if ('line_start' in locator) {
    return locator.line_start === locator.line_end
      ? `line ${locator.line_start}`
      : `lines ${locator.line_start}–${locator.line_end}`;
  }
  if ('row' in locator) return locator.row === 0 ? 'header row' : `row ${locator.row}`;
  if ('page' in locator) return locator.paragraph ? `page ${locator.page}, paragraph ${locator.paragraph}` : `page ${locator.page}`;
  return `paragraph ${locator.paragraph}`;
}

/** Lines of a file and rows of a table are shown as they were written; prose is shown as prose. */
export function isFixedWidth(segment: Segment): boolean {
  return segment.kind === 'code' || segment.kind === 'row' || 'line_start' in segment.locator;
}
