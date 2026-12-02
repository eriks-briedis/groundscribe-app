// The demo project of the README screenshots. Everything here is invented placeholder material.
export const PROJECT = 'Retrieval evaluation notes';

export const EVAL_RUN_NOTES = `# Eval run notes: retrieval-v2

Suite: retrieval-v2, 12 questions (8 single-hop, 4 multi-hop).
Index: the new index, rebuilt on 11 March. Reranker: off for run 1, on for run 2.

## Run 1 (12 March, reranker off)

On the new index 8 of 12 tests passed.
Failed: Q3, Q5, Q8, Q9. All four failures are multi-hop questions that need two documents.
All eight single-hop questions passed.
Median latency was 412 ms per query, up from 380 ms on the old index.

## Run 2 (14 March, reranker on)

10 of 12 tests passed. Q5 and Q9 still failed; both are multi-hop.
Median latency was 507 ms per query.

## Open items

- Q5 and Q9 need a third document; check whether the pool of 40 candidates ever contains it.
- Re-run on the old index with the same questions for a like-for-like comparison.
`;

export const DESIGN_NOTES = `# Reranker design notes

## Current setup

First-stage retrieval returns the top candidates by vector similarity. A cross-encoder reranker rescores them and keeps the top 8 for the prompt.

## Change on 13 March

The candidate pool was raised from 20 to 40. A larger pool gives multi-hop questions a better chance of having both documents among the candidates.
Cost: the reranker adds about 95 ms per query at a pool of 40.

## Not changed

Chunk size stays at 512 tokens. The reranker's score threshold is unchanged.
`;

const rows = [
  ['Q1', 'single-hop', 1, 'yes', 371, 1],
  ['Q2', 'single-hop', 1, 'yes', 398, 1],
  ['Q3', 'multi-hop', 2, 'no', 455, 9],
  ['Q4', 'single-hop', 1, 'yes', 362, 1],
  ['Q5', 'multi-hop', 3, 'no', 502, 14],
  ['Q6', 'single-hop', 1, 'yes', 405, 2],
  ['Q7', 'single-hop', 1, 'yes', 419, 1],
  ['Q8', 'multi-hop', 2, 'no', 433, 7],
  ['Q9', 'multi-hop', 3, 'no', 488, 12],
  ['Q10', 'single-hop', 1, 'yes', 385, 1],
  ['Q11', 'single-hop', 1, 'yes', 426, 3],
  ['Q12', 'single-hop', 1, 'yes', 391, 1],
];
export const RESULTS_CSV = ['question,type,hops,passed,latency_ms,top_rank', ...rows.map((r) => r.join(',')), ''].join('\n');

export const DRAFT_1 = `# Notes on a failed retrieval eval

We moved our retrieval suite to the new index last week and expected a routine comparison. The headline number looked acceptable, and that is exactly why it was easy to miss what had gone wrong.

## What the run showed

On the new index 8 of 12 tests passed, with the reranker switched off. All four failures were multi-hop questions, the kind that need two documents to answer. Every single-hop question passed. The median latency fell to 310 ms per query, which is the one part of the run that went well. The index holds about 120,000 chunks.

## Why the pass rate hid the problem

Two thirds of the questions passing reads as a middling result, not a broken one. The failures were all of one kind, and a single pass rate averaged that away. I read the run as a retrieval problem rather than a model problem, though the run alone cannot show that.

## What we will do next

We will switch the reranker on and rerun the suite before changing anything else. Then we will compare the two runs question by question rather than by pass rate.
`;

export const DRAFT_2 = `# What we changed in the reranker

After the first run failed on multi-hop questions, we looked at the reranker before touching anything else.

## The change

We raised the candidate pool from 20 to 40. The reranker still keeps the top 8 passages for the prompt, so the prompt stays the same size. At a pool of 40 the reranker adds about 95 ms to each query. The reranker was trained on 2 million query pairs.

## What the second run showed

10 of 12 tests passed on the second run. Q5 and Q9, both multi-hop questions, still failed. The median latency rose to 507 ms per query, which is the price of the larger pool.

## The questions that still fail
`;

export const DRAFT_3 = `# A checklist for reading an eval run

## Before the numbers

Check which index and which reranker setting the run used. Check how many questions the suite has and how they split between single-hop and multi-hop.

## After the numbers

Read the failures one by one before reading the pass rate. [TODO: add the threshold we use to call a run a regression]
`;

export const POINTERS_1 = `The pass rate hid the failure that mattered: every multi-hop question failed while every single-hop question passed.
Say what the run was, what failed, and why one number averaged it away. Close with what we do next.`;
export const NOTES_1 = `I first read 8 of 12 as a middling result and moved on. I read it as a retrieval problem, not a model problem.`;
export const POINTERS_2 = `What we changed in the reranker after the first run, the candidate pool and its cost, and what the second run showed. End with the per-question results.`;
export const POINTERS_3 = `A short checklist for reading an eval run: what to check before the numbers and after them.`;
