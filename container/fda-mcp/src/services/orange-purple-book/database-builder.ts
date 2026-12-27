import { DatabaseSync } from 'node:sqlite';
import fs from 'node:fs';
import path from 'node:path';
import type {
  OrangeBookProduct,
  OrangeBookPatent,
  OrangeBookExclusivity,
  PurpleBookBiologic,
  DatabaseMetadata,
} from '../../types/orange-purple-book/index.js';

export const SCHEMA_VERSION = '3';

export function createSchema(db: DatabaseSync) {
  db.exec(`
    CREATE TABLE IF NOT EXISTS products (
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      ingredient TEXT NOT NULL,
      dosage_form TEXT,
      route TEXT,
      trade_name TEXT,
      applicant TEXT,
      applicant_full_name TEXT,
      strength TEXT,
      appl_type TEXT NOT NULL,
      appl_no TEXT NOT NULL,
      product_no TEXT NOT NULL,
      te_code TEXT,
      approval_date TEXT,
      rld TEXT,
      rs TEXT,
      type TEXT,
      UNIQUE(appl_type, appl_no, product_no)
    );
    CREATE TABLE IF NOT EXISTS patents (
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      appl_type TEXT NOT NULL,
      appl_no TEXT NOT NULL,
      product_no TEXT NOT NULL,
      patent_no TEXT,
      patent_expire_date TEXT,
      drug_substance_flag TEXT,
      drug_product_flag TEXT,
      patent_use_code TEXT,
      delist_flag TEXT,
      submission_date TEXT
    );
    CREATE TABLE IF NOT EXISTS exclusivity (
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      appl_type TEXT NOT NULL,
      appl_no TEXT NOT NULL,
      product_no TEXT NOT NULL,
      exclusivity_code TEXT,
      exclusivity_date TEXT
    );
    CREATE TABLE IF NOT EXISTS biologics (
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      bla_number TEXT NOT NULL,
      product_number TEXT,
      product_presentation TEXT,
      license_type TEXT,
      proper_name TEXT,
      proprietary_name TEXT,
      date_of_licensure TEXT,
      licensure_status TEXT,
      marketing_status TEXT,
      applicant TEXT,
      applicant_full_name TEXT,
      strength TEXT,
      dosage_form TEXT,
      route_of_administration TEXT,
      reference_product TEXT,
      reference_product_proper_name TEXT,
      reference_product_proprietary_name TEXT,
      biosimilar TEXT,
      interchangeable TEXT,
      interchangeable_date TEXT,
      exclusivity_expiration_date TEXT,
      orphan_exclusivity TEXT,
      pediatric_exclusivity TEXT
    );
    CREATE TABLE IF NOT EXISTS metadata (
      key TEXT PRIMARY KEY,
      value TEXT NOT NULL
    );
  `);
}

export function createIndexes(db: DatabaseSync) {
  db.exec(`
    CREATE INDEX IF NOT EXISTS idx_products_ingredient ON products(ingredient);
    CREATE INDEX IF NOT EXISTS idx_products_trade_name ON products(trade_name);
    CREATE INDEX IF NOT EXISTS idx_products_appl_no ON products(appl_type, appl_no);
    CREATE INDEX IF NOT EXISTS idx_products_te_code ON products(te_code);
    CREATE INDEX IF NOT EXISTS idx_products_rld ON products(rld);
    CREATE INDEX IF NOT EXISTS idx_products_anda_ingredient_form_te
    ON products(UPPER(ingredient), UPPER(dosage_form), UPPER(route), te_code, applicant, strength)
    WHERE appl_type = 'A';
    CREATE INDEX IF NOT EXISTS idx_products_anda_ingredient_te
    ON products(UPPER(ingredient), te_code, applicant, strength)
    WHERE appl_type = 'A';
    CREATE INDEX IF NOT EXISTS idx_patents_appl_no ON patents(appl_type, appl_no);
    CREATE INDEX IF NOT EXISTS idx_patents_patent_no ON patents(patent_no);
    CREATE INDEX IF NOT EXISTS idx_patents_expire_date ON patents(patent_expire_date);
    CREATE INDEX IF NOT EXISTS idx_exclusivity_appl_no ON exclusivity(appl_type, appl_no);
    CREATE INDEX IF NOT EXISTS idx_exclusivity_code ON exclusivity(exclusivity_code);
    CREATE INDEX IF NOT EXISTS idx_exclusivity_date ON exclusivity(exclusivity_date);
    CREATE INDEX IF NOT EXISTS idx_biologics_bla ON biologics(bla_number);
    CREATE INDEX IF NOT EXISTS idx_biologics_proper_name ON biologics(proper_name);
    CREATE INDEX IF NOT EXISTS idx_biologics_proprietary_name ON biologics(proprietary_name);
    CREATE INDEX IF NOT EXISTS idx_biologics_ref_prop ON biologics(reference_product_proprietary_name);
    CREATE INDEX IF NOT EXISTS idx_biologics_ref_proper ON biologics(reference_product_proper_name);
    CREATE INDEX IF NOT EXISTS idx_biologics_biosimilar ON biologics(biosimilar);
    CREATE INDEX IF NOT EXISTS idx_biologics_interchangeable ON biologics(interchangeable);
  `);
}

