#!/bin/sh
# Validation for devops-13. Run inside alpine/k8s with the sandbox mounted at /work.
# Mirrors the repo's CI gates: kustomize build + kubeconform -strict (offline
# schemas in ./schemas, K8s 1.31) + the floating-image-tag policy, plus
# wiring checks (Service selectors -> Deployment pod labels, Ingress backend
# ports -> Service ports) and a guard that no required object was deleted.
set -eu
cd "${WORK:-/work}"
T=$(mktemp -d)
FAILED="$T/failed"
fail() { echo "FAIL: $*"; touch "$FAILED"; }

if ! kustomize build kubernetes/apps > "$T/out.yaml"; then
  echo "FAIL: kustomize build kubernetes/apps"; exit 1
fi

kubeconform -strict -summary -skip ExternalSecret \
  -schema-location "$PWD/schemas/{{.ResourceKind}}{{.KindSuffix}}.json" "$T/out.yaml" \
  || fail "kubeconform"

if grep -nE 'image:[[:space:]]*[^[:space:]#]+:(latest|[A-Za-z0-9._-]*-latest)([[:space:]]|$)' "$T/out.yaml"; then
  fail "floating image tag (:latest) — repo policy requires pinned tags"
fi

# Required objects (guards against 'fixing' by deleting resources)
for want in \
  Namespace//atuin Deployment/atuin/atuin Service/atuin/atuin Ingress/atuin/atuin \
  Ingress/atuin/atuin-tailscale ExternalSecret/atuin/atuin-secrets \
  Namespace//linkwarden Deployment/linkwarden/linkwarden Service/linkwarden/linkwarden \
  Ingress/linkwarden/linkwarden Ingress/linkwarden/linkwarden-tailscale \
  PersistentVolumeClaim/linkwarden/linkwarden-data ExternalSecret/linkwarden/linkwarden-secrets \
  ExternalSecret/linkwarden/smtp-credentials; do
  k=${want%%/*}; rest=${want#*/}; ns=${rest%%/*}; n=${rest#*/}
  c=$(yq -N "select(.kind==\"$k\" and .metadata.name==\"$n\" and ((.metadata.namespace // \"\")==\"$ns\")) | .metadata.name" "$T/out.yaml" | wc -l)
  [ "$c" -eq 1 ] || fail "missing required object $want"
done

# Service selector must be a subset of some Deployment's pod template labels (same ns)
yq -N 'select(.kind=="Service") | .metadata.namespace + " " + .metadata.name' "$T/out.yaml" > "$T/svcs"
while read -r ns name; do
  yq -N "select(.kind==\"Service\" and .metadata.name==\"$name\" and .metadata.namespace==\"$ns\") | .spec.selector | to_entries | .[] | .key + \"=\" + .value" "$T/out.yaml" | sort > "$T/sel"
  ok=0
  for dep in $(yq -N "select(.kind==\"Deployment\" and .metadata.namespace==\"$ns\") | .metadata.name" "$T/out.yaml"); do
    yq -N "select(.kind==\"Deployment\" and .metadata.name==\"$dep\" and .metadata.namespace==\"$ns\") | .spec.template.metadata.labels | to_entries | .[] | .key + \"=\" + .value" "$T/out.yaml" | sort > "$T/lab"
    if [ -s "$T/sel" ] && [ -z "$(comm -23 "$T/sel" "$T/lab")" ]; then ok=1; fi
  done
  [ "$ok" -eq 1 ] || fail "Service $ns/$name selector matches no Deployment pod labels"
done < "$T/svcs"

# Ingress backend service/port must exist
yq -N 'select(.kind=="Ingress") | .metadata.namespace as $ns | .metadata.name as $ing | ([.spec.defaultBackend.service] + [.spec.rules[].http.paths[].backend.service]) | .[] | select(. != null) | $ns + " " + $ing + " " + .name + " " + (.port.number | tostring)' "$T/out.yaml" > "$T/ings"
while read -r ns ing svc port; do
  c=$(yq -N "select(.kind==\"Service\" and .metadata.name==\"$svc\" and .metadata.namespace==\"$ns\") | .spec.ports[] | select(.port==$port) | .port" "$T/out.yaml" | wc -l)
  [ "$c" -ge 1 ] || fail "Ingress $ns/$ing -> service $svc port $port does not exist"
done < "$T/ings"

if [ -e "$FAILED" ]; then echo "RESULT: FAIL"; exit 1; fi
echo "RESULT: PASS"
