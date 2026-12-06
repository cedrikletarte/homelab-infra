#!/usr/bin/env bash
# Runs inside a disposable Debian container started by prepare-iso.yml:
#   /work holds answer.toml, /iso holds the source ISO and receives the prepared one.
# Usage: build-iso.sh <source-iso-name> <output-iso-name>
set -euo pipefail

source_iso="/iso/$1"
output_iso="/iso/$2"
keyring=/usr/share/keyrings/proxmox-archive-keyring.gpg
keyring_sha256=136673be77aba35dcce385b28737689ad64fd785a797e57897589aed08db6e45

export DEBIAN_FRONTEND=noninteractive
apt-get update -qq
apt-get install -y -qq --no-install-recommends ca-certificates curl xorriso >/dev/null

curl -fsSL -o "$keyring" https://enterprise.proxmox.com/debian/proxmox-archive-keyring-trixie.gpg
echo "$keyring_sha256  $keyring" | sha256sum -c --quiet
cat >/etc/apt/sources.list.d/pve.sources <<EOF
Types: deb
URIs: http://download.proxmox.com/debian/pve
Suites: trixie
Components: pve-no-subscription
Signed-By: $keyring
EOF
apt-get update -qq
apt-get install -y -qq --no-install-recommends proxmox-auto-install-assistant >/dev/null

proxmox-auto-install-assistant validate-answer /work/answer.toml
rm -f "$output_iso"
proxmox-auto-install-assistant prepare-iso "$source_iso" \
  --fetch-from iso --answer-file /work/answer.toml --output "$output_iso"
