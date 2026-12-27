import { DatabaseSync } from 'node:sqlite';
import fs from 'node:fs';
import path from 'node:path';
import { setTimeout as sleep } from 'node:timers/promises';
import { fileURLToPath } from 'node:url';
import { logger } from '../../logging/index.js';
import type {
  OrangeBookSearchResult, TherapeuticEquivalentsResult, PatentExclusivityResult, PatentCliffAnalysis,
  PurpleBookSearchResult, BiosimilarInterchangeabilityResult, DatabaseMetadata, OrangeBookProduct,
  OrangeBookPatent, OrangeBookExclusivity, PurpleBookBiologic,
} from '../../types/orange-purple-book/index.js';
import { downloadAll } from './downloader.js';
import { parseOrangeBook } from './orange-book-parser.js';
import { parsePurpleBook } from './purple-book-parser.js';
import { buildDatabase, property, SCHEMA_VERSION } from './database-builder.js';
import { patentSummary } from './patents.js';

const minute = 60_000;
const defaultDirectory = fileURLToPath(new URL('../../../data/', import.meta.url));

export function sanitizeFtsQuery(input: string) {
  return (input.match(/\S+/g) ?? []).map(token => `"${token.replaceAll('"', '""')}"`).join(' ');
}

export function normalizeApplicationNumber(raw: string) {
  const text = raw.trim().toUpperCase();
  const prefix = text.match(/^(ANDA|NDA|[AN](?=\d+$))/)?.[0];
  const digits = text.slice(prefix?.length ?? 0).replace(/^[-\s]+/, '');
  const applType = prefix?.[0] as 'N' | 'A' | undefined;
  return { applNo: /^\d+$/.test(digits) ? digits.padStart(6, '0') : digits, applType };
}

function rows<T>(db: DatabaseSync, sql: string, ...args: string[]): T[] {
  const statement = db.prepare(sql);
  return statement.all(...args).map(row => Object.fromEntries(
    Object.entries(row).map(([column, value]) => [property(column), value ?? ''])
  ) as T);
}

function metadata(db: DatabaseSync): DatabaseMetadata {
  const entries = db.prepare('SELECT key, value FROM metadata').all();
  const values = Object.fromEntries(entries.map(({ key, value }) => [key, String(value)]));
  return {
    version: values.version, schemaVersion: values.schema_version,
    orangeBookDate: values.orange_book_date, purpleBookDate: values.purple_book_date,
    purpleBookStatus: values.purple_book_status as DatabaseMetadata['purpleBookStatus'],
    createdAt: values.created_at, updatedAt: values.updated_at,
  };
}

function reference(products: OrangeBookProduct[], name: string) {
  const exact = products.filter(p => p.tradeName.toUpperCase() === name.trim().toUpperCase());
  const listed = (p: OrangeBookProduct) => p.rld === 'Yes';
  return exact.find(listed) ?? exact[0] ?? products.find(listed) ?? products[0] ?? null;
}

interface Snapshot {
  db: DatabaseSync;
  ino: number;
  mtimeMs: number;
  meta: DatabaseMetadata;
}

export class OrangePurpleBookService {
  private snapshot?: Snapshot;
  private pending?: Promise<void>;
  private retryAt = 0;
  private readonly file: string;

  constructor(private readonly dataDir = defaultDirectory) {
    this.file = path.join(dataDir, 'orange-purple-book.db');
  }

  ensureReady(): Promise<void> {
    return this.pending ??= this.initialise().finally(() => { this.pending = undefined; });
  }

  private open(): Snapshot | undefined {
    const stat = fs.statSync(this.file, { throwIfNoEntry: false });
    if (!stat) return;
    const { ino, mtimeMs } = stat;
    if (this.snapshot?.ino === ino && this.snapshot.mtimeMs === mtimeMs) return this.snapshot;
    let db: DatabaseSync | undefined;
    try {
      db = new DatabaseSync(this.file, { readOnly: true });
      const meta = metadata(db);
      this.close();
      return this.snapshot = { db, ino, mtimeMs, meta };
    } catch {
      db?.close();
      return;
    }
  }

