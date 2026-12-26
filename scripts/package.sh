#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PLUGIN_DIR_NAME="decky-brightness-control"
ZIP_NAME="Decky Brightness Control.zip"
STAGING_BASE="$(mktemp -d)"
STAGING_DIR="${STAGING_BASE}/${PLUGIN_DIR_NAME}"

cleanup() {
  rm -rf "${STAGING_BASE}"
}
trap cleanup EXIT

cd "${ROOT_DIR}"

echo "[1/4] Checking Python syntax..."
python3 -m py_compile main.py

echo "[2/4] Staging production files..."
mkdir -p "${STAGING_DIR}/dist"
cp plugin.json "${STAGING_DIR}/"
cp package.json "${STAGING_DIR}/"
cp main.py "${STAGING_DIR}/"
cp LICENSE "${STAGING_DIR}/"
cp README.md "${STAGING_DIR}/"
cp dist/index.js "${STAGING_DIR}/dist/"

chmod 755 "${STAGING_DIR}" "${STAGING_DIR}/dist"
chmod 644 "${STAGING_DIR}/plugin.json" "${STAGING_DIR}/package.json" "${STAGING_DIR}/main.py" "${STAGING_DIR}/LICENSE" "${STAGING_DIR}/README.md" "${STAGING_DIR}/dist/index.js"

echo "[3/4] Creating '${ZIP_NAME}'..."
rm -f "${ROOT_DIR}/${ZIP_NAME}"
(
  cd "${STAGING_BASE}"
  zip -r -9 "${ROOT_DIR}/${ZIP_NAME}" "${PLUGIN_DIR_NAME}"
)

echo "[4/4] Verifying archive integrity..."
python3 - "${ROOT_DIR}/${ZIP_NAME}" <<'PY'
import json
import sys
import zipfile

zip_path = sys.argv[1]
required = {
    "decky-brightness-control/plugin.json",
    "decky-brightness-control/package.json",
    "decky-brightness-control/main.py",
    "decky-brightness-control/dist/index.js",
}
with zipfile.ZipFile(zip_path, "r") as zf:
    bad = zf.testzip()
    if bad is not None:
        raise SystemExit(f"Corrupt entry in zip: {bad}")
    names = set(zf.namelist())
    missing = required - names
    if missing:
        raise SystemExit(f"Missing required files in zip: {sorted(missing)}")
    # Ensure no dev junk slipped in
    for n in names:
        if "node_modules" in n or "/src/" in n or "/tests/" in n or "__pycache__" in n:
            raise SystemExit(f"Unexpected dev file in zip: {n}")
    plugin_meta = json.loads(zf.read("decky-brightness-control/plugin.json"))
    pkg_meta = json.loads(zf.read("decky-brightness-control/package.json"))
    assert plugin_meta["name"] == "Decky Brightness Control", plugin_meta
    assert plugin_meta["api_version"] == 1, plugin_meta
    assert pkg_meta["version"] == "1.0.0", pkg_meta
    print(f"ZIP verified OK: {plugin_meta['name']} v{pkg_meta['version']} ({len(names)} entries)")
PY
