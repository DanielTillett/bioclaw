// Keep optional service credentials out of the general SDK environment.
export function splitServerEnv(
  environment: NodeJS.ProcessEnv,
  secrets: Record<string, string> = {},
) {
  const {
    OPENALEX_API_KEY,
    OPENALEX_MAILTO,
    COSMIC_EMAIL,
    COSMIC_PASSWORD,
    NCBI_EMAIL,
    FRED_API_KEY,
    ...sdkEnv
  } = {
    ...environment,
    ...secrets,
  };
  const openalexEnv: Record<string, string> = {};
  if (OPENALEX_API_KEY) openalexEnv.OPENALEX_API_KEY = OPENALEX_API_KEY;
  if (OPENALEX_MAILTO) openalexEnv.OPENALEX_MAILTO = OPENALEX_MAILTO;
  const cosmicEnv: Record<string, string> = {};
  if (COSMIC_EMAIL && COSMIC_PASSWORD) {
    cosmicEnv.COSMIC_EMAIL = COSMIC_EMAIL;
    cosmicEnv.COSMIC_PASSWORD = COSMIC_PASSWORD;
  }
  const ncbiEnv: Record<string, string> = {};
  if (NCBI_EMAIL) ncbiEnv.NCBI_EMAIL = NCBI_EMAIL;
  const financialsEnv: Record<string, string> = {};
  if (FRED_API_KEY) financialsEnv.FRED_API_KEY = FRED_API_KEY;
  const secEnv: Record<string, string> = {};
  // The public EDGAR contact is also needed by Python skills and their child servers.
  if (sdkEnv.SEC_USER_AGENT) secEnv.SEC_USER_AGENT = sdkEnv.SEC_USER_AGENT;
  return { sdkEnv, openalexEnv, cosmicEnv, ncbiEnv, financialsEnv, secEnv };
}
