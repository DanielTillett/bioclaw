"""Run the staged Python MCP server without credentials or remote queries."""

import json
import os
import re
import select
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CONTAINER = ROOT / 'container'
CHECKOUT = Path(
    os.getenv('PATENTS_MCP_SERVER_PATH') or ROOT.parent / 'patents-mcp'
).resolve()


class PatentTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.python = CHECKOUT / '.venv/bin/python'
        if not cls.python.is_file():
            raise FileNotFoundError(f'Run uv sync --locked in {CHECKOUT}')
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.base = Path(tmp.name)
        container = cls.base / 'container'
        container.mkdir()
        script = container / 'build-mcp-bundled.sh'
        shutil.copyfile(CONTAINER / script.name, script)
        inspect = cls.base / 'inspect'
        inspect.write_text(
            '#!/bin/bash\nset -eu\ncp -R container/mcp-servers-stage/patents-mcp-server staged\n'
        )
        inspect.chmod(0o700)
        subprocess.run(
            ['bash', str(script)],
            check=True,
            cwd=cls.base,
            env={
                'PATH': os.environ['PATH'],
                'PATENTS_MCP_SERVER_PATH': str(CHECKOUT),
                'CONTAINER_RUNTIME': str(inspect),
            },
            stdout=subprocess.DEVNULL,
        )
        cls.source = cls.base / 'staged/src'
        requests = [
            (
                'initialize',
                {
                    'protocolVersion': '2025-06-18',
                    'clientInfo': {'name': 'test', 'version': '1'},
                    'capabilities': {},
                },
            ),
            ('notifications/initialized', {}),
            ('tools/list', {}),
            (
                'tools/call',
                {
                    'name': 'uspto_patents',
                    'arguments': {'method': 'get_app', 'app_num': '12345678'},
                },
            ),
            (
                'tools/call',
                {'name': 'google_search_patents', 'arguments': {'query': 'example'}},
            ),
        ]
        lines = []
        for index, (method, params) in enumerate(requests):
            message = {'jsonrpc': '2.0', 'method': method, 'params': params}
            if not method.startswith('notifications/'):
                message['id'] = index
            lines.append(json.dumps(message))
        env = {
            'PATH': os.environ['PATH'],
            'PYTHONPATH': str(cls.source),
            'HOME': tmp.name,
            'PYTHON_DOTENV_DISABLED': '1',
        }
        probe = subprocess.run(
            [
                str(cls.python),
                '-B',
                '-P',
                '-c',
                'import patent_mcp_server as p;print(p.__file__)',
            ],
            env=env,
            cwd=cls.base,
            check=True,
            capture_output=True,
            text=True,
        )
        if (
            not Path(probe.stdout.strip())
            .resolve()
            .is_relative_to(cls.source.resolve())
        ):
            raise AssertionError('Python loaded the wrong checkout')
        cls.messages = {}
        with subprocess.Popen(
            [str(cls.python), '-B', '-P', '-m', 'patent_mcp_server'],
            env=env,
            cwd=cls.base,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            text=True,
        ) as proc:
            assert proc.stdin and proc.stdout
            try:
                for index, line in enumerate(lines):
                    proc.stdin.write(line + '\n')
                    proc.stdin.flush()
                    if index == 1:
                        continue
                    if not select.select([proc.stdout], [], [], 20)[0]:
                        raise TimeoutError('No response from the staged Patents server')
                    reply = json.loads(proc.stdout.readline())
                    if reply.get('id') != index:
                        raise AssertionError('Unexpected MCP reply')
                    cls.messages[index] = reply['result']
                proc.stdin.close()
                if proc.wait(timeout=10) != 0:
                    raise AssertionError('Patents server failed to shut down')
            finally:
                if proc.poll() is None:
                    proc.kill()
        cls.tools = {tool['name']: tool for tool in cls.messages[2]['tools']}

    def test_package(self):
        files = [p for p in (self.base / 'staged').rglob('*') if p.is_file()]
        self.assertTrue(
            all(
                p.suffix == '.py' or p.name in {'search_query.json', 'LICENSE.md'}
                for p in files
            )
        )
        self.assertTrue(
            (self.source / 'patent_mcp_server/json/search_query.json').is_file()
        )
        self.assertEqual(len(self.tools), 8)

    def test_credentials_are_optional(self):
        for index, key in [(3, 'USPTO_API_KEY'), (4, 'GOOGLE_CLOUD_PROJECT')]:
            message = self.messages[index]
            self.assertTrue(message['isError'])
            self.assertIn(key, message['content'][0]['text'])

    def test_guide(self):
        guide = (CONTAINER / 'skills/pharma-patent-analyst/SKILL.md').read_text()
        names = set(re.findall(r'mcp__patents__(\w+)', guide))
        self.assertIn('uspto_patents', names)
        self.assertFalse(names - self.tools.keys())
        methods = set(
            re.findall(
                r'^\| `(\w+)`',
                guide.split('### `mcp__patents__uspto_patents`')[1].split('###')[0],
                re.MULTILINE,
            )
        )
        available = self.tools['uspto_patents']['inputSchema']['properties']['method'][
            'enum'
        ]
        self.assertIn('ppubs_search_patents', methods)
        self.assertFalse(methods - set(available))

    def test_runtime(self):
        runner = (CONTAINER / 'agent-runner/src/index.ts').read_text()
        self.assertIn('mcp__patents__*', runner)
        self.assertIn('PYTHONPATH: patentsSource', runner)
        self.assertLess(
            runner.index('/opt/patents-mcp-server/src'),
            runner.index('/opt/mcp-bundled/patents-mcp-server/src'),
        )
        self.assertIn("args: ['-B', '-P', '-m', 'patent_mcp_server']", runner)
        for file in ['Dockerfile', 'Dockerfile.mcp-bundled']:
            text = (CONTAINER / file).read_text()
            self.assertIn('COPY --from=patents /opt/patents /opt/patents', text)
            self.assertIn('patents-requirements.txt', text)
        mounts = (ROOT / 'src/container-runner.ts').read_text()
        self.assertIn('/opt/patents-mcp-server/src/patent_mcp_server', mounts)
        self.assertIn("'USPTO_API_KEY'", mounts)


if __name__ == '__main__':
    unittest.main()
