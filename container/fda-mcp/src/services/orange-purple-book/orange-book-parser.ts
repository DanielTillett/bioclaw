import AdmZip from 'adm-zip';
import type { OrangeBookProduct, OrangeBookPatent, OrangeBookExclusivity } from '../../types/orange-purple-book/index.js';

export function extractOrangeBookZip(zipPath: string) {
  const entries = new AdmZip(zipPath).getEntries();
  function read(name: string) {
    const file = entries.find(entry => entry.name.toLowerCase() === name);
    const text = file?.getData().toString('utf8');
    if (!text) throw new Error('Orange Book ZIP is missing required files');
    return text;
  }
  return {
    productsText: read('products.txt'),
    patentsText: read('patent.txt'),
    exclusivityText: read('exclusivity.txt'),
  };
}

function records<T>(text: string, width: number, decode: (fields: string[]) => T): T[] {
  const result: T[] = [];
  const [, ...lines] = text.trimStart().split(/\r?\n/);
  for (const line of lines) {
    const fields = line.split('~');
    if (fields.length >= width) result.push(decode(fields.map(field => field.trim())));
  }
  return result;
}

export function parseProducts(text: string): OrangeBookProduct[] {
  return records(text, 14, ([ingredient, form, tradeName, applicant, strength, applType, applNo,
    productNo, teCode, approvalDate, rld, rs, type, applicantFullName]) => {
    const [dosageForm, ...routes] = form.split(';');
    return {
      ingredient, dosageForm, route: routes.join(';'), tradeName, applicant, strength,
      applType, applNo, productNo, teCode, approvalDate, rld, rs, type, applicantFullName,
    } as OrangeBookProduct;
  });
}

export function parsePatents(text: string): OrangeBookPatent[] {
  return records(text, 10, ([applType, applNo, productNo, patentNo, patentExpireDate,
    drugSubstanceFlag, drugProductFlag, patentUseCode, delistFlag, submissionDate]) => ({
    applType, applNo, productNo, patentNo, patentExpireDate, drugSubstanceFlag, drugProductFlag,
    patentUseCode, delistFlag, submissionDate,
  } as OrangeBookPatent));
}

export function parseExclusivity(text: string): OrangeBookExclusivity[] {
  return records(text, 5, ([applType, applNo, productNo, exclusivityCode, exclusivityDate]) =>
    ({ applType, applNo, productNo, exclusivityCode, exclusivityDate } as OrangeBookExclusivity));
}

export function parseOrangeBook(zipPath: string) {
  const data = extractOrangeBookZip(zipPath);
  return {
    products: parseProducts(data.productsText),
    patents: parsePatents(data.patentsText),
    exclusivity: parseExclusivity(data.exclusivityText),
  };
}
