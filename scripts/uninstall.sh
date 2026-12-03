#!/usr/bin/env bash
# Remove Vaani for the current user.
#   ./scripts/uninstall.sh          keep settings, models and your voice print
#   ./scripts/uninstall.sh --purge  delete everything, including the voice print
set -euo pipefail

DATA="${XDG_DATA_HOME:-$HOME/.local/share}"
CONF="${XDG_CONFIG_HOME:-$HOME/.config}"
STATE="${XDG_STATE_HOME:-$HOME/.local/state}"

if command -v vaani >/dev/null; then
    vaani quit 2>/dev/null || true
    vaani shortcut --remove 2>/dev/null || true
fi
rm -f "$HOME/.local/bin/vaani" "$DATA/applications/vaani.desktop" \
      "$DATA/icons/hicolor/scalable/apps/vaani.svg" "$CONF/autostart/vaani.desktop"
rm -rf "$DATA/vaani/venv"
rm -f "$DATA/vaani/portal_restore_token"

if [[ "${1:-}" == "--purge" ]]; then
    rm -rf "$DATA/vaani" "$CONF/vaani" "$STATE/vaani"
    echo "Vaani and all its data (models, settings, voice print) were removed."
else
    echo "Vaani was removed. Settings, models and your voice print were kept:"
    echo "  $CONF/vaani  $DATA/vaani   (use --purge to delete them)"
fi
