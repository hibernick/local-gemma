import copy
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import urllib.error

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'local-gemma/scripts'))
import google_backend as cloud
import gemma


class GoogleTests(unittest.TestCase):
    def setUp(self):
        self.env = patch.dict(os.environ, {'GEMINI_API_KEY': 'fake-key'}, clear=True)
        self.env.start()
        self.addCleanup(self.env.stop)

    def test_ask(self):
        content = {'role': 'model', 'parts': [{'text': 'hidden', 'thought': True}, {'text': '391'}]}
        with patch.object(cloud, 'generate', return_value=(content, 'STOP')) as generate:
            self.assertEqual(cloud.run('17*23', cloud.DEFAULT_MODEL, 10), '391')
            self.assertNotIn('tools', generate.call_args.args[2])

    def test_cli_no_local_preflight(self):
        with patch.object(sys, 'argv', ['local-gemma', 'ask', '--backend', 'google', '--model', 'gemma-4-31b-it', '--stdin']), \
             patch.object(sys.stdin, 'read', return_value='task'), patch.object(cloud, 'run', return_value='OK') as run, \
             patch.object(gemma, 'preflight', side_effect=AssertionError('local preflight')):
            self.assertEqual(gemma.main(), 0)
            run.assert_called_once_with('task', 'gemma-4-31b-it', 600, None)

    def test_no_key(self):
        with patch.dict(os.environ, {}, clear=True), self.assertRaisesRegex(cloud.GoogleError, 'set GEMINI_API_KEY'):
            cloud.run('task', cloud.DEFAULT_MODEL, 10)

    def test_429_no_key_in_error(self):
        error = urllib.error.HTTPError('https://example.test', 429, 'fake-key', {}, None)
        with patch('urllib.request.build_opener') as opener:
            opener.return_value.open.side_effect = error
            with self.assertRaisesRegex(cloud.GoogleError, 'HTTP 429') as ctx:
                cloud.generate(cloud.DEFAULT_MODEL, 'fake-key', {}, 1)
            self.assertNotIn('fake-key', str(ctx.exception))
            self.assertEqual(opener.return_value.open.call_count, 1)
            req = opener.return_value.open.call_args.args[0]
            self.assertNotIn('fake-key', req.full_url)
            self.assertEqual(req.get_header('X-goog-api-key'), 'fake-key')

    def test_agent_round_trip(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            subprocess.run(['git', 'init', '-q', str(root)], check=True)
            (root / 'hello.txt').write_text('hello world')
            (root / '.env').write_text('secret')
            (root / 'link').symlink_to('/etc/passwd')
            (root / 'private.txt').write_text('untracked')
            subprocess.run(['git', '-C', str(root), 'add', 'hello.txt', '.env', 'link'], check=True)
            first = {'role': 'model', 'parts': [{'functionCall': {
                'name': 'view_file', 'args': {'path': 'hello.txt'}, 'id': '123'},
                'thoughtSignature': 'opaque'}]}
            second = {'role': 'model', 'parts': [{'text': 'found hello'}]}
            history = []
            def fake(model, key, payload, timeout):
                history.append(copy.deepcopy(payload))
                return (first if len(history) == 1 else second, 'STOP')
            with patch.object(cloud, 'generate', side_effect=fake):
                self.assertEqual(cloud.run('find hello', cloud.DEFAULT_MODEL, 10, root), 'found hello')
            self.assertEqual(history[1]['contents'][1], first)
            self.assertEqual(history[1]['contents'][2]['parts'][0]['functionResponse'],
                             {'name': 'view_file', 'id': '123', 'response': {'text': 'hello world'}})
            workspace = cloud.Workspace(root, 10)
            for path in ('../etc/passwd', '.env', 'link', 'private.txt'):
                self.assertIn('error', workspace.call('view_file', {'path': path}, float('inf')))
            self.assertIn('error', workspace.call('shell', {'query': 'make'}, float('inf')))


if __name__ == '__main__':
    unittest.main()
