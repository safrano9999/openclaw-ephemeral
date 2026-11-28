"""Exercise the hostname adapter against an installed upstream release on CI."""

import os
from pathlib import Path
import subprocess

from openclaw_ephemeral.network_policy import prepare_network_policy


root = Path(os.environ["UPGRADE_TARGET_PACKAGE"])
environment = {**os.environ, "OPENCLAW_ALLOWED_HOSTNAMES": "trusted.example,169.254.1.2"}
prepare_network_policy(environment, package_root=root)
prepare_network_policy(environment, package_root=root)
result = subprocess.run(
    ["node", "--test", str(Path(__file__).with_suffix(".mjs"))],
    env=environment,
    timeout=90,
)
raise SystemExit(result.returncode)
