#!/usr/bin/env bash
# Borgel ERP staging, optional step 3: Let's Encrypt certificate, HTTP->HTTPS redirect, auto renewal.
# Usage (root): SITE=<fqdn> bash 03-https.sh
set -euo pipefail
SITE="${SITE:?set SITE to the staging host name}"
DEBIAN_FRONTEND=noninteractive apt-get install -y -qq certbot python3-certbot-nginx >/dev/null
certbot --nginx -d "$SITE" --non-interactive --agree-tos --register-unsafely-without-email --redirect
nginx -t && systemctl reload nginx
sudo -u frappe -H bash -lc "cd ~/frappe-bench && bench --site $SITE set-config host_name https://$SITE"
systemctl is-enabled certbot.timer
