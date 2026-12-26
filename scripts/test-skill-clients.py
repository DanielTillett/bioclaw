"""Exercise packaged Python clients against a local stdio server."""
import runpy
import tempfile
import unittest
from pathlib import Path

SYNC = runpy.run_path(str(Path(__file__).with_name('sync-skill-clients.py')))
CLIENTS = sorted(SYNC['SKILLS'].glob('*/scripts/mcp_client.py'))
SERVER = r"""
const readline = require('node:readline');
const send = msg => console.log(JSON.stringify({jsonrpc: '2.0', ...msg}));
readline.createInterface({input: process.stdin}).on('line', line => {
    const {id, method, params} = JSON.parse(line);
    if (!method || id === undefined) return;
    send({method: 'notifications/message', params: {level: 'info', data: 'waiting'}});
    if (method === 'initialize') return send({id, result: {}});
    if (method === 'tools/list') return send({id, result: {tools: [{name: 'records'}]}});
    switch (params.name) {
        case 'partial': return process.stdout.write('{');
        case 'eof': return process.exit(0);
        case 'malformed': return console.log('not json');
        case 'wrong': return send({id: id + 1, result: {}});
        case 'boolean': return send({id: true, result: {}});
        case 'error': return send({id, result: {isError: true, content: []}});
        default:
            send({id: 'ping', method: 'ping'});
            send({id, result: {record: params.arguments.record}});
    }
});
"""


class ClientTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        (self.root / 'build').mkdir()
        (self.root / 'build/index.js').write_text(SERVER)

    def client(self, path=SYNC['SOURCE']):
        return runpy.run_path(str(path))['McpClient']('nlm', str(self.root))

    def test_packaged_clients(self):
        self.assertEqual(SYNC['sync'](), [])
        self.assertGreaterEqual(len(CLIENTS), 11)
        for path in CLIENTS:
            with self.subTest(path=path), self.client(path) as client:
                self.assertEqual(client.call(record=1), {'record': 1})
                self.assertEqual(client.call(record=2), {'record': 2})
                if path.parents[1].name in SYNC['RETURN_ERRORS']:
                    self.assertIn('error', client.call('error'))
                else:
                    with self.assertRaises(RuntimeError):
                        client.call('error')
            self.assertIsNone(client.proc)

    def test_protocol_failures(self):
        for invalid in ('eof', 'wrong', 'boolean', 'malformed'):
            with self.subTest(invalid=invalid), self.client() as client:
                with self.assertRaises(ConnectionError):
                    client.call(invalid)
                self.assertIsNone(client.proc)

    def test_partial_frame_has_a_deadline(self):
        with self.client() as client:
            client.RESPONSE_TIMEOUT_SECONDS = 0.1
            with self.assertRaises(TimeoutError):
                client.call('partial')


if __name__ == '__main__':
    unittest.main()
