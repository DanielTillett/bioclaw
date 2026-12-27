"""Check standalone skill clients. Pass --write to regenerate them."""

import argparse
from pathlib import Path

SKILLS = Path(__file__).resolve().parents[1] / 'container/skills'
SOURCE = SKILLS / 'real-world-utilization/scripts/mcp_client.py'
RUNNER = SKILLS / 'apify-audience-analysis/reference/scripts/run_actor.js'
RETURN_ERRORS = {
    'company-pipeline-breakdown', 'company-swot-analysis', 'company-us-earnings',
    'drug-sales-forecasting', 'target-landscape-analysis',
}


def packages():
    source = SOURCE.read_text()
    policy = 'RAISE_ON_TOOL_ERROR = ("pubmed", "biorxiv", "openalex", "nlm")'
    if source.count(policy) != 1:
        raise ValueError(f'Expected a single tool error policy in {SOURCE}')
    return_errors = source.replace(policy, 'RAISE_ON_TOOL_ERROR = ()')
    for path in sorted(SKILLS.glob('*/scripts/mcp_client.py')):
        yield path, return_errors if path.parents[1].name in RETURN_ERRORS else source

    # Each Apify package keeps its own user agent and examples.
    marker = '// Shared runtime\n'
    _, runtime = RUNNER.read_text().split(marker)
    for path in sorted(SKILLS.glob('apify-*/reference/scripts/run_actor.js')):
        settings, _ = path.read_text().split(marker)
        yield path, settings + marker + runtime


def sync(write=False):
    stale = []
    for path, expected in packages():
        if path.read_text() == expected:
            continue
        if write:
            path.write_text(expected)
        else:
            stale.append(str(path))
    return stale


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--write', action='store_true')
    stale = sync(parser.parse_args().write)
    if stale:
        raise SystemExit('Outdated skill clients: ' + ', '.join(stale))
