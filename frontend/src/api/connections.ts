/** The signed-in person's model connection: read, save, test and remove. */
import type { components } from '@contracts/api-types';

import { api, ApiError, unwrap } from './client';

type Schemas = components['schemas'];

export type ApiTypeOption = Schemas['ApiTypeOut'];
export type ModelConnection = Schemas['ModelConnectionOut'];
export type ConnectionReport = Schemas['ConnectionReportOut'];
export type ConnectionCheck = Schemas['CheckOut'];
export type CheckStatus = Schemas['CheckStatus'];
export type CheckName = Schemas['CheckName'];
export type ConnectionTest = Schemas['ConnectionTestOut'];
export type ConnectionSave = Schemas['SaveConnectionRequest'];
/** What a test is asked about: the form without the id of an earlier test. */
export type ConnectionSettings = Omit<ConnectionSave, 'test_id'>;

/** Whether a failure says that the writer has no model connection: the server names the field `connection`, whatever its words. */
export const isMissingConnection = (failure: unknown): failure is ApiError => failure instanceof ApiError && failure.status === 409 && failure.field === 'connection';

export async function listApiTypes(): Promise<ApiTypeOption[]> {
  return unwrap(await api.GET('/settings/api-types'));
}

/** The connection, or `null` before one is saved. */
export async function getModelConnection(): Promise<ModelConnection | null> {
  return unwrap(await api.GET('/settings/model-connection')).connection;
}

/** The endpoint is not contacted; the answer is the connection as stored, never with its key. */
export async function saveModelConnection(connection: ConnectionSave): Promise<ModelConnection> {
  return unwrap(await api.PUT('/settings/model-connection', { body: connection }));
}

export async function deleteModelConnection(): Promise<void> {
  unwrap(await api.DELETE('/settings/model-connection'));
}

/** A few small requests to the endpoint; against an endpoint that hangs it can take several minutes. A failed test is still an answer: its report says what failed. */
export async function testModelConnection(settings: ConnectionSettings): Promise<ConnectionTest> {
  return unwrap(await api.POST('/settings/model-connection/test', { body: settings }));
}
