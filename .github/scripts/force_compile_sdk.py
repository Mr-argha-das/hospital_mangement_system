"""Raise numeric compileSdk values in pub-cache plugin build files to >=36.

AAR metadata check: some plugins pin android-34 while their dependencies
(e.g. flutter_plugin_android_lifecycle) require compileSdk36+. This
edits the cached plugin build.gradle(.kts) files BEFORE gradle runs —
no Gradle-time hooks (root build file may not even exist in new
templates). Only raises numeric literals below36; dynamic values
(flutter.compileSdkVersion, safeExt...) are left alone.
"""
import glob
import os
import re
import sys

TARGET = 36


def pub_cache() -> str:
    return os.environ.get("PUB_CACHE") or os.path.expanduser("~/.pub-cache")


def bump(src: str) -> tuple[str, int]:
    changed = [0]

    def repl(match: re.Match) -> str:
        prefix, val = match.group(1), int(match.group(2))
        if val < TARGET:
            changed[0] += 1
            return f"{prefix}{TARGET}"
        return match.group(0)

    def safe_ext(match: re.Match) -> str:
        if int(match.group(2)) < TARGET:
            changed[0] += 1
            return f"{match.group(1)}{TARGET}"
        return match.group(0)

    def dyn(match: re.Match) -> str:
        # compileSdk = flutterCompileSdkVersion — file_picker reads the
        # flutter extension which can resolve to34 on some SDK versions
        changed[0] += 1
        return f"{match.group(1)}{TARGET}"

    # numeric: compileSdk =34 / compileSdkVersion34 / compileSdkVersion =34
    # / Groovy command-syntax `compileSdk 34`
    out = re.sub(r"(compileSdk\s*=\s*)(\d+)", repl, src)
    out = re.sub(r"(compileSdkVersion\s*=\s*)(\d+)", repl, out)
    out = re.sub(r"(compileSdkVersion[ \t]+)(\d+)", repl, out)
    out = re.sub(r"(compileSdk[ \t]+)(\d+)", repl, out)
    # safeExt default: safeExt.get("compileSdkVersion",34)
    out = re.sub(r'(safeExt\.get\(\s*"compileSdkVersion"\s*,\s*)(\d+)', safe_ext, out)
    # dynamic (identifier) compileSdk value -> force TARGET;
    # the trailing lookahead blocks backtracking into call expressions
    # (safeExt.get(...) — handled above) and partial identifiers
    out = re.sub(r"(compileSdk\s*=\s*)(?!36\b)([A-Za-z_][A-Za-z0-9_.]*)(?![A-Za-z0-9_.(])", dyn, out)
    return out, changed[0]


def package_config_files() -> list[str]:
    """Exact package roots from .dart_tool/package_config.json (cwd = flutter/)."""
    cfg = os.path.join(".dart_tool", "package_config.json")
    import json

    try:
        with open(cfg) as fh:
            packages = json.load(fh).get("packages", [])
    except (OSError, ValueError):
        return []
    out = []
    base_dir = os.path.dirname(cfg)
    for pkg in packages:
        uri = pkg.get("rootUri", "")
        if uri.startswith("file://"):
            root = uri[len("file://"):]
        elif not os.path.isabs(uri):
            root = os.path.normpath(os.path.join(base_dir, uri))
        else:
            root = uri
        for name in ("android/build.gradle", "android/build.gradle.kts"):
            path = os.path.join(root, name)
            if os.path.exists(path):
                out.append(path)
    return out


def main() -> int:
    files = package_config_files()
    source = "package_config"
    if not files:
        cache = pub_cache()
        patterns = [
            os.path.join(cache, "hosted", "pub.dev", "*", "android", "build.gradle"),
            os.path.join(cache, "hosted", "pub.dev", "*", "android", "build.gradle.kts"),
            os.path.join(cache, "git", "*", "android", "build.gradle"),
            os.path.join(cache, "git", "*", "android", "build.gradle.kts"),
        ]
        for pat in patterns:
            files.extend(glob.glob(pat))
        source = f"pub-cache glob ({cache})"

    if not files:
        print(f"WARNING: no plugin build files via {source} — nothing to patch")
        return 0
    print(f"discovered {len(files)} plugin build file(s) via {source}")

    patched = 0
    hits = 0
    for path in sorted(set(files)):
        try:
            src = open(path).read()
        except OSError:
            continue
        out, n = bump(src)
        if n:
            open(path, "w").write(out)
            patched += 1
            hits += n
            print(f"  patched {path} ({n} value(s))")
        if "file_picker" in path:
            # diagnostic: dump file_picker's whole build file (small)
            print(f"  file_picker> BEGIN {path}")
            for line in out.splitlines():
                print(f"  file_picker> {line}")
            print(f"  file_picker> END {path}")

    print(f"compileSdk>= {TARGET}: {hits} value(s) in {patched} file(s)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
