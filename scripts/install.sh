#!/usr/bin/env bash
set -euo pipefail

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
BIN_DIR="${HOME}/.local/bin"
APP_DIR="${HOME}/.local/share/applications"
DESKTOP_FILE="${APP_DIR}/filecastr.desktop"
LAUNCHER="${BIN_DIR}/filecastr"

mkdir -p "${BIN_DIR}" "${APP_DIR}"

# 1. Install executable launcher
cat > "${LAUNCHER}" <<EOF
#!/usr/bin/env bash
export PYTHONPATH="${REPO_DIR}\${PYTHONPATH:+:\${PYTHONPATH}}"
exec python3 -m filecastr "\$@"
EOF
chmod +x "${LAUNCHER}"
echo "Installed launcher: ${LAUNCHER}"

# 2. Generate .desktop file from filecastr.formats.ALL_SUPPORTED_MIME_TYPES
MIME_LIST="$(PYTHONPATH="${REPO_DIR}" python3 -c "from filecastr.formats import ALL_SUPPORTED_MIME_TYPES; print(';'.join(ALL_SUPPORTED_MIME_TYPES) + ';')")"

cat > "${DESKTOP_FILE}" <<EOF
[Desktop Entry]
Type=Application
Name=FileCastr
GenericName=Universal File Viewer & Audio Player
Comment=Open audio, video, images, PDFs, and text files with right-click audio looping
Exec=${LAUNCHER} %F
Icon=multimedia-player
Terminal=false
Categories=AudioVideo;Audio;Video;Graphics;Office;Utility;
MimeType=${MIME_LIST}
StartupNotify=true
EOF
echo "Installed desktop entry: ${DESKTOP_FILE}"

if command -v update-desktop-database >/dev/null 2>&1; then
    update-desktop-database "${APP_DIR}" || true
fi
if command -v kbuildsycoca6 >/dev/null 2>&1; then
    kbuildsycoca6 --noincremental >/dev/null 2>&1 || true
fi

# 3. Backup existing mimeapps.list before modifying defaults
MIMEAPPS="${XDG_CONFIG_HOME:-${HOME}/.config}/mimeapps.list"
if [[ -f "${MIMEAPPS}" ]]; then
    BACKUP="${MIMEAPPS}.bak.$(date +%Y%m%d_%H%M%S)"
    cp "${MIMEAPPS}" "${BACKUP}"
    echo "Backed up existing mimeapps.list to: ${BACKUP}"
fi

# 4. Set FileCastr as default opener for all supported MIME types
readarray -t MIMES < <(PYTHONPATH="${REPO_DIR}" python3 -c "from filecastr.formats import ALL_SUPPORTED_MIME_TYPES; print('\n'.join(ALL_SUPPORTED_MIME_TYPES))")
xdg-mime default filecastr.desktop "${MIMES[@]}"
echo "Configured FileCastr as default opener for ${#MIMES[@]} MIME types."