export function createFTS(db: DatabaseSync) {
  const search = {
    products: 'ingredient, trade_name, applicant_full_name',
    biologics: 'proper_name, proprietary_name, applicant_full_name, reference_product_proper_name, reference_product_proprietary_name',
  };
  for (const [table, fields] of Object.entries(search)) {
    db.exec(`
      CREATE VIRTUAL TABLE IF NOT EXISTS ${table}_fts USING fts5(${fields});
      INSERT INTO ${table}_fts(rowid, ${fields}) SELECT id, ${fields} FROM ${table};
    `);
  }
}

function transaction(db: DatabaseSync, write: () => void) {
  db.exec('BEGIN');
  try {
    write();
    db.exec('COMMIT');
  } catch (error) {
    db.exec('ROLLBACK');
    throw error;
  }
}

export function property(column: string) {
  return column.replace(/_([a-z])/g, (_, letter) => letter.toUpperCase());
}

function populate<T extends object>(db: DatabaseSync, table: string, records: T[]) {
  // The schema fixes the column order. Never use keys supplied by the data source in SQL.
  const columns = db.prepare(`PRAGMA table_info(${table})`).all()
    .map(row => String(row.name)).filter(name => name !== 'id');
  const keys = columns.map(property) as (keyof T)[];
  const insert = table === 'products' ? 'INSERT OR REPLACE' : 'INSERT';
  const statement = db.prepare(`${insert} INTO ${table} (${columns}) VALUES (${columns.map(() => '?')})`);
  transaction(db, () => {
    for (const record of records) statement.run(...keys.map(key => record[key] as string));
  });
}

export function insertProducts(db: DatabaseSync, rows: OrangeBookProduct[]) {
  populate(db, 'products', rows);
}

export function insertPatents(db: DatabaseSync, rows: OrangeBookPatent[]) {
  populate(db, 'patents', rows);
}

export function insertExclusivity(db: DatabaseSync, rows: OrangeBookExclusivity[]) {
  populate(db, 'exclusivity', rows);
}

export function insertBiologics(db: DatabaseSync, rows: PurpleBookBiologic[]) {
  populate(db, 'biologics', rows.map(row => ({
    ...row, productNumber: row.productNumber ?? '',
    productPresentation: row.productPresentation ?? '', licenseType: row.licenseType ?? '',
  })));
}

export function insertMetadata(db: DatabaseSync, metadata: DatabaseMetadata) {
  const put = db.prepare('INSERT OR REPLACE INTO metadata (key, value) VALUES (?, ?)');
  transaction(db, () => {
    put.run('version', metadata.version);
    put.run('schema_version', metadata.schemaVersion || SCHEMA_VERSION);
    put.run('orange_book_date', metadata.orangeBookDate);
    put.run('purple_book_date', metadata.purpleBookDate);
    put.run('purple_book_status', metadata.purpleBookStatus || 'ok');
    put.run('created_at', metadata.createdAt);
    put.run('updated_at', metadata.updatedAt);
  });
}

interface OrangeBook {
  products: OrangeBookProduct[];
  patents: OrangeBookPatent[];
  exclusivity: OrangeBookExclusivity[];
}

export function buildDatabase(destination: string, orange: OrangeBook, purple: PurpleBookBiologic[], metadata: DatabaseMetadata) {
  fs.mkdirSync(path.dirname(destination), { recursive: true });
  const dir = fs.mkdtempSync(destination + '.tmp-');
  const file = path.join(dir, 'books.db');
  try {
    const db = new DatabaseSync(file);
    try {
      db.exec('PRAGMA journal_mode = DELETE; PRAGMA synchronous = NORMAL');
      createSchema(db);
      insertProducts(db, orange.products);
      insertPatents(db, orange.patents);
      insertExclusivity(db, orange.exclusivity);
      insertBiologics(db, purple);
      insertMetadata(db, metadata);
      createIndexes(db);
      createFTS(db);
      db.exec('PRAGMA optimize');
    } finally {
      db.close();
    }
    fs.renameSync(file, destination);
  } finally {
    fs.rmSync(dir, { recursive: true, force: true });
  }
}
