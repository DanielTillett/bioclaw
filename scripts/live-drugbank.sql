-- Synthetic rows with overlapping and distinct attributes for filter checks.
CREATE TABLE drugs (
    drugbank_id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    description TEXT,
    cas_number TEXT,
    unii TEXT,
    state TEXT,
    indication TEXT,
    pharmacodynamics TEXT,
    mechanism_of_action TEXT,
    toxicity TEXT,
    absorption TEXT,
    metabolism TEXT,
    half_life TEXT,
    half_life_hours REAL,
    protein_binding TEXT,
    route_of_elimination TEXT,
    average_mass REAL,
    monoisotopic_mass REAL,

    -- JSON columns for complex data
    all_ids TEXT,
    groups TEXT,
    categories TEXT,
    synonyms TEXT,
    calculated_properties TEXT,
    external_identifiers TEXT,
    drug_interactions TEXT,
    food_interactions TEXT,
    targets TEXT,
    enzymes TEXT,
    carriers TEXT,
    transporters TEXT,
    pathways TEXT,
    products TEXT,
    atc_codes TEXT
  );
INSERT INTO drugs (drugbank_id, name, description, indication, half_life_hours, categories, calculated_properties, external_identifiers, drug_interactions, targets, pathways, products, atc_codes)
  VALUES ('DB00001', 'Example1', 'Synthetic', 'Example indication', 2.0, '["Example"]', '{"SMILES": "CCO"}', '[{"resource": "Demo", "identifier": "E1"}]', '[{"drugbank_id": "DB00002", "name": "Example2", "description": "Synthetic"}]', '[{"name": "Example"}]', '[{"name": "Demo", "smpdb_id": "S1"}]', '[{"name": "Demo", "country": "AU"}]', '["A01AA"]');
INSERT INTO drugs (drugbank_id, name, description, indication, half_life_hours, categories, calculated_properties, external_identifiers, drug_interactions, targets, pathways, products, atc_codes)
  VALUES ('DB00002', 'Example2', 'Synthetic', 'Example indication', 5.0, '["Example"]', '{}', '[{"resource": "Demo", "identifier": "E1"}]', '[]', '[{"name": "Example"}]', '[{"name": "Demo", "smpdb_id": "S1"}]', '[{"name": "Demo", "country": "AU"}]', '["A01AA"]');
INSERT INTO drugs (drugbank_id, name, description, indication, half_life_hours, categories, calculated_properties, external_identifiers, drug_interactions, targets, pathways, products, atc_codes)
  VALUES ('DB00003', 'Other3', 'Synthetic', 'Other indication', 8.0, '["Other"]', '{}', '[{"resource": "Demo", "identifier": "E1"}]', '[]', '[{"name": "Other"}]', '[{"name": "Demo", "smpdb_id": "S1"}]', '[{"name": "Demo", "country": "AU"}]', '["B03CC"]');
CREATE TABLE drug_targets (
    drug_id TEXT,
    target_name TEXT,
    organism TEXT,
    FOREIGN KEY (drug_id) REFERENCES drugs(drugbank_id)
  );
INSERT INTO drug_targets (drug_id, target_name, organism)
  VALUES ('DB00001', 'Example', 'Human');
INSERT INTO drug_targets (drug_id, target_name, organism)
  VALUES ('DB00002', 'Example', 'Human');
INSERT INTO drug_targets (drug_id, target_name, organism)
  VALUES ('DB00003', 'Other', 'Human');
CREATE TABLE drug_categories (
    drug_id TEXT,
    category TEXT,
    FOREIGN KEY (drug_id) REFERENCES drugs(drugbank_id)
  );
INSERT INTO drug_categories (drug_id, category)
  VALUES ('DB00001', 'Example');
INSERT INTO drug_categories (drug_id, category)
  VALUES ('DB00002', 'Example');
INSERT INTO drug_categories (drug_id, category)
  VALUES ('DB00003', 'Other');
CREATE TABLE drug_carriers (
    drug_id TEXT,
    carrier_id TEXT,
    carrier_name TEXT,
    organism TEXT,
    known_action TEXT,
    FOREIGN KEY (drug_id) REFERENCES drugs(drugbank_id)
  );
INSERT INTO drug_carriers (drug_id, carrier_id, carrier_name, organism, known_action)
  VALUES ('DB00001', 'X', 'Demo', 'Human', 'yes');
CREATE TABLE drug_transporters (
    drug_id TEXT,
    transporter_id TEXT,
    transporter_name TEXT,
    organism TEXT,
    known_action TEXT,
    FOREIGN KEY (drug_id) REFERENCES drugs(drugbank_id)
  );
INSERT INTO drug_transporters (drug_id, transporter_id, transporter_name, organism, known_action)
  VALUES ('DB00001', 'X', 'Demo', 'Human', 'yes');
CREATE TABLE drug_salts (
    drug_id TEXT,
    salt_id TEXT,
    salt_name TEXT,
    unii TEXT,
    cas_number TEXT,
    inchikey TEXT,
    average_mass REAL,
    FOREIGN KEY (drug_id) REFERENCES drugs(drugbank_id)
  );
INSERT INTO drug_salts (drug_id, salt_id, salt_name, average_mass)
  VALUES ('DB00001', 'S', 'Synthetic', 10.0);

CREATE VIRTUAL TABLE drugs_fts USING fts5(drugbank_id, name, description, indication);
INSERT INTO drugs_fts SELECT drugbank_id, name, description, indication FROM drugs;

INSERT INTO drug_carriers VALUES ('DB00003', 'Y', 'Other', 'Human', 'yes');
INSERT INTO drug_transporters VALUES ('DB00003', 'Y', 'Other', 'Human', 'yes');
