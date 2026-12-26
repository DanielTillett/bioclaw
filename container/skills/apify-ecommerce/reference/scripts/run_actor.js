#!/usr/bin/env node
/**
 * Apify Actor Runner - Runs Apify actors and exports results.
 *
 * Usage:
 *   # Quick answer (display in chat, no file saved)
 *   node --env-file=.env scripts/run_actor.js --actor ACTOR_ID --input '{}'
 *
 *   # Export to file
 *   node --env-file=.env scripts/run_actor.js --actor ACTOR_ID --input '{}' --output data.csv --format csv
 */

import { parseArgs } from 'node:util';
import { readFileSync, writeFileSync, statSync } from 'node:fs';

// User-Agent for tracking skill usage in Apify analytics
const USER_AGENT = 'apify-agent-skills/apify-ecommerce-1.0.0';

// Parse command-line arguments
function parseCliArgs() {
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

    const { values } = parseArgs({ options, allowPositionals: false });

    if (values.help) {
        printHelp();
        process.exit(0);
    }

    const runId = values['run-id'];
    if (runId !== undefined) {
        if (!/^[A-Za-z0-9_-]+$/.test(runId) || values.actor || values.input) {
            throw new Error('Use --run-id alone to resume an existing run');
        }
    } else if (!values.actor || !values.input) {
        throw new Error('Provide --actor and --input, or --run-id to resume');
    }
    const maxWaitSeconds = Number(values.timeout);
    const pollIntervalSeconds = Number(values['poll-interval']);
    for (const seconds of [maxWaitSeconds, pollIntervalSeconds]) {
        if (!Number.isInteger(seconds) || seconds < 1 || seconds > 2147483) {
            throw new Error('Wait times must be whole seconds between 1 and 2147483');
        }
    }

    return {
        runId, maxWaitSeconds, pollIntervalSeconds,
        actor: values.actor,
        input: values.input,
        output: values.output,
        format: values.format || 'csv',
    };
}

function printHelp() {
    console.log(`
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
`);
}

// Start an actor run and return { runId, datasetId }
async function startActor(token, actorId, inputJson) {
    // Convert "author/actor" format to "author~actor" for API compatibility
    const apiActorId = actorId.replace('/', '~');
    const url = `https://api.apify.com/v2/acts/${apiActorId}/runs?token=${encodeURIComponent(token)}`;

    let data;
    try {
        data = JSON.parse(inputJson);
    } catch (e) {
        console.error(`Error: Invalid JSON input: ${e.message}`);
        process.exit(1);
    }

    const response = await fetch(url, {
        method: 'POST',
        headers: {
            'Content-Type': 'application/json',
            'User-Agent': `${USER_AGENT}/start_actor`,
        },
        body: JSON.stringify(data),
    });

    if (response.status === 404) {
        console.error(`Error: Actor '${actorId}' not found`);
        process.exit(1);
    }

    if (!response.ok) {
        const text = await response.text();
        console.error(`Error: API request failed (${response.status}): ${text}`);
        process.exit(1);
    }

    const result = await response.json();
    return {
        runId: result.data.id,
        datasetId: result.data.defaultDatasetId,
    };
}

// The local deadline stops polling. It does not stop the remote run.
async function pollUntilComplete(token, runId, maxWaitSeconds, pollIntervalSeconds) {
    const url = `https://api.apify.com/v2/actor-runs/${runId}?token=${encodeURIComponent(token)}`;
    const deadline = performance.now() + maxWaitSeconds * 1000;
    let actorStatus = 'UNKNOWN';

    while (performance.now() < deadline) {
        const remaining = Math.ceil(deadline - performance.now());
        if (remaining <= 0) break;
        const signal = AbortSignal.timeout(remaining);
        let data;
        try {
            const response = await fetch(url, { signal });
            if (!response.ok) throw new Error(`Status request failed (${response.status})`);
            ({ data } = await response.json());
        } catch (err) {
            if (signal.aborted) break;
            throw err;
        }
        if (data.status !== actorStatus) {
            actorStatus = data.status;
            console.log(`Status: ${actorStatus}`);
        }
        if (['SUCCEEDED', 'FAILED', 'ABORTED', 'TIMED-OUT'].includes(actorStatus)) {
            return { actorStatus, localWaitExpired: false, datasetId: data.defaultDatasetId };
        }
        const delay = Math.min(pollIntervalSeconds * 1000, deadline - performance.now());
        if (delay > 0) await sleep(delay);
    }
    return { actorStatus, localWaitExpired: true };
}

