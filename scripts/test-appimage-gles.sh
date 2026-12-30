#!/usr/bin/env bash
# Exercise loader selection in a disposable AppDir without opening a display.
set -euo pipefail
cd "$(dirname "$0")/.."
root=$(mktemp -d)
trap 'rm -rf -- "$root"' EXIT
app="$root/Desktop App.AppDir"
triplet=$(dpkg-architecture -qDEB_HOST_MULTIARCH)
hook="$app/apprun-hooks/linuxdeploy-plugin-gtk.sh"
dir="$app/usr/lib/gitnotes-gles"
mkdir -p "$app/apprun-hooks" "$root/native" "$root/broken"
echo '#!/usr/bin/env bash' >"$hook"
bash scripts/stage-appimage-gles.sh "$app" "$triplet" "${PKG_CONFIG_SYSROOT_DIR:-}"
test -s "$dir/copyright"
test ! -e "$dir/libGLdispatch.so.0"

# A loadable host client must keep the original search path and precedence.
cc -fPIC -shared -x c - -o "$root/native/libGLESv2.so.2" <<'C'
void glClear(unsigned int mask) { (void)mask; }
C
(
    export LD_LIBRARY_PATH="$root/native"
    "$dir/probe"
    source "$hook"
    test "$LD_LIBRARY_PATH" = "$root/native"
)
echo "PASS host client takes precedence"

# A present but unusable file prevents dlopen from finding the system copy.
printf invalid >"$root/broken/libGLESv2.so.2"
(
    export LD_LIBRARY_PATH="$root/broken"
    if "$dir/probe"; then exit 1; fi
    source "$hook"
    test "$(realpath "${LD_LIBRARY_PATH%%:*}")" = "$dir"
    test "${LD_LIBRARY_PATH#*:}" = "$root/broken"
    "$dir/probe"
)
echo "PASS packaged client selected for a broken host library"

(
    unset LD_LIBRARY_PATH
    if "$dir/probe"; then
        source "$hook"
        test -z "${LD_LIBRARY_PATH+x}"
        echo "PASS existing system client without path overrides"
    else
        source "$hook"
        test "$LD_LIBRARY_PATH" = "${LD_LIBRARY_PATH%%:*}"
        test "$(realpath "$LD_LIBRARY_PATH")" = "$dir"
        echo "PASS missing system client without empty search directory"
    fi
    "$dir/probe"
)

printf invalid >"$root/broken/libGLdispatch.so.0"
if LD_LIBRARY_PATH="$root/broken" bash "$hook" 2>"$root/diagnostic"; then
    echo "Unexpected success without a usable GLdispatch" >&2
    exit 1
fi
grep -Fq 'Cannot load OpenGL ES 2' "$root/diagnostic"
echo "PASS missing system dispatcher diagnosed"

mkdir -p "$root/incomplete/usr/lib/$triplet" "$root/incomplete/usr/share/doc/libgles2"
cp "$root/native/libGLESv2.so.2" "$root/incomplete/usr/lib/$triplet/"
echo test >"$root/incomplete/usr/share/doc/libgles2/copyright"
if bash scripts/stage-appimage-gles.sh "$app" "$triplet" "$root/incomplete" 2>"$root/log"; then
    exit 1
fi
grep -Fq 'Expected the GLVND' "$root/log"
echo "PASS unrelated library rejected before packaging"
