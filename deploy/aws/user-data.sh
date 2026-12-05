#!/bin/bash
set -euo pipefail

exec > >(tee /var/log/nvda-deploy.log) 2>&1

dnf install -y docker git
systemctl enable --now docker

git clone --depth 1 https://github.com/CtrlAltHamza/nvda-21i-0735.git /opt/nvda
cd /opt/nvda

docker build -t nvda-market-intelligence:aws .
docker run -d \
  --name nvda-api \
  --restart unless-stopped \
  --env ROLL_NO=21i-0735 \
  --env DATA_MODE=offline \
  --volume /opt/nvda/evidence:/app/evidence \
  --publish 80:8000 \
  nvda-market-intelligence:aws
