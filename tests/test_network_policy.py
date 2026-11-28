from pathlib import Path
import subprocess
import tempfile
import unittest

from openclaw_ephemeral.environment import ConfigurationError
from openclaw_ephemeral.network_policy import (
    ALLOWED_HOSTNAMES, LEGACY_ALLOWED_HOSTNAMES, MARKER,
    allowed_hostnames, patch_ssrf_source, prepare_network_policy,
)


# Interface fixtures only; native guard behavior is covered by the integration test.
GUARD = '''
function normalizeHostname(value) { return value.trim().toLowerCase().replace(/\\.+$/, ""); }
function resolveHostnamePolicyChecks(host, policy){return policy;}
async function resolvePinnedHostnameWithPolicy(host, options = {}){return options.policy;}
function resolvePinnedDispatcherLookup(pinned, override, policy){return policy;}
'''


class NetworkPolicyTests(unittest.TestCase):
    def test_exact_hostnames_and_ip_addresses_are_normalized(self):
        self.assertEqual(allowed_hostnames({ALLOWED_HOSTNAMES:
            " Host.Example.,host.example,169.254.1.2,2001:0db8::1,bücher.example "}),
            ["host.example", "169.254.1.2", "2001:db8::1", "xn--bcher-kva.example"])

    def test_new_name_takes_precedence_including_an_explicit_empty_value(self):
        old = {LEGACY_ALLOWED_HOSTNAMES: "legacy.example"}
        self.assertEqual(allowed_hostnames(old), ["legacy.example"])
        self.assertEqual(allowed_hostnames({**old, ALLOWED_HOSTNAMES: ""}), [])
        self.assertEqual(allowed_hostnames({**old, ALLOWED_HOSTNAMES: "new.example"}), ["new.example"])

    def test_ambiguous_entries_are_rejected(self):
        for value in ["*", "*.internal", "http://host", "host:123", "host/path",
                      "host@other", "a..b", "127.1", "0177.0.0.1", "0x7f000001",
                      "fe80::1%eth0", "[::1]", "host\\other", "host#fragment"]:
            with self.subTest(value=value), self.assertRaises(ConfigurationError):
                allowed_hostnames({ALLOWED_HOSTNAMES: value})

    def test_adapter_is_idempotent_and_preserves_disabled_deployments(self):
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            dist = root / "dist"
            dist.mkdir()
            module = dist / "ssrf-hash.mjs"
            module.write_text(GUARD)
            module.chmod(0o644)
            prepare_network_policy({}, package_root=root)
            self.assertEqual(module.read_text(), GUARD)
            env = {ALLOWED_HOSTNAMES: "host.example"}
            prepare_network_policy(env, package_root=root)
            patched = module.read_text()
            self.assertIn(MARKER, patched)
            prepare_network_policy(env, package_root=root)
            self.assertEqual(module.read_text(), patched)
            self.assertEqual(module.stat().st_mode & 0o777, 0o644)

    def test_unsupported_layouts_fail_before_any_module_is_written(self):
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            (root / "dist").mkdir()
            first = root / "dist/ssrf-a.mjs"
            first.write_text(GUARD)
            (root / "dist/ssrf-b.mjs").write_text(GUARD.replace("resolvePinnedDispatcherLookup", "changed"))
            with self.assertRaises(ConfigurationError):
                prepare_network_policy({ALLOWED_HOSTNAMES: "host.example"}, package_root=root)
            self.assertEqual(first.read_text(), GUARD)

    def test_policy_is_per_hostname_without_mutating_shared_redirect_policy(self):
        source = patch_ssrf_source(GUARD) + '''
import assert from "node:assert/strict";
process.env.OPENCLAW_ALLOWED_HOSTNAMES = "host.example,169.254.1.2,2001:db8::1,bücher.example";
const policy = {blockedHostnames: ["blocked.example"]};
for (const host of ["host.example", "169.254.1.2", "2001:db8::1", "xn--bcher-kva.example"]) {
  assert.equal(resolveHostnamePolicyChecks(host, policy).allowPrivateNetwork, true);
  assert.equal((await resolvePinnedHostnameWithPolicy(host, {policy})).allowPrivateNetwork, true);
  assert.equal(resolvePinnedDispatcherLookup({hostname:host}, {}, policy).allowPrivateNetwork, true);
}
assert.deepEqual(policy, {blockedHostnames:["blocked.example"]});
for (const host of ["unlisted.example", "host.example.evil", "169.254.1.3"]) {
  assert.equal(resolveHostnamePolicyChecks(host, policy), policy);
}
process.env.OPENCLAW_WEB_FETCH_ALLOWED_HOSTNAMES = "legacy.example";
process.env.OPENCLAW_ALLOWED_HOSTNAMES = "";
assert.equal(resolveHostnamePolicyChecks("legacy.example", policy), policy);
delete process.env.OPENCLAW_ALLOWED_HOSTNAMES;
assert.equal(resolveHostnamePolicyChecks("legacy.example", policy).allowPrivateNetwork, true);
'''
        result = subprocess.run(["node", "--input-type=module"], input=source,
                                capture_output=True, text=True, timeout=20)
        self.assertEqual(result.returncode, 0, result.stderr)
