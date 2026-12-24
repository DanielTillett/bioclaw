type ToolResponse = {
  error?: { message: string };
  result?: { isError?: boolean; content?: { text?: string }[] };
};

export function decodeToolResult(response: ToolResponse): unknown {
  if (response.error) throw new Error(response.error.message);
  const text = response.result?.content?.[0]?.text;
  if (response.result?.isError || !text?.trim())
    throw new Error(text || 'Missing MCP output');
  let value;
  try {
    value = JSON.parse(text);
  } catch {
    return text;
  }
  if (value?.error || value?.errors?.length || value?.success === false) {
    throw new Error(
      String(value.error || value.errors?.[0]?.message || 'Lookup failed'),
    );
  }
  return value;
}

export function checkTrials(
  value: unknown,
  filters: Record<string, string | number>,
  expected: RegExp,
) {
  if (typeof value !== 'string') throw new Error('Missing trial report');
  const [header, ...studies] = value.split(/^### \d+\. NCT\d{8}\b/m);
  if (!studies.length || studies.length > Number(filters.pageSize))
    throw new Error('Incorrect trial count');
  for (const [field, filter] of Object.entries(filters)) {
    if (!header.split('\n').includes('- ' + field + ': ' + filter))
      throw new Error('Missing filter ' + field);
  }
  if (!studies.every((study) => expected.test(study)))
    throw new Error('Unrelated trial result');
}
