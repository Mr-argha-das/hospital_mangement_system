"""Add lint { checkReleaseBuilds = false } to the app build file.

Release builds run :lintVitalAnalyzeRelease, which crashes inside AGP's
CommentDetector on some JDK/lint combinations (NoSuchMethodError
List.removeLast) — a lint bug unrelated to app code. CI must not gate the
APK on it.
"""
import re
import sys


def main() -> int:
    for path, insert in (
        (
            "android/app/build.gradle.kts",
            "\n    lint {\n        checkReleaseBuilds = false\n    }\n",
        ),
        (
            "android/app/build.gradle",
            "\n    lint {\n        checkReleaseBuilds false\n    }\n",
        ),
    ):
        try:
            src = open(path).read()
        except OSError:
            continue
        if "checkReleaseBuilds" in src:
            print(f"{path}: lint disable already present")
            return 0
        m = re.search(r"android\s*\{", src)
        if not m:
            print(f"ERROR: android {{ block not found in {path}")
            return 1
        out = src[: m.end()] + insert + src[m.end():]
        open(path, "w").write(out)
        print(f"{path}: checkReleaseBuilds=false added")
        return 0

    print("ERROR: android/app/build.gradle(.kts) not found")
    return 1


if __name__ == "__main__":
    sys.exit(main())
