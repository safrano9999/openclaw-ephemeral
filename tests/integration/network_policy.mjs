import assert from "node:assert/strict";
import path from "node:path";
import {pathToFileURL} from "node:url";
import test from "node:test";

const root = process.env.UPGRADE_TARGET_PACKAGE;
const sdk = await import(pathToFileURL(path.join(root, "dist/plugin-sdk/ssrf-runtime.js")));
const lookupFn = async () => [{address: "169.254.1.2", family: 4}];
process.env.OPENCLAW_ALLOWED_HOSTNAMES = "trusted.example,169.254.1.2,2001:db8::1";

test("native shared DNS guard permits only injected exact hostnames and IPs", async () => {
  for (const host of ["trusted.example", "169.254.1.2", "2001:db8::1"]) {
    const result = await sdk.resolvePinnedHostnameWithPolicy(host, {lookupFn});
    assert.deepEqual(result.addresses, ["169.254.1.2"]);
  }
  for (const host of ["unlisted.example", "trusted.example.evil", "169.254.1.3"]) {
    await assert.rejects(sdk.resolvePinnedHostnameWithPolicy(host, {lookupFn}), /Blocked/);
  }
});

test("native explicit blocklists and restrictive host policies still apply", async () => {
  for (const policy of [
    {blockedHostnames: ["trusted.example"]},
    {hostnameAllowlist: ["different.example"]},
  ]) {
    await assert.rejects(sdk.resolvePinnedHostnameWithPolicy("trusted.example", {lookupFn, policy}), /Domain policy/);
  }
});

test("native dispatcher overrides apply the same exception", async () => {
  const pinned = await sdk.resolvePinnedHostnameWithPolicy("trusted.example", {lookupFn});
  const dispatcher = sdk.createPinnedDispatcher(pinned, {
    mode: "direct", pinnedHostname: {hostname: "trusted.example", addresses: ["169.254.1.2"]},
  });
  await sdk.closeDispatcher(dispatcher);
});

test("guarded requests permit a trusted link-local target without a service opt-in", async () => {
  const seen = [];
  const {response, release} = await sdk.fetchWithSsrFGuard({
    url: "https://trusted.example:2001/mcp", lookupFn,
    fetchImpl: async url => { seen.push(String(url)); return new Response("ok"); },
  });
  try { assert.equal(await response.text(), "ok"); } finally { await release(); }
  assert.deepEqual(seen, ["https://trusted.example:2001/mcp"]);
});

test("redirects do not inherit the originating hostname's exception", async () => {
  const policy = {allowedOrigins: ["https://trusted.example:2001"]};
  const before = structuredClone(policy);
  const seen = [];
  await assert.rejects(sdk.fetchWithSsrFGuard({
    url: "https://trusted.example:2001/mcp", lookupFn, policy,
    fetchImpl: async url => {
      seen.push(String(url));
      return new Response(null, {status: 302, headers: {Location: "https://unlisted.example/mcp"}});
    },
  }), /Blocked/);
  assert.deepEqual(seen, ["https://trusted.example:2001/mcp"]);
  assert.deepEqual(policy, before);
});

test("explicitly empty new variable removes inherited legacy exceptions", async () => {
  process.env.OPENCLAW_WEB_FETCH_ALLOWED_HOSTNAMES = "trusted.example";
  process.env.OPENCLAW_ALLOWED_HOSTNAMES = "";
  try {
    await assert.rejects(sdk.resolvePinnedHostnameWithPolicy("trusted.example", {lookupFn}), /Blocked/);
  } finally {
    process.env.OPENCLAW_ALLOWED_HOSTNAMES = "trusted.example,169.254.1.2,2001:db8::1";
    delete process.env.OPENCLAW_WEB_FETCH_ALLOWED_HOSTNAMES;
  }
});
