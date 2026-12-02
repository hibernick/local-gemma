# Optional macOS LaunchAgent

After a fresh installation of the updated local-gemma runtime,
run these commands as the logged-in macOS user, without sudo:

```sh
~/.local/bin/local-gemma-service install
~/.local/bin/local-gemma-service start
~/.local/bin/local-gemma-service status
~/.local/bin/local-gemma ask 'Return the word OK'
```

Installation writes a user LaunchAgent but does not enable or start it. Start
enables it at subsequent GUI logins and starts it now. Repeated install/start
does not overwrite a changed plist or restart a running instance.
Status reports launchd state, not model readiness: use an ask smoke test after
the model has loaded. The server binds to 127.0.0.1:9379 only.

The service runs once at login. There is deliberately no KeepAlive or automatic
restart on crash, to prevent repeated loading/failure loops. Inspect logs and
explicitly start again after resolving a failure.

```sh
tail -n 100 ~/Library/Logs/local-gemma/server.stderr.log
tail -n 100 ~/Library/Logs/local-gemma/server.stdout.log
~/.local/bin/local-gemma-service stop
~/.local/bin/local-gemma-service uninstall
```

Stop disables login startup and unloads only the managed LaunchAgent.
Uninstall additionally removes its plist; logs and model/configuration are
retained. A manually started or foreign listener is never terminated by these
commands. Stop any previous manually started local-gemma server in its own
terminal before starting the service. If the port is occupied by something else,
identify it manually (e.g. `lsof -nP -iTCP:9379 -sTCP:LISTEN`).
The service never automatically stops a server to switch modes.

For SDK agent maintenance:

```sh
~/.local/bin/local-gemma-service stop
~/.local/bin/local-gemma agent --workspace "$PWD" 'Investigate the code'
~/.local/bin/local-gemma-service start
```

If stop has not yet released the engine lock, retry agent mode after shutdown
completes. Leave the service stopped if you do not want login startup.
The updated manual server wrapper and SDK agent share an advisory per-user
engine lock; they also check port occupancy. This guards supported entry points,
not arbitrary external programs or older unguarded SDK clients. An external
process can still race to bind the port; the server then fails without a restart
loop. No cloud fallback is introduced.

To retain manual-only operation, do not install the service (or uninstall it);
use `~/.local/bin/local-gemma-serve` and Ctrl+C as before. The wrapper fixes host,
port and configuration and no longer accepts server overrides. Existing custom
installations must be backed up before updating; do not overwrite them manually.
If using a previous installation, stop the old server before upgrading. The
`--upgrade-skill` option updates only SKILL.md and is insufficient for this
service. For a runtime migration, first move the existing skill directory and
CLI wrappers to a private backup location, run the fresh installer, and review
and selectively restore custom configuration (not the old runtime or wrappers).
Retain the backup for rollback; do not activate the service before reviewing
custom changes.

## Apple Silicon verification (requires the real machine and installed model)

1. Install twice; confirm the second invocation is harmless and does not start
   the server. Start twice, compare launchd PID, and run the ask smoke test.
2. Stop twice; confirm the job is unloaded and disabled with status. Verify
   no listener at port 9379. Start again and verify ask.
3. Stop and run a temporary foreign localhost listener on 9379; start must
   fail without terminating that listener. Repeat with the manual Gemma server.
4. Stop the service and run SDK agent mode. In another terminal, try starting
   the service or manual server; both must refuse while the SDK lock is held.
   Conversely, SDK mode must refuse while the server is running.
5. Check login startup and explicit-stop persistence across login sessions.
   Verify a failed server invocation stays stopped, with stderr logged.
6. Uninstall twice; verify the plist is gone and logs remain.

Unit tests: `python3 -m unittest discover -s tests -p 'test_service.py' -v`.
They require neither the model nor launchd.
