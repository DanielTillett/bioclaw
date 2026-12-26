"""Offline client lifetime tests using synthetic responses."""

import contextlib
import inspect
import io
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))

import get_drug_safety_intelligence as module

analyse = module.get_drug_safety_intelligence
FLAGS = [name for name in inspect.signature(analyse).parameters if name.startswith('include_')]
SERVERS = ('drugbank', 'fda', 'ema', 'opentargets', 'ctgov', 'pubmed', 'biorxiv', 'cdc', 'chembl')


class FakeClient:
    instances = []
    failing = ()
    broken_close = ()

    def __init__(self, name):
        self.server_name, self.closed, self.connected = name, False, False
        self.instances.append(self)

    def connect(self):
        if self.server_name in self.failing:
            raise FileNotFoundError(self.server_name)
        self.connected = True

    def close(self):
        self.closed = True
        if self.server_name in self.broken_close:
            raise BrokenPipeError(self.server_name)

    def call(self, tool, **params):
        assert not self.closed, f'{self.server_name} called after close'
        return {}


class ClientLifetimeTests(unittest.TestCase):
    def analyse(self, failing=(), broken_close=(), **kwargs):
        self.client = type('Client', (FakeClient,), {
            'instances': [], 'failing': failing, 'broken_close': broken_close,
        })
        with patch.object(module, 'McpClient', self.client), contextlib.redirect_stdout(io.StringIO()):
            return analyse(**{'target_name': 'EXAMPLE', **dict.fromkeys(FLAGS, False), **kwargs})

    def assert_closed(self):
        self.assertEqual([c.server_name for c in self.client.instances], list(SERVERS))
        self.assertTrue(all(c.closed for c in self.client.instances if c.connected))

    def test_closes_after_success(self):
        result = self.analyse()
        self.assertEqual(result['input_summary']['drug_names'], ['EXAMPLE'])
        self.assertIn('risk_matrix', result)
        self.assert_closed()

    def test_closes_after_partial_startup(self):
        self.assertIn('risk_matrix', self.analyse(failing=('ema', 'chembl')))
        self.assert_closed()

    def test_runs_when_no_server_starts(self):
        self.assertIn('risk_matrix', self.analyse(failing=SERVERS))

    def test_closes_after_an_exception(self):
        with patch.object(module, 'build_risk_matrix', side_effect=RuntimeError('synthetic')):
            with self.assertRaisesRegex(RuntimeError, 'synthetic'):
                self.analyse()
        self.assert_closed()

    def test_failed_close_keeps_the_report(self):
        self.assertIn('risk_matrix', self.analyse(broken_close=('drugbank', 'chembl')))
        self.assert_closed()

    def test_injected_functions_stay_with_the_caller(self):
        caller = FakeClient('drugbank')
        self.analyse(mcp_funcs={'drugbank_search': lambda **kw: caller.call('drugbank_info', **kw)})
        self.assertEqual(self.client.instances, [])
        self.assertFalse(caller.closed)

    def test_missing_query_starts_no_clients(self):
        self.assertIn('error', self.analyse(target_name=None))
        self.assertEqual(self.client.instances, [])


if __name__ == '__main__':
    unittest.main()
