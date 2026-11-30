#!/usr/bin/env bash
# Instala/atualiza o Zion NFS-e em /opt/zion_nfse (Ubuntu 24.04).
# Espera em /tmp: zion_nfse.tgz (código) e, opcionalmente, emitente.pfx.
# Variáveis: PFX_SENHA (senha do .pfx enviado), DOMINIO.
# Idempotente: na reinstalação preserva o .env e o banco.
set -euo pipefail

APP=/opt/zion_nfse
USR=zionnfse
DOMINIO=${DOMINIO:-nfse.zionpdv.net.br}

echo "== usuário e código"
id "$USR" >/dev/null 2>&1 || useradd --system --home "$APP" --shell /usr/sbin/nologin "$USR"
mkdir -p "$APP"
tar xzf /tmp/zion_nfse.tgz -C "$APP"
mkdir -p "$APP/backend/certs"
if [ -f /tmp/emitente.pfx ]; then
  mv /tmp/emitente.pfx "$APP/backend/certs/emitente.pfx"
fi

echo "== ambientes Python"
[ -d "$APP/venv-api" ] || python3 -m venv "$APP/venv-api"
[ -d "$APP/venv-web" ] || python3 -m venv "$APP/venv-web"
"$APP/venv-api/bin/pip" install -q --upgrade pip
"$APP/venv-api/bin/pip" install -q -r "$APP/backend/requirements.txt"
"$APP/venv-web/bin/pip" install -q --upgrade pip
"$APP/venv-web/bin/pip" install -q -r "$APP/frontend/requirements.txt" uvicorn

echo "== banco e .env"
ENV="$APP/backend/.env"
if [ ! -f "$ENV" ]; then
  DBPW=$(python3 -c 'import secrets;print(secrets.token_urlsafe(24))')
  SK=$(python3 -c 'import secrets;print(secrets.token_urlsafe(48))')
  ADM=$(python3 -c 'import secrets;print(secrets.token_urlsafe(9))')
  mysql -e "CREATE DATABASE IF NOT EXISTS zion_nfse CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci;
            CREATE USER IF NOT EXISTS 'zion_nfse'@'127.0.0.1' IDENTIFIED BY '$DBPW';
            GRANT ALL PRIVILEGES ON zion_nfse.* TO 'zion_nfse'@'127.0.0.1'; FLUSH PRIVILEGES;"
  cat > "$ENV" <<EOF
DB_HOST=127.0.0.1
DB_PORT=3306
DB_NAME=zion_nfse
DB_USER=zion_nfse
DB_PASSWORD=$DBPW
DB_POOL_SIZE=3
SECRET_KEY=$SK
API_HOST=127.0.0.1
API_PORT=8020
ADMIN_SENHA_INICIAL=$ADM
CORS_ORIGINS=https://$DOMINIO
API_PUBLIC_URL=https://$DOMINIO/api
CERT_MODO=arquivo
CERT_SERIAL=
CERT_PFX_PATH=certs/emitente.pfx
CERT_PFX_SENHA=${PFX_SENHA:-}
CORA_AMBIENTE=producao
CORA_CLIENT_ID=
CORA_CLIENT_SECRET=
CORA_REDIRECT_URI=https://$DOMINIO/api/cora/callback
FRONT_URL=https://$DOMINIO
CORA_CERT_PATH=certs/cora_certificate.pem
CORA_KEY_PATH=certs/cora_private-key.key
EOF
  echo "SENHA_ADMIN_INICIAL=$ADM"
elif [ -n "${PFX_SENHA:-}" ]; then
  sed -i "s|^CERT_PFX_SENHA=.*|CERT_PFX_SENHA=$PFX_SENHA|" "$ENV"
fi
# Instalações anteriores: acrescenta a URL pública (webhook da InfinitePay).
grep -q "^API_PUBLIC_URL=" "$ENV" || echo "API_PUBLIC_URL=https://$DOMINIO/api" >> "$ENV"

chown -R "$USR:$USR" "$APP"
# O tar gerado no Windows não traz permissões Unix sensatas.
chmod -R u+rwX,go-w,o-rwx "$APP"
chmod 755 "$APP"
chmod 700 "$APP/backend/certs"
chmod 600 "$ENV" "$APP/backend/certs/"* 2>/dev/null || true

