import { McpServer } from '@modelcontextprotocol/sdk/server/mcp.js';
import { BaseTool } from './base.js';
import { FdaInfoTool } from './fda-info.js';
import { ResolveDrugTool } from './resolve-drug.js';
import { GetLabelSectionsTool, CompareLabelsTool } from './label-tools.js';
import { SummariseAdverseEventsTool } from './faers-summary.js';
import { GetApprovalHistoryTool } from './approval-history.js';
import { Registry } from '../utils/registry.js';
import { settingsManager } from '../config/settings.js';

export interface ToolRegistry {
  tools: Map<string, BaseTool>;
  register(tool: BaseTool): void;
  registerAll(server: McpServer): void;
  get(name: string): BaseTool | undefined;
  getStats(): Record<string, unknown>;
  clearCaches(requestId?: string): void;
}

export class FdaToolRegistry extends Registry<BaseTool> implements ToolRegistry {
  readonly tools = this.entries;

  constructor() {
    super([
      new FdaInfoTool(),
      new ResolveDrugTool(),
      new GetLabelSectionsTool(),
      new CompareLabelsTool(),
      new SummariseAdverseEventsTool(),
      new GetApprovalHistoryTool()
    ]);
  }

  getStats() {
    const tools = Object.fromEntries([...this.tools].map(([name, tool]) => [
      name, 'getStats' in tool && typeof tool.getStats === 'function'
        ? tool.getStats() : { name, description: tool.getDescription() }
    ]));
    return { toolCount: this.tools.size, tools };
  }
}

export const toolRegistry = new FdaToolRegistry();
export { BaseTool, FdaInfoTool, ResolveDrugTool, GetLabelSectionsTool, CompareLabelsTool, SummariseAdverseEventsTool, GetApprovalHistoryTool };

export async function registerDefaultTools(server: McpServer) {
  if (settingsManager.getEnabledTools().includes('fda_info')) toolRegistry.registerAll(server);
}
