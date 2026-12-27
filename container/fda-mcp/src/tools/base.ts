import { z } from 'zod';
import { CallToolResult } from '@modelcontextprotocol/sdk/types.js';
import { McpServer } from '@modelcontextprotocol/sdk/server/mcp.js';
import { ToolExecutionResult } from '../types/index.js';
import { createRequestId, sanitizeError } from '../types/schemas.js';


export interface ToolProgress {
  requestId: string;
  stage: string;
  progress: number; // 0-100
  message: string;
  timestamp: string;
  details?: Record<string, unknown>;
}


export interface CancellationToken {
  isCancelled: boolean;
  reason?: string;
  signal: AbortSignal;
  cancel(reason?: string): void;
}

export class ToolCancellationToken implements CancellationToken {
  private readonly controller = new AbortController();
  readonly signal: AbortSignal;
  constructor(parent?: AbortSignal) {
    this.signal = parent ? AbortSignal.any([parent, this.controller.signal]) : this.controller.signal;
  }
  get isCancelled() { return this.signal.aborted; }
  get reason() {
    if (!this.isCancelled) return undefined;
    if (!this.controller.signal.aborted) return 'Client cancelled request';
    return typeof this.signal.reason === 'string' ? this.signal.reason : undefined;
  }
  cancel(reason?: string) { if (!this.isCancelled) this.controller.abort(reason); }
}

export function checkCancellation(token?: CancellationToken) {
  if (token?.isCancelled) throw new Error(`Operation cancelled: ${token.reason || 'No reason provided'}`);
}

export abstract class BaseTool<TParams = unknown> {
  constructor(protected toolName: string, protected description: string, protected schema: z.ZodSchema) {}

  getName() { return this.toolName; }
  getDescription() { return this.description; }

  register(server: McpServer) {
    // Expose the object fields to MCP and apply refinements on execution.
    let schema = this.schema;
    while (schema instanceof z.ZodEffects) schema = schema.innerType();
    server.tool(this.toolName, this.description, schema instanceof z.ZodObject ? schema.shape : {}, {
      readOnlyHint: true, destructiveHint: false, idempotentHint: true, openWorldHint: true
    }, (args: unknown, extra?: { signal?: AbortSignal }) => this.safeExecute(args, extra?.signal));
  }

  protected validateParams(params: unknown): TParams {
    const parsed = this.schema.safeParse(params);
    if (parsed.success) return parsed.data;
    const validationErrors = parsed.error.issues.map(issue =>
      [issue.path.join('.'), issue.message].filter(Boolean).join(': '));
    throw Object.assign(new Error(`MCP schema validation failed: ${validationErrors.join(', ')}`), {
      code: 'INVALID_PARAMS', data: { validationErrors, receivedParams: params, toolName: this.toolName }
    });
  }

  protected abstract execute(params: TParams, requestId: string, token?: CancellationToken): Promise<ToolExecutionResult>;

  private async safeExecute(params: unknown, parent?: AbortSignal): Promise<CallToolResult> {
    const requestId = createRequestId();
    const started = Date.now();
    const token = new ToolCancellationToken(parent);
    const report = (stage: string, progress: number, message: string, details?: Record<string, unknown>) =>
      this.reportProgress(requestId, { requestId, stage, progress, message, details, timestamp: new Date().toISOString() });
    try {
      const validated = this.validateParams(params);
      report('validation', 10, 'Parameters validated');
      checkCancellation(token);
      report('executing', 20, 'Starting tool execution');
      const result = await this.execute(validated, requestId, token);
      checkCancellation(token);
      const executionTime = Date.now() - started;
      report('completed', 100, 'Tool execution completed', { executionTime });
      if (result.success && result.data) return this.formatSuccessResponse(result.data, { executionTime, requestId, cancelled: false });
      return this.formatErrorResponse(result.error?.error || 'Tool execution failed', result.error?.code, requestId);
    } catch (error) {
      const { message, code } = sanitizeError(error);
      const cancelled = token.isCancelled || /cancelled|aborted/i.test(message);
      if (cancelled) report('cancelled', -1, 'Operation cancelled', { reason: token.reason });
      return this.formatErrorResponse(message, code || (cancelled ? 'OPERATION_CANCELLED' : 'EXECUTION_ERROR'), requestId);
    }
  }

  protected reportProgress(requestId: string, { stage, progress, message }: ToolProgress) {
    this.log('debug', 'Tool progress update', { requestId, stage, progress, message });
  }

  protected log(level: 'info' | 'error' | 'warn' | 'debug', message: string, data?: Record<string, unknown>) {
    process.stderr.write(JSON.stringify({ timestamp: new Date().toISOString(), level, tool: this.toolName, message, data }) + '\n');
  }

  protected formatSuccessResponse(data: Record<string, unknown>,
    metadata?: { executionTime: number; requestId: string; cancelled?: boolean }): CallToolResult {
    const text = JSON.stringify({ success: true, data, metadata: {
      ...metadata, tool: this.toolName, timestamp: new Date().toISOString(), mcpSpecVersion: '2025-06-18'
    } });
    return { content: [{ type: 'text', text }] };
  }

  protected formatErrorResponse(error: string, code?: string, requestId?: string): CallToolResult {
    const text = JSON.stringify({ success: false, error, code, requestId });
    return { isError: true, content: [{ type: 'text', text }] };
  }
}
