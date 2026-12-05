#!/bin/sh
# Entrypoint for the `step-ca` service in docker/step-ca/compose.yaml.
#
# The upstream image's own DOCKER_STEPCA_INIT_* auto-init encrypts both
# the CA keys and the initial JWK provisioner key with a single shared
# password, and has no flag for a non-default provisioner claim duration
# - see docs/topics/services/step-ca.md. This runs the same `step ca init` operation by
# hand instead, to get both. It's still gated on the same idempotency
# check the stock entrypoint uses (config/ca.json not yet existing), so
# the CA's identity in the `data` volume is created once, not regenerated.
# The claim duration is applied on every start instead: a value changed in
# the environment reaches a CA whose config already exists, and a start
# with an unchanged value rewrites the same one.
set -eu

CONFIG="${STEPPATH}/config/ca.json"
CA_PASSWORD_FILE=/tmp/step-ca-password
PROVISIONER_PASSWORD_FILE=/tmp/step-ca-provisioner-password

umask 077
printf '%s' "${STEP_CA_PASSWORD}" > "${CA_PASSWORD_FILE}"
printf '%s' "${STEP_CA_PROVISIONER_PASSWORD}" > "${PROVISIONER_PASSWORD_FILE}"

if [ ! -f "${CONFIG}" ]; then
    step ca init \
        --name "${STEP_CA_NAME}" \
        --dns "${STEP_CA_DNS_NAMES}" \
        --address ":9000" \
        --provisioner "${STEP_CA_PROVISIONER_NAME}" \
        --password-file "${CA_PASSWORD_FILE}" \
        --provisioner-password-file "${PROVISIONER_PASSWORD_FILE}" \
        --deployment-type standalone
fi

step ca provisioner update "${STEP_CA_PROVISIONER_NAME}" \
    --ca-config "${CONFIG}" \
    --x509-default-dur "${STEP_CA_DEFAULT_CERT_DURATION}"

exec step-ca "${CONFIG}" --password-file "${CA_PASSWORD_FILE}"
