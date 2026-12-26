#!/usr/bin/env bash
set -euo pipefail
root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
d="$root/.toolchain"
mkdir -p "$d"
if [[ -z "${JAVA_HOME:-}" ]]; then JAVA_HOME="$(find "$d" -maxdepth 1 -name 'zulu*' -type d -print -quit)"; fi
[[ -f "$JAVA_HOME/include/jni.h" ]]
python3 - "$root" <<'PY'
from pathlib import Path
import subprocess,sys
root=Path(sys.argv[1])
pin="4a0740dc2a41e53bbb563eee9dafdcf3999bb8d7"
s=subprocess.check_output(["git","show",pin+":TMessagesProj/jni/image.cpp"],cwd=root/".upstream",text=True)
a=s.index("std::vector<std::pair<float, float>> gatherPositions(")
b=s.index("// ---- QR share backdrop",a)
c=s.index("// Soft-Light blend — exact Android/Skia formula")
d=s.index('extern "C"\nJNIEXPORT jboolean JNICALL\nJava_org_telegram_messenger_Utilities_nLibyuvARGBSaleBitmap', c)
(root/".toolchain/upstream-mesh.inc").write_text(s[a:b]+s[c:d])
PY
c++ -O2 -fPIC -shared -I"$JAVA_HOME/include" -I"$JAVA_HOME/include/linux" -I"$d" \
    "$root/fixture/host-mesh/adapter.cpp" -o "$d/libtelegram-host-mesh.so"
