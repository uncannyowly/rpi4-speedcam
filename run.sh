#!/usr/bin/env bash
# Start the speed camera (web page on port 8080). Stop with Ctrl+C.
cd ~/speedcam && exec python3 -m speedcam --port 8080 "$@"
