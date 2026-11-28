import importlib.util
import json
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

from openclaw_ephemeral import gateway_lock
from openclaw_ephemeral.environment import ConfigurationError


HELPER = Path(__file__).resolve().parents[1] / "quadlet/gateway-owner.py"
spec = importlib.util.spec_from_file_location("gateway_owner", HELPER)
host = importlib.util.module_from_spec(spec)
spec.loader.exec_module(host)


class GatewayLockTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.directory = Path(temp.name)
        self.receipts = self.directory / "stopped"
        self.cid = "a" * 64
        self.name = self.cid[:12]
        self.namespace = "4026536222"
        host.prepare(self.directory)
        self.patch(gateway_lock, "RECEIPTS", self.receipts)
        self.stat = self.patch(gateway_lock.os, "statvfs", Mock(return_value=Mock(f_flag=os.ST_RDONLY)))
        self.fingerprint = "b" * 64
        self.holder = f"holder 2786 at {self.name}/pid-ns {self.namespace}, last renewed 500 s ago."
        self.report = {"present": True, "confirmation": self.fingerprint,
                       "holders": ["/state/file.lock: " + self.holder, "SQLite Gateway owner lease: " + self.holder]}
        self.runner = Mock()

    def patch(self, obj, key, value):
        context = patch.object(obj, key, value)
        self.addCleanup(context.stop)
        return context.start()

    def issue_receipt(self, exists_status=1):
        replies = [f"{self.cid} {self.name} 320", "320"]
        with patch.object(host, "podman", side_effect=[
            *(subprocess.CompletedProcess([], 0, text) for text in replies),
            subprocess.CompletedProcess([], exists_status)]), patch.object(
                    host.os, "readlink", return_value=f"pid:[{self.namespace}]"):
            host.record(self.directory, "gateway")
            host.prepare(self.directory)

    def recover(self, env=None):
        self.runner.return_value = subprocess.CompletedProcess([], 0, json.dumps(self.report), "")
        gateway_lock.recover_gateway_lock(env or {}, self.runner)

    def test_removed_container_can_recover_all_matching_holders_by_default(self):
        self.issue_receipt()
        self.recover()
        self.assertEqual([call.args[0] for call in self.runner.call_args_list], [
            ["openclaw", "gateway", "recover-lock", "--json"],
            ["openclaw", "gateway", "recover-lock", "--confirm", self.fingerprint],
        ])

    def test_existing_container_or_unavailable_podman_never_gets_a_receipt(self):
        self.issue_receipt(0)
        with self.assertRaises(RuntimeError):
            self.issue_receipt(125)
        self.recover()
        self.runner.assert_not_called()

    def test_unknown_or_mixed_owner_and_writable_mount_are_refused(self):
        self.issue_receipt()
        self.report["holders"].append("SQLite Gateway owner lease: " + self.holder.replace(self.name, "c" * 12))
        with self.assertRaisesRegex(ConfigurationError, "not confirmed"):
            self.recover()
        self.stat.return_value.f_flag = 0
        with self.assertRaisesRegex(ConfigurationError, "read-only"):
            self.recover()
        self.assertTrue(all(c.args[0][-1] == "--json" for c in self.runner.call_args_list))

    def test_disabled_or_missing_ownership_skips_recovery(self):
        self.issue_receipt()
        self.recover({"OPENCLAW_EPHEMERAL_RECOVER_LOCK": "0"})
        self.runner.assert_not_called()
        self.report = {"present": False}
        self.recover()
        self.runner.assert_called_once()

    def test_changed_fingerprint_does_not_retry(self):
        self.issue_receipt()
        self.runner.side_effect = [
            subprocess.CompletedProcess([], 0, json.dumps(self.report), ""),
            subprocess.CalledProcessError(1, ["openclaw"]),
        ]
        with self.assertRaisesRegex(ConfigurationError, "recovery failed"):
            self.recover()
        self.assertEqual(self.runner.call_count, 2)