  private usable() {
    const snapshot = this.open();
    if (snapshot?.meta.schemaVersion !== SCHEMA_VERSION) return false;
    const status = snapshot.meta.purpleBookStatus;
    const lifetime = status === 'stale' || status === 'unavailable' ? 30 * minute : 30 * 24 * 60 * minute;
    return Date.now() < this.retryAt || Date.now() - snapshot.mtimeMs <= lifetime;
  }

  private async initialise() {
    if (this.usable()) return;
    try {
      await this.withBuildLock(async () => {
        if (!this.usable()) await this.downloadAndBuild();
      });
      this.retryAt = 0;
    } catch (error) {
      this.retryAt = Date.now() + 15 * minute;
      if (!this.usable()) {
        this.close();
        throw error;
      }
      logger.warn('Book refresh failed, using existing database', { error: String(error) });
    }
  }

  private async withBuildLock<T>(work: () => Promise<T>): Promise<T> {
    fs.mkdirSync(this.dataDir, { recursive: true });
    // Keep the lock separate from the database that gets replaced by rename.
    const lock = new DatabaseSync(path.join(this.dataDir, '.build-lock.sqlite'));
    try {
      const deadline = performance.now() + 120_000;
      for (;;) {
        try {
          lock.exec('BEGIN IMMEDIATE');
          break;
        } catch (error) {
          if ((error as { errcode?: number }).errcode !== 5) throw error;
          const remaining = deadline - performance.now();
          if (remaining <= 0) throw new Error('Timed out waiting for Orange/Purple Book database build lock');
          await sleep(Math.min(250, remaining));
        }
      }
      return await work();
    } finally {
      lock.close();
    }
  }

  private biologics(file: string | null, meta: DatabaseMetadata): PurpleBookBiologic[] {
    if (file) {
      try {
        return parsePurpleBook(file);
      } catch (error) {
        logger.warn('Could not parse Purple Book', { error: String(error) });
      }
    }
    const previous = this.snapshot;
    if (previous && previous.meta.purpleBookStatus !== 'unavailable') {
      try {
        const cached = rows<PurpleBookBiologic>(previous.db, 'SELECT * FROM biologics');
        if (cached.length) {
          meta.purpleBookStatus = 'stale';
          meta.purpleBookDate = previous.meta.purpleBookDate || meta.purpleBookDate;
          return cached;
        }
      } catch {
        logger.warn('Could not read cached Purple Book');
      }
    }
    meta.purpleBookStatus = 'unavailable';
    meta.purpleBookDate = '';
    return [];
  }

  private async downloadAndBuild() {
    const dir = fs.mkdtempSync(path.join(this.dataDir, 'temp-'));
    try {
      const { orangeBookPath, purpleBookPath } = await downloadAll(dir, ({ name, percent }) => {
        if (percent && percent % 20 === 0) logger.info(`${name}: ${percent}%`);
      });
      const orange = parseOrangeBook(orangeBookPath);
      const now = new Date().toISOString();
      const today = now.slice(0, 10);
      const meta: DatabaseMetadata = {
        version: now.slice(0, 7), schemaVersion: SCHEMA_VERSION, createdAt: now, updatedAt: now,
        orangeBookDate: today, purpleBookDate: today, purpleBookStatus: 'ok',
      };
      const purple = this.biologics(purpleBookPath, meta);
      this.close();
      buildDatabase(this.file, orange, purple, meta);
      if (!this.usable()) throw new Error('Could not open rebuilt database');
    } finally {
      fs.rmSync(dir, { recursive: true, force: true });
    }
  }

  getMetadata() {
    return this.snapshot ? { ...this.snapshot.meta } : null;
  }

  close() {
    this.snapshot?.db.close();
    this.snapshot = undefined;
  }

  private get db() {
    if (!this.snapshot) throw new Error('Database not initialized. Call ensureReady() first.');
    return this.snapshot.db;
  }

  private get purple() {
    if (this.snapshot?.meta.purpleBookStatus === 'unavailable') {
      throw new Error('Purple Book data is currently unavailable because the last FDA download failed. Retry later to refresh.');
    }
    return this.db;
  }

