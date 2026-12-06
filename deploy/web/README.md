# Public report web server (mrbubbles)

The Pi builds the speeder report as plain files and uploads them here. This folder runs
a locked-down nginx that only serves those files. Nothing on this side runs code, accepts
uploads over the web, or can reach the Pi.

    Pi (rsync over SSH, write-only key) -> /srv/speedcam-web/site
    speedcam-web container (nginx, read-only) -> host port 8095
    SWAG (letsencrypt) /speeders/ -> 192.168.1.101:8095 -> https://uncannyowly.com/speeders/

## Files

- `compose.yml`: the container. Read-only filesystem, non-root (uid 101), all Linux
  capabilities dropped, no privilege escalation, small memory, CPU and process limits,
  site and config mounted read-only, its own Docker network, host port 8095.
- `nginx-main.conf`: nginx's main config, the image's own with 2 workers (instead of one
  per CPU; mrbubbles has 16).
- `nginx.conf`: GET and HEAD only; no directory listings; dotfiles hidden; a per-visitor rate
  limit (the visitor's address comes from Cloudflare's `CF-Connecting-IP`, trusted only from
  Docker's private ranges, since every request arrives through the proxy); strict
  Content-Security-Policy (no scripts at all), nosniff, no referrer, `X-Robots-Tag: noindex`;
  short caching for pages, long for pictures and fonts. Every file says `no-transform`, so
  Cloudflare passes it through unchanged (otherwise its bot detection adds a script to each
  page, which the CSP blocks). That also stops Cloudflare compressing, so nginx gzips here.
  A future domain not behind Cloudflare would share one rate-limit bucket until its proxy
  passes the visitor's address.
- `check.sh`: checks a running container (methods, hidden files, listings, headers,
  compression, and that one flooding visitor doesn't lock out another). Run it against a local copy:
  `deploy/web/check.sh http://127.0.0.1:8095`.
- `speeders.subfolder.conf`: the `/speeders/` route for SWAG.

## Set up (done 2026-12-03)

Everything lives on the root disk, not `/storage` (that's the mergerfs pool, whose stale
bind mounts once broke the Mellow container).

1. Upload account and folder:

       sudo useradd -m -s /bin/sh speedcam-pub && sudo passwd -l speedcam-pub
       sudo mkdir -p /srv/speedcam-web/site
       sudo chown shoots:shoots /srv/speedcam-web
       sudo chown speedcam-pub:speedcam-pub /srv/speedcam-web/site
       sudo chmod 755 /srv/speedcam-web/site

   The account has no sudo, isn't in the docker group, and can't log in with a password.

2. The Pi's key, installed as the account itself (sudo's root on mrbubbles can't write
   into another user's home):

       sudo -u speedcam-pub sh -c 'umask 077; mkdir -p ~/.ssh; cat > ~/.ssh/authorized_keys'

   fed this single line (the key is `~/.ssh/speedcam_publish.pub` on the Pi):

       restrict,command="/usr/bin/rrsync -wo /srv/speedcam-web/site" ssh-ed25519 AAAA... speedcam-pi

   `rrsync -wo` lets the key write into that folder and nothing else: no shell, no
   downloads, no other paths.

3. The container: copy `compose.yml`, `nginx.conf` and `nginx-main.conf` to `/srv/speedcam-web/`, then

       cd /srv/speedcam-web && docker compose up -d

4. The route: copy `speeders.subfolder.conf` to
   `/storage/RAIDMain/.configs/revprox/nginx/proxy-confs/`, then

       docker exec letsencrypt nginx -t && docker exec letsencrypt nginx -s reload

   Only reload if the test passes.

## Change the config

Write the new file over the old one in place, for example
`ssh mrbubbles 'cat > /srv/speedcam-web/nginx.conf' < deploy/web/nginx.conf`. rsync and most
editors swap in a new file instead, and the container keeps reading the old one. Then

    docker exec speedcam-web nginx -t && docker exec speedcam-web nginx -s reload

and run `check.sh`.

## Take it down

- The public path only: delete `speeders.subfolder.conf` from proxy-confs, then
  `docker exec letsencrypt nginx -s reload`.
- The server: `cd /srv/speedcam-web && docker compose down`.
- Uploads: delete `/home/speedcam-pub/.ssh/authorized_keys` (or `sudo userdel -r speedcam-pub`).

## Moving to goldeneaglespeedcam.com

The site's links are all relative, so nothing on the Pi or in `site/` changes. Point the
new domain's proxy at `http://192.168.1.101:8095/` (at the root, no path), and remove the
`/speeders` route when it's no longer wanted.
