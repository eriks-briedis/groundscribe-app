import { Banner } from '@/ui/Banner';

import type { DiscardNotice } from './useCheckJob';

/** After a check that left results out because the article or its sources changed while it ran. */
export function StaleCheckBanner({ notice, onDismiss }: { notice: DiscardNotice; onDismiss: () => void }) {
  return (
    <Banner className="stale-check" onDismiss={onDismiss}>
      {`Some results of the last check were not used because the article or its sources changed while it ran (${notice.discarded} discarded). Checking again after you pause.`}
    </Banner>
  );
}
