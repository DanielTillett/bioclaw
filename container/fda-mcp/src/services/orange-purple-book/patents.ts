import type { PatentCliffAnalysis, PatentExclusivityResult } from '../../types/orange-purple-book/index.js';

const year = 365.25 * 86_400_000;
type Patent = Required<PatentCliffAnalysis['patents'][number]>;
type Exclusivity = PatentCliffAnalysis['exclusivity'][number];

function chronological(a: { expires: string }, b: { expires: string }) {
  return Date.parse(a.expires) - Date.parse(b.expires);
}

export function patentSummary(records: PatentExclusivityResult[], yearsAhead: number) {
  const now = Date.now();
  const patents = new Map<string, Patent>();
  const exclusivity = new Map<string, Exclusivity>();
  for (const record of records) {
    for (const row of record.patents) {
      const { applNo, patentNo: no, patentExpireDate: expires, patentUseCode, productNo } = row;
      if (row.delistFlag?.trim() || !(Date.parse(expires) > now)) continue;
      const key = `${applNo}|${no}|${expires}`;
      const item: Patent = patents.get(key) ?? {
        applNo, no, expires, use: '', useCodes: [], productNos: [],
        drugSubstanceFlag: row.drugSubstanceFlag || '', drugProductFlag: row.drugProductFlag || '',
      };
      if (patentUseCode && !item.useCodes.includes(patentUseCode)) item.useCodes.push(patentUseCode);
      if (productNo && !item.productNos.includes(productNo)) item.productNos.push(productNo);
      if (row.drugSubstanceFlag === 'Y') item.drugSubstanceFlag = 'Y';
      if (row.drugProductFlag === 'Y') item.drugProductFlag = 'Y';
      patents.set(key, item);
    }
    for (const { applNo, exclusivityCode: code, exclusivityDate: expires } of record.exclusivity) {
      if (Date.parse(expires) > now) exclusivity.set(`${applNo}|${code}|${expires}`, { applNo, code, expires });
    }
  }

  // The display window must not affect the latest listed expiry.
  const active = [...patents.values()].sort(chronological);
  const rights = [...exclusivity.values()].sort(chronological);
  const latestListedExpiry = [...active, ...rights].sort(chronological).at(-1)?.expires ?? null;
  const within = ({ expires }: { expires: string }) => yearsAhead <= 0 || Date.parse(expires) <= now + yearsAhead * year;
  return {
    patentCliffAnalysis: {
      nextExpiration: active[0]?.expires ?? null,
      allPatentsExpire: active.at(-1)?.expires ?? null,
      exclusivityExpires: rights.at(-1)?.expires ?? null,
      latestListedExpiry,
      genericEntryEstimate: latestListedExpiry,
      yearsUntilLOE: latestListedExpiry ? Math.round(10 * (Date.parse(latestListedExpiry) - now) / year) / 10 : null,
      disclaimer: 'Reflects latest active non-delisted Orange Book patent or exclusivity expiration across matched NDA(s). Does not account for patent litigation, settlements, licenses, or Paragraph IV challenges.',
    },
    patents: active.filter(within).map(item => ({ ...item, use: item.useCodes.join(', ') })),
    exclusivity: rights.filter(within),
  };
}
