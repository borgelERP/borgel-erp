#!/usr/bin/env bash
# Borgel ERP staging, step 2 of 2: bench, ERPNext v16, borgel_erp, site, tests, demo data, nginx.
# Requires step 1 and the deploy key added to the GitHub repository.
# Usage (root): SITE=<fqdn> [APP_SRC=<git url or path>] bash 02-app.sh
set -euo pipefail
exec > >(tee -a /var/log/borgel-staging-02.log) 2>&1
SITE="${SITE:?set SITE to the staging host name}"
# APP_SRC: git URL (default, needs the deploy key) or a local git checkout of borgel-erp
APP_SRC="${APP_SRC:-git@github.com:borgelERP/borgel-erp.git}"
. /root/borgel-staging-secrets

sudo -u frappe -H env SITE="$SITE" APP_SRC="$APP_SRC" DB_ROOT_PASSWORD="$DB_ROOT_PASSWORD" ADMIN_PASSWORD="$ADMIN_PASSWORD" bash -lc '
	set -euo pipefail
	export PATH=/opt/node24/bin:$HOME/.local/bin:$PATH
	cd ~
	[ -d frappe-bench ] || bench init --frappe-branch version-16 --python "$(uv python find 3.14)" frappe-bench
	cd frappe-bench
	# use the system redis (systemd) instead of bench-managed redis processes
	for k in redis_cache redis_queue redis_socketio; do bench set-config -g "$k" redis://127.0.0.1:6379; done
	[ -d apps/erpnext ] || bench get-app --branch version-16 https://github.com/frappe/erpnext
	[ -d apps/borgel_erp ] || bench get-app --branch main "$APP_SRC"
	if [ ! -d "sites/$SITE" ]; then
		bench new-site "$SITE" --db-root-password "$DB_ROOT_PASSWORD" --admin-password "$ADMIN_PASSWORD" --install-app erpnext
		bench --site "$SITE" execute frappe.desk.page.setup_wizard.setup_wizard.setup_complete --kwargs "{\"args\": {\"language\": \"Deutsch\", \"country\": \"Germany\", \"timezone\": \"Europe/Berlin\", \"currency\": \"EUR\", \"full_name\": \"Staging Admin\", \"email\": \"staging-admin@example.com\", \"password\": \"$ADMIN_PASSWORD\", \"company_name\": \"Borgel Staging GmbH\", \"company_abbr\": \"BST\", \"chart_of_accounts\": \"Standard\", \"fy_start_date\": \"2026-01-01\", \"fy_end_date\": \"2026-12-31\", \"setup_demo\": 0}}"
		bench --site "$SITE" install-app borgel_erp
		bench --site "$SITE" set-config borgel_environment staging
	fi
	bench use "$SITE"
	# tests first, migrate only after green tests
	bench --site "$SITE" set-config allow_tests true
	bench --site "$SITE" run-tests --module borgel_erp.borgel_einkauf.test_purchasing
	bench --site "$SITE" run-tests --module borgel_erp.borgel_erp.test_numbering
	bench --site "$SITE" set-config allow_tests false
	bench --site "$SITE" migrate
	bench build --app borgel_erp
	bench --site "$SITE" execute borgel_erp.borgel_einkauf.demo.create || true
'
# production-style process management (nginx + supervisor) for the staging site
cd /home/frappe/frappe-bench
sudo -u frappe -H bash -lc 'export PATH=/opt/node24/bin:$HOME/.local/bin:$PATH; cd ~/frappe-bench && bench setup supervisor --yes && bench setup nginx --yes'
ln -sf /home/frappe/frappe-bench/config/supervisor.conf /etc/supervisor/conf.d/frappe-bench.conf
ln -sf /home/frappe/frappe-bench/config/nginx.conf /etc/nginx/conf.d/frappe-bench.conf
rm -f /etc/nginx/sites-enabled/default
# bench's nginx config uses log format "main", which stock Ubuntu nginx does not define
cat > /etc/nginx/conf.d/00-borgel-logformat.conf <<'CONF'
log_format main '$remote_addr - $remote_user [$time_local] "$request" $status $body_bytes_sent "$http_referer" "$http_user_agent"';
CONF
supervisorctl reread && supervisorctl update
nginx -t && systemctl reload nginx
echo "=== step 2 done: http://$SITE ==="
