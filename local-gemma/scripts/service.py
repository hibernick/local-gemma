"""Opt-in macOS user service and shared engine exclusion."""
import argparse
from contextlib import contextmanager
import errno
import fcntl
import os
from pathlib import Path
import plistlib
import re
import socket
import subprocess
import sys

LABEL = "io.github.hibernick.local-gemma"
HOST, PORT = "127.0.0.1", 9379
LAUNCHCTL = "/bin/launchctl"


def state_dir():
    return Path.home() / "Library/Application Support/local-gemma"


def plist_path():
    return Path.home() / "Library/LaunchAgents" / (LABEL + ".plist")


def wrapper_path():
    return Path.home() / ".local/bin/local-gemma-serve"


@contextmanager
def lock(name):
    directory = state_dir()
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    # Never unlink the lock file: another process may hold its inode.
    with (directory / (name + ".lock")).open("a+b") as handle:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise RuntimeError(
                "local-gemma " + name + " is busy; stop the server or wait for the SDK agent"
            ) from exc
        yield handle


def engine_lock():
    return lock("engine")


def ensure_port_free():
    # Probe the fixed endpoint without terminating or contacting an existing server.
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            probe.bind((HOST, PORT))
            probe.listen(1)
        except OSError as exc:
            if exc.errno == errno.EADDRINUSE:
                raise RuntimeError(
                    f"{HOST}:{PORT} is occupied; stop the existing server manually "
                    "or choose a different time for SDK mode. No process was killed."
                ) from exc
            raise


def plist_data(wrapper, logs):
    return {
        "Label": LABEL,
        "ProgramArguments": [str(wrapper)],
        "RunAtLoad": True,
        "KeepAlive": False,
        "StandardOutPath": str(logs / "server.stdout.log"),
        "StandardErrorPath": str(logs / "server.stderr.log"),
    }


def launch_command(*args):
    return [LAUNCHCTL, *args]


class Service:
    def __init__(self):
        self.domain = "gui/" + str(os.getuid())
        self.target = self.domain + "/" + LABEL
        self.path = plist_path()
        self.logs = Path.home() / "Library/Logs/local-gemma"
        self.data = plist_data(wrapper_path(), self.logs)

    def call(self, *args, check=True):
        result = subprocess.run(
            launch_command(*args), capture_output=True, text=True
        )
        if check and result.returncode:
            raise RuntimeError(
                "launchctl " + args[0] + ": " +
                (result.stderr.strip() or result.stdout.strip() or str(result.returncode))
            )
        return result

    def job(self):
        result = self.call("print", self.target, check=False)
        if result.returncode == 0:
            return result.stdout
        # Do not mistake a missing GUI session or permission failure for an absent job.
        self.call("print", self.domain)
        error = (result.stdout + result.stderr).lower()
        if result.returncode == 113 or "could not find service" in error or "no such process" in error:
            return None
        raise RuntimeError("Cannot inspect LaunchAgent: " + error.strip())

    def running(self, job):
        return job is not None and bool(re.search(r"(?m)^\s*pid\s*=\s*[1-9]\d*\s*$", job))

    def verify_plist(self):
        if self.path.is_symlink() or not self.path.is_file():
            raise RuntimeError("No matching installed LaunchAgent; run local-gemma-service install")
        with self.path.open("rb") as handle:
            if plistlib.load(handle) != self.data:
                raise RuntimeError("Existing LaunchAgent differs; inspect it manually before replacing it")

    def install(self):
        if not os.access(wrapper_path(), os.X_OK):
            raise RuntimeError("Server wrapper missing; run install.sh first")
        if self.path.exists() or self.path.is_symlink():
            self.verify_plist()
            return
        if self.job() is not None:
            raise RuntimeError("A job with this label already exists without the expected plist")
        self.logs.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        # Installation alone is opt-in and does not start an engine, even at next login.
        self.call("disable", self.target)
        with self.path.open("xb") as handle:
            plistlib.dump(self.data, handle)

    def start(self):
        self.verify_plist()
        job = self.job()
        if self.running(job):
            return
        # Check both lock and endpoint, then release the lock so the launched wrapper
        # can acquire it. The wrapper repeats both checks to close the startup race.
        with engine_lock():
            ensure_port_free()
        self.call("enable", self.target)
        if job is None:
            self.call("bootstrap", self.domain, str(self.path))
        else:
            self.call("kickstart", self.target)

    def stop(self):
        job = self.job()
        if not self.path.exists() and not self.path.is_symlink():
            if job is not None:
                raise RuntimeError("Refusing to stop a job without the expected plist")
            return
        self.verify_plist()
        # Persist an explicit stop across logins; never signal a port owner.
        self.call("disable", self.target)
        if job is not None:
            self.call("bootout", self.target)

    def uninstall(self):
        self.stop()
        if self.path.exists():
            self.path.unlink()

    def status(self):
        job = self.job()
        print("Installed:", self.path.is_file())
        print("Loaded:", job is not None)
        print("Running (launchd PID, not HTTP readiness):", self.running(job))
        if job is not None:
            print(job.rstrip())
        print("Login policy:")
        print(self.call("print-disabled", self.domain).stdout.rstrip())
        try:
            with engine_lock():
                print("Engine lock: free")
                ensure_port_free()
                print(f"Endpoint {HOST}:{PORT}: free")
        except RuntimeError as exc:
            print(str(exc))
        print("Logs:", self.logs)


def serve():
    # Keep the advisory lock across exec, for the entire server process lifetime.
    # No extra CLI arguments can override the localhost endpoint.
    executable = Path(sys.executable).parent / "litert-lm"
    config = Path(__file__).absolute().parent.parent / "litert-config.json"
    with engine_lock() as handle:
        ensure_port_free()
        os.set_inheritable(handle.fileno(), True)
        os.execv(str(executable), [
            str(executable), "serve", "--host", HOST, "--port", str(PORT),
            "--config", str(config),
        ])


def main():
    parser = argparse.ArgumentParser(description="Manage local-gemma's optional user LaunchAgent")
    parser.add_argument("command", choices=["install", "start", "stop", "status", "uninstall", "serve"])
    args = parser.parse_args()
    try:
        if args.command == "serve":
            serve()
        else:
            if sys.platform != "darwin":
                raise RuntimeError("LaunchAgent management requires macOS and a logged-in GUI user")
            with lock("service"):
                getattr(Service(), args.command)()
        return 0
    except (OSError, RuntimeError, ValueError, plistlib.InvalidFileException) as exc:
        print(f"local-gemma-service: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
