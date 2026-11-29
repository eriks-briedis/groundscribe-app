import '../../shared/screen.css';

export function ConnectionAside() {
  return (
    <>
      <section className="card aside-card">
        <h2>One connection, three uses</h2>
        <ul className="aside-card__list">
          <li>Optional initial drafts</li>
          <li>Edits you request through comments</li>
          <li>Claim checking against your sources</li>
        </ul>
        <p className="aside-card__note">These features are being built; the connection is ready for them.</p>
      </section>
      <section className="card aside-card">
        <h2>What gets sent</h2>
        <p>
          AI actions send the selected text, nearby article context and the relevant source passages
          to this endpoint. Nothing is sent while you write, save or export.
        </p>
      </section>
      <section className="card aside-card">
        <h2>No silent fallback</h2>
        <p>
          If this endpoint fails, the action stops and shows the error. GroundScribe never switches
          to another provider.
        </p>
      </section>
      <section className="card aside-card">
        <h2>Works without a model</h2>
        <p>Writing, saving, version history and export never need this connection.</p>
      </section>
    </>
  );
}