  searchOrangeBook(drugName: string, includeGenerics = true): OrangeBookSearchResult {
    const db = this.db;
    const query = sanitizeFtsQuery(drugName);
    const name = drugName.trim().toUpperCase();
    const from = `FROM products p JOIN products_fts f ON f.rowid = p.id
      WHERE products_fts MATCH ? ${includeGenerics ? '' : "AND p.appl_type = 'N'"}`;
    const totalMatching = query ? Number(db.prepare(`SELECT COUNT(*) AS n ${from}`).get(query)?.n) : 0;
    const matches = totalMatching ? rows<OrangeBookProduct>(db, `SELECT p.* ${from}
      ORDER BY CASE WHEN UPPER(p.trade_name) = ? THEN 0 WHEN UPPER(p.ingredient) = ? THEN 1 ELSE 2 END,
      p.rld DESC, p.trade_name, p.ingredient LIMIT 100`, query, name, name) : [];
    const brandProducts = matches.filter(p => p.applType === 'N');
    const genericProducts = matches.filter(p => p.applType === 'A');
    const totalCount = brandProducts.length + genericProducts.length;
    return { brandProducts, genericProducts, totalCount, returnedCount: totalCount, totalMatching, isTruncated: totalCount < totalMatching };
  }

  getTherapeuticEquivalents(name: string): TherapeuticEquivalentsResult {
    const rld = reference(this.searchOrangeBook(name, false).brandProducts, name);
    const base = "SELECT * FROM products WHERE appl_type = 'A' AND UPPER(ingredient) = UPPER(?)";
    const same = 'UPPER(dosage_form) = UPPER(?) AND UPPER(route) = UPPER(?)';
    const order = 'te_code, applicant, strength';
    const result: Required<TherapeuticEquivalentsResult> = {
      referenceListedDrug: rld,
      matchedFormulation: rld && {
        ingredient: rld.ingredient, dosageForm: rld.dosageForm, route: rld.route,
        strength: rld.strength, teCode: rld.teCode,
      },
      teRatedGenerics: [], nonTeGenerics: [], otherTeGroupGenerics: [],
      otherStrengthTeRatedGenerics: [], otherFormulationGenerics: [],
    };
    let generics: OrangeBookProduct[];
    if (!rld) {
      generics = this.searchOrangeBook(name).genericProducts;
    } else if (rld.dosageForm && rld.route) {
      const args = [rld.ingredient, rld.dosageForm, rld.route];
      generics = rows(this.db, `${base} AND ${same} ORDER BY ${order}`, ...args);
      result.otherFormulationGenerics = rows(this.db,
        `${base} AND NOT (${same}) ORDER BY dosage_form, route, ${order}`, ...args);
    } else {
      generics = rows(this.db, `${base} ORDER BY ${order}`, rld.ingredient);
    }
    const codes = (value = '') => value.toUpperCase().split(/[,\s]+/);
    const groups = codes(rld?.teCode).filter(code => /^A[A-Z]\d+$/.test(code));
    const strength = rld?.strength.trim().toUpperCase();
    for (const product of generics) {
      const rated = codes(product.teCode).filter(code => /^A[A-Z0-9]*$/.test(code));
      const dose = product.strength.trim().toUpperCase();
      if (!rated.length) result.nonTeGenerics.push(product);
      else if (groups.length && !groups.some(code => rated.includes(code))) result.otherTeGroupGenerics.push(product);
      else if (strength && dose && strength !== dose) result.otherStrengthTeRatedGenerics.push(product);
      else result.teRatedGenerics.push(product);
    }
    return result;
  }

  getPatentExclusivity(number: string): PatentExclusivityResult {
    const { applNo, applType } = normalizeApplicationNumber(number);
    const [application] = rows<PatentExclusivityResult['application']>(this.db, `
      SELECT appl_type, appl_no, trade_name, ingredient FROM products
      WHERE appl_no = ? AND (? = '' OR appl_type = ?) ORDER BY appl_type = 'N' DESC LIMIT 1`,
    applNo, applType ?? '', applType ?? '');
    if (!application) throw new Error(`No product found for NDA ${number}`);
    const where = 'WHERE appl_type = ? AND appl_no = ?';
    return {
      application,
      patents: rows<OrangeBookPatent>(this.db, 'SELECT * FROM patents ' + where, application.applType, applNo),
      exclusivity: rows<OrangeBookExclusivity>(this.db, 'SELECT * FROM exclusivity ' + where, application.applType, applNo),
    };
  }

