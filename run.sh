#!/usr/bin/env bash
# Run the speed camera by hand (Ctrl+C to stop). Normally it runs as a service at boot:
#   sudo systemctl stop speedcam    # free the camera before running this script
cd ~/speedcam && exec python3 -m speedcam --port 8080 "$@"
