"""Apply environment-selected host exceptions to OpenClaw's shared SSRF guard."""

from __future__ import annotations

import ipaddress
import json
import os
from pathlib import Path
import re
import shutil
import tempfile
from collections.abc import Mapping

from .environment import ConfigurationError, openclaw_command


ALLOWED_HOSTNAMES = "OPENCLAW_ALLOWED_HOSTNAMES"
LEGACY_ALLOWED_HOSTNAMES = "OPENCLAW_WEB_FETCH_ALLOWED_HOSTNAMES"
MARKER = "// openclaw-ephemeral: shared hostname policy v1"
RUNTIME_SOURCE = r'''
// openclaw-ephemeral: shared hostname policy v1
function ephemeralAllowedHostnamePolicy(hostname, policy) {
  const raw = process.env.OPENCLAW_ALLOWED_HOSTNAMES
    ?? process.env.OPENCLAW_WEB_FETCH_ALLOWED_HOSTNAMES ?? "";
  const canonical = value => {
    const host = normalizeHostname(value);
    if (!host || /[\s\/@?#*%\\]/.test(host)) return "";
    try {
      return normalizeHostname(new URL(`http://${host.includes(":") ? `[${host}]` : host}`).hostname);
    } catch {
      return "";
    }
  };
  const target = canonical(hostname);
  const allowed = raw.split(",").some(entry => {
    const host = entry.trim();
    return host !== "" && canonical(host) === target;
  });
  // Apply to this hostname only. Never mutate a policy reused for redirects.
  return allowed && target ? {...policy, allowPrivateNetwork: true} : policy;
}
'''


def allowed_hostnames(environ: Mapping[str, str]) -> list[str]:
    """Normalize exact DNS names and IP literals, preserving explicit empty values."""

    raw = environ.get(ALLOWED_HOSTNAMES, environ.get(LEGACY_ALLOWED_HOSTNAMES, ""))
    hosts: list[str] = []
    for entry in raw.split(","):
        host = entry.strip().lower().removesuffix(".")
        if not host:
            continue
        if "%" in host:
            raise ConfigurationError(f"{ALLOWED_HOSTNAMES} does not accept scoped IP addresses")
        try:
            host = str(ipaddress.ip_address(host))
        except ValueError:
            try:
                host = host.encode("idna").decode("ascii")
            except UnicodeError:
                raise ConfigurationError(f"{ALLOWED_HOSTNAMES} requires exact hostnames or IP addresses") from None
            if (len(host) > 253 or re.fullmatch(r"(?:0x[0-9a-f]+|[0-9]+)(?:\.(?:0x[0-9a-f]+|[0-9]+))*", host)
                    or any(not re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", label)
                           for label in host.split("."))):
                raise ConfigurationError(
                    f"{ALLOWED_HOSTNAMES} requires exact hostnames or IP addresses without URLs, ports or wildcards"
                )
        if host not in hosts:
            hosts.append(host)
    return hosts


def patch_ssrf_source(source: str) -> str:
    """Adapt verified shared guard entry points without depending on bundle hashes."""

    if MARKER in source:
        if source.endswith(RUNTIME_SOURCE) and source.count("=ephemeralAllowedHostnamePolicy(") == 2 \
                and source.count("policy:ephemeralAllowedHostnamePolicy(") == 1:
            return source
        raise ConfigurationError("The installed OpenClaw hostname policy adapter has changed")
    identifier = r"[A-Za-z_$][\w$]*"
    signatures = (
        (rf"(function resolveHostnamePolicyChecks\(\s*({identifier})\s*,\s*({identifier})\s*\)\s*\{{)",
         lambda m: f"{m[1]}{m[3]}=ephemeralAllowedHostnamePolicy({m[2]},{m[3]});"),
        (rf"(function resolvePinnedHostnameWithPolicy\(\s*({identifier})\s*,\s*({identifier})\s*=\s*\{{\s*\}}\s*\)\s*\{{)",
         lambda m: f"{m[1]}{m[3]}={{...{m[3]},policy:ephemeralAllowedHostnamePolicy({m[2]},{m[3]}.policy)}};"),
        (rf"(function resolvePinnedDispatcherLookup\(\s*({identifier})\s*,\s*({identifier})\s*,\s*({identifier})\s*\)\s*\{{)",
         lambda m: f"{m[1]}{m[4]}=ephemeralAllowedHostnamePolicy({m[2]}.hostname,{m[4]});"),
    )
    for pattern, replacement in signatures:
        source, count = re.subn(pattern, replacement, source)
        if count != 1:
            raise ConfigurationError("Unsupported OpenClaw SSRF guard layout; review the shared hostname policy adapter")
    return source + RUNTIME_SOURCE


def _package_root(environ: Mapping[str, str]) -> Path:
    command = openclaw_command(environ)
    executable = shutil.which(command[0], path=environ.get("PATH"))
    candidates = ([Path(executable).resolve()] if executable else [])
    candidates.extend(Path(arg).resolve() for arg in command[1:] if Path(arg).is_file())
    for candidate in candidates:
        for parent in candidate.parents:
            manifest = parent / "package.json"
            if manifest.is_file():
                try:
                    if json.loads(manifest.read_text()).get("name") == "openclaw":
                        return parent
                except (ValueError, OSError):
                    continue
    raise ConfigurationError("Cannot locate the OpenClaw package for the shared hostname policy")


def prepare_network_policy(environ: Mapping[str, str], *, package_root: Path | None = None) -> None:
    """Install an idempotent runtime adapter before any OpenClaw process starts."""

    if not allowed_hostnames(environ):
        return
    root = package_root if package_root is not None else _package_root(environ)
    dist = root / "dist"
    changes: list[tuple[Path, str]] = []
    for path in sorted({*dist.rglob("ssrf*.mjs"), *dist.rglob("ssrf*.js")}):
        source = path.read_text(encoding="utf-8")
        if "function resolvePinnedHostnameWithPolicy(" in source:
            changes.append((path, patch_ssrf_source(source)))
    if not changes:
        raise ConfigurationError("Cannot find OpenClaw's shared SSRF guard; hostname exceptions were not installed")
    # Validate every module before changing any. Each replacement is atomic.
    for path, source in changes:
        if path.read_text(encoding="utf-8") == source:
            continue
        fd, temporary = tempfile.mkstemp(prefix=".ephemeral-network-", dir=path.parent)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as stream:
                stream.write(source)
            os.chmod(temporary, path.stat().st_mode & 0o777)
            os.replace(temporary, path)
        finally:
            Path(temporary).unlink(missing_ok=True)
