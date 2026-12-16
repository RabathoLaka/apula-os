"""Launch a self-authored iOS .ipa containing an Apula-compatible executable."""
import argparse
from dataclasses import dataclass
import json
import os
from pathlib import Path
import plistlib
from xml.parsers.expat import ExpatError
import re
import stat
import sys
from zipfile import BadZipFile, ZipFile

from .arm64_exec import MAX_BYTES, UnsupportedImage, execute_process, load

MAX_ARCHIVE = 128 << 20
MAX_PLIST = 1 << 20
MAX_MEMBERS = 8192
APP_INFO = re.compile(r"Payload/[^/\\]+\.app/Info\.plist")
BUNDLE_ID = re.compile(r"[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+")
VERSION = re.compile(r"[0-9]{1,5}(?:\.[0-9]{1,5}){0,2}")


@dataclass(frozen=True)
class Bundle:
    identifier: str
    minimum_os: str | None
    executable: str
    image: bytes


def _member(zip_file, info, limit):
    kind = stat.S_IFMT(info.external_attr >> 16)
    if info.is_dir() or kind not in (0, stat.S_IFREG) or info.flag_bits & 1:
        raise UnsupportedImage("Expected a regular, unencrypted bundle member")
    if not 0 < info.file_size <= limit:
        raise UnsupportedImage("Bundle member exceeds its size limit or is empty")
    with zip_file.open(info) as stream:
        data = stream.read(limit + 1)
    if len(data) != info.file_size:
        raise UnsupportedImage("Bundle member size does not match the archive")
    return data


def read_bundle(path: Path) -> Bundle:
    with path.open("rb") as stream:
        if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
            raise UnsupportedImage("Use a regular local .ipa file")
        if stream.seek(0, 2) > MAX_ARCHIVE:
            raise UnsupportedImage("IPA exceeds Apula's size limit")
        stream.seek(0)
        try:
            with ZipFile(stream) as z:
                infos = z.infolist()
                if len(infos) > MAX_MEMBERS:
                    raise UnsupportedImage("Too many bundle members")
                files = {item.filename: item for item in infos}
                if len(files) != len(infos):
                    raise UnsupportedImage("Duplicate archive path")
                roots = [name for name in files if APP_INFO.fullmatch(name)]
                if len(roots) != 1:
                    raise UnsupportedImage("Expected one top-level Payload/*.app/Info.plist")
                meta = plistlib.loads(_member(z, files[roots[0]], MAX_PLIST))
                if not isinstance(meta, dict) or meta.get("CFBundlePackageType") != "APPL":
                    raise UnsupportedImage("Not an application bundle")
                platforms = meta.get("CFBundleSupportedPlatforms")
                if platforms is not None and platforms != ["iPhoneOS"]:
                    raise UnsupportedImage("Use a device iOS application bundle")
                binary, identifier = meta.get("CFBundleExecutable"), meta.get("CFBundleIdentifier")
                if (not isinstance(binary, str) or not 1 <= len(binary) <= 255
                        or binary in (".", "..") or "/" in binary or "\\" in binary
                        or any(ord(c) < 32 for c in binary)):
                    raise UnsupportedImage("Invalid CFBundleExecutable")
                if not isinstance(identifier, str) or not BUNDLE_ID.fullmatch(identifier):
                    raise UnsupportedImage("Invalid CFBundleIdentifier")
                minimum = meta.get("MinimumOSVersion")
                if minimum is not None and (not isinstance(minimum, str) or not VERSION.fullmatch(minimum)):
                    raise UnsupportedImage("Invalid MinimumOSVersion")
                entry = files.get(roots[0].rsplit("/", 1)[0] + "/" + binary)
                if entry is None:
                    raise UnsupportedImage("The declared executable is absent")
                return Bundle(identifier, minimum, binary, _member(z, entry, MAX_BYTES))
        except (BadZipFile, plistlib.InvalidFileException, RuntimeError, NotImplementedError,
                ExpatError, OverflowError, RecursionError, UnicodeError, IndexError, KeyError, TypeError) as error:
            raise UnsupportedImage("Unreadable IPA archive or Info.plist") from error


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("ipa", type=Path)
    parser.add_argument("--inspect", action="store_true",
                        help="validate the executable and print package metadata without running it")
    options = parser.parse_args()
    try:
        b = read_bundle(options.ipa)
        if options.inspect:
            load(b.image)
            print(json.dumps({"bundle_id": b.identifier, "minimum_os": b.minimum_os,
                              "executable": b.executable}))
            return
        result = execute_process(b.image)
        sys.stdout.buffer.write(result.stdout)
        sys.stderr.buffer.write(result.stderr)
        raise SystemExit(result.status & 255)
    except (OSError, ValueError, ModuleNotFoundError) as error:
        parser.exit(1, f"Apula IPA: {error}\n")


if __name__ == "__main__":
    main()
