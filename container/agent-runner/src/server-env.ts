// Only the OpenAlex subprocess needs its contact and API credentials.
export function splitServerEnv(
  environment: NodeJS.ProcessEnv,
  secrets: Record<string, string> = {},
) {
  const { OPENALEX_API_KEY, OPENALEX_MAILTO, ...sdkEnv } = {
    ...environment,
    ...secrets,
  };
  const openalexEnv: Record<string, string> = {};
  if (OPENALEX_API_KEY) openalexEnv.OPENALEX_API_KEY = OPENALEX_API_KEY;
  if (OPENALEX_MAILTO) openalexEnv.OPENALEX_MAILTO = OPENALEX_MAILTO;
  return { sdkEnv, openalexEnv };
}
