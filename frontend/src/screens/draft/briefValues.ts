/** The brief as the form holds it (text in every field) and as the server takes it (empty is `null`). */
import type { DraftBrief, DraftLength } from '@/api/draft';

export type BriefField = 'pointers' | 'notes' | 'reader' | 'length' | 'voice';

export type BriefValues = Record<BriefField, string>;

export const DEFAULT_LENGTH: DraftLength = 'medium';

export const BLANK_VALUES: BriefValues = { pointers: '', notes: '', reader: '', length: DEFAULT_LENGTH, voice: '' };

export function valuesOf(brief: DraftBrief | null): BriefValues {
  if (brief === null) return BLANK_VALUES;
  return {
    pointers: brief.pointers ?? '',
    notes: brief.notes ?? '',
    reader: brief.reader ?? '',
    length: brief.length,
    voice: brief.voice ?? '',
  };
}

const textOrNull = (value: string) => (value.trim() === '' ? null : value.trim());

const isLength = (value: string): value is DraftLength => value === 'short' || value === 'medium' || value === 'long';

export function briefOf(values: BriefValues, sourceIds: string[] | null): DraftBrief {
  return {
    pointers: textOrNull(values.pointers),
    notes: textOrNull(values.notes),
    reader: textOrNull(values.reader),
    length: isLength(values.length) ? values.length : DEFAULT_LENGTH,
    voice: textOrNull(values.voice),
    source_ids: sourceIds,
  };
}
