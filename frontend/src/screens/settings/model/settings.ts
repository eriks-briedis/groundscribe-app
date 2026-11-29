/** What the form means as a request, and whether a result still describes what is typed. */
import type {
  ConnectionReport,
  ConnectionSettings,
  ModelConnection,
} from '@/api/connections';

export type FieldName = 'name' | 'api_type' | 'base_url' | 'api_key' | 'model';
export type FormValues = Record<FieldName, string>;

export const DEFAULT_NAME = 'My model';
export const DEFAULT_API_TYPE = 'openai_compatible';

export function initialValues(stored: ModelConnection | null): FormValues {
  return {
    name: stored?.name ?? DEFAULT_NAME,
    api_type: stored?.api_type ?? DEFAULT_API_TYPE,
    base_url: stored?.base_url ?? '',
    api_key: '',
    model: stored?.model ?? '',
  };
}

/**
 * The request the form stands for. A typed key replaces the stored one; with
 * none typed the stored key stays unless the person asked to remove it.
 */
export function settingsOf(
  values: FormValues,
  stored: ModelConnection | null,
  removeKey: boolean,
): ConnectionSettings {
  const typed = values.api_key.trim() !== '';
  return {
    name: values.name.trim(),
    api_type: values.api_type,
    base_url: values.base_url.trim(),
    api_key: typed ? values.api_key : null,
    keep_api_key: !typed && !removeKey && (stored?.has_api_key ?? false),
    model: values.model.trim(),
  };
}

/** The form as it is right after loading `stored`, so the two can be compared. */
export function storedSettings(stored: ModelConnection): ConnectionSettings {
  return settingsOf(initialValues(stored), stored, false);
}

export function sameSettings(a: ConnectionSettings, b: ConnectionSettings): boolean {
  return JSON.stringify(a) === JSON.stringify(b);
}

/** A report, the settings it was found for, and when (only a stored one has a time). */
export interface ShownResult {
  report: ConnectionReport;
  settings: ConnectionSettings;
  testedAt: string | null;
}

export interface TestedSettings {
  settings: ConnectionSettings;
  testId: string;
  report: ConnectionReport;
}

/** The latest test of this visit, else what the server stored. */
export function shownResult(
  tested: TestedSettings | null,
  stored: ModelConnection | null,
): ShownResult | null {
  if (tested) return { report: tested.report, settings: tested.settings, testedAt: null };
  if (stored?.test_report) {
    return {
      report: stored.test_report,
      settings: storedSettings(stored),
      testedAt: stored.tested_at,
    };
  }
  return null;
}
