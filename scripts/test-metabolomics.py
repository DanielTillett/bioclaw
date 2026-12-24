"""Offline tests for the HMDB stdio server and BioClaw guides."""

import ast
import os
import re
import runpy
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
SKILLS = ROOT / 'container/skills'


class MetabolomicsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        sys.path.insert(0, str(SKILLS / 'clinical-trial-landscape/scripts'))
        from mcp_client import McpClient

        checkout = Path(
            os.getenv('HMDB_MCP_SERVER_PATH') or ROOT.parent / 'hmdb-mcp-server'
        ).resolve()
        fixture = checkout / 'fixtures/api.js'
        if not fixture.is_file():
            raise FileNotFoundError(f'Missing HMDB fixture at {fixture}')
        cls.client = McpClient('hmdb', str(checkout))
        with patch.dict(os.environ, {'NODE_OPTIONS': '--import=' + fixture.as_uri()}):
            cls.client.connect()
        cls.addClassCleanup(cls.client.close)
        cls.client.msg_id += 1
        cls.client._send(
            {
                'jsonrpc': '2.0',
                'id': cls.client.msg_id,
                'method': 'tools/list',
                'params': {},
            }
        )
        (cls.tool,) = cls.client._recv()['result']['tools']

    def test_tool(self):
        self.assertEqual(self.tool['name'], 'hmdb_data')
        schema = self.tool['inputSchema']
        self.assertFalse({'allOf', 'oneOf', 'anyOf'} & schema.keys())
        self.assertEqual(len(schema['properties']['method']['enum']), 8)

    def test_guides(self):
        rules = {
            rule['if']['properties']['method']['const']: rule['then']
            for rule in self.tool['_meta']['methodRules']
        }
        covered = set()
        for guide in SKILLS.glob('*/SKILL.md'):
            text = guide.read_text()
            if 'mcp__hmdb__' not in text:
                continue
            with self.subTest(guide=guide.parent.name):
                self.assertEqual(
                    set(re.findall(r'mcp__hmdb__\w+', text)), {'mcp__hmdb__hmdb_data'}
                )
                section = (
                    text.split('### `mcp__hmdb__hmdb_data`', 1)[1]
                    .split('\n\n|', 1)[1]
                    .split('\n\n', 1)[0]
                )
                lines = section.splitlines()[2:]
                self.assertTrue(lines)
                for line in lines:
                    method, _, parameters = (
                        cell.strip() for cell in line.strip('|').split('|')
                    )
                    method = method.strip('`')
                    rule = rules[method]
                    covered.add(method)
                    self.assertEqual(
                        set(re.findall(r'`(\w+)`', parameters)),
                        set(rule['properties']) - {'method'},
                    )
                    self.assertEqual(
                        set(re.findall(r'`(\w+)` \(required\)', parameters)),
                        set(rule['required']) - {'method'},
                    )
        self.assertEqual(
            covered, set(self.tool['inputSchema']['properties']['method']['enum'])
        )

    def test_registration(self):
        container = ROOT / 'container'
        runner = (container / 'agent-runner/src/index.ts').read_text()
        self.assertIn('mcp__hmdb__*', runner)
        self.assertIn('/tmp/hmdb-mcp-server/build/index.js', runner)
        self.assertIn(
            "envPath: HMDB_MCP_SERVER_PATH, containerName: 'hmdb-mcp-server'",
            ' '.join((ROOT / 'src/container-runner.ts').read_text().split()),
        )
        for path in ['entrypoint.sh', 'build-mcp-bundled.sh']:
            self.assertIn('hmdb', (container / path).read_text().split())
        for path in ['Dockerfile', 'Dockerfile.mcp-bundled']:
            dependencies = (container / path).read_text().split()
            for package in [
                'fast-xml-parser@5',
                'cheerio@1',
                'axios@1',
                '@modelcontextprotocol/sdk@1',
            ]:
                self.assertIn(package, dependencies)

    def test_record(self):
        result = self.client.call(
            'hmdb_data', method='get_metabolite_properties', hmdb_id='HMDB00001'
        )
        self.assertEqual(result['hmdb_id'], 'HMDB0000001')
        self.assertEqual(result['experimental_properties'][0]['value'], 'measured')
        self.assertEqual(result['predicted_properties'][0]['value'], 'predicted')

    def test_search(self):
        result = self.client.call(
            'hmdb_data', method='search_by_mass', mass=100, tolerance=0
        )
        self.assertEqual(result['results'][0]['monoisotopic_molecular_weight'], 100)
        self.assertEqual(result['tolerance'], 0)

    def test_verification(self):
        result = self.client.call(
            'hmdb_data', method='search_metabolites', query='blocked'
        )
        self.assertIn('verification', result['error'])


class RecipeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            import numpy as np
            import pandas as pd
        except ImportError as exc:
            raise unittest.SkipTest("Recipe tests need numpy and pandas") from exc
        cls.pd = pd
        cls.recipes = {"np": np, "pd": pd}
        for name in ("SKILL.md", "spectral-recipes.md"):
            guide = SKILLS / "metabolomics-analysis" / name
            for code in re.findall(
                r"```python\n(.*?)```", guide.read_text(), re.DOTALL
            ):
                if not any(
                    f"def {fn}(" in code
                    for fn in (
                        "identify_features",
                        "accurate_mass_search",
                        "cosine_similarity",
                    )
                ):
                    continue
                # Only load definitions from the examples. Skip file reads and exports.
                tree = ast.parse(code)
                tree.body = [
                    node
                    for node in tree.body
                    if isinstance(node, ast.FunctionDef)
                    or (
                        isinstance(node, ast.Assign)
                        and isinstance(node.targets[0], ast.Name)
                        and node.targets[0].id in {"ADDUCTS_POS", "ADDUCTS_NEG"}
                    )
                ]
                with TemporaryDirectory() as directory:
                    module = Path(directory) / "recipes.py"
                    module.write_text(ast.unparse(tree))
                    cls.recipes.update(
                        runpy.run_path(str(module), init_globals={"np": np, "pd": pd})
                    )

    def test_mass_results(self):
        db = self.pd.DataFrame(
            {"compound_id": ["A"], "name": ["Example"], "monoisotopic_mass": [100.0]}
        )
        search = self.recipes["accurate_mass_search"]
        self.assertEqual(len(search([101.007276, 51.007276], db)), 2)
        self.assertEqual(len(search([118.033826], db, ppm_tolerance=0.1)), 1)
        empty = search([20], db)
        self.assertTrue(empty.empty)
        self.assertIn("compound_id", empty)
        db = db.rename(columns={"compound_id": "hmdb_id", "monoisotopic_mass": "mass"})
        match = self.recipes["identify_features"]
        self.assertEqual(len(match([118.033826], db, ppm=0.1)), 1)
        self.assertTrue(match([20], db).empty)
        self.assertEqual(match([101.007276], db)["hmdb_id"].tolist(), ["A"])

    def test_peak_matching(self):
        score = self.recipes["cosine_similarity"]
        self.assertEqual(score([], [[10, 1]]), 0)
        self.assertEqual(score([[10, 0]], [[10, 0]]), 0)
        self.assertEqual(score([[10, 1]], [[10, 1]]), 1)
        self.assertAlmostEqual(score([[10, 1], [10.001, 1]], [[10, 1]]), 2**-0.5)
        matches = self.recipes["match_ms2_to_library"]({"A": [[10, 1]]}, {})
        self.assertIsNone(matches.iloc[0]["match"])


if __name__ == '__main__':
    unittest.main()