// Download dataset items
async function downloadResults(token, datasetId, outputPath, format) {
    const url = `https://api.apify.com/v2/datasets/${datasetId}/items?token=${encodeURIComponent(token)}&format=json`;

    const response = await fetch(url, {
        headers: {
            'User-Agent': `${USER_AGENT}/download_${format}`,
        },
    });

    if (!response.ok) {
        const text = await response.text();
        console.error(`Error: Failed to download results: ${text}`);
        process.exit(1);
    }

    const data = await response.json();

    if (format === 'json') {
        writeFileSync(outputPath, JSON.stringify(data, null, 2));
    } else {
        // CSV output
        if (data.length > 0) {
            const fieldnames = Object.keys(data[0]);
            const csvLines = [fieldnames.join(',')];

            for (const row of data) {
                const values = fieldnames.map((key) => {
                    let value = row[key];

                    // Truncate long text fields
                    if (typeof value === 'string' && value.length > 200) {
                        value = value.slice(0, 200) + '...';
                    } else if (Array.isArray(value) || (typeof value === 'object' && value !== null)) {
                        value = JSON.stringify(value) || '';
                    }

                    // CSV escape: wrap in quotes if contains comma, quote, or newline
                    if (value === null || value === undefined) {
                        return '';
                    }
                    const strValue = String(value);
                    if (strValue.includes(',') || strValue.includes('"') || strValue.includes('\n')) {
                        return `"${strValue.replace(/"/g, '""')}"`;
                    }
                    return strValue;
                });
                csvLines.push(values.join(','));
            }

            writeFileSync(outputPath, csvLines.join('\n'));
        } else {
            writeFileSync(outputPath, '');
        }
    }

    console.log(`Saved to: ${outputPath}`);
}

// Display top 5 results in chat format
async function displayQuickAnswer(token, datasetId) {
    const url = `https://api.apify.com/v2/datasets/${datasetId}/items?token=${encodeURIComponent(token)}&format=json`;

    const response = await fetch(url, {
        headers: {
            'User-Agent': `${USER_AGENT}/quick_answer`,
        },
    });

    if (!response.ok) {
        const text = await response.text();
        console.error(`Error: Failed to download results: ${text}`);
        process.exit(1);
    }

    const data = await response.json();
    const total = data.length;

    if (total === 0) {
        console.log('\nNo results found.');
        return;
    }

    // Display top 5
    console.log(`\n${'='.repeat(60)}`);
    console.log(`TOP 5 RESULTS (of ${total} total)`);
    console.log('='.repeat(60));

    for (let i = 0; i < Math.min(5, data.length); i++) {
        const item = data[i];
        console.log(`\n--- Result ${i + 1} ---`);

        for (const [key, value] of Object.entries(item)) {
            let displayValue = value;

            // Truncate long values
            if (typeof value === 'string' && value.length > 100) {
                displayValue = value.slice(0, 100) + '...';
            } else if (Array.isArray(value) || (typeof value === 'object' && value !== null)) {
                const jsonStr = JSON.stringify(value);
                displayValue = jsonStr.length > 100 ? jsonStr.slice(0, 100) + '...' : jsonStr;
            }

            console.log(`  ${key}: ${displayValue}`);
        }
    }

    console.log(`\n${'='.repeat(60)}`);
    if (total > 5) {
        console.log(`Showing 5 of ${total} results.`);
    }
    console.log(`Full data available at: https://console.apify.com/storage/datasets/${datasetId}`);
    console.log('='.repeat(60));
}

// Report summary of downloaded data
function reportSummary(outputPath, format) {
    const stats = statSync(outputPath);
    const size = stats.size;

    let count;
    try {
        const content = readFileSync(outputPath, 'utf-8');
        if (format === 'json') {
            const data = JSON.parse(content);
            count = Array.isArray(data) ? data.length : 1;
        } else {
            // CSV - count lines minus header
            const lines = content.split('\n').filter((line) => line.trim());
            count = Math.max(0, lines.length - 1);
        }
    } catch {
        count = 'unknown';
    }

    console.log(`Records: ${count}`);
    console.log(`Size: ${size.toLocaleString()} bytes`);
}

// Helper: sleep for ms
function sleep(ms) {
    return new Promise((resolve) => setTimeout(resolve, ms));
}

// Main function
async function main() {
    // Parse args first so --help works without token
    const args = parseCliArgs();

    // Check for APIFY_TOKEN
    const token = process.env.APIFY_TOKEN;
    if (!token) {
        console.error('Error: APIFY_TOKEN not found in .env file');
        console.error('');
        console.error('Add your token to .env file:');
        console.error('  APIFY_TOKEN=your_token_here');
        console.error('');
        console.error('Get your token: https://console.apify.com/account/integrations');
        process.exit(1);
    }

    const run = args.runId
        ? { runId: args.runId }
        : await startActor(token, args.actor, args.input);
    const { runId } = run;
    console.log(`Run ID: ${runId}`);
    const result = await pollUntilComplete(token, runId, args.maxWaitSeconds, args.pollIntervalSeconds);

    if (result.localWaitExpired) {
        console.error(`Local wait expired. Last actor status: ${result.actorStatus}. Resume with --run-id ${runId}`);
        process.exitCode = 2;
        return;
    }
    if (result.actorStatus !== 'SUCCEEDED') {
        console.error(`Error: Actor run ${result.actorStatus}`);
        console.error(`Details: https://console.apify.com/actors/runs/${runId}`);
        process.exitCode = 1;
        return;
    }
    const datasetId = result.datasetId || run.datasetId;
    if (!datasetId) throw new Error(`Run ${runId} has no dataset`);
    console.log(`Dataset ID: ${datasetId}`);

    // Determine output mode
    if (args.output) {
        // File output mode
        await downloadResults(token, datasetId, args.output, args.format);
        reportSummary(args.output, args.format);
    } else {
        // Quick answer mode - display in chat
        await displayQuickAnswer(token, datasetId);
    }
}

main().catch((err) => {
    console.error(`Error: ${err.message}`);
    process.exit(1);
});
