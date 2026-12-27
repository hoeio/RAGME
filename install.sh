#!/bin/sh
# Installs RAGME:  curl -fsSL https://github.com/hoeio/RAGME/releases/latest/download/install.sh | sh
# Updates it:      ~/.local/share/ragme/install.sh   (this copy checks the new version against the key you already have)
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

  echo "Installing RAGME. The first time downloads about 5.6 GB; if it stops, run the same command to continue."
  NEW="$(mktemp -d)"; trap 'rm -rf "$NEW"' EXIT
  URL="${RAGME_PACKAGE:-https://github.com/hoeio/RAGME/releases/latest/download/ragme.tar.gz}"
  curl -fsSL --retry 5 -o "$NEW/ragme.tar.gz" "$URL"
  if [ -f "$DIR/release.signers" ]; then  # the key that came with the version installed now, never one that comes with the new
    curl -fsSL --retry 5 -o "$NEW/ragme.tar.gz.sig" "$URL.sig" || die "this version is not signed. Nothing was changed."
    /usr/bin/ssh-keygen -Y verify -f "$DIR/release.signers" -I ragme -n ragme-release -s "$NEW/ragme.tar.gz.sig" < "$NEW/ragme.tar.gz" >/dev/null 2>&1 \
      || die "this version was not signed with RAGME's key, so it may have been tampered with. Nothing was changed."
  fi
  tar xzf "$NEW/ragme.tar.gz" -C "$NEW"
  version() { sed -n 's/^version = "\([0-9.]*\)"$/\1/p' "$1/pyproject.toml" 2>/dev/null | head -1; }
  HAVE="$(version "$DIR")"; GET="$(version "$NEW/ragme")"
  [ -n "$GET" ] || die "the download is damaged. Nothing was changed."
  # an old version is signed too, and would bring its old holes back
  [ -z "$HAVE" ] || [ "$(printf '%s\n%s\n' "$HAVE" "$GET" | sort -V | tail -1)" = "$GET" ] || die "version $GET is older than yours ($HAVE). Nothing was changed."
  rm -rf "$DIR/ragme" "$DIR/eval" "$DIR/sandbox" "$DIR/sandbox.sb"  # the old program only: models stay, and your index is in ~/.ragme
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
main "$@"; exit  # last line: a download cut short runs nothing. exit: an update replaces this very file
