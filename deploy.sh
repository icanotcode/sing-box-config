#!/usr/bin/env bash
set -euo pipefail

DIR="$(cd "$(dirname "$(readlink -f -- "${BASH_SOURCE[0]}")")" && pwd)"
TARGET="/etc/sing-box/config.json"
UFW_SYSCTL="/etc/ufw/sysctl.conf"
SYSCTL_DROPIN="/etc/sysctl.d/99-sing-box-tun.conf"

if [[ ${EUID:-$(id -u)} -ne 0 ]]; then
  echo "deploy.sh must run as root (use sudo or pkexec)" >&2
  exit 1
fi

TMP=""
cleanup() {
  [[ -z $TMP ]] || rm -f -- "$TMP"
}
trap cleanup EXIT

if [[ $# -ge 1 ]]; then
  TMP="$(mktemp /tmp/sing-box-XXXXXX.json)"
  python3 "$DIR/clash2singbox.py" "$1" -o "$TMP"
  SRC="$TMP"
else
  SRC="$DIR/config.json"
fi

sing-box check -c "$SRC"

if [[ $# -ge 1 ]]; then
  CONF_OWNER=$(stat -c '%u' "$DIR/config.json" 2>/dev/null || stat -c '%u' "$DIR")
  CONF_GROUP=$(stat -c '%g' "$DIR/config.json" 2>/dev/null || stat -c '%g' "$DIR")
  CONF_MODE=$(stat -c '%a' "$DIR/config.json" 2>/dev/null || echo 644)
  install -m "$CONF_MODE" -o "$CONF_OWNER" -g "$CONF_GROUP" "$SRC" "$DIR/config.json"
fi

# Always refresh the single-file mobile (SFA/SFI) and macOS (SFM) profiles
DIR_OWNER=$(stat -c '%u' "$DIR")
DIR_GROUP=$(stat -c '%g' "$DIR")

MOBILE_DIR="$DIR/mobile-profiles"
MOBILE_OUT="$MOBILE_DIR/sing-box-mobile.json"
MOBILE_TMP="$(mktemp /tmp/sing-box-mobile-XXXXXX.json)"
python3 "$DIR/clash2singbox.py" "$DIR/config.json" --mobile -o "$MOBILE_TMP"
sing-box check -c "$MOBILE_TMP"
install -d -m 755 -o "$DIR_OWNER" -g "$DIR_GROUP" "$MOBILE_DIR"
install -m 644 -o "$DIR_OWNER" -g "$DIR_GROUP" "$MOBILE_TMP" "$MOBILE_OUT"
rm -f -- "$MOBILE_TMP"

MACOS_DIR="$DIR/macos-profiles"
MACOS_OUT="$MACOS_DIR/sing-box-macos.json"
MACOS_TMP="$(mktemp /tmp/sing-box-macos-XXXXXX.json)"
python3 "$DIR/clash2singbox.py" "$DIR/config.json" --macos -o "$MACOS_TMP"
sing-box check -c "$MACOS_TMP"
install -d -m 755 -o "$DIR_OWNER" -g "$DIR_GROUP" "$MACOS_DIR"
install -m 644 -o "$DIR_OWNER" -g "$DIR_GROUP" "$MACOS_TMP" "$MACOS_OUT"
rm -f -- "$MACOS_TMP"

# Persist and apply the kernel settings required by auto_route + gvisor:
# rp_filter must be loose (2), not strict (1). If UFW is installed, update its
# sysctl file (applied on boot and every `ufw reload`); otherwise use a
# regular sysctl.d drop-in. Apply the values now as well.
python3 - "$UFW_SYSCTL" "$SYSCTL_DROPIN" <<'PY'
import os
import pathlib
import re
import sys
import tempfile

ufw_path = pathlib.Path(sys.argv[1])
dropin_path = pathlib.Path(sys.argv[2])
keys = ("net/ipv4/conf/default/rp_filter", "net/ipv4/conf/all/rp_filter")


def atomic_write(path: pathlib.Path, data: str, mode: int) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=f".{path.name}.")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data.encode())
            f.flush()
            os.fsync(f.fileno())
        os.chmod(tmp, mode)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


if ufw_path.exists():
    text = ufw_path.read_text()
    updated = text
    for key in keys:
        pattern = re.compile(rf"(?m)^{re.escape(key)}\s*=\s*\d+\s*$")
        if pattern.search(updated):
            updated = pattern.sub(f"{key}=2", updated)
        else:
            if updated and not updated.endswith("\n"):
                updated += "\n"
            updated += f"{key}=2\n"
    if updated != text:
        atomic_write(ufw_path, updated, ufw_path.stat().st_mode & 0o777)
else:
    dropin = "\n".join(f"{key}=2" for key in keys) + "\n"
    if not dropin_path.exists() or dropin_path.read_text() != dropin:
        atomic_write(dropin_path, dropin, 0o644)
PY
sysctl -q -w net.ipv4.conf.all.rp_filter=2
sysctl -q -w net.ipv4.conf.default.rp_filter=2

install -m 644 "$SRC" "$TARGET"
# Deploy drop-in configs (merged by sing-box -C in lexicographic order,
# so 00-/01- put their rules first — before fake-IP/ad-block/global). Optional files.
if [[ -f "$DIR/00-tailscale.json" ]]; then
  install -m 644 "$DIR/00-tailscale.json" /etc/sing-box/00-tailscale.json
fi
if [[ -f "$DIR/01-direct-allow.json" ]]; then
  install -m 644 "$DIR/01-direct-allow.json" /etc/sing-box/01-direct-allow.json
fi
systemctl enable --quiet sing-box
systemctl restart sing-box
systemctl is-active --quiet sing-box
for _ in {1..30}; do
  [[ -n $(ip -4 -br addr show tun0 2>/dev/null) ]] && break
  sleep 0.1
done
echo "sing-box active | tun=$(ip -4 -br addr show tun0 2>/dev/null | awk '{print $3}') | rp_filter=$(sysctl -n net.ipv4.conf.all.rp_filter) | proxy: 127.0.0.1:7890 | dashboard: http://127.0.0.1:9090/dashboard/"
