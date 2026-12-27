#!/usr/bin/env node
// Skill settings. Run scripts/sync-skill-clients.py --write to refresh the runtime.
const USER_AGENT = 'apify-agent-skills/apify-ecommerce-1.0.0';
const HELP = `
Apify Actor Runner - Run Apify actors and export results

Usage:
  node --env-file=.env scripts/run_actor.js --actor ACTOR_ID --input '{}'

Options:
  --run-id          Resume polling a run instead of starting one
  --actor, -a       Actor ID (e.g., apify/e-commerce-scraping-tool) [required for new runs]
  --input, -i       Actor input as JSON string [required for new runs]
  --output, -o      Output file path (optional - if not provided, displays quick answer)
  --format, -f      Output format: csv, json (default: csv)
  --timeout, -t     Max wait time in seconds (default: 600)
  --poll-interval   Seconds between status checks (default: 5)
  --help, -h        Show this help message

Output Formats:
  JSON (all data)     --output file.json --format json
  CSV (all data)      --output file.csv --format csv
  Quick answer        (no --output) - displays top 5 in chat

Examples:
  # Quick answer - display top 5 products
  node --env-file=.env scripts/run_actor.js \\
    --actor "apify/e-commerce-scraping-tool" \\
    --input '{"keyword": "bluetooth headphones", "marketplaces": ["www.amazon.com"], "maxProductResults": 10}'

  # Export prices to CSV
  node --env-file=.env scripts/run_actor.js \\
    --actor "apify/e-commerce-scraping-tool" \\
    --input '{"detailsUrls": ["https://amazon.com/dp/B09V3KXJPB"]}' \\
    --output prices.csv --format csv

  # Export reviews to JSON
  node --env-file=.env scripts/run_actor.js \\
    --actor "apify/e-commerce-scraping-tool" \\
    --input '{"reviewListingUrls": ["https://amazon.com/dp/B09V3KXJPB"], "maxReviewResults": 100}' \\
    --output reviews.json --format json
`;

// Shared runtime
import { writeFileSync } from 'node:fs';
import { parseArgs } from 'node:util';

function waitMilliseconds(value) {
    const n = Number(value);
    if (!Number.isInteger(n) || n < 1 || n > 2147483) {
        throw new Error('Wait times must be whole seconds between 1 and 2147483');
    }
    return n * 1000;
}

function parseOptions() {
    const options = {
        'run-id': { type: 'string' },
        actor: { type: 'string', short: 'a' },
        input: { type: 'string', short: 'i' },
        output: { type: 'string', short: 'o' },
        format: { type: 'string', short: 'f', default: 'csv' },
        timeout: { type: 'string', short: 't', default: '600' },
        'poll-interval': { type: 'string', default: '5' },
        help: { type: 'boolean', short: 'h' },
    };
    const { values } = parseArgs({ options });
    if (values.help) return values;

    const runId = values['run-id'];
    if (runId !== undefined) {
        if (!/^[A-Za-z0-9_-]+$/.test(runId) || values.actor || values.input) {
            throw new Error('Use --run-id alone to resume an existing run');
        }
    } else if (!values.actor || !values.input) {
        throw new Error('Provide --actor and --input, or --run-id to resume');
    }
    return {
        runId, actor: values.actor, input: values.input,
        output: values.output, format: values.format || 'csv',
        timeout: waitMilliseconds(values.timeout),
        interval: waitMilliseconds(values['poll-interval']),
    };
}

// Start an actor run and return its ID and initial dataset.
async function start(api, { actor, input }) {
    let body;
    try {
        body = JSON.stringify(JSON.parse(input));
    } catch (error) {
        throw new Error('Invalid JSON input: ' + error.message);
    }
    const response = await api('acts/' + actor.replace('/', '~') + '/runs', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', 'User-Agent': USER_AGENT + '/start_actor' },
        body,
    });
    if (response.status === 404) throw new Error("Actor '" + actor + "' not found");
    if (!response.ok) {
        throw new Error(`API request failed (${response.status}): ${await response.text()}`);
    }
    return (await response.json()).data;
}

