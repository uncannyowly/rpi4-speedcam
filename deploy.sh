#!/usr/bin/env bash
# Copy the speed camera source to the Pi. Never touches the Pi's config.json or data/.
set -euo pipefail
cd "$(dirname "$0")"
rsync -a --delete --exclude .git --exclude .superpowers --exclude data/ --exclude config.json --exclude secrets.json \
	--exclude __pycache__ --exclude .pytest_cache ./ pi@192.168.1.175:~/speedcam/
