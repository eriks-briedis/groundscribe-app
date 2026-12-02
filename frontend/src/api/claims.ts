/** Claims: the marked sentences of an article, the passages linked to them, and the checks that compare the two. */
import type { components } from '@contracts/api-types';

import type { ArticleRef } from './articles';
import { api, ApiError, unwrap } from './client';
import { isMissingConnection } from './connections';

type Schemas = components['schemas'];

export type Claim = Schemas['ClaimOut'];
export type ClaimDetail = Schemas['ClaimDetail'];
export type ClaimStatus = Schemas['ClaimState'];
export type ClaimCounts = Schemas['ClaimCounts'];
export type ClaimEvent = Schemas['ClaimEventOut'];
export type Evidence = Schemas['EvidenceOut'];
export type EvidenceStance = Schemas['EvidenceStance'];
export type EvidenceCandidates = Schemas['EvidenceCandidates'];
export type NewEvidence = Schemas['AttachEvidenceRequest'];
export type ResolutionReason = Schemas['ResolutionReason'];

/** What should be checked: everything, the claims that want it, or exactly the ones named. */
export type CheckScope = Schemas['CheckScope'];
/** How the latest finished check went. */
export type CheckSummary = Schemas['LastCheck'];
export type CheckState = Schemas['ClaimCheckState'];
/** The claims of an article: attached ones counted and listed, proposed ones waiting for a mark. */
export type ArticleClaims = Schemas['ClaimList'];

export type CheckStart =
  | { status: 'started'; jobId: string }
  | { status: 'no_connection'; detail: string }
  | { status: 'wait'; retryAfter: number; detail: string };

export async function listClaims(article: ArticleRef): Promise<ArticleClaims> {
  return unwrap(
    await api.GET('/projects/{project_id}/articles/{article_id}/claims', {
      params: { path: { project_id: article.projectId, article_id: article.articleId } },
    }),
  );
}

/** The claim with what happened to it, oldest first. */
export async function getClaim(article: ArticleRef, claimId: string): Promise<ClaimDetail> {
  return unwrap(
    await api.GET('/projects/{project_id}/articles/{article_id}/claims/{claim_id}', {
      params: { path: { project_id: article.projectId, article_id: article.articleId, claim_id: claimId } },
    }),
  );
}

/** Links a passage, or a whole file with a note, as the writer's own citation. Linking a passage again changes nothing. */
export async function attachEvidence(article: ArticleRef, claimId: string, evidence: NewEvidence): Promise<Claim> {
  return unwrap(
    await api.POST('/projects/{project_id}/articles/{article_id}/claims/{claim_id}/evidence', {
      params: { path: { project_id: article.projectId, article_id: article.articleId, claim_id: claimId } },
      body: evidence,
    }),
  );
}

export async function removeEvidence(article: ArticleRef, claimId: string, evidenceId: string): Promise<Claim> {
  return unwrap(
    await api.DELETE('/projects/{project_id}/articles/{article_id}/claims/{claim_id}/evidence/{evidence_id}', {
      params: { path: { project_id: article.projectId, article_id: article.articleId, claim_id: claimId, evidence_id: evidenceId } },
    }),
  );
}

/** Keeps the sentence as written; `other` needs a note. */
export async function resolveClaim(
  article: ArticleRef,
  claimId: string,
  resolution: { reason: ResolutionReason; note?: string | null },
): Promise<Claim> {
  return unwrap(
    await api.POST('/projects/{project_id}/articles/{article_id}/claims/{claim_id}/resolve', {
      params: { path: { project_id: article.projectId, article_id: article.articleId, claim_id: claimId } },
      body: resolution,
    }),
  );
}

export async function reopenClaim(article: ArticleRef, claimId: string): Promise<Claim> {
  return unwrap(
    await api.POST('/projects/{project_id}/articles/{article_id}/claims/{claim_id}/reopen', {
      params: { path: { project_id: article.projectId, article_id: article.articleId, claim_id: claimId } },
    }),
  );
}

/** Passages that may be evidence. Without `query` the claim's own words are searched for. */
export async function suggestEvidence(
  article: ArticleRef,
  claimId: string,
  query?: string,
): Promise<EvidenceCandidates> {
  return unwrap(
    await api.GET('/projects/{project_id}/articles/{article_id}/claims/{claim_id}/candidates', {
      params: {
        path: { project_id: article.projectId, article_id: article.articleId, claim_id: claimId },
        query: query ? { q: query } : {},
      },
    }),
  );
}

/**
 * Starts a check. A refusal the writer can act on comes back as a result:
 * there is no model connection (409), or checks are coming too fast (429).
 */
export async function checkClaims(
  article: ArticleRef,
  scope: CheckScope,
  claimIds?: readonly string[],
): Promise<CheckStart> {
  try {
    const started = unwrap(
      await api.POST('/projects/{project_id}/articles/{article_id}/claims/check', {
        params: { path: { project_id: article.projectId, article_id: article.articleId } },
        body: { scope, claim_ids: scope === 'claims' ? [...(claimIds ?? [])] : null },
      }),
    );
    return { status: 'started', jobId: started.job_id };
  } catch (failure) {
    if (isMissingConnection(failure)) return { status: 'no_connection', detail: failure.detail };
    if (failure instanceof ApiError && failure.status === 429) {
      return { status: 'wait', retryAfter: failure.retryAfter ?? 1, detail: failure.detail };
    }
    throw failure;
  }
}

/** Drops a claim the server proposed that the writer will not see marked; refused for any other claim. */
export async function discardClaim(article: ArticleRef, claimId: string): Promise<void> {
  unwrap(
    await api.DELETE('/projects/{project_id}/articles/{article_id}/claims/{claim_id}', {
      params: { path: { project_id: article.projectId, article_id: article.articleId, claim_id: claimId } },
    }),
  );
}
