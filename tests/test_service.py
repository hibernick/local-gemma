import os
from pathlib import Path
import plistlib
import socket
import sys
import tempfile
import unittest
from unittest.mock import patch, call

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "local-gemma/scripts"))
import service


class ServiceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        home = Path(self.temp.name) / "path with spaces & XML"
        self.home = patch.object(service.Path, "home", return_value=home)
        self.home.start()
        self.addCleanup(self.home.stop)
        wrapper = service.wrapper_path()
        wrapper.parent.mkdir(parents=True)
        wrapper.touch()
        wrapper.chmod(0o755)
        self.s = service.Service()

    def test_plist_paths_and_no_restart(self):
        data = plistlib.loads(plistlib.dumps(self.s.data))
        self.assertEqual(data["ProgramArguments"], [str(service.wrapper_path())])
        self.assertTrue(Path(data["ProgramArguments"][0]).is_absolute())
        self.assertEqual(data["Label"], service.LABEL)
        self.assertTrue(data["RunAtLoad"])
        self.assertFalse(data["KeepAlive"])
        self.assertEqual(data["StandardErrorPath"], str(self.s.logs / "server.stderr.log"))
        self.assertEqual(service.launch_command("bootstrap", self.s.domain, str(self.s.path)),
                         ["/bin/launchctl", "bootstrap", self.s.domain, str(self.s.path)])

    def test_install_idempotent_disabled(self):
        with patch.object(self.s, "job", return_value=None), patch.object(self.s, "call") as run:
            self.s.install()
            self.s.install()
            run.assert_called_once_with("disable", self.s.target)
        self.s.verify_plist()

    def test_start_and_repeated_start(self):
        with patch.object(self.s, "verify_plist"), patch.object(self.s, "job", side_effect=[None, "pid = 123\n"]), \
                patch.object(service, "ensure_port_free"), patch.object(self.s, "call") as run:
            self.s.start()
            self.s.start()
            self.assertEqual(run.call_args_list, [
                call("enable", self.s.target), call("bootstrap", self.s.domain, str(self.s.path))])

    def test_start_loaded_failed_job_without_force(self):
        with patch.object(self.s, "verify_plist"), patch.object(self.s, "job", return_value="state = not running"), \
                patch.object(service, "ensure_port_free"), patch.object(self.s, "call") as run:
            self.s.start()
            self.assertEqual(run.call_args_list, [
                call("enable", self.s.target), call("kickstart", self.s.target)])

    def test_busy_port_does_not_touch_launchd(self):
        with patch.object(self.s, "verify_plist"), patch.object(self.s, "job", return_value=None), \
                patch.object(service, "ensure_port_free", side_effect=RuntimeError("occupied")), \
                patch.object(self.s, "call") as run:
            with self.assertRaisesRegex(RuntimeError, "occupied"):
                self.s.start()
            run.assert_not_called()

    def test_stop_and_uninstall(self):
        with patch.object(self.s, "job", side_effect=[None, "pid = 42", None, None]), \
                patch.object(self.s, "call") as run:
            self.s.install()
            run.reset_mock()
            self.s.stop()
            self.s.uninstall()
            self.s.uninstall()
            self.assertEqual(run.call_args_list, [
                call("disable", self.s.target), call("bootout", self.s.target),
                call("disable", self.s.target)])
        self.assertFalse(self.s.path.exists())
        self.assertTrue(self.s.logs.is_dir())

    def test_modified_plist_not_overwritten(self):
        with patch.object(self.s, "job", return_value=None), patch.object(self.s, "call"):
            self.s.install()
            self.s.path.write_bytes(plistlib.dumps({"Label": "custom"}))
            with self.assertRaisesRegex(RuntimeError, "differs"):
                self.s.install()
            with self.assertRaisesRegex(RuntimeError, "differs"):
                self.s.uninstall()
            self.assertTrue(self.s.path.exists())

    def test_lock_excludes_and_releases(self):
        with service.engine_lock():
            with self.assertRaisesRegex(RuntimeError, "busy"):
                with service.engine_lock():
                    self.fail("second engine lock acquired")
        with service.engine_lock():
            pass

    def test_foreign_listener_is_not_killed(self):
        with socket.socket() as foreign:
            foreign.bind((service.HOST, 0))
            foreign.listen()
            with patch.object(service, "PORT", foreign.getsockname()[1]):
                with self.assertRaisesRegex(RuntimeError, "occupied"):
                    service.ensure_port_free()
                with socket.create_connection(foreign.getsockname(), timeout=2) as client:
                    foreign.settimeout(2)
                    conn, _ = foreign.accept()
                    with conn:
                        client.sendall(b'ok')
                        self.assertEqual(conn.recv(2), b'ok')
        # Releasing the socket lets the caller proceed; no process was signalled.

    def test_serve_fixed_endpoint_and_inherited_lock(self):
        def fake_exec(path, args):
            self.assertEqual(args[1:6], ["serve", "--host", "127.0.0.1", "--port", "9379"])
            self.assertEqual(path, str(Path(sys.executable).parent / "litert-lm"))
            with self.assertRaisesRegex(RuntimeError, "busy"):
                with service.engine_lock():
                    pass
        with patch.object(service, "ensure_port_free"), patch.object(service.os, "execv", side_effect=fake_exec):
            service.serve()
        with service.engine_lock():
            pass


if __name__ == "__main__":
    unittest.main()
