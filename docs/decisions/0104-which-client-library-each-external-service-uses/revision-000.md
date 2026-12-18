---
id: ADR-0104
revision: 0
type: adr
title: Which client library each external service uses
short: Python client libraries
solution: "Official SDKs for OCI SCIM and B2, hvac and paramiko for OpenBao, and rclone for S3-compatible storage; raw requests for R2 and OCI classic IAM"
summary: Which client library the repo's Python uses for each cloud provider, OpenBao and S3-compatible storage, so each client's behaviour is known and the offsite-copy guarantees hold.
topic: cloud-credentials
status: superseded
superseded_by: 1
former_ids: [ADR-0029, ADR-0030, ADR-0046]
---

# 0104. Which client library each external service uses

## Problem

The repo's Python calls cloud-provider control planes (B2, R2, OCI), OpenBao
and S3-compatible object storage. Each call had been hand-rolled over `requests`
or shelled out to `ssh`, with no retry, inconsistent exception handling and the
same defect (an SSH call with no timeout) fixed in one copy and left in another.
Each service needs one client whose behaviour is known, chosen without
weakening the guarantees the backup design rests on.

## Decision

**Cloud-provider control planes** adopt an SDK only where it is a clear
improvement, and leave the rest on `requests`:

1. OCI SCIM goes through `oci.identity_domains.IdentityDomainsClient`.
2. B2 goes through `b2sdk`.

R2's account-token calls and OCI's classic-IAM bootstrap
(`rotation_keys/oci_iam.py`) stay on `requests`: the R2 surface is small and
stable, so an SDK would save boilerplate and no drift risk. The single Telegram
`sendMessage` call in `check_freshness.py` (renamed: `check_credential_expiry.py`) stays as it is. The one SCIM call the
SDK does not cover, regenerating an application client secret, stays on raw
`requests`.

**OpenBao.** Every internal Python client that talks to OpenBao directly uses
`hvac` for the Vault client and, where an SSH hop is needed to fetch step-ca's
root certificate, `paramiko` in place of a `subprocess` call to `ssh`. `paramiko`
loads the system host keys and uses `AutoAddPolicy`, which reproduces
trust-on-first-use and fails closed on a changed key. Every SSH call has a
bounded timeout. `hvac`'s `raise_on_deleted_version` is pinned to `True` in every
read call. How the clients share code is a matter of where tooling lives, not of
which library they use.

**S3-compatible storage.** `rclone` remains the client at every call site, Python
and bash. `verify.py` and `restore_all.py` stay on it, and `boto3` is not added to
`pyproject.toml`. Two reasons decide it. Verification must follow production's
client, since a key could pass a boto3 check and still fail under rclone. And
rclone needs one configuration for all three providers, recorded once in
[`rotation.md`](../../topics/security/cloud-credentials/rotation.md), where boto3
would add a per-provider checksum setting and, for B2, a hook that removes a header
botocore adds by default.

## Non-goals

- Whether the three bash scripts become Python wrappers around the same `rclone`
  binary. That keeps `rclone copy`'s semantics but changes the deployment shape (a
  container with no Python interpreter today), so it needs its own record.
- Where the shared OpenBao client code lives.

## Reconsideration triggers

- `cloud_sync` or `restore_all.py` stops using rclone, so verification should follow
  the new client.
- A provider's S3-compatible API starts requiring a request shape rclone cannot
  produce.
- A rotation run hits a breaking change on the R2 account-token endpoint.
