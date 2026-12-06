#!/usr/bin/env bash
# Check a running speedcam-web container: methods, hidden files, listings, headers, and that
# the rate limit is per visitor (one busy client must not lock out everyone else).
# Usage: deploy/web/check.sh [base url]   (default http://127.0.0.1:8095; needs a built site)
set -uo pipefail
B=${1:-http://127.0.0.1:8095}
fail=0
expect() { # name, wanted, got
	if [ "$2" = "$3" ]; then echo "ok    $1 ($3)"; else echo "FAIL  $1: wanted $2, got $3"; fail=1; fi
}
code() { curl -s -o /dev/null -w "%{http_code}" "$@"; }

expect "GET /" 200 "$(code "$B/")"
expect "HEAD /" 200 "$(code -I "$B/")"
expect "POST /" 405 "$(code -X POST "$B/")"
expect "dotfile" 404 "$(code "$B/.env")"
expect "no folder listing" 403 "$(code "$B/fonts/")"
expect "missing file" 404 "$(code "$B/nope")"
expect "healthz" 200 "$(code "$B/healthz")"
headers=$(curl -s -D - -o /dev/null "$B/")
for h in "content-security-policy: default-src 'none'" "x-content-type-options: nosniff" "referrer-policy: no-referrer" "x-robots-tag: noindex" \
		"cache-control: public, max-age=300, no-transform"; do
	if grep -qi "^$h" <<<"$headers"; then echo "ok    header $h"; else echo "FAIL  header $h missing"; fail=1; fi
done
# no-transform keeps Cloudflare from adding its bot-check script to the pages, and from compressing
# them too, so nginx compresses them itself
encoding() { curl -s -D - -o /dev/null -H "Accept-Encoding: gzip" "$1" | tr -d '\r' | awk -F': ' 'tolower($1) == "content-encoding" { print $2 }'; }
expect "page gzipped" gzip "$(encoding "$B/")"
expect "stylesheet gzipped" gzip "$(encoding "$B/style.css")"

# one visitor floods well past the limit (30/s, burst 100) for a couple of seconds...
flood_out=$(mktemp)
( for round in 1 2 3 4 5 6; do
	for i in $(seq 1 80); do curl -s -o /dev/null -w "%{http_code}\n" -H "CF-Connecting-IP: 203.0.113.1" "$B/robots.txt" & done
	wait
done ) > "$flood_out" &
sleep 0.3
# ...while a different visitor asks for a page; a shared limit would refuse them too
others=$(for i in $(seq 1 10); do code -H "CF-Connecting-IP: 203.0.113.2" "$B/robots.txt"; echo; sleep 0.05; done)
wait
limited=$(grep -c 429 "$flood_out"); rm -f "$flood_out"
if [ "$limited" -gt 0 ]; then echo "ok    the flooding visitor is limited ($limited of 480 got 429)"; else echo "FAIL  the flooding visitor was never limited"; fail=1; fi
expect "another visitor during the flood" 10 "$(grep -c 200 <<<"$others")"

exit $fail
