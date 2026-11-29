import '../../shared/screen.css';

export function ConnectionAside() {
  return (
    <>
      <section className="card aside-card">
        <h2>One connection, three uses</h2>
        <ul className="aside-card__list">
          <li>Drafting an article from a brief and the sources you choose</li>
          <li>Edits for your comments on selected text</li>
          <li>Checking claims against your sources</li>
        </ul>
      </section>
      <section className="card aside-card">
        <h2>What gets sent</h2>
        <ul className="aside-card__list">
          <li>A draft sends your brief, and the text of the sources you chose.</li>
          <li>An edit sends the text you selected, the text around it, the source passages linked to it and your comment.</li>
          <li>A claim check sends the text of the article, to find its factual sentences, and each claim with the passages of your sources that may bear on it.</li>
        </ul>
        <p>Each goes only to this endpoint, and only when you start it. Nothing is sent while you write, save or export.</p>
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
