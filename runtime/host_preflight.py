"""Read-only resource screen for the Linux graphics candidate; not a boot test."""
import argparse
import json
import os
import platform
import shutil
from pathlib import Path

GIB = 1024 ** 3
MEMORY_BYTES = 16_000_000_000
STORAGE_BYTES = 100_000_000_000


def read(path):
    try:
        return Path(path).read_text()
    except OSError:
        return ""


def memory_limit(meminfo, cgroup_limit):
    host = next((int(parts[1]) * 1024 for line in meminfo.splitlines()
                 if (parts := line.split()) and parts[0] == "MemTotal:"
                 and len(parts) >= 2 and parts[1].isdigit()), None)
    limit = int(cgroup_limit) if cgroup_limit.isdigit() else None
    return min(host, limit) if host is not None and limit is not None else host or limit


def screen(system, machine, memory, storage, graphics_visible):
    checks = {
        "linux_x86_64": system == "Linux" and machine in ("x86_64", "AMD64"),
        "memory_at_least_16_GB": memory is not None and memory >= MEMORY_BYTES,
        "free_storage_at_least_100_GB": storage >= STORAGE_BYTES,
        "graphics_device_node_visible": graphics_visible,
    }
    return {
        "status": "resource_screen_passed_runtime_unverified" if all(checks.values())
                  else "resource_requirements_not_met_or_unverified",
        "checks": checks,
        "effective_memory_gib": round(memory / GIB, 1) if memory is not None else None,
        "free_storage_gib": round(storage / GIB, 1),
        "vulkan_verified": False,
        "app_store_verified": False,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", type=Path, default=Path.cwd())
    args = parser.parse_args(argv)
    if not args.workspace.is_dir():
        parser.error("--workspace must be an existing directory")
    try:
        memory = memory_limit(read("/proc/meminfo"), read("/sys/fs/cgroup/memory.max").strip())
        devices = [*Path("/dev/dri").glob("renderD*"), *Path("/dev").glob("nvidia[0-9]*")]
        result = screen(platform.system(), platform.machine(), memory,
                        shutil.disk_usage(args.workspace).free,
                        any(os.access(device, os.R_OK | os.W_OK) for device in devices))
    except OSError as exc:
        parser.error(str(exc))
    print(json.dumps(result, indent=2))
    return int(not all(result["checks"].values()))


if __name__ == "__main__":
    raise SystemExit(main())
