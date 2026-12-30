#!/usr/bin/env bash
# Stage the vendor-neutral GLES client only. Drivers and GLdispatch stay on the host.
set -euo pipefail
app=${1:?Pass the AppDir}
triplet=${2:?Pass the Debian architecture triplet}
sysroot=${3:-}
source_lib="$sysroot/usr/lib/$triplet/libGLESv2.so.2"
notice="$sysroot/usr/share/doc/libgles2/copyright"
hook="$app/apprun-hooks/linuxdeploy-plugin-gtk.sh"
dir="$app/usr/lib/gitnotes-gles"
test -f "$hook" && test ! -L "$hook" || exit 1
if [[ ! -s "$source_lib" || ! -s "$notice" ]]; then
    echo "Install libgles2 and its copyright notice in the build environment." >&2
    exit 1
fi
dynamic=$(LC_ALL=C readelf -d "$source_lib")
[[ "$dynamic" == *"(SONAME)"*"[libGLESv2.so.2]"* && "$dynamic" == *"(NEEDED)"*"[libGLdispatch.so.0]"* ]] || {
    echo "Expected the GLVND libGLESv2.so.2 client." >&2
    exit 1
}
mkdir -p "$app/usr/lib"
mkdir "$dir"
install -m 0644 "$source_lib" "$dir/libGLESv2.so.2"
install -m 0644 "$notice" "$dir/copyright"
# Probe in a separate process so a missing library cannot abort the editor.
"${CC:-cc}" -Os -s -x c - -o "$dir/probe" -ldl <<'C'
#include <dlfcn.h>
int main(void) {
    void *lib = dlopen("libGLESv2.so.2", RTLD_NOW | RTLD_LOCAL);
    return lib && dlsym(lib, "glClear") ? 0 : 1;
}
C
cat >>"$hook" <<'HOOK'

# Keep the system GLES implementation whenever the dynamic loader can use it.
gles_dir="${BASH_SOURCE[0]%/*}/../usr/lib/gitnotes-gles"
if ! "$gles_dir/probe"; then
    # The dynamic loader interprets separators and tokens in library paths.
    if [[ "$gles_dir" != /* || "$gles_dir" == *[:\;\$]* ]]; then
        echo "Cannot use the GLES fallback from this path. Install libgles2 on the host." >&2
        exit 1
    fi
    export LD_LIBRARY_PATH="$gles_dir${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
    if ! "$gles_dir/probe"; then
        echo "Cannot load OpenGL ES 2. Check the host graphics stack and libgles2." >&2
        exit 1
    fi
fi
unset gles_dir
HOOK
