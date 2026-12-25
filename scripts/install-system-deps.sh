#!/usr/bin/env bash
# Optional system packages that make Vaani work better (Ubuntu/Debian). Needs sudo.
#
#   libxcb-cursor0  lets the voice bar float above windows without stealing focus,
#                   and enables clipboard paste (Hindi/Unicode) without wl-clipboard
#                   (with the other libxcb-*/libxkbcommon-x11 libraries Qt needs for this)
#   wl-clipboard    reliable clipboard on Wayland (Hindi/Unicode/emoji typing)
#   libportaudio2   alternative microphone backend
#   xdotool         typing on X11 sessions
#   pulseaudio-utils parec/pactl: microphone on PulseAudio systems (Ubuntu 22.04)
#                   and device names; preinstalled on Ubuntu desktops
#
# ydotool (typing on any desktop, including Wayland without the portal) is not
# installed here: it needs a root daemon and /dev/uinput access. See README.
set -euo pipefail

# The XWayland/X11 libraries only work as a complete set (Qt needs every one of them).
PKGS=(libxcb-cursor0 libxcb-icccm4 libxcb-image0 libxcb-keysyms1 libxcb-randr0 libxcb-render-util0
      libxcb-shape0 libxcb-util1 libxcb-xkb1 libxkbcommon-x11-0 libx11-xcb1
      wl-clipboard libportaudio2 xdotool pulseaudio-utils)
echo "This will run: sudo apt-get install -y ${PKGS[*]}"
read -r -p "Continue? [y/N] " answer
[[ "$answer" =~ ^[Yy]$ ]] || { echo "Cancelled."; exit 0; }
sudo apt-get update
sudo apt-get install -y "${PKGS[@]}"
echo "Done. Restart Vaani (vaani quit; vaani) to use them."
