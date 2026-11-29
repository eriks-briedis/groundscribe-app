import { Banner } from '@/ui/Banner';

import type { DiscardNotice } from './useCheckJob';

/** After a check that overlapped the writer's edits: what was kept, and how much was left out. */
export function StaleCheckBanner({ notice, onDismiss }: { notice: DiscardNotice; onDismiss: () => void }) {
  const results = notice.discarded === 1 ? '1 result was' : `${notice.discarded} results were`;
  return (
    <Banner
      className="stale-check"
      title={`A check started on revision ${notice.revision} finished after your edit.`}
      onDismiss={onDismiss}
    >
      Its results were kept only for sentences you did not change. {results} discarded.
    </Banner>
  );
}
