import type { CheckName, CheckStatus, ConnectionCheck, ConnectionReport } from '@/api/connections';
import { Button } from '@/ui/Button';
import { Icon, type IconName } from '@/ui/Icon';

import { RelativeTime } from '../../shared/RelativeTime';

const TITLES: Record<CheckName, string> = {
  reachable: 'Endpoint reachable, key accepted',
  completion: 'Chat completion with this model',
  structured_output: 'Structured output',
  streaming: 'Streaming responses',
  model_list: 'Model list',
};

const STATUSES: Record<CheckStatus, { word: string; icon: IconName }> = {
  works: { word: 'Works', icon: 'check' },
  not_available: { word: 'Not available', icon: 'not-available' },
  failed: { word: 'Failed', icon: 'not-readable' },
  skipped: { word: 'Not tested', icon: 'unchecked' },
  inconclusive: { word: 'No answer', icon: 'unsupported' },
};

function CheckRow({ check }: { check: ConnectionCheck }) {
  const { word, icon } = STATUSES[check.status];
  return (
    <li className="check" data-status={check.status}>
      <Icon name={icon} size={18} className="check__icon" />
      <span className="check__title">
        {TITLES[check.name]}
        <span className="check__status">{word}</span>
      </span>
      <span className="check__about">
        {check.detail}
        <span className="check__needed">{check.needed_for}</span>
      </span>
    </li>
  );
}

function requestsSent(count: number): string {
  return count === 1
    ? '1 small request was sent to this endpoint.'
    : `${count} small requests were sent to this endpoint.`;
}

export interface TestResultProps {
  report: ConnectionReport;
  /** When a stored report was made; a report from this visit has none to show. */
  testedAt: string | null;
  /** The settings were changed after this result was found. */
  stale: boolean;
  testDisabled: boolean;
  onTestAgain: () => void;
}

export function TestResult({ report, testedAt, stale, testDisabled, onTestAgain }: TestResultProps) {
  const inconclusive = report.checks.some((check) => check.status === 'inconclusive');
  return (
    <section className="card test-result" data-stale={stale ? '' : undefined} aria-label="Test result">
      {stale ? (
        <p className="test-result__stale">
          Result for the settings before your changes. Test again to check the current ones.
        </p>
      ) : null}
      <header className="test-result__head">
        <h2>Test result</h2>
        <p className="test-result__headline" data-usable={report.usable ? '' : undefined}>
          {report.usable ? 'This connection works.' : 'This connection cannot be used yet.'}
        </p>
        <p className="test-result__sub">
          {requestsSent(report.model_calls)}
          {testedAt ? (
            <>
              {' '}
              Tested <RelativeTime at={testedAt} />.
            </>
          ) : null}
        </p>
      </header>
      <ul className="test-result__checks">
        {report.checks.map((check) => (
          <CheckRow key={check.name} check={check} />
        ))}
      </ul>
      {inconclusive ? (
        <div className="test-result__foot">
          <span>The endpoint did not answer some requests in time.</span>
          <Button variant="outline" disabled={testDisabled} onClick={onTestAgain}>
            Test again
          </Button>
        </div>
      ) : null}
      {report.notes.length > 0 ? (
        <div className="test-result__foot test-result__notes">
          <h3>Adjustments</h3>
          <ul>
            {report.notes.map((note) => (
              <li key={note}>{note}</li>
            ))}
          </ul>
        </div>
      ) : null}
    </section>
  );
}