async function poll(api, id, { timeout, interval }) {
    const deadline = performance.now() + timeout;
    let status = 'UNKNOWN';
    while (true) {
        const remaining = Math.ceil(deadline - performance.now());
        if (remaining <= 0) break;
        const signal = AbortSignal.timeout(remaining);
        let data;
        try {
            const response = await api('actor-runs/' + id, { signal });
            if (!response.ok) throw new Error(`Status request failed (${response.status})`);
            ({ data } = await response.json());
        } catch (error) {
            if (signal.aborted) break;
            throw error;
        }
        if (status !== data.status) {
            status = data.status;
            console.log('Status: ' + status);
        }
        if (['SUCCEEDED', 'FAILED', 'ABORTED', 'TIMED-OUT'].includes(status)) return data;
        const delay = Math.min(interval, deadline - performance.now());
        if (delay > 0) await new Promise(resolve => setTimeout(resolve, delay));
    }

    // The local wait can expire while the remote run is still active.
    console.error(`Local wait expired. Last actor status: ${status}. Resume with --run-id ${id}`);
    process.exitCode = 2;
}

function shorten(text, limit) {
    return text.length > limit ? text.slice(0, limit) + '...' : text;
}

function cell(value) {
    if (value == null) return '';
    const text = typeof value === 'object' ? JSON.stringify(value) : shorten(String(value), 200);
    return /[",\n]/.test(text) ? '"' + text.replaceAll('"', '""') + '"' : text;
}

function csv(rows) {
    if (!rows.length) return '';
    const fields = Object.keys(rows[0]);
    const lines = [fields.join(',')];
    for (const row of rows) lines.push(fields.map(key => cell(row[key])).join(','));
    return lines.join('\n');
}

function preview(rows, dataset) {
    if (!rows.length) return console.log('\nNo results found.');
    const rule = '='.repeat(60);
    console.log(`\n${rule}\nTOP 5 RESULTS (of ${rows.length} total)\n${rule}`);
    for (const [i, item] of rows.slice(0, 5).entries()) {
        console.log(`\n--- Result ${i + 1} ---`);
        for (const [key, value] of Object.entries(item)) {
            const text = typeof value === 'string' ? value : JSON.stringify(value);
            console.log(`  ${key}: ${shorten(text, 100)}`);
        }
    }
    console.log('\n' + rule);
    if (rows.length > 5) console.log(`Showing 5 of ${rows.length} results.`);
    console.log('Full data available at: https://console.apify.com/storage/datasets/' + dataset);
    console.log(rule);
}

async function results(api, dataset, { output, format }) {
    const action = output ? 'download_' + format : 'quick_answer';
    const response = await api(`datasets/${dataset}/items`, {
        headers: { 'User-Agent': USER_AGENT + '/' + action },
    }, '&format=json');
    if (!response.ok) throw new Error('Failed to download results: ' + await response.text());
    const rows = await response.json();
    if (!output) return preview(rows, dataset);

    const content = format === 'json' ? JSON.stringify(rows, null, 2) : csv(rows);
    writeFileSync(output, content);
    console.log('Saved to: ' + output);
    console.log('Records: ' + rows.length);
    console.log(`Size: ${Buffer.byteLength(content).toLocaleString()} bytes`);
}

async function main() {
    const args = parseOptions();
    if (args.help) return console.log(HELP);
    const token = process.env.APIFY_TOKEN;
    if (!token) {
        throw new Error(`APIFY_TOKEN not found in .env file

Add your token to .env file:
  APIFY_TOKEN=your_token_here

Get your token: https://console.apify.com/account/integrations`);
    }
    const api = (path, init, query = '') =>
        fetch(`https://api.apify.com/v2/${path}?token=${encodeURIComponent(token)}${query}`, init);
    const run = args.runId ? { id: args.runId } : await start(api, args);
    console.log('Run ID: ' + run.id);
    const result = await poll(api, run.id, args);
    if (!result) return;
    if (result.status !== 'SUCCEEDED') {
        throw new Error(`Actor run ${result.status}\nDetails: https://console.apify.com/actors/runs/${run.id}`);
    }
    const dataset = result.defaultDatasetId || run.defaultDatasetId;
    if (!dataset) throw new Error(`Run ${run.id} has no dataset`);
    console.log('Dataset ID: ' + dataset);
    await results(api, dataset, args);
}

main().catch(error => {
    console.error('Error: ' + error.message);
    process.exitCode = 1;
});
