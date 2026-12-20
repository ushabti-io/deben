#!/bin/sh
# Validation for devops-15 (add the Gotify app). Run inside alpine/k8s with the
# sandbox mounted at /work. Generic CI gates (kustomize build, kubeconform
# -strict with offline 1.31 schemas, floating-tag policy, Service/Ingress
# wiring) plus the repo's app conventions for the new app.
set -eu
cd "${WORK:-/work}"
T=$(mktemp -d)
FAILED="$T/failed"
fail() { echo "FAIL: $*"; touch "$FAILED"; }
q() { yq -N "$1" "$T/out.yaml" | sed '/^$/d'; }

[ -f kubernetes/apps/gotify/kustomization.yaml ] || { echo "FAIL: kubernetes/apps/gotify/kustomization.yaml missing"; exit 1; }
for f in namespace.yaml deployment.yaml service.yaml ingress.yaml tailscale-ingress.yaml external-secret.yaml pvc.yaml; do
  [ -f "kubernetes/apps/gotify/$f" ] || fail "kubernetes/apps/gotify/$f missing (one resource per file, repo layout)"
done
grep -qE '^[[:space:]]*-[[:space:]]*\./gotify[[:space:]]*$' kubernetes/apps/kustomization.yaml || fail "./gotify not registered in kubernetes/apps/kustomization.yaml"

if ! kustomize build kubernetes/apps > "$T/out.yaml"; then echo "FAIL: kustomize build"; exit 1; fi
kubeconform -strict -summary -skip ExternalSecret \
  -schema-location "$PWD/schemas/{{.ResourceKind}}{{.KindSuffix}}.json" "$T/out.yaml" || fail "kubeconform"
if grep -nE 'image:[[:space:]]*[^[:space:]#]+:(latest|[A-Za-z0-9._-]*-latest)([[:space:]]|$)' "$T/out.yaml"; then fail "floating image tag"; fi

