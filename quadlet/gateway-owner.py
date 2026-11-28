#!/usr/bin/env python3
"""Record a Podman container's identity and attest its removal before replacement."""

import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile


def podman(*args):
    return subprocess.run(["podman", *args], text=True, capture_output=True, timeout=30)


def record(directory, container):
    result = podman("container", "inspect", "--format",
                    "{{.Id}} {{.Config.Hostname}} {{.State.Pid}}", container)
    result.check_returncode()
    cid, hostname, pid = result.stdout.split()
    if not re.fullmatch(r"[0-9a-f]{64}", cid) or hostname not in (cid, cid[:12]):
        raise ValueError("Gateway recovery requires the default unique Podman hostname")
    if not pid.isdecimal() or int(pid) < 1:
        raise ValueError("Container has no running init process")
    namespace = re.fullmatch(r"pid:\[([0-9]+)\]", os.readlink(f"/proc/{pid}/ns/pid"))
    if namespace is None:
        raise ValueError("Cannot identify the container PID namespace")
    # The namespace must still belong to the same running container.
    again = podman("container", "inspect", "--format", "{{.State.Pid}}", cid)
    again.check_returncode()
    if again.stdout.strip() != pid:
        raise ValueError("Container init process changed during inspection")
    with tempfile.NamedTemporaryFile("w", dir=directory, delete=False) as tmp:
        json.dump({"id": cid, "hostname": hostname, "namespace": namespace[1]}, tmp)
    os.replace(tmp.name, directory / "current.json")


def prepare(directory):
    receipts = directory / "stopped"
    receipts.mkdir(mode=0o700, exist_ok=True)
    current = directory / "current.json"
    if not current.exists():
        return
    owner = json.loads(current.read_text())
    cid, hostname, namespace = (owner[k] for k in ("id", "hostname", "namespace"))
    if (not re.fullmatch(r"[0-9a-f]{64}", cid) or hostname not in (cid, cid[:12])
            or not re.fullmatch(r"[0-9]+", namespace)):
        raise ValueError("Invalid recorded container identity")
    result = podman("container", "exists", cid)
    if result.returncode == 0:
        return
    if result.returncode != 1:
        raise RuntimeError("Podman could not verify the previous container's removal")
    os.replace(current, receipts / f"{hostname}.{namespace}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["prepare", "record"])
    parser.add_argument("directory", type=Path)
    parser.add_argument("container")
    args = parser.parse_args()
    args.directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    if args.mode == "prepare":
        prepare(args.directory)
    else:
        record(args.directory, args.container)


if __name__ == "__main__":
    main()
