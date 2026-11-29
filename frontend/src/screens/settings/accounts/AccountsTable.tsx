import type { Account, AccountStatus } from '@/api/admin';
import { Link } from '@/app/router';
import { StatusPill } from '@/ui/Badge';
import { Button } from '@/ui/Button';
import { Table } from '@/ui/Table';

const ROLE_NAME: Record<Account['role'], string> = {
  administrator: 'Administrator',
  user: 'User',
};

const STATUS_TEXT: Record<AccountStatus, string> = {
  active: 'Active',
  pending: 'Created, setup link not used',
  disabled: 'Disabled. Sessions revoked, work kept.',
};

export interface AccountActions {
  /** Reset an active account's password, or issue a pending one a new setup link. */
  onReset: (account: Account) => void;
  onDisable: (account: Account) => void;
  onEnable: (account: Account) => void;
}

interface RowProps extends AccountActions {
  account: Account;
  own: boolean;
  disabled: boolean;
}

function RowActions({ account, own, disabled, onReset, onDisable, onEnable }: RowProps) {
  if (own) {
    return (
      <span className="account__own-note">
        Change your password under <Link to="/settings/password">Password</Link>
      </span>
    );
  }
  // The visible words repeat in every row; the accessible name says whose row it is.
  const name = account.display_name;
  const pending = account.status === 'pending';
  if (account.status === 'disabled') {
    return (
      <div className="account__actions">
        <Button variant="secondary" aria-disabled={disabled} aria-label={`Enable ${name}`} onClick={() => onEnable(account)}>
          Enable
        </Button>
      </div>
    );
  }
  return (
    <div className="account__actions">
      <Button
        variant="secondary"
        aria-disabled={disabled}
        aria-label={pending ? `New setup link for ${name}` : `Reset password of ${name}`}
        onClick={() => onReset(account)}
      >
        {pending ? 'New setup link' : 'Reset password'}
      </Button>
      <Button variant="secondary" aria-disabled={disabled} aria-label={`Disable ${name}`} onClick={() => onDisable(account)}>
        Disable
      </Button>
    </div>
  );
}

function AccountRow(props: RowProps) {
  const { account, own } = props;
  return (
    <tr data-account={account.id} data-status={account.status} data-muted={account.status === 'pending' ? '' : undefined}>
      <td>
        <div className="account__name">
          {account.display_name} {own ? <span className="account__you">(you)</span> : null}
        </div>
        <div className="mono account__login">{account.login}</div>
      </td>
      <td>{ROLE_NAME[account.role]}</td>
      <td>
        <StatusPill status={account.status}>{STATUS_TEXT[account.status]}</StatusPill>
      </td>
      <td data-align="end">
        <RowActions {...props} />
      </td>
    </tr>
  );
}

export interface AccountsTableProps extends AccountActions {
  accounts: readonly Account[];
  /** The signed-in administrator's own id: that row cannot be disabled or reset. */
  ownId: string | undefined;
  /** True while an action is being sent: the buttons wait, and keep the focus. */
  disabled: boolean;
}

export function AccountsTable({ accounts, ownId, disabled, ...actions }: AccountsTableProps) {
  return (
    <Table caption="Accounts" minWidth={560}>
      <thead>
        <tr>
          <th scope="col">Person</th>
          <th scope="col">Role</th>
          <th scope="col">Status</th>
          <th scope="col" data-align="end">
            Actions
          </th>
        </tr>
      </thead>
      <tbody>
        {accounts.map((account) => (
          <AccountRow
            key={account.id}
            account={account}
            own={account.id === ownId}
            disabled={disabled}
            {...actions}
          />
        ))}
      </tbody>
    </Table>
  );
}
