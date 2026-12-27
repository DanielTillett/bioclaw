/**
 * Base resource class for FDA MCP Server
 * Resources provide context and data for users or AI models
 */

import { McpServer } from '@modelcontextprotocol/sdk/server/mcp.js';

export interface ResourceContent {
  uri: string;
  mimeType: string;
  text?: string;
  blob?: Uint8Array;
  metadata?: Record<string, unknown>;
}

/**
 * Abstract base class for all FDA MCP resources
 */
export abstract class BaseResource {
  constructor(
    protected resourceUri: string,
    protected name: string,
    protected description: string,
    protected mimeType = 'text/plain'
  ) {}

  abstract getContent(params?: Record<string, unknown>): Promise<ResourceContent>;

  register(server: McpServer) {
    const read = async (url: URL) => {
      const { mimeType, text, blob } = await this.getContent();
      const body = blob === undefined ? { text: text ?? '' } : { blob: Buffer.from(blob).toString('base64') };
      return { contents: [{ uri: url.href, mimeType, ...body }] };
    };
    const metadata = { title: this.name, description: this.description, mimeType: this.mimeType };
    if (typeof server.registerResource === 'function') {
      server.registerResource(this.name, this.resourceUri, metadata, read);
    } else {
      server.resource(this.name, this.resourceUri, metadata, read);
    }
  }

  getUri() { return this.resourceUri; }
  getName() { return this.name; }
  getDescription() { return this.description; }
  getMimeType() { return this.mimeType; }
}
