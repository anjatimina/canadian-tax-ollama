#!/bin/bash
# ─────────────────────────────────────────────────────────
#  Canadian Tax Advisor — VPS Deployment Script
#  Tested on Ubuntu 22.04
#  Usage: bash deploy.sh yourdomain.com
# ─────────────────────────────────────────────────────────
set -e

DOMAIN=${1:-"yourdomain.com"}
APP_DIR="/opt/canadian-tax-advisor"
SERVICE_USER="taxapp"

echo "==> Deploying Canadian Tax Advisor to $DOMAIN"

# 1. System packages
apt-get update -q
apt-get install -y python3.11 python3.11-venv python3-pip nginx certbot python3-certbot-nginx curl

# 2. Install Ollama
if ! command -v ollama &>/dev/null; then
  echo "==> Installing Ollama..."
  curl -fsSL https://ollama.com/install.sh | sh
  systemctl enable ollama
  systemctl start ollama
  sleep 3
fi

# 3. Pull model
echo "==> Pulling llama3.2 model..."
ollama pull llama3.2

# 4. App user
if ! id "$SERVICE_USER" &>/dev/null; then
  useradd --system --shell /bin/false $SERVICE_USER
fi

# 5. Copy app files
mkdir -p $APP_DIR
cp -r . $APP_DIR/
chown -R $SERVICE_USER:$SERVICE_USER $APP_DIR

# 6. Python virtualenv
cd $APP_DIR
python3.11 -m venv venv
source venv/bin/activate
pip install -q -r requirements.txt

# 7. Systemd service
cat > /etc/systemd/system/canadian-tax.service << EOF
[Unit]
Description=Canadian Tax Advisor
After=network.target ollama.service

[Service]
User=$SERVICE_USER
WorkingDirectory=$APP_DIR
Environment=OLLAMA_HOST=http://localhost:11434
Environment=OLLAMA_MODEL=llama3.2
ExecStart=$APP_DIR/venv/bin/gunicorn server:app \\
    -k uvicorn.workers.UvicornWorker \\
    --workers 2 \\
    --bind 127.0.0.1:8000 \\
    --timeout 180 \\
    --access-logfile /var/log/canadian-tax/access.log \\
    --error-logfile /var/log/canadian-tax/error.log
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
EOF

mkdir -p /var/log/canadian-tax
chown $SERVICE_USER:$SERVICE_USER /var/log/canadian-tax

systemctl daemon-reload
systemctl enable canadian-tax
systemctl start canadian-tax

# 8. Nginx config
sed "s/yourdomain.com/$DOMAIN/g" $APP_DIR/nginx.conf > /etc/nginx/sites-available/canadian-tax
ln -sf /etc/nginx/sites-available/canadian-tax /etc/nginx/sites-enabled/
rm -f /etc/nginx/sites-enabled/default
nginx -t && systemctl reload nginx

# 9. SSL via Let's Encrypt
certbot --nginx -d $DOMAIN -d www.$DOMAIN --non-interactive --agree-tos -m admin@$DOMAIN

echo ""
echo "✅  Deployed! Site live at https://$DOMAIN"
echo "    Logs: journalctl -u canadian-tax -f"