  analyzePatentCliff(name: string, yearsAhead = 5): PatentCliffAnalysis {
    const brands = this.searchOrangeBook(name, false).brandProducts;
    const primary = reference(brands, name);
    if (!primary) throw new Error(`No brand product found for ${name}`);
    const trade = primary.tradeName.trim();
    const applications = trade ? rows<OrangeBookProduct>(this.db, `SELECT * FROM products
      WHERE appl_type = 'N' AND UPPER(trade_name) = UPPER(?) ORDER BY rld DESC, appl_no`, trade) : [];
    if (!applications.length) applications.push(primary);
    const distinct = new Map<string, OrangeBookProduct>();
    for (const app of applications) if (!distinct.has(app.applNo)) distinct.set(app.applNo, app);
    const applicationsAnalyzed = Array.from(distinct.values(), ({ applType, applNo, tradeName }) =>
      ({ applType, applNo, tradeName }));
    const otherMatchingBrands = [...new Set(brands.map(p => p.tradeName.trim())
      .filter(brand => brand && brand.toUpperCase() !== trade.toUpperCase()))];
    const records = applicationsAnalyzed.map(app => this.getPatentExclusivity(app.applType + app.applNo));
    return {
      drug: primary.tradeName || primary.ingredient, applicationsAnalyzed,
      ...(otherMatchingBrands.length ? { otherMatchingBrands } : {}),
      ...patentSummary(records, yearsAhead),
    };
  }

  searchPurpleBook(name: string): PurpleBookSearchResult {
    const db = this.purple;
    const query = sanitizeFtsQuery(name);
    const from = 'FROM biologics b JOIN biologics_fts f ON f.rowid = b.id WHERE biologics_fts MATCH ?';
    const totalMatching = query ? Number(db.prepare(`SELECT COUNT(*) AS n ${from}`).get(query)?.n) : 0;
    const all = totalMatching ? rows<PurpleBookBiologic>(db, `SELECT b.* ${from}
      ORDER BY b.biosimilar, b.proprietary_name, b.proper_name LIMIT 200`, query) : [];
    const referenceProducts = all.filter(b => b.biosimilar === 'No');
    return {
      referenceProduct: referenceProducts[0] ?? null, referenceProducts,
      biosimilars: all.filter(b => b.biosimilar === 'Yes'),
      totalCount: all.length, totalMatching, isTruncated: totalMatching > all.length,
    };
  }

  getBiosimilarInterchangeability(name: string): BiosimilarInterchangeabilityResult {
    const key = name.trim().toUpperCase();
    let matches = rows<PurpleBookBiologic>(this.purple, `SELECT * FROM biologics WHERE biosimilar = 'Yes'
      AND (UPPER(reference_product_proprietary_name) = ? OR UPPER(reference_product_proper_name) = ?)
      ORDER BY interchangeable DESC, proprietary_name, strength`, key, key);
    let fallback = name;
    if (!matches.length) {
      const result = this.searchPurpleBook(name);
      matches = result.biosimilars;
      fallback = result.referenceProduct?.proprietaryName || name;
    }
    const families = new Map<string, PurpleBookBiologic[]>();
    for (const item of matches) {
      const family = (item.referenceProductProprietaryName || item.referenceProductProperName || 'Unknown Reference Product').trim();
      if (!families.has(family)) families.set(family, []);
      families.get(family)!.push(item);
    }
    const interchangeable = (item: PurpleBookBiologic) => item.interchangeable === 'Yes';
    if (families.size > 1) {
      const referenceProductFamilies = Array.from(families, ([referenceProduct, items]) => ({
        referenceProduct, interchangeableCount: items.filter(interchangeable).length, biosimilarCount: items.length,
      })).sort((a, b) => b.biosimilarCount - a.biosimilarCount);
      return {
        referenceProduct: name, ambiguous: true, referenceProductFamilies,
        interchangeableBiosimilars: [], similarButNotInterchangeable: [],
      };
    }
    return {
      referenceProduct: families.keys().next().value || fallback, ambiguous: false,
      interchangeableBiosimilars: matches.filter(interchangeable),
      similarButNotInterchangeable: matches.filter(item => !interchangeable(item)),
    };
  }
}

let shared: OrangePurpleBookService | undefined;

export function getOrangePurpleBookService() {
  return shared ??= new OrangePurpleBookService();
}
