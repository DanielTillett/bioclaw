import { readFileSync } from 'node:fs';
import type { PurpleBookBiologic } from '../../types/orange-purple-book/index.js';

export function parseCsv(text: string): string[][] {
  const rows: string[][] = [];
  let row: string[] = [];
  let quoted = false;
  let value = '';
  for (let i = text.startsWith('\uFEFF') ? 1 : 0; i < text.length; i++) {
    const char = text[i];
    if (char === '"') {
      if (quoted && text[i + 1] === '"') {
        value += '"';
        i++;
      } else quoted = !quoted;
    } else if (quoted || !',\r\n'.includes(char)) {
      value += char;
    } else {
      row.push(value.trim());
      value = '';
      if (char === ',') continue;
      rows.push(row);
      row = [];
      if (char === '\r' && text[i + 1] === '\n') i++;
    }
  }
  if (row.length || value) rows.push([...row, value.trim()]);
  return rows;
}

function normalise(header: string) {
  return header.toLowerCase().replace(/[^a-z0-9]+/g, ' ').trim();
}

function present(value: string) {
  return /^n\/a$/i.test(value) ? '' : value;
}

export function parsePurpleBookCsvText(text: string): PurpleBookBiologic[] {
  const rows = parseCsv(text);
  // The earlier table contains only monthly changes.
  let start = rows.length;
  let columns: string[] = [];
  while (start) {
    columns = rows[--start].map(normalise);
    if (columns.includes('bla number') && columns.includes('proprietary name')) break;
  }
  if (!columns.includes('bla number') || !columns.includes('proprietary name')) {
    throw new Error('Purple Book CSV is missing expected header row (BLA Number, Proprietary Name)');
  }

  const records: PurpleBookBiologic[] = [];
  for (const row of rows.slice(start + 1)) {
    const read = (...names: string[]) => {
      for (const name of names) {
        const value = row[columns.indexOf(name)];
        if (value) return value;
      }
      return '';
    };
    const blaNumber = read('bla number');
    if (row.length < 4 || !blaNumber || blaNumber.toLowerCase() === 'bla number') continue;

    const applicant = read('applicant');
    const licenseType = read('license type', 'bla type');
    const approval = read('inter approval date', 'interchangeable approval date');
    const first = read('first interchangeable exclusivity exp date', 'first interchangeable exclusivity');
    const proper = present(read('ref product proper name', 'reference product proper name'));
    const brand = present(read('ref product proprietary name', 'reference product proprietary name'));
    const interchangeable = /interchangeable/i.test(licenseType) || present(approval) || present(first);
    const similar = interchangeable || /351\(k\)|biosimilar/i.test(licenseType) || proper || brand;
    records.push({
      blaNumber, licenseType, applicant, applicantFullName: applicant,
      productNumber: read('product number'),
      productPresentation: read('product presentation'),
      properName: read('proper name'),
      proprietaryName: read('proprietary name'),
      dateOfLicensure: read('date of first licensure', 'approval date'),
      licensureStatus: read('licensure', 'licensure status'),
      marketingStatus: read('marketing status'),
      strength: read('strength'),
      dosageForm: read('dosage form'),
      routeOfAdministration: read('route of administration'),
      referenceProduct: '',
      referenceProductProperName: proper,
      referenceProductProprietaryName: brand,
      biosimilar: similar ? 'Yes' : 'No',
      interchangeable: interchangeable ? 'Yes' : 'No',
      interchangeableDate: approval || first,
      exclusivityExpirationDate: read('exclusivity expiration date'),
      orphanExclusivity: read('orphan exclusivity exp date', 'orphan exclusivity'),
      pediatricExclusivity: '',
    });
  }
  if (!records.length) throw new Error('Purple Book CSV parsed zero biologic records');
  return records;
}

export function parsePurpleBook(csvPath: string) {
  return parsePurpleBookCsvText(readFileSync(csvPath, 'utf8'));
}
