// Preserve literal option values, including negative chat IDs and names starting with a dash.
export function options(args: string[], ...valueFlags: string[]) {
  const flags = new Set<string>();
  const values = new Map<string, string>();
  for (let i = 0; i < args.length; i++) {
    const key = args[i];
    if (valueFlags.includes(key)) {
      values.set(key, args[++i] ?? '');
    } else {
      flags.add(key);
    }
  }
  return { flags, values };
}
