"""Enable core library desugaring in the generated Android app module.

flutter_local_notifications requires desugaring; the CI-generated
android/ project does not have it. Handles both Groovy (build.gradle)
and Kotlin DSL (build.gradle.kts) templates. Run from flutter/.
"""
import os
import re
import sys

CANDIDATES = ("android/app/build.gradle", "android/app/build.gradle.kts")


def main() -> int:
    path = next((c for c in CANDIDATES if os.path.exists(c)), None)
    if path is None:
        print("ERROR: app gradle file not found", file=sys.stderr)
        return 1

    src = open(path).read()
    kts = path.endswith(".kts")

    if kts:
        enable = "isCoreLibraryDesugaringEnabled = true"
        dep = 'coreLibraryDesugaring("com.android.tools:desugar_jdk_libs:2.1.4")'
    else:
        enable = "coreLibraryDesugaringEnabled true"
        dep = "coreLibraryDesugaring 'com.android.tools:desugar_jdk_libs:2.1.4'"

    changed = False

    if enable not in src:
        m = re.search(r"compileOptions\s*\{", src)
        if m is None:
            print("ERROR: compileOptions block not found", file=sys.stderr)
            return 1
        src = src[: m.end()] + "\n        " + enable + src[m.end() :]
        changed = True

    if dep not in src:
        m = re.search(r"^dependencies\s*\{", src, re.M)
        if m is None:
            # Newer templates omit an empty dependencies block — append one.
            src = src.rstrip() + "\n\ndependencies {\n    " + dep + "\n}\n"
        else:
            src = src[: m.end()] + "\n    " + dep + src[m.end() :]
        changed = True

    open(path, "w").write(src)
    print(f"patched {path} (changed={changed})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
