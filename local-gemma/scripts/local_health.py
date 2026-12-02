"""Local-only HTTP diagnostics; no service lifecycle operations."""
import errno
import http.client
import json
import queue
import socket
import threading
import urllib.error
import urllib.request
from urllib.parse import urlsplit, urlunsplit

PERMISSION = 3
REFUSED = 4
TIMEOUT = 5
UNEXPECTED = 6
INVALID = 7
PORT_CONFLICT = 8
TRANSPORT = 9
MAX_MODELS_BYTES = 1024 * 1024

HINTS = {
    PERMISSION: "Loopback access denied. In Codex request explicit approval for the narrowly scoped local-gemma command, if policy permits; otherwise try a normal terminal. Do not start another server.",
    REFUSED: "No connection accepted at the configured endpoint. Check service status; if stopped, start ~/.local/bin/local-gemma-serve explicitly.",
    TIMEOUT: "The local request timed out. Check service logs and load; do not assume the server is stopped.",
    UNEXPECTED: "Check the expected model registration and which service owns the port (e.g. lsof -nP -iTCP:9379 -sTCP:LISTEN for the default port). Do not kill or restart it automatically.",
    INVALID: "The endpoint returned an invalid API response. Check the local server logs and API compatibility.",
    PORT_CONFLICT: "Address already in use. Inspect the listener; an existing healthy server may already be running. Do not start another or kill the listener.",
    TRANSPORT: "Check the local service logs and HTTP/API compatibility.",
}


class LocalError(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


def classify(exc, phase):
    if isinstance(exc, LocalError):
        return exc
    if isinstance(exc, urllib.error.HTTPError):
        code = UNEXPECTED if exc.code in (404, 405) or 300 <= exc.code < 400 else TRANSPORT
        status = exc.code
        exc.close()
        return LocalError(code, f"{phase}: HTTP {status}")
    reason = exc.reason if isinstance(exc, urllib.error.URLError) else exc
    number = getattr(reason, 'errno', None)
    if isinstance(reason, PermissionError) or number in (errno.EPERM, errno.EACCES):
        code = PERMISSION
    elif isinstance(reason, ConnectionRefusedError) or number == errno.ECONNREFUSED:
        code = REFUSED
    elif isinstance(reason, (TimeoutError, socket.timeout)) or number == errno.ETIMEDOUT:
        code = TIMEOUT
    elif number == errno.EADDRINUSE:
        code = PORT_CONFLICT
    elif isinstance(reason, (json.JSONDecodeError, UnicodeError, http.client.BadStatusLine,
                             http.client.IncompleteRead)):
        code = INVALID
    else:
        code = TRANSPORT
    # Do not echo arbitrary server bodies, URLs containing credentials, or prompts.
    return LocalError(code, f"{phase}: {type(reason).__name__}" +
                      (f" (errno {number})" if number is not None else ""))


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def local_urls(chat_url):
    try:
        parts = urlsplit(chat_url)
        if (parts.scheme != 'http' or parts.hostname not in ('127.0.0.1', '::1')
                or parts.username is not None or parts.password is not None
                or parts.port is None or parts.path != '/v1/chat/completions'
                or parts.query or parts.fragment):
            raise ValueError()
    except ValueError:
        raise LocalError(UNEXPECTED, "Expected an explicit HTTP loopback chat endpoint") from None
    return urlunsplit(parts._replace(path='/v1/models')), chat_url


def request_json(url, timeout, phase, payload=None, limit=None):
    req = urllib.request.Request(
        url, data=None if payload is None else json.dumps(payload).encode('utf-8'),
        headers={'Accept': 'application/json', 'Content-Type': 'application/json'})
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
    try:
        with opener.open(req, timeout=timeout) as response:
            if limit is None:
                return json.load(response)
            raw = response.read(limit + 1)
            if len(raw) > limit:
                raise LocalError(INVALID, f"{phase}: response exceeds size limit")
            return json.loads(raw)
    except (OSError, ValueError, http.client.HTTPException, LocalError) as exc:
        raise classify(exc, phase) from None


def preflight(chat_url, model, timeout):
    models_url, _ = local_urls(chat_url)
    # urllib's socket timeout alone is not a wall-clock deadline (slow trickles).
    # Only the read-only GET runs in this daemon; it can never submit a prompt.
    result = queue.Queue(maxsize=1)

    def check():
        try:
            data = request_json(models_url, timeout, 'preflight', limit=MAX_MODELS_BYTES)
            if not isinstance(data, dict) or not isinstance(data.get('data'), list):
                raise LocalError(INVALID, "preflight: expected a model list")
            if any(not isinstance(item, dict) or not isinstance(item.get('id'), str)
                   for item in data['data']):
                raise LocalError(INVALID, "preflight: malformed model entry")
            if not any(item['id'] == model for item in data['data']):
                raise LocalError(UNEXPECTED, f"preflight: expected model {model!r} is not listed")
            result.put(None)
        except Exception as exc:
            result.put(classify(exc, 'preflight'))

    threading.Thread(target=check, daemon=True).start()
    try:
        error = result.get(timeout=timeout)
    except queue.Empty:
        raise LocalError(TIMEOUT, "preflight: deadline exceeded") from None
    if error is not None:
        raise error


def completion(chat_url, model, prompt, timeout):
    _, url = local_urls(chat_url)
    payload = {'model': model, 'messages': [{'role': 'user', 'content': prompt}], 'stream': False}
    result = request_json(url, timeout, 'generation', payload)
    try:
        choice = result['choices'][0]
        content = choice['message']['content']
        if not isinstance(content, str) or not content.strip():
            raise ValueError()
        finish = choice.get('finish_reason')
    except (KeyError, IndexError, TypeError, AttributeError, ValueError):
        raise LocalError(INVALID, "generation: missing or invalid completion text") from None
    if 'model' in result and result['model'] != model:
        raise LocalError(UNEXPECTED, "generation: response model differs from expected model")
    return content, finish
