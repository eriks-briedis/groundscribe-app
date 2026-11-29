import { useEffect, useRef, useState } from 'react';

import {
  disableAccount,
  enableAccount,
  listAccounts,
  resetAccount,
  type Account,
  type IssuedLink,
} from '@/api/admin';
import { ApiError } from '@/api/client';
import { SettingsLayout } from '@/app/layouts';
import { Loaded, useResource } from '@/app/resource';
import { useSession } from '@/app/session';
import { Banner } from '@/ui/Banner';

import { ConfirmDialog } from '../../shared/ConfirmDialog';

import { AccountsTable } from './AccountsTable';
import { CreateAccountForm } from './CreateAccountForm';
import { IssuedLinkPanel } from './IssuedLinkPanel';

import '../../shared/screen.css';
import './accounts.css';

/**
 * An action changed a row: once the list as it now is has been drawn, focus
 * belongs on that row's action. The button that started it may be gone (a
 * disabled account offers Enable instead of Disable), and focus left on a
 * removed button falls back to the top of the page.
 */
interface Refocus {
  accountId: string;
  /** The list the action was taken on; a different one means the reload has arrived. */
  before: Account[] | null;
}

/** An action waiting for the administrator to confirm it. */
interface Pending {
  action: 'disable' | 'reset';
  account: Account;
}

function AccountsAside({ issued, onCreated }: { issued: IssuedLink | null; onCreated: (link: IssuedLink) => void }) {
  return (
    <>
      <CreateAccountForm onCreated={onCreated} />
      {issued ? <IssuedLinkPanel issued={issued} /> : null}
    </>
  );
}

export function AccountsScreen() {
  const { user } = useSession();
  const accounts = useResource(listAccounts, []);
  const [issued, setIssued] = useState<IssuedLink | null>(null);
  const [pending, setPending] = useState<Pending | null>(null);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const [refocus, setRefocus] = useState<Refocus | null>(null);
  const list = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!refocus || accounts.data === refocus.before) return;
    const row = [...(list.current?.querySelectorAll<HTMLElement>('[data-account]') ?? [])].find(
      (candidate) => candidate.dataset.account === refocus.accountId,
    );
    row?.querySelector('button')?.focus();
    setRefocus(null);
  }, [refocus, accounts.data]);

  const changed = (account: Account) => {
    setRefocus({ accountId: account.id, before: accounts.data });
    accounts.reload();
  };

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
      accounts.reload();
    } finally {
      setBusy(false);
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
    changed(account);
  };

  const enable = (account: Account) =>
    void act(async () => {
      await enableAccount(account.id);
      changed(account);
    });

  return (
    <SettingsLayout aside={<AccountsAside issued={issued} onCreated={showIssued} />}>
      <header className="screen-head">
        <h1 className="page-title">Accounts</h1>
        <p className="screen-lead">
          You can create, disable and reset accounts. You cannot open another person&apos;s
          projects, sources, exports or model credentials. Disabling an account ends its sessions
          at once and deletes nothing.
        </p>
      </header>
      <div ref={list} className="accounts__list">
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
    </SettingsLayout>
  );
}
