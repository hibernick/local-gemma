import contextlib
import errno
import io
import json
import socket
import sys
import threading
import time
import unittest
import urllib.error
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'local-gemma' / 'scripts'))
import gemma
import local_health as health


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def send_data(self, status, raw):
        self.send_response(status)
        self.send_header('Content-Length', str(len(raw)))
        self.end_headers()
        try:
            self.wfile.write(raw)
        except OSError:
            pass

    def do_GET(self):
        self.server.calls.append(('GET', self.path))
        if self.server.delay:
            time.sleep(self.server.delay)
        self.send_data(self.server.get_status, self.server.models)

    def do_POST(self):
        self.server.calls.append(('POST', self.path))
        self.server.payload = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
        self.send_data(self.server.post_status, self.server.completion)


class HealthTests(unittest.TestCase):
    def setUp(self):
        self.server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        self.server.calls = []
        self.server.delay = 0
        self.server.get_status = self.server.post_status = 200
        self.server.models = b'{"data":[{"id":"gemma4-26b"}]}'
        self.server.completion = b'{"model":"gemma4-26b","choices":[{"message":{"content":"391"}}]}'
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.url = f'http://127.0.0.1:{self.server.server_port}/v1/chat/completions'

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()

    def cli(self, *args, url=None):
        out, err = io.StringIO(), io.StringIO()
        with patch.object(gemma, 'URL', url or self.url), patch.object(sys, 'argv', ['local-gemma', *args]):
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                code = gemma.main()
        return code, out.getvalue(), err.getvalue()

    def test_status_and_doctor_are_read_only(self):
        for command in ('status', 'doctor'):
            code, out, err = self.cli(command)
            self.assertEqual((code, out), (0, ''))
            self.assertIn('generation not tested', err)
        self.assertEqual(self.server.calls, [('GET', '/v1/models')] * 2)

    def test_ask_preflights_then_generates(self):
        self.assertEqual(self.cli('ask', '17 * 23'), (0, '391\n', ''))
        self.assertEqual(self.server.calls, [('GET', '/v1/models'), ('POST', '/v1/chat/completions')])
        self.assertEqual(self.server.payload['messages'][0]['content'], '17 * 23')

    def test_wrong_model_blocks_generation(self):
        self.server.models = b'{"data":[{"id":"different"}]}'
        code, out, err = self.cli('ask', 'do not send')
        self.assertEqual((code, out), (health.UNEXPECTED, ''))
        self.assertIn('not listed', err)
        self.assertEqual(self.server.calls, [('GET', '/v1/models')])

    def test_invalid_api(self):
        for raw in (b'not json', b'{}', b'{"data":[null]}', b'{"data":[{"id":2}]}'):
            self.server.models = raw
            self.assertEqual(self.cli('status')[:2], (health.INVALID, ''))

    def test_foreign_http_listener(self):
        self.server.get_status = 404
        code, out, err = self.cli('status')
        self.assertEqual((code, out), (health.UNEXPECTED, ''))
        self.assertIn('which service owns the port', err)

    def test_generation_failure(self):
        self.server.completion = b'{"choices":[]}'
        self.assertEqual(self.cli('ask', 'x')[:2], (health.INVALID, ''))
        self.server.completion = b'{"model":"other","choices":[{"message":{"content":"x"}}]}'
        self.assertEqual(self.cli('ask', 'x')[:2], (health.UNEXPECTED, ''))
        self.server.post_status = 500
        self.assertEqual(self.cli('ask', 'x')[:2], (health.TRANSPORT, ''))

    def test_permission_and_port_conflict(self):
        for number, expected in ((errno.EPERM, health.PERMISSION),
                                 (errno.EACCES, health.PERMISSION),
                                 (errno.EADDRINUSE, health.PORT_CONFLICT),
                                 (errno.ECONNREFUSED, health.REFUSED)):
            error = urllib.error.URLError(OSError(number, 'injected'))
            with patch('urllib.request.OpenerDirector.open', side_effect=error):
                code, out, err = self.cli('ask', 'x')
            self.assertEqual((code, out), (expected, ''))
            self.assertIn(f'errno {number}', err)
        self.assertEqual(self.server.calls, [])

    def test_refused_real_socket(self):
        with socket.socket() as sock:
            sock.bind(('127.0.0.1', 0))  # reserved but not listening
            url = f'http://127.0.0.1:{sock.getsockname()[1]}/v1/chat/completions'
            self.assertEqual(self.cli('status', url=url)[:2], (health.REFUSED, ''))

    def test_preflight_deadline(self):
        self.server.delay = 3
        start = time.monotonic()
        self.assertEqual(self.cli('ask', 'x', '--preflight-timeout', '1')[:2], (health.TIMEOUT, ''))
        self.assertLess(time.monotonic() - start, 2.5)
        self.assertEqual(self.server.calls, [('GET', '/v1/models')])

    def test_nonloopback_rejected(self):
        self.assertEqual(self.cli('ask', 'x', url='http://example.com:80/v1/chat/completions')[:2],
                         (health.UNEXPECTED, ''))
        self.assertEqual(self.server.calls, [])

    def test_no_redirect_or_proxy(self):
        self.server.get_status = 302
        self.assertEqual(self.cli('ask', 'x')[:2], (health.UNEXPECTED, ''))
        self.assertEqual(self.server.calls, [('GET', '/v1/models')])
        self.server.get_status = 200
        with patch.dict('os.environ', {'http_proxy': 'http://127.0.0.1:1', 'no_proxy': ''}):
            self.assertEqual(self.cli('status')[:2], (0, ''))


if __name__ == '__main__':
    unittest.main()
