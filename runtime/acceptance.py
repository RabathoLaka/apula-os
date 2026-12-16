#!/usr/bin/env python3
"""Read-only App Store and app-launch evidence for a vphone guest."""
import argparse
import json
import platform
import re
import subprocess
import sys

BUNDLE = "com.gymcosmos.ios"
STORE = "com.apple.AppStore"
MIN_IOS = 17

class Unavailable(Exception):
    pass

def version_major(value):
    m = re.fullmatch(r"(\d+)(?:\.\d+){0,2}(?:[ -].+)?", str(value or ""))
    return int(m.group(1)) if m else None

def make_rpc(vm, cli="vphone-launchpad-cli"):
    def rpc(method, params=None):
        command = [cli, "guest", "rpc", vm, method]
        if params is not None:
            command.append(json.dumps(params, separators=(",", ":")))
        try:
            cp = subprocess.run(command, capture_output=True, text=True, timeout=15, check=True)
            reply = json.loads(cp.stdout)
        except (OSError, subprocess.SubprocessError, ValueError) as e:
            raise Unavailable(method) from e
        if not isinstance(reply, dict) or reply.get("error"):
            raise Unavailable(method)
        result = reply.get("result", reply)
        if not isinstance(result, dict):
            raise Unavailable(method)
        return result
    return rpc

def observe(rpc):
    stages = {}
    def safe(name, args=None):
        try:
            return rpc(name, args)
        except Unavailable:
            return {}
    info = safe("device.info")
    version = info.get("ios_version")
    major = version_major(version)
    # A tvOS guest can report a modern version as well. Require the model to be
    # recognisably an iPhone. Fail closed on an unfamiliar schema.
    iphone = str(info.get("model", "")).casefold().startswith("iphone")
    stages["iphone_guest_17_or_later"] = bool(iphone and major and major >= MIN_IOS)
    if not stages["iphone_guest_17_or_later"]:
        return {"ios_version": version, "stages": stages, "status": "guest_not_verified"}
    store = safe("apps.info", {"bundle_id": STORE})
    target = safe("apps.info", {"bundle_id": BUNDLE})
    front = safe("apps.foreground")
    stages["app_store_present"] = store.get("bundle_id") == STORE
    stages["app_store_foreground_verified"] = front.get("bundle_id") == STORE and front.get("verified") is True
    stages["gymcosmos_installed"] = target.get("bundle_id") == BUNDLE
    stages["gymcosmos_foreground_verified"] = front.get("bundle_id") == BUNDLE and front.get("verified") is True
    if stages["gymcosmos_installed"] and stages["gymcosmos_foreground_verified"]:
        status = "gymcosmos_running_install_source_unverified"
    elif not stages["app_store_present"]:
        status = "app_store_not_verified"
    elif not stages["gymcosmos_installed"]:
        status = "gymcosmos_not_installed_or_unverified"
    else:
        status = "gymcosmos_not_foreground_verified"
    return {"ios_version": version, "stages": stages, "status": status,
            "store_download_observed": False, "browser_session_observed": False}

def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--vm", required=True, help="A running vphone guest name")
    args = parser.parse_args(argv)
    if platform.system() != "Darwin" or platform.machine() != "arm64":
        state = {"status": "vphone_host_unavailable", "required_host": "Apple-silicon macOS"}
        print(json.dumps(state))
        return 2
    state = observe(make_rpc(args.vm))
    print(json.dumps(state, indent=2))
    return 0 if state["status"]=="gymcosmos_running_install_source_unverified" else 1

if __name__ == "__main__":
    sys.exit(main())
