/** Purpose: the state and progress stream of background jobs, for the screens that start one (checks, drafts, exports). */
import type { components } from '@contracts/api-types';

import { api, unwrap } from './client';

export { subscribeToJob, type JobEvent } from './client';

export type Job = components['schemas']['JobOut'];
export type JobStatus = components['schemas']['JobStatus'];

/** Purpose: what a job has come to, for a screen opened after its stream ended. */
export async function getJob(jobId: string): Promise<Job> {
  return unwrap(await api.GET('/jobs/{job_id}', { params: { path: { job_id: jobId } } }));
}
