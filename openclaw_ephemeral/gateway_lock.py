"""Recover unchanged Gateway locks belonging to a verified, removed container."""

import json
import os
import re
import subprocess
from pathlib import Path

from .environment import ConfigurationError, boolean, openclaw_command


RECEIPTS = Path("/run/openclaw-ephemeral/stopped-owners")
# OpenClaw 2026.11.10 exposes holder descriptions as strings in its JSON report.
HOLDER = re.compile(r": holder [0-9]+ at ([0-9a-f]{12}|[0-9a-f]{64})/pid-ns ([0-9]+), last renewed ")
FINGERPRINT = re.compile(r"[a-f0-9]{64}")


def recover_gateway_lock(environ, runner):
    if not boolean(environ, "OPENCLAW_EPHEMERAL_RECOVER_LOCK", default=True):
        return
    if not RECEIPTS.is_dir() or not any(RECEIPTS.iterdir()):
        # Standalone and older deployments have no supervisor receipts.
        return

    command = [*openclaw_command(environ), "gateway", "recover-lock"]
    try:
        inspection = runner([*command, "--json"], check=False, capture_output=True,
                            text=True, timeout=60, env=environ)
        if inspection.returncode:
            # Older standalone images predate this Gateway subcommand.
            if re.search(r"""(?:unknown command|has no command) ['"]recover-lock['"]""",
                         inspection.stderr + inspection.stdout, re.IGNORECASE):
                return
            inspection.check_returncode()
        report = json.loads(inspection.stdout)
        if not isinstance(report, dict):
            raise ValueError()
        if report.get("present") is False:
            return
        if not os.statvfs(RECEIPTS).f_flag & os.ST_RDONLY:
            raise ConfigurationError("Gateway recovery requires a read-only supervisor mount")
        owners = report.get("holders")
        fingerprint = report.get("confirmation")
        if (report.get("present") is not True or not isinstance(owners, list) or not owners
                or not isinstance(fingerprint, str) or not FINGERPRINT.fullmatch(fingerprint)):
            raise ValueError()
        for description in owners:
            matches = HOLDER.findall(description) if isinstance(description, str) else []
            if len(matches) != 1:
                raise ConfigurationError("Unrecognized Gateway owner. Inspect the lock manually")
            hostname, namespace = matches[0]
            if not (RECEIPTS / f"{hostname}.{namespace}").is_file():
                raise ConfigurationError("The supervisor has not confirmed that this Gateway owner stopped")
        runner([*command, "--confirm", fingerprint], check=True, capture_output=True,
               text=True, timeout=60, env=environ)
    except (subprocess.SubprocessError, OSError) as exc:
        raise ConfigurationError("Gateway lock recovery failed. Inspect with openclaw gateway recover-lock") from exc
    except ConfigurationError:
        raise
    except ValueError as exc:
        raise ConfigurationError("Invalid Gateway lock inspection result") from exc
