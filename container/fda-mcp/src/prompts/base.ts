/**
 * Base prompt class with hybrid registration for FDA MCP Server
 */

import { z } from 'zod';
import { McpServer } from '@modelcontextprotocol/sdk/server/mcp.js';
import {
  type GetPromptResult,
  ListPromptsRequestSchema,
  GetPromptRequestSchema
} from '@modelcontextprotocol/sdk/types.js';
import {
  PromptExecutionResult,
  LegacyPromptSchema
} from '../types/index.js';
import { createRequestId, sanitizeError } from '../types/schemas.js';

type PromptArgs = Record<string, z.ZodString | z.ZodOptional<z.ZodString>>;
const promptInstances = new WeakMap<McpServer['server'], Map<string, BasePrompt>>();

/**
 * Abstract base class for all FDA MCP prompts with hybrid registration
 */
export abstract class BasePrompt<TParams = unknown> {
  constructor(protected promptName: string, protected description: string, protected argsSchema: PromptArgs) {}

  getName() { return this.promptName; }
  getDescription() { return this.description; }

  getLegacyPromptSchema(): LegacyPromptSchema {
    const args = Object.entries(this.argsSchema).map(([name, field]) => ({
      name, description: field.description || `${name} parameter`, required: !field.isOptional()
    }));
    return { name: this.promptName, description: this.description, arguments: args };
  }

  register(server: McpServer) {
    if (typeof server.registerPrompt === 'function') {
      const execute = async (args: unknown): Promise<GetPromptResult> => ({ ...await this.safeExecute(args) });
      server.registerPrompt(this.promptName, { description: this.description, argsSchema: this.argsSchema }, execute);
      return;
    }

    // Older MCP servers share a single pair of handlers per connection.
    const sdk = server.server;
    if (!sdk) return;
    if (!promptInstances.has(sdk)) {
      const prompts = new Map<string, BasePrompt>();
      sdk.setRequestHandler(ListPromptsRequestSchema, () => ({
        prompts: Array.from(prompts.values(), prompt => prompt.getLegacyPromptSchema())
      }));
      sdk.setRequestHandler(GetPromptRequestSchema, async ({ params }) => {
        const prompt = prompts.get(params.name);
        if (!prompt) throw new Error(`Prompt not found: ${params.name}`);
        return { ...await prompt.safeExecute(params.arguments ?? {}) };
      });
      promptInstances.set(sdk, prompts);
    }
    promptInstances.get(sdk)?.set(this.promptName, this);
  }

  protected abstract execute(params: TParams, requestId: string): Promise<PromptExecutionResult>;

  protected validateParams(params: unknown): TParams {
    if (!params || typeof params !== 'object') throw new Error('Parameters must be an object');
    const result = z.object(this.argsSchema).safeParse(params);
    if (result.success) return result.data as TParams;
    const [issue] = result.error.issues;
    throw new Error(`Parameter '${issue.path[0]}' validation failed: ${issue.message}`);
  }

  private async safeExecute(params: unknown) {
    try {
      return await this.execute(this.validateParams(params), createRequestId());
    } catch (error) {
      const { message } = sanitizeError(error);
      return this.createPromptResult(
        `Error in ${this.promptName}: ${message}`,
        `Error executing prompt "${this.promptName}": ${message}`
      );
    }
  }

  protected createPromptResult(description: string, text: string): PromptExecutionResult {
    return { description, messages: [{ role: 'user', content: { type: 'text', text } }] };
  }

  protected log(level: 'info' | 'error' | 'warn' | 'debug', message: string, data?: unknown) {
    process.stderr.write(JSON.stringify({ timestamp: new Date().toISOString(), level, prompt: this.promptName, message, data }) + '\n');
  }
}
