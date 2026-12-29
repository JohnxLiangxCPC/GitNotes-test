#!/usr/bin/env bash
set -euo pipefail
binary=$1
platform=$2
minimum=$3
xcrun vtool -show-build "$binary" | tee "$RUNNER_TEMP/version.txt"
awk -v os="$platform" -v min="$minimum" '
  $1=="platform" { platforms++; if ($2==os) match_os++ }
  $1=="minos" { versions++; if ($2==min || $2==min ".0") match_min++ }
  END { exit !(platforms==1 && versions==1 && match_os==1 && match_min==1) }
' "$RUNNER_TEMP/version.txt"
case $platform in
  MACOS) functions=(SecKeychainFindGenericPassword SecKeychainAddGenericPassword SecKeychainItemModifyAttributesAndData SecKeychainItemDelete) ;;
  IOS|IOSSIMULATOR) functions=(SecItemAdd SecItemCopyMatching SecItemUpdate SecItemDelete) ;;
  *) exit 1 ;;
esac
xcrun nm -uj "$binary" > "$RUNNER_TEMP/imports.txt"
for symbol in "${functions[@]}"; do
  grep -Fx "_$symbol" "$RUNNER_TEMP/imports.txt"
done
