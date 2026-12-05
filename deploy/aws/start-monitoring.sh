#!/bin/bash
set -euo pipefail

cd /opt/nvda
docker network inspect nvda-monitor >/dev/null 2>&1 || docker network create nvda-monitor
docker network connect --alias api nvda-monitor nvda-api 2>/dev/null || true
docker volume create nvda-grafana >/dev/null

if [ ! -f /opt/nvda-grafana-admin-password ]; then
  openssl rand -hex 24 > /opt/nvda-grafana-admin-password
  chmod 600 /opt/nvda-grafana-admin-password
fi

docker rm -f nvda-prometheus nvda-grafana nvda-proxy 2>/dev/null || true
docker run -d --name nvda-prometheus --restart unless-stopped --network nvda-monitor \
  -v /opt/nvda/observability/prometheus.yaml:/etc/prometheus/prometheus.yml:ro \
  -v /opt/nvda/observability/alerts.yaml:/etc/prometheus/alerts.yaml:ro \
  prom/prometheus:v3.5.0 \
  --config.file=/etc/prometheus/prometheus.yml \
  --web.external-url=https://d3rh09nvha84qw.cloudfront.net/prometheus/ \
  --web.route-prefix=/prometheus/

docker run -d --name nvda-grafana --restart unless-stopped --network nvda-monitor \
  -e GF_SERVER_ROOT_URL=https://d3rh09nvha84qw.cloudfront.net/grafana/ \
  -e GF_SERVER_SERVE_FROM_SUB_PATH=true \
  -e GF_AUTH_ANONYMOUS_ENABLED=true \
  -e GF_AUTH_ANONYMOUS_ORG_ROLE=Viewer \
  -e GF_SECURITY_ADMIN_PASSWORD="$(cat /opt/nvda-grafana-admin-password)" \
  -v /opt/nvda/deploy/aws/grafana-datasource.yaml:/etc/grafana/provisioning/datasources/local.yaml:ro \
  -v /opt/nvda/observability/dashboards.yaml:/etc/grafana/provisioning/dashboards/local.yaml:ro \
  -v /opt/nvda/observability/nvda-dashboard.json:/var/lib/grafana/dashboards/nvda.json:ro \
  -v nvda-grafana:/var/lib/grafana \
  grafana/grafana:12.1.1

docker run -d --name nvda-proxy --restart unless-stopped --network nvda-monitor \
  --add-host host.docker.internal:host-gateway \
  -v /opt/nvda/deploy/aws/monitoring-nginx.conf:/etc/nginx/conf.d/default.conf:ro \
  -p 8080:80 nginx:stable-alpine
