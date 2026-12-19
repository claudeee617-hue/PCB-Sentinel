#!/bin/bash
# One-command tool setup for a fresh Ubuntu 24.04 sandbox (root, apt access to archive.ubuntu.com).
#   - ngspice 42 from the normal archive
#   - KiCad 9.0.3 (needed for native ERC/DRC; Ubuntu 24.04 only ships 7.0, which has no `pcb drc`/`sch erc`)
#     unpacked into an isolated root at /opt/kc9 from Ubuntu 25.10 packages, so the system is not modified.
# Afterwards:  export PCB_SENTINEL_KICAD_CLI=/usr/local/bin/kicad-cli-9
# Takes a few minutes (about 180 MB download). The sandbox is not persistent, so rerun it in each new chat.
set -euo pipefail
export DEBIAN_FRONTEND=noninteractive
apt-get update -qq && apt-get install -y -qq --no-install-recommends ngspice

Q=/opt/qapt; R=/opt/kc9
rm -rf "$Q" "$R"; mkdir -p "$Q/state/lists/partial" "$Q/cache/archives/partial" "$R"; : > "$Q/status"
echo "deb [signed-by=/usr/share/keyrings/ubuntu-archive-keyring.gpg] http://archive.ubuntu.com/ubuntu questing main universe" > "$Q/sources.list"
cat > "$Q/apt.conf" <<CONF
Dir::State "$Q/state"; Dir::State::status "$Q/status"; Dir::Cache "$Q/cache";
Dir::Etc::sourcelist "$Q/sources.list"; Dir::Etc::sourceparts "/dev/null";
APT::Architecture "amd64"; APT::Get::Assume-Yes "true"; Acquire::Languages "none";
CONF
APT_CONFIG="$Q/apt.conf" apt-get update -qq
APT_CONFIG="$Q/apt.conf" apt-get install -d -y -qq --no-install-recommends kicad
for d in "$Q"/cache/archives/*.deb; do dpkg -x "$d" "$R" 2>/dev/null; done

cat > /usr/local/bin/kicad-cli-9 <<'WRAP'
#!/bin/sh
# Mounts are per sandbox call, so (re)mount on every run. Use absolute paths for input/output files.
R=/opt/kc9
for m in /tmp /home /mnt /proc /dev; do
  mountpoint -q $R$m 2>/dev/null || { mkdir -p $R$m; if [ "$m" = /proc ]; then mount -t proc proc $R/proc; else mount --bind $m $R$m; fi; }
done
export HOME=/tmp/kicad9home; mkdir -p "$HOME"
exec chroot $R /usr/bin/kicad-cli "$@"
WRAP
chmod +x /usr/local/bin/kicad-cli-9
/usr/local/bin/kicad-cli-9 version
echo "ngspice: $(ngspice --version 2>&1 | grep -m1 ngspice-)"
echo "Now: export PCB_SENTINEL_KICAD_CLI=/usr/local/bin/kicad-cli-9"