echo "== systemd"
cat > /etc/systemd/system/zion-nfse-api.service <<EOF
[Unit]
Description=Zion NFS-e API (somente loopback)
After=network.target mysql.service
Wants=mysql.service

[Service]
User=$USR
Group=$USR
WorkingDirectory=$APP/backend
ExecStart=$APP/venv-api/bin/uvicorn main:app --host 127.0.0.1 --port 8020 --workers 1 --proxy-headers --forwarded-allow-ips 127.0.0.1 --no-server-header
Restart=always
RestartSec=5
NoNewPrivileges=true
PrivateTmp=true
ProtectSystem=strict
ProtectHome=true
ReadWritePaths=$APP

[Install]
WantedBy=multi-user.target
EOF

cat > /etc/systemd/system/zion-nfse-web.service <<EOF
[Unit]
Description=Zion NFS-e Web (Flet) atrás do nginx
After=network.target zion-nfse-api.service
Wants=zion-nfse-api.service

[Service]
User=$USR
Group=$USR
WorkingDirectory=$APP/frontend
Environment=HOME=$APP
Environment=ZION_NFSE_API=http://127.0.0.1:8020
Environment=ZION_NFSE_BROWSER_API=https://$DOMINIO/api
ExecStart=$APP/venv-web/bin/uvicorn server:app --host 127.0.0.1 --port 8565 --workers 1 --proxy-headers --forwarded-allow-ips 127.0.0.1 --no-server-header
Restart=on-failure
NoNewPrivileges=true
PrivateTmp=true
ProtectSystem=strict
ProtectHome=true
ReadWritePaths=$APP

[Install]
WantedBy=multi-user.target
EOF

echo "== nginx"
SITE=/etc/nginx/sites-available/zion_nfse
if [ ! -f "$SITE" ] || ! grep -q "managed by Certbot" "$SITE"; then
cat > "$SITE" <<EOF
# Zion NFS-e. Instalado só com HTTP; o certbot acrescenta o HTTPS.
limit_req_zone \$binary_remote_addr zone=zionnfse_login:10m rate=10r/m;

server {
    listen 80;
    listen [::]:80;
    server_name $DOMINIO;
    server_tokens off;
    client_max_body_size 5m;

    # Login: limite contra força bruta.
    location = /api/auth/login {
        limit_req zone=zionnfse_login burst=5 nodelay;
        proxy_pass http://127.0.0.1:8020/auth/login;
        proxy_set_header Host \$host;
        proxy_set_header X-Forwarded-For \$remote_addr;
        proxy_set_header X-Forwarded-Proto \$scheme;
    }

    # API (DANFSe/XML abertos no navegador). Emissão pode demorar.
    location /api/ {
        proxy_pass http://127.0.0.1:8020/;
        proxy_set_header Host \$host;
        proxy_set_header X-Forwarded-For \$remote_addr;
        proxy_set_header X-Forwarded-Proto \$scheme;
        proxy_read_timeout 180s;
    }

    # Front Flet (WebSocket)
    location / {
        proxy_pass http://127.0.0.1:8565;
        proxy_http_version 1.1;
        proxy_set_header Upgrade \$http_upgrade;
        proxy_set_header Connection "upgrade";
        proxy_set_header Host \$host;
        proxy_set_header X-Forwarded-For \$remote_addr;
        proxy_set_header X-Forwarded-Proto \$scheme;
        proxy_read_timeout 3600s;
        proxy_send_timeout 3600s;
    }
}
EOF
fi
ln -sf "$SITE" /etc/nginx/sites-enabled/zion_nfse
nginx -t
systemctl reload nginx

echo "== serviços"
systemctl daemon-reload
systemctl enable zion-nfse-api zion-nfse-web >/dev/null
systemctl restart zion-nfse-api
sleep 4
systemctl restart zion-nfse-web
sleep 6
systemctl --no-pager --lines=0 status zion-nfse-api zion-nfse-web | grep -E "Active|●"
curl -s -o /dev/null -w "api /health: %{http_code}\n" http://127.0.0.1:8020/health
curl -s -o /dev/null -w "web /: %{http_code}\n" http://127.0.0.1:8565/
curl -s -o /dev/null -w "nginx (Host=$DOMINIO): %{http_code}\n" -H "Host: $DOMINIO" http://127.0.0.1/api/health
rm -f /tmp/zion_nfse.tgz
echo "== ok"
