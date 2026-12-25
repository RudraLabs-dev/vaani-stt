#!/usr/bin/env bash
# Remove Vaani for the current user.
#   ./scripts/uninstall.sh          keep settings, models and your voice print
#   ./scripts/uninstall.sh --purge  delete everything, including the voice print
set -euo pipefail

PURGE=""
for arg in "$@"; do
    case "$arg" in
        --purge) PURGE=1 ;;
        *) echo "Unknown option: $arg (use --purge). Nothing was removed." >&2; exit 1 ;;
    esac
done

DATA="${XDG_DATA_HOME:-$HOME/.local/share}"
CONF="${XDG_CONFIG_HOME:-$HOME/.config}"
STATE="${XDG_STATE_HOME:-$HOME/.local/state}"

# The installer puts the command here, but this folder is not always in PATH.
VAANI="$HOME/.local/bin/vaani"
[[ -x "$VAANI" ]] || VAANI="$(command -v vaani || true)"
if [[ -n "$VAANI" ]]; then
    "$VAANI" quit 2>/dev/null || true
    "$VAANI" shortcut --remove 2>/dev/null || true
    "$VAANI" dock --remove >/dev/null 2>&1 || true
fi
rm -f "$HOME/.local/bin/vaani" "$DATA/applications/vaani.desktop" \
      "$DATA/icons/hicolor/scalable/apps/vaani.svg" "$CONF/autostart/vaani.desktop"
rm -rf "$DATA/vaani/venv"
rm -f "$DATA/vaani/portal_restore_token" "$DATA/vaani/dock_pinned"

if [[ -n "$PURGE" ]]; then
    rm -rf "$DATA/vaani" "$CONF/vaani" "$STATE/vaani"
    echo "Vaani and all its data (models, settings, voice print) were removed."
else
    echo "Vaani was removed. Settings, models and your voice print were kept:"
    echo "  $CONF/vaani  $DATA/vaani   (use --purge to delete them)"
fi
