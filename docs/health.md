# Local HTTP health and diagnostics

Run either command without a prompt:

    ~/.local/bin/local-gemma status
    ~/.local/bin/local-gemma doctor

Both send a bounded GET to the configured loopback server's /v1/models
endpoint and check that gemma4-26b is listed. No generation or service
startup occurs. This verifies API reachability and registration, **not**
that the checkpoint can load, that it is warm, or that the listener is
authentically LiteRT. An unrelated compatible service could return the
same metadata. The CLI cannot establish port ownership from HTTP alone.

Every ask preflights before sending the prompt. The default preflight
deadline is 5 seconds; use --preflight-timeout SECONDS to change it.
--timeout controls the separate generation socket timeout (not a total
generation wall-clock deadline). HTTP proxies and redirects are disabled;
only literal HTTP loopback endpoints are accepted.

stdout is reserved for generated text. Health results, warnings and
failures go to stderr. Stable exit codes:

| Code | Meaning |
| --- | --- |
| 0 | Success |
| 1 | Other CLI/SDK error |
| 2 | Invalid CLI arguments |
| 3 | OS permission denied (EPERM/EACCES) |
| 4 | Connection refused |
| 5 | Timeout |
| 6 | Unexpected endpoint/model (including HTTP 404/405/redirect) |
| 7 | Invalid API response |
| 8 | Port conflict (EADDRINUSE, only when directly observed) |
| 9 | Other transport or HTTP error |
| 130 | Interrupted |

A refusal is not permission denial; a permission denial says nothing
about whether the server is running. An unexpected listener may indicate
a port conflict, but the client cannot prove this. If starting the server
reports address already in use, run status and inspect the listener
(lsof -nP -iTCP:9379 -sTCP:LISTEN on macOS). Do not start a duplicate,
kill the existing listener, or change global sandbox settings.

Manual server controls: run ~/.local/bin/local-gemma-serve in a terminal
only when the server is known to be stopped; Ctrl+C in that terminal
stops it. No CLI health/ask operation starts or stops processes. If using
a separately installed service manager, use its explicit controls.
For Codex loopback permission errors, request explicit approval for the
narrowly scoped local command if policy permits, or use a regular
terminal. Do not bypass sandbox policy, retry after approval is denied,
or fall back to a cloud model.

## Automated tests

    python3 -m unittest discover -s tests -p test_health.py -v

Uses a local fake HTTP server and injected errors. No model or SDK needed.

## Required manual verification on the real Mac

With the installed CLI updated and the existing server running:

    ~/.local/bin/local-gemma status
    ~/.local/bin/local-gemma ask 'Return only the integer 17 * 23.'
    time ~/.local/bin/local-gemma ask 'Return only the integer 17 * 23.'

Expected: status reports the model is listed (no generation); both asks
return 391; second request is warm. Confirm HTTP 200 in the local server
log. Also confirm the status command does not start another server.
Record the actual runtime/version, exit codes and warm timing in issue #3.
Do not treat this procedure as a completed real-hardware test.
