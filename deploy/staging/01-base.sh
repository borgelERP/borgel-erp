#!/usr/bin/env bash
# Borgel ERP staging, step 1 of 2: system packages, frappe user, GitHub deploy key.
# Target: Ubuntu 24.04 LTS on Azure (run as root, e.g. via "Run command" in the portal).
# Idempotent: safe to run again.
set -euo pipefail
exec > >(tee -a /var/log/borgel-staging-01.log) 2>&1

export DEBIAN_FRONTEND=noninteractive
apt-get update -qq
apt-get install -y -qq build-essential git curl xz-utils mariadb-server mariadb-client libmariadb-dev pkg-config \
	redis-server nginx supervisor cron fontconfig xvfb chromium-browser >/dev/null || \
apt-get install -y -qq build-essential git curl xz-utils mariadb-server mariadb-client libmariadb-dev pkg-config \
	redis-server nginx supervisor cron fontconfig xvfb >/dev/null

# MariaDB for Frappe
cat > /etc/mysql/mariadb.conf.d/99-frappe.cnf <<'CNF'
[mysqld]
character-set-client-handshake = FALSE
character-set-server = utf8mb4
collation-server = utf8mb4_unicode_ci
[mysql]
default-character-set = utf8mb4
CNF
systemctl restart mariadb

# Secrets stay on the VM, root-only
SECRETS=/root/borgel-staging-secrets
if [ ! -f "$SECRETS" ]; then
	(umask 077; printf 'DB_ROOT_PASSWORD=%s\nADMIN_PASSWORD=%s\n' "$(openssl rand -hex 16)" "$(openssl rand -hex 12)" > "$SECRETS")
	. "$SECRETS"
	mariadb -e "ALTER USER 'root'@'localhost' IDENTIFIED BY '${DB_ROOT_PASSWORD}'; FLUSH PRIVILEGES;"
fi

# Node 24
if [ ! -x /opt/node24/bin/node ]; then
	cd /tmp
	curl -fsSLO https://nodejs.org/dist/latest-v24.x/SHASUMS256.txt
	F=$(grep linux-x64.tar.xz SHASUMS256.txt | awk '{print $2}')
	curl -fsSLO "https://nodejs.org/dist/latest-v24.x/$F"
	grep " $F\$" SHASUMS256.txt | sha256sum -c -
	mkdir -p /opt/node24 && tar -xJf "$F" -C /opt/node24 --strip-components=1
fi
chmod -R a+rX /opt/node24
ln -sf /opt/node24/bin/node /usr/local/bin/node   # supervisor (socketio) needs node on the default PATH

# frappe user with uv, Python 3.14, bench, yarn
id frappe >/dev/null 2>&1 || useradd -m -s /bin/bash frappe
chmod 755 /home/frappe
# bench calls "sudo supervisorctl" during init and setup; allow only that command
echo 'frappe ALL=(root) NOPASSWD: /usr/bin/supervisorctl' > /etc/sudoers.d/frappe-supervisor
chmod 440 /etc/sudoers.d/frappe-supervisor
sudo -u frappe -H bash -lc '
	export PATH=/opt/node24/bin:$HOME/.local/bin:$PATH
	command -v uv >/dev/null || curl -LsSf https://astral.sh/uv/install.sh | sh
	export PATH=$HOME/.local/bin:$PATH
	uv python install 3.14
	uv tool install frappe-bench || true
	npm i -g --prefix $HOME/.local yarn >/dev/null
	grep -q node24 ~/.bashrc || echo "export PATH=/opt/node24/bin:\$HOME/.local/bin:\$PATH" >> ~/.bashrc
	[ -f ~/.ssh/id_ed25519 ] || ssh-keygen -q -t ed25519 -N "" -C "borgel-erp-staging-deploy" -f ~/.ssh/id_ed25519
	ssh-keyscan -t ed25519 github.com >> ~/.ssh/known_hosts 2>/dev/null
'
echo "=== DEPLOY KEY (read-only deploy key for borgelERP/borgel-erp) ==="
cat /home/frappe/.ssh/id_ed25519.pub
echo "=== step 1 done ==="
