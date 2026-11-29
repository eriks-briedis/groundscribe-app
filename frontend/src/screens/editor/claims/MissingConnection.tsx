import { LeavingTextLink, type LeavingSaving } from '../LeavingLink';

interface MissingConnectionProps {
  /** What needs the connection, as the start of a sentence: "Checking". */
  what: string;
  saving: LeavingSaving;
  className?: string;
}

/** Says that the model is out of reach until a connection is saved, and where to add one. */
export function MissingConnection({ what, saving, className }: MissingConnectionProps) {
  return (
    <p className={['muted', className].filter(Boolean).join(' ')}>
      {what} needs a model connection.{' '}
      <LeavingTextLink to="/settings/model" saving={saving}>
        Add one in Settings
      </LeavingTextLink>
    </p>
  );
}