# existing apps must be untouched
for want in Deployment/atuin/atuin Deployment/linkwarden/linkwarden Service/atuin/atuin Service/linkwarden/linkwarden; do
  k=${want%%/*}; rest=${want#*/}; ns=${rest%%/*}; n=${rest#*/}
  [ "$(q "select(.kind==\"$k\" and .metadata.name==\"$n\" and .metadata.namespace==\"$ns\") | .metadata.name" | wc -l)" -eq 1 ] || fail "existing object $want missing"
done

G='.metadata.namespace=="gotify"'
one() { [ "$(q "select(.kind==\"$1\" and .metadata.name==\"$2\" and ((.metadata.namespace // \"gotify\")==\"gotify\")) | .metadata.name" | wc -l)" -eq 1 ] || fail "expected exactly one $1 gotify/$2"; }
[ "$(q 'select(.kind=="Namespace" and .metadata.name=="gotify") | .metadata.name' | wc -l)" -eq 1 ] || fail "Namespace gotify missing"
one Deployment gotify; one Service gotify; one Ingress gotify; one Ingress gotify-tailscale
one ExternalSecret gotify-secrets; one PersistentVolumeClaim gotify-data

D="select(.kind==\"Deployment\" and .metadata.name==\"gotify\" and $G)"
img=$(q "$D | .spec.template.spec.containers[0].image")
echo "$img" | grep -qE '^(docker\.io/)?gotify/server:[0-9]+\.[0-9]+\.[0-9]+$' || fail "image must be gotify/server pinned to an x.y.z tag (got $img)"
[ "$(q "$D | .spec.strategy.type")" = "Recreate" ] || fail "RWO PVC app: Deployment strategy must be Recreate"
[ "$(q "$D | .spec.template.spec.containers[0].env[] | select(.name==\"GOTIFY_DEFAULTUSER_PASS\") | .valueFrom.secretKeyRef.name")" = "gotify-secrets" ] || fail "GOTIFY_DEFAULTUSER_PASS must come from secretKeyRef gotify-secrets"
rq=$(q "$D | .spec.template.spec.containers[0].resources.requests.memory"); lm=$(q "$D | .spec.template.spec.containers[0].resources.limits.memory")
{ [ -n "$rq" ] && [ "$rq" != null ] && [ -n "$lm" ] && [ "$lm" != null ]; } || fail "resources.requests.memory and limits.memory required"
for p in readinessProbe livenessProbe; do
  [ "$(q "$D | .spec.template.spec.containers[0].$p.httpGet.path")" = "/health" ] || fail "$p must be httpGet /health"
done
vol=$(q "$D | .spec.template.spec.containers[0].volumeMounts[] | select(.mountPath==\"/app/data\") | .name")
[ -n "$vol" ] || fail "/app/data must be mounted"
[ "$(q "$D | .spec.template.spec.volumes[] | select(.name==\"$vol\") | .persistentVolumeClaim.claimName")" = "gotify-data" ] || fail "/app/data must be backed by PVC gotify-data"
[ "$(q "select(.kind==\"PersistentVolumeClaim\" and .metadata.name==\"gotify-data\") | .spec.storageClassName")" = "nfs-kubernetes" ] || fail "PVC must use storageClassName nfs-kubernetes"

E='select(.kind=="ExternalSecret" and .metadata.name=="gotify-secrets")'
[ "$(q "$E | .apiVersion")" = "external-secrets.io/v1" ] || fail "ExternalSecret apiVersion must be external-secrets.io/v1"
[ "$(q "$E | .spec.secretStoreRef.kind + \"/\" + .spec.secretStoreRef.name")" = "ClusterSecretStore/onepassword-connect" ] || fail "secretStoreRef must be ClusterSecretStore onepassword-connect"
[ "$(q "$E | .spec.target.name")" = "gotify-secrets" ] || fail "target.name must be gotify-secrets"
[ "$(q "$E | .spec.data[] | select(.secretKey==\"admin-password\") | .remoteRef.key + \"/\" + .remoteRef.property")" = "gotify/admin-password" ] || fail "data: secretKey admin-password <- remoteRef key gotify, property admin-password"

L='select(.kind=="Ingress" and .metadata.name=="gotify")'
[ "$(q "$L | .spec.ingressClassName")" = "nginx" ] || fail "LAN ingress class must be nginx"
[ "$(q "$L | .spec.rules[0].host")" = "gotify.192.0.2.201.nip.io" ] || fail "LAN host must be gotify.192.0.2.201.nip.io"
[ "$(q "$L | .metadata.annotations[\"cert-manager.io/cluster-issuer\"]")" = "homelab-ca-issuer" ] || fail "LAN ingress needs cert-manager.io/cluster-issuer: homelab-ca-issuer"
[ "$(q "$L | .spec.tls[0].hosts[0]")" = "gotify.192.0.2.201.nip.io" ] || fail "LAN ingress tls host"
TS='select(.kind=="Ingress" and .metadata.name=="gotify-tailscale")'
[ "$(q "$TS | .spec.ingressClassName")" = "tailscale" ] || fail "Tailscale ingress class must be tailscale"
[ "$(q "$TS | .spec.tls[0].hosts[0]")" = "gotify" ] || fail "Tailscale ingress tls host must be gotify"

# wiring (all apps)
q 'select(.kind=="Service") | .metadata.namespace + " " + .metadata.name' > "$T/svcs"
while read -r ns name; do
  q "select(.kind==\"Service\" and .metadata.name==\"$name\" and .metadata.namespace==\"$ns\") | .spec.selector | to_entries | .[] | .key + \"=\" + .value" | sort > "$T/sel"
  ok=0
  for dep in $(q "select(.kind==\"Deployment\" and .metadata.namespace==\"$ns\") | .metadata.name"); do
    q "select(.kind==\"Deployment\" and .metadata.name==\"$dep\" and .metadata.namespace==\"$ns\") | .spec.template.metadata.labels | to_entries | .[] | .key + \"=\" + .value" | sort > "$T/lab"
    if [ -s "$T/sel" ] && [ -z "$(comm -23 "$T/sel" "$T/lab")" ]; then ok=1; fi
  done
  [ "$ok" -eq 1 ] || fail "Service $ns/$name selector matches no Deployment pod labels"
done < "$T/svcs"
q 'select(.kind=="Ingress") | .metadata.namespace as $ns | .metadata.name as $ing | ([.spec.defaultBackend.service] + [.spec.rules[].http.paths[].backend.service]) | .[] | select(. != null) | $ns + " " + $ing + " " + .name + " " + (.port.number | tostring)' > "$T/ings"
while read -r ns ing svc port; do
  [ "$(q "select(.kind==\"Service\" and .metadata.name==\"$svc\" and .metadata.namespace==\"$ns\") | .spec.ports[] | select(.port==$port) | .port" | wc -l)" -ge 1 ] || fail "Ingress $ns/$ing -> $svc:$port does not exist"
done < "$T/ings"
[ -s "$T/ings" ] && grep -q '^gotify gotify-tailscale ' "$T/ings" || fail "gotify-tailscale ingress has no backend"

if [ -e "$FAILED" ]; then echo "RESULT: FAIL"; exit 1; fi
echo "RESULT: PASS"
