#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")/.."

PROFILE="${PROFILE:-integration-aggregator}"
NS=integration

APP_IMAGE="docker.io/library/integration-aggregator:1.0.1"
BAO_IMAGE="docker.io/library/integration-openbao:2.7.4-oauthapp-3.4.3"

OIDC_ISSUER="http://dex.integration.svc.cluster.local:5556/dex"

umask 077
mkdir -p .local .build/openbao

for cmd in docker minikube kubectl helm curl jq openssl python3
do
    command -v "$cmd" >/dev/null || {
        echo "Missing dependency: $cmd"
        exit 1
    }
done

bash scripts/setup-python.sh

echo "Checking Minikube"

if ! minikube -p "$PROFILE" status >/dev/null 2>&1; then
    minikube start -p "$PROFILE" \
      --driver=docker \
      --cpus=2 \
      --memory=3072
fi

if [ "$(kubectl config current-context 2>/dev/null || true)" != "$PROFILE" ]; then
    kubectl config use-context "$PROFILE"
fi

if ! kubectl get namespace "$NS" >/dev/null 2>&1; then
    kubectl create namespace "$NS"
fi

for key in bao-token operator-key caller-key
do
    if [ ! -s ".local/$key" ]; then
        openssl rand -hex 32 > ".local/$key"
    fi
done

image_exists() {
    minikube -p "$PROFILE" image ls |
        grep -Fx "$1" >/dev/null
}

helm_deployed() {
    helm list -n "$NS" --all -o json |
        jq -e --arg name "$1" \
        'any(.[]; .name == $name and .status == "deployed")' \
        >/dev/null
}

echo "Checking OpenBao image"

if ! image_exists "$BAO_IMAGE"; then
    bash scripts/fetch-plugin.sh

    cp deploy/openbao/Dockerfile \
       .build/openbao/Dockerfile

    minikube -p "$PROFILE" image build \
      -t "$BAO_IMAGE" .build/openbao
fi

echo "Checking OpenBao release"

if ! helm_deployed openbao; then

    helm repo add openbao \
      https://openbao.github.io/openbao-helm

    helm repo update

    python3 - <<'PY'
import json
from pathlib import Path

token = Path(".local/bao-token").read_text().strip()

config = {
    "server": {
        "dev": {
            "devRootToken": token
        }
    }
}

Path(".local/openbao-runtime.json").write_text(
    json.dumps(config)
)
PY

    helm upgrade --install openbao openbao/openbao \
      --version 0.30.9 \
      --namespace "$NS" \
      -f deploy/openbao/values.yaml \
      -f .local/openbao-runtime.json \
      --wait \
      --timeout 5m
fi

kubectl wait -n "$NS" \
  --for=condition=Ready pod/openbao-0 \
  --timeout=180s

echo "Checking OAuthApp plugin"

kubectl exec -i -n "$NS" openbao-0 -- sh -ec '
read -r BAO_TOKEN
export BAO_TOKEN

if ! bao plugin info secret oauthapp >/dev/null 2>&1; then
    SHA=$(sha256sum /opt/openbao/plugins/oauthapp | cut -d" " -f1)
    bao plugin register -sha256="$SHA" secret oauthapp
fi

if ! bao secrets list -format=json | grep -q "\"oauth2/\""; then
    bao secrets enable -path=oauth2 oauthapp
fi
' < .local/bao-token

echo "Checking application credentials"

RUNTIME_CHANGED=0
APP_TOKEN=""

if kubectl get secret aggregator-runtime \
    -n "$NS" >/dev/null 2>&1
then
    APP_TOKEN=$(kubectl get secret aggregator-runtime \
      -n "$NS" \
      -o jsonpath='{.data.BAO_TOKEN}' | base64 -d)
fi

if [ -n "$APP_TOKEN" ] &&
   printf '%s\n%s\n' "$(cat .local/bao-token)" "$APP_TOKEN" |
   kubectl exec -i -n "$NS" openbao-0 -- sh -ec '
       read -r BAO_TOKEN
       read -r APP_TOKEN
       export BAO_TOKEN
       bao token lookup "$APP_TOKEN" >/dev/null 2>&1
   '
then
    echo "Existing OpenBao application token is valid"
else
    kubectl exec -i -n "$NS" openbao-0 -- sh -ec '
    read -r BAO_TOKEN
    export BAO_TOKEN

    bao policy write aggregator - >/dev/null <<EOF
path "oauth2/servers/*" { capabilities = ["create", "update"] }
path "oauth2/auth-code-url" { capabilities = ["create", "update"] }
path "oauth2/creds/*" { capabilities = ["create", "update", "read"] }
EOF

    bao token create \
      -policy=aggregator \
      -no-default-policy \
      -orphan \
      -ttl=24h \
      -field=token
    ' < .local/bao-token > .local/aggregator-token

    printf 'BAO_TOKEN=%s\nOPERATOR_API_KEY=%s\nCALLER_API_KEY=%s\n' \
      "$(cat .local/aggregator-token)" \
      "$(cat .local/operator-key)" \
      "$(cat .local/caller-key)" \
      > .local/runtime.env

    kubectl create secret generic aggregator-runtime \
      -n "$NS" \
      --from-env-file=.local/runtime.env \
      --dry-run=client -o yaml | kubectl apply -f -

    RUNTIME_CHANGED=1
fi

echo "Checking Dex deployment"

if ! kubectl get secret dex-config -n "$NS" >/dev/null 2>&1 ||
   ! kubectl get deployment dex -n "$NS" >/dev/null 2>&1
then
    .venv/bin/python scripts/configure-dex.py

    kubectl create secret generic dex-config \
      -n "$NS" \
      --from-file=config.yaml=.local/dex-config.json \
      --dry-run=client -o yaml | kubectl apply -f -

    kubectl apply -n "$NS" \
      -f deploy/dex/deployment.yaml
fi

kubectl rollout status deployment/dex \
  -n "$NS" --timeout=180s

echo "Checking aggregator image"

if ! image_exists "$APP_IMAGE"; then
    minikube -p "$PROFILE" image build \
      -t "$APP_IMAGE" .
fi

echo "Checking aggregator release"

if ! helm_deployed integration-aggregator; then
    helm upgrade --install integration-aggregator \
      charts/integration-aggregator \
      --namespace "$NS" \
      --set-string oidcIssuerUrl="$OIDC_ISSUER" \
      --wait \
      --timeout 5m
elif [ "$RUNTIME_CHANGED" -eq 1 ]; then
    kubectl rollout restart \
      deployment/integration-aggregator -n "$NS"
fi

kubectl rollout status \
  deployment/integration-aggregator \
  -n "$NS" --timeout=180s

echo "Infrastructure ready"

kubectl get pods -n "$NS"
