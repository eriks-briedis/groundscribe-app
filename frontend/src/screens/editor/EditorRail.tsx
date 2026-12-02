import type { ArticleRef } from '@/api/articles';
import { articlePlace } from '@/app/modelCallPlaces';
import { Icon } from '@/ui/Icon';
import { IconButton } from '@/ui/IconButton';

import type { ProjectSources } from '../sources/useProjectSources';

import { CheckStatus } from './claims/CheckStatus';
import { ClaimsRail } from './claims/ClaimsRail';
import { STATUS_META } from './claims/stateNames';
import type { ArticleClaimsState } from './claims/useArticleClaims';
import { LeavingTextLink, type LeavingSaving } from './LeavingLink';
import { SourcesRail } from './SourcesRail';

export interface RailCollapse {
  collapsed: boolean;
  toggle: () => void;
}

/** What a thin rail keeps showing, so that folding the panel away does not hide a problem. */
function Attention({ claims }: { claims: ArticleClaimsState }) {
  const entries = [
    { id: 'contradicted', icon: STATUS_META.contradicted.icon, count: claims.counts.contradicted, words: 'contradicted' },
    { id: 'unsupported', icon: STATUS_META.unsupported.icon, count: claims.counts.unsupported, words: 'potentially unsupported' },
    { id: 'waiting', icon: STATUS_META.needs_rechecking.icon, count: claims.waiting.ids.length, words: 'waiting for a check' },
  ].filter((entry) => entry.count > 0);

  return (
    <section className="rail-attention" aria-label="Claims needing attention">
      {entries.length === 0 ? <span className="visually-hidden">None.</span> : null}
      <ul>
        {entries.map(({ id, icon, count, words }) => (
          <li key={id} className={`rail-attention__item rail-attention__item--${id}`} title={`${count} ${words}`}>
            <Icon name={icon} size={16} />
            <span aria-hidden="true">{count}</span>
            <span className="visually-hidden">{`${count} ${words}`}</span>
          </li>
        ))}
      </ul>
    </section>
  );
}

/** The way to everything the article asked a model for. */
function ModelCallsRailLink({ article, saving }: { article: ArticleRef; saving: LeavingSaving }) {
  return (
    <div className="rail-link">
      <LeavingTextLink to={articlePlace(article)} saving={saving}>
        Model calls
      </LeavingTextLink>
    </div>
  );
}

interface EditorRailProps {
  article: ArticleRef;
  claims: ArticleClaimsState;
  sources: ProjectSources;
  /** Where the rail can be folded away. Left out where it is a sheet, which closes instead. */
  collapse?: RailCollapse;
}

/** The claims by state, the sources, and at the bottom where checking stands; or, folded away, only what needs attention. */
export function EditorRail({ article, claims, sources, collapse }: EditorRailProps) {
  const folded = collapse?.collapsed ?? false;
  return (
    <>
      {/* The same button in both states, so that the keyboard stays where it was when the rail changes shape. */}
      {collapse ? (
        <IconButton
          icon={folded ? 'panel-expand' : 'panel-collapse'}
          label={folded ? 'Expand claims and sources' : 'Collapse claims and sources'}
          aria-expanded={!folded}
          size="md"
          className="rail-toggle"
          onClick={collapse.toggle}
        />
      ) : null}
      {folded ? (
        <Attention claims={claims} />
      ) : (
        <>
          <ClaimsRail claims={claims} />
          <SourcesRail projectId={article.projectId} sources={sources} saving={claims.saving} />
          <CheckStatus claims={claims} article={article} />
          <ModelCallsRailLink article={article} saving={claims.saving} />
        </>
      )}
    </>
  );
}
