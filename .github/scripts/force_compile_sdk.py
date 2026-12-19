"""Raise compileSdk of every Android module (app + plugins) to >=36.

Some plugins ship build.gradle pinned to android-34 while their
dependencies (e.g. flutter_plugin_android_lifecycle) require36+ -> AAR
metadata check fails. Only raises values below36; never downgrades a
newer template default. Handles Groovy and Kotlin DSL root build files.
"""
import os
import re
import sys

TARGET =36
ROOT_CANDIDATES = ("android/build.gradle", "android/build.gradle.kts")

KTS_BLOCK = """
// Force compileSdk >=36 for all modules (AAR metadata: plugin deps require36+)
subprojects {
    afterEvaluate {
        val androidExt = extensions.findByName("android") ?: return@afterEvaluate
        try {
            val getter = androidExt.javaClass.methods.firstOrNull { it.name == "getCompileSdk" }
            val current = getter?.invoke(androidExt) as? Int ?:0
            if (current < %d) {
                val setter = androidExt.javaClass.methods.firstOrNull {
                    it.name == "setCompileSdk" && it.parameterCount ==1
                }
                setter?.invoke(androidExt, %d)
                println("compileSdk: $name ->%d (was %d)")
            }
        } catch (e: Exception) {
            logger.warn("compileSdk override failed for $name: $e")
        }
    }
}
"""

GROOVY_BLOCK = """
// Force compileSdk >=36 for all modules (AAR metadata: plugin deps require36+)
subprojects {
    afterEvaluate { p ->
        def androidExt = p.extensions.findByName("android")
        if (androidExt != null) {
            try {
                def current = androidExt.metaClass.respondsTo(androidExt, "getCompileSdk") ?
                    androidExt.getCompileSdk() : null
                if ((current ?:0) as int < %d) {
                    androidExt.setCompileSdk(%d)
                    println("compileSdk: ${p.name} ->%d (was ${current})")
                }
            } catch (Exception e) {
                logger.warn("compileSdk override failed for ${p.name}: ${e.message}")
            }
        }
    }
}
"""


def main() -> int:
    path = next((c for c in ROOT_CANDIDATES if os.path.exists(c)), None)
    if path is None:
        print("ERROR: root build file not found", file=sys.stderr)
        return 1

    src = open(path).read()
    if "Force compileSdk >=" in src:
        print(f"already patched: {path}")
        return 0

    if path.endswith(".kts"):
        block = KTS_BLOCK % (TARGET, TARGET, TARGET, TARGET)
    else:
        block = GROOVY_BLOCK % (TARGET, TARGET, TARGET)

    open(path, "a").write(block)
    print(f"appended compileSdk override to {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
