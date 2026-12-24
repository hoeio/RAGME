#!/bin/sh
# Installs or updates RAGME:  curl -fsSL https://github.com/hoeio/RAGME/releases/latest/download/install.sh | sh
# Everything goes into ~/.local/share/ragme, plus a small RAGME app in ~/Applications. No administrator password needed.
set -eu
die() { echo "RAGME: $1" >&2; exit 1; }

main() {
  DIR="$HOME/.local/share/ragme"; APP="$HOME/Applications/RAGME.app"
  [ "$(sysctl -n hw.optional.arm64 2>/dev/null)" = 1 ] || die "this needs a Mac with Apple Silicon (M1 or newer)."
  [ "$(sw_vers -productVersion | cut -d. -f1)" -ge 14 ] || die "this needs macOS 14 or newer."
  pgrep -f "$DIR/vendor/llama/llama-server" >/dev/null && die "RAGME is running. Quit it, then run this again."
  mkdir -p "$DIR" "$APP/Contents/MacOS"
  [ -f "$DIR/models/chat.gguf" ] || [ "$(df -Pk "$DIR" | awk 'NR==2 {print $4}')" -ge 8000000 ] || die "please free up 8 GB of disk space first."

  echo "Installing RAGME. The first time downloads about 5.5 GB; if it stops, run the same command to continue."
  NEW="$(mktemp -d)"; trap 'rm -rf "$NEW"' EXIT
  curl -fsSL --retry 5 -o "$NEW/ragme.tar.gz" "${RAGME_PACKAGE:-https://github.com/hoeio/RAGME/releases/latest/download/ragme.tar.gz}"
  tar xzf "$NEW/ragme.tar.gz" -C "$NEW"
  rm -rf "$DIR/ragme" "$DIR/eval"  # the old program only: models stay, and your index is in ~/.ragme
  cp -R "$NEW/ragme/." "$DIR/"
  "$DIR/setup.sh"

  cat > "$APP/Contents/Info.plist" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict><key>CFBundleName</key><string>RAGME</string><key>CFBundleIdentifier</key><string>io.github.hoeio.ragme</string>
<key>CFBundleExecutable</key><string>RAGME</string><key>CFBundlePackageType</key><string>APPL</string></dict></plist>
PLIST
  printf '#!/bin/sh\nexec open "$HOME/.local/share/ragme/RAGME.command"\n' > "$APP/Contents/MacOS/RAGME"
  chmod +x "$APP/Contents/MacOS/RAGME"
  echo; echo "Done. Open RAGME from Spotlight or ~/Applications."
  [ -n "${RAGME_NO_OPEN:-}" ] || open "$DIR/RAGME.command"
}
main "$@"  # last line: a download cut short runs nothing
