"""Keep the self-contained skill clients in sync. Run with --write to regenerate."""
import argparse
from pathlib import Path

SKILLS = Path(__file__).resolve().parents[1] / 'container/skills'
SOURCE = SKILLS / 'real-world-utilization/scripts/mcp_client.py'
# These skill callers expect tool failures as data, including literature tools.
RETURN_ERRORS = {
    'company-pipeline-breakdown', 'company-swot-analysis', 'company-us-earnings',
    'drug-sales-forecasting', 'target-landscape-analysis',
}


def sync(write=False):
    source = SOURCE.read_text()
    mismatches = []
    for path in sorted(SKILLS.glob('*/scripts/mcp_client.py')):
        content = source
        if path.parents[1].name in RETURN_ERRORS:
            content = content.replace(
                'RAISE_ON_TOOL_ERROR = ("pubmed", "biorxiv", "openalex", "nlm")',
                'RAISE_ON_TOOL_ERROR = ()',
            )
        if path.read_text() != content:
            if write:
                path.write_text(content)
            else:
                mismatches.append(str(path))
    return mismatches


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--write', action='store_true')
    stale = sync(parser.parse_args().write)
    if stale:
        raise SystemExit('Outdated skill clients: ' + ', '.join(stale))
