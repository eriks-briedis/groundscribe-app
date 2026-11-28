/** Background jobs: their state, and their progress stream. */
import type { components } from '@contracts/api-types';

import { api, unwrap } from './client';

export { subscribeToJob, type JobEvent } from './client';

export type Job = components['schemas']['JobOut'];
export type JobStatus = components['schemas']['JobStatus'];

export async function getJob(jobId: string): Promise<Job> {
  return unwrap(await api.GET('/jobs/{job_id}', { params: { path: { job_id: jobId } } }));
}
