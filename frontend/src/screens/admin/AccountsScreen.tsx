import { useState } from 'react';

import {
  disableAccount,
  enableAccount,
  listAccounts,
  resetAccount,
  type Account,
  type IssuedLink,
} from '@/api/admin';
import { ApiError } from '@/api/client';
import { PageLayout } from '@/app/layouts';
import { Loaded, useResource } from '@/app/resource';
import { useSession } from '@/app/session';
import { Banner } from '@/ui/Banner';

import { AccountsTable } from './AccountsTable';
import { ConfirmDialog } from './ConfirmDialog';
import { CreateAccountForm } from './CreateAccountForm';
import { IssuedLinkPanel } from './IssuedLinkPanel';

import '../shared/screen.css';
import './accounts.css';

/** An action waiting for the administrator to confirm it. */
interface Pending {
  action: 'disable' | 'reset';
  account: Account;
}

export function AccountsScreen() {
  const { user } = useSession();
  const accounts = useResource(listAccounts, []);
  const [issued, setIssued] = useState<IssuedLink | null>(null);
  const [pending, setPending] = useState<Pending | null>(null);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);

  const showIssued = (link: IssuedLink) => {
    setIssued(link);
    accounts.reload();
  };

  /** Run an action that needs no confirmation; a refusal is said above the table. */
  const act = async (command: () => Promise<void>) => {
    setBusy(true);
    setProblem(null);
    try {
      await command();
    } catch (failure) {
      setProblem(failure instanceof ApiError ? failure.detail : String(failure));
    } finally {
      setBusy(false);
      accounts.reload();
    }
  };

  // Closing the dialog and showing the link happen together, so focus lands on Copy link.
  const reset = async (account: Account) => {
    const link = await resetAccount(account.id);
    setPending(null);
    showIssued(link);
  };

  const requestReset = (account: Account) => {
    // A pending account has no sessions to end, so there is nothing to warn about.
    if (account.status === 'pending') void act(() => reset(account));
    else setPending({ action: 'reset', account });
  };

  const disable = async (account: Account) => {
    await disableAccount(account.id);
    setPending(null);
    accounts.reload();
  };

  const enable = (account: Account) =>
    void act(async () => {
      await enableAccount(account.id);
    });

  return (
    <PageLayout width={1280}>
      <header className="screen-head">
        <h1 className="page-title">Accounts</h1>
        <p className="screen-lead">
          You can create, disable and reset accounts. You cannot open another person&apos;s
          projects, sources, exports or model credentials. Disabling an account ends its sessions
          at once and deletes nothing.
        </p>
      </header>
      <div className="accounts">
        <div className="accounts__list">
          {problem ? (
            <Banner tone="error" onDismiss={() => setProblem(null)}>
              {problem}
            </Banner>
          ) : null}
          <Loaded resource={accounts}>
            {(list) => (
              <>
                <AccountsTable
                  accounts={list}
                  ownId={user?.id}
                  disabled={busy}
                  onReset={requestReset}
                  onDisable={(account) => setPending({ action: 'disable', account })}
                  onEnable={enable}
                />
                {list.length <= 1 ? (
                  <p className="muted">
                    Yours is the only account. Create one for each person who will write.
                  </p>
                ) : null}
              </>
            )}
          </Loaded>
        </div>
        <aside className="accounts__aside">
          <CreateAccountForm onCreated={showIssued} />
          {issued ? <IssuedLinkPanel issued={issued} /> : null}
        </aside>
      </div>
      {pending?.action === 'disable' ? (
        <ConfirmDialog
          title={`Disable ${pending.account.display_name}?`}
          consequence="This ends their sessions at once and stops them signing in. It deletes nothing: their projects, sources and drafts stay as they are, and are theirs again when the account is enabled."
          confirmLabel="Disable account"
          danger
          onConfirm={() => disable(pending.account)}
          onClose={() => setPending(null)}
        />
      ) : null}
      {pending?.action === 'reset' ? (
        <ConfirmDialog
          title={`Reset the password of ${pending.account.display_name}?`}
          consequence="This ends their sessions at once and deletes nothing. You get a one-time link to pass on; their current password keeps working until they use it."
          confirmLabel="Reset password"
          onConfirm={() => reset(pending.account)}
          onClose={() => setPending(null)}
        />
      ) : null}
    </PageLayout>
  );
}
