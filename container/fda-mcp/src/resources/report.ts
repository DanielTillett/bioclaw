import type { BaseResource, ResourceContent } from './base.js';
import type { FdaApiClient } from '../api/client.js';

type Metadata = Record<string, unknown>;

export function compactReport(
  resource: BaseResource, data: object, dataFreshness: string, metadata: Metadata, generatedAt: string
): ResourceContent {
  const text = JSON.stringify(data);
  return {
    uri: resource.getUri(),
    mimeType: resource.getMimeType(),
    text,
    metadata: { generatedAt, dataFreshness, contentSize: text.length, ...metadata },
  };
}

export function report(
  resource: BaseResource, data: object, freshness: string, metadata: Metadata = {}
): ResourceContent {
  // Indented reports also expose the size of the compact payload.
  const content = compactReport(resource, data, freshness, metadata, new Date().toISOString());
  return { ...content, text: JSON.stringify(data, null, 2) };
}

export function query(
  client: FdaApiClient, endpoint: string, params: Record<string, string>, requestId: string
): ReturnType<FdaApiClient['rawQuery']> {
  return client.rawQuery(endpoint, new URLSearchParams(params), requestId, { timeout: 15_000 });
}

export function isoDate(raw: string) {
  return `${raw.slice(0, 4)}-${raw.slice(4, 6)}-${raw.slice(6, 8)}`;
}
