type ServiceEnv = Record<string, string>;

export function splitServerEnv(
  environment: NodeJS.ProcessEnv,
  secrets: Record<string, string> = {},
) {
  const sdkEnv = { ...environment, ...secrets };

  // Remove even empty or incomplete service settings from the SDK copy.
  function extract(...keys: string[]): ServiceEnv {
    const settings: ServiceEnv = {};
    for (const key of keys) {
      const value = sdkEnv[key];
      delete sdkEnv[key];
      if (value) settings[key] = value;
    }
    return settings;
  }

  const openalexEnv = extract('OPENALEX_API_KEY', 'OPENALEX_MAILTO');
  const ncbiEnv = extract('NCBI_EMAIL');
  const financialsEnv = extract('FRED_API_KEY');
  const cosmic = extract('COSMIC_EMAIL', 'COSMIC_PASSWORD');
  const patentsEnv = extract('USPTO_API_KEY');
  const cloud = extract(
    'PATENTS_GOOGLE_CLOUD_PROJECT',
    'PATENTS_GOOGLE_APPLICATION_CREDENTIALS',
    'PATENTS_BIGQUERY_MAX_BYTES_BILLED',
  );
  if (cloud.PATENTS_GOOGLE_CLOUD_PROJECT) {
    for (const [key, value] of Object.entries(cloud)) {
      patentsEnv[key.slice('PATENTS_'.length)] = value;
    }
  }

  // Python skills also need the public EDGAR contact.
  const secEnv: ServiceEnv = {};
  if (sdkEnv.SEC_USER_AGENT) secEnv.SEC_USER_AGENT = sdkEnv.SEC_USER_AGENT;
  const cosmicEnv: ServiceEnv =
    cosmic.COSMIC_EMAIL && cosmic.COSMIC_PASSWORD ? cosmic : {};
  return {
    sdkEnv,
    openalexEnv,
    cosmicEnv,
    ncbiEnv,
    financialsEnv,
    secEnv,
    patentsEnv,
  };
}
