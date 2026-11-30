import type { ReactNode } from 'react';

export interface Fact {
  name: string;
  value: ReactNode;
}

/** What is known of something, as names and values side by side, stacked on a narrow screen. */
export function Facts({ facts }: { facts: readonly Fact[] }) {
  return (
    <dl className="facts">
      {facts.map(({ name, value }) => (
        <div key={name} className="facts__row">
          <dt>{name}</dt>
          <dd>{value}</dd>
        </div>
      ))}
    </dl>
  );
}
