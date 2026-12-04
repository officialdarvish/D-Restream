#!/usr/bin/env bash
# Dedicated vhost only; never modify another site's configuration.
set -Eeuo pipefail
domain=$1
role=$2
[[ "$domain" =~ ^[a-z0-9][a-z0-9.-]*\.[a-z]{2,63}$ && "$domain" != *..* ]] || { echo "Invalid domain"; exit 1; }
[[ "$role" == master || "$role" == node ]] || exit 1
[[ -n "$(getent ahostsv4 "$domain")" ]] || { echo "Create the DNS A record first."; exit 1; }
conf="/etc/nginx/sites-available/d-restream-$role-$domain.conf"
# Refuse conflicting existing vhosts. A valid existing certificate may be reused.
if [[ ! -e "$conf" ]] && nginx -T 2>/dev/null | grep -E '^[[:space:]]*server_name[[:space:]]' | grep -Fqw "$domain"; then
  echo "Existing Nginx domain; refusing to overwrite it." >&2; exit 1
fi
install -d -m 0755 /var/www/d-restream-acme
if [[ ! -e "$conf" ]]; then
cat > "$conf" <<EOF
# Managed by D Restream
server {
    listen 80;
    server_name $domain;
    location /.well-known/acme-challenge/ { root /var/www/d-restream-acme; }
    location / { return 404; }
}
EOF
ln -s "$conf" "/etc/nginx/sites-enabled/$(basename "$conf")"
fi
grep -Fxq '# Managed by D Restream' "$conf" || { echo "Unmanaged config"; exit 1; }
nginx -t && systemctl reload nginx
certbot certonly --webroot -w /var/www/d-restream-acme --cert-name "$domain" -d "$domain" --non-interactive --agree-tos --register-unsafely-without-email --keep-until-expiring
if [[ "$role" == master ]]; then
cat > "$conf" <<EOF
# Managed by D Restream
server {
    listen 80;
    server_name $domain;
    location /.well-known/acme-challenge/ { root /var/www/d-restream-acme; }
    location / { return 301 https://$domain\$request_uri; }
}
server {
    listen 443 ssl;
    server_name $domain;
    ssl_certificate /etc/letsencrypt/live/$domain/fullchain.pem;
    ssl_certificate_key /etc/letsencrypt/live/$domain/privkey.pem;
    location / {
        proxy_pass http://127.0.0.1:18080;
        proxy_http_version 1.1;
        proxy_set_header Host \$host;
        proxy_set_header X-Forwarded-Proto https;
        proxy_set_header X-Real-IP \$remote_addr;
        proxy_buffering off;
        proxy_read_timeout 60s;
    }
}
EOF
nginx -t && systemctl reload nginx
fi
