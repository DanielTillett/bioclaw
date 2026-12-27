#!/usr/bin/env node
import { StdioServerTransport } from '@modelcontextprotocol/sdk/server/stdio.js';
import { fdaMcpServer as server } from './servers/fda-mcp.js';
import { logger } from './logging/index.js';

async function stop(code: number, cause?: unknown) {
  if (cause) logger.error('FDA MCP Server failed', cause instanceof Error ? cause : new Error(String(cause)));
  try {
    await server.shutdown();
  } catch (error) {
    process.stderr.write(`Shutdown error: ${error}\n`);
    code = 1;
  }
  process.exit(code);
}

// Only the executable owns process-wide signal handlers.
process.once('SIGINT', () => stop(0));
process.once('SIGTERM', () => stop(0));
process.once('uncaughtException', error => stop(1, error));
process.once('unhandledRejection', reason => stop(1, reason));

try {
  await server.initialize();
  await server.getServer().connect(new StdioServerTransport());
  process.stderr.write(`FDA MCP Server v${server.getVersion()} running on stdio\n`);
} catch (error) {
  await stop(1, error);
}
