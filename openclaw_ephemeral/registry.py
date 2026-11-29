"""Refresh native plugin metadata without exposing injected credentials."""

from __future__ import annotations

import re
import subprocess
from collections.abc import Callable, Mapping, Sequence
from typing import Any

from .environment import ConfigurationError, openclaw_command


def refresh_plugin_registry(
    environ: Mapping[str, str], *, runner: Callable[..., Any] = subprocess.run,
) -> None:
    """Let OpenClaw initialize its own database and credential store."""

    run_plugin_command(environ, ["registry", "--refresh"], runner=runner)


def run_plugin_command(
    environ: Mapping[str, str], arguments: Sequence[str], *,
    runner: Callable[..., Any] = subprocess.run,
) -> None:
    """Run a native metadata operation and retain its sanitized diagnostics."""

    try:
        runner(
            [*openclaw_command(environ), "plugins", *arguments],
            check=True, capture_output=True, text=True, env=dict(environ),
        )
    except (OSError, subprocess.SubprocessError) as exc:
        detail = getattr(exc, "stderr", None) or str(exc)
        if isinstance(detail, bytes):
            detail = detail.decode("utf-8", errors="replace")
        secrets = {
            value for key, value in environ.items()
            if value and re.search(r"KEY|TOKEN|SECRET|PASSWORD|BEARER", key, re.I)
        }
        for value in sorted(secrets, key=len, reverse=True):
            detail = detail.replace(value, "[redacted]")
        detail = re.sub(r"(?i)(Bearer\s+)\S+", r"\1[redacted]", detail)
        action = "refresh the OpenClaw plugin registry" if arguments[0] == "registry" else "initialize the OpenClaw plugin ledger"
        raise ConfigurationError(f"cannot {action}: {detail.strip()[-4000:]}") from exc
