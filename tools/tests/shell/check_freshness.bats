#!/usr/bin/env bats

TEMPLATE=ansible/roles/backup_agent/templates/check-freshness.sh.j2

setup() {
  load test_helper/harness
  harness_setup
  SCRIPT="$TEST_ROOT/check-freshness.sh"
  ENV_FILES="$BATS_TEST_TMPDIR/env-files"
  : > "$ENV_FILES"
  export ENV_FILES
  # An app is told apart by the prefix it lists: `infra` fails to run, `stale`
  # has no object newer than its threshold, any other app has one. The env file
  # is read while the container "runs", as docker would read it.
  stub docker <<'BODY'
prev=
for arg in "$@"; do
  if [ "$prev" = --env-file ]; then
    {
      echo "path=$arg"
      echo "mode=$(stat -c %a "$arg")"
      grep -qx 'RCLONE_S3_SECRET_ACCESS_KEY=SECRETKEY' "$arg" && echo has-secret
    } >> "$ENV_FILES"
  fi
  prev=$arg
done
case "$*" in
  *":s3:b/h-infra/"*) echo boom >&2; exit 5 ;;
  *":s3:b/h-stale/"*) exit 0 ;;
  # `unsigned` holds an archive past the grace period with no signature beside it,
  # `late` one whose signature is young but present, `listfail` fails only the
  # listing of everything.
  *":s3:b/h-unsigned/"*) echo object.tar.gz ;;
  *":s3:b/h-late/"*--min-age*) echo object.tar.gz ;;
  *":s3:b/h-late/"*) printf 'object.tar.gz\nobject.tar.gz.sig\n' ;;
  *":s3:b/h-listfail/"*--max-age*) echo object.tar.gz ;;
  *":s3:b/h-listfail/"*) echo boom >&2; exit 7 ;;
  *--min-age*) echo object.tar.gz ;;
  *"--files-only") printf 'object.tar.gz\nobject.tar.gz.sig\n' ;;
  *) echo object.tar.gz ;;
esac
BODY
  # The push to Gatus is the one curl call, and it reads its config from stdin;
  # CURL_FAIL=1 makes it fail with curl's HTTP error status.
  CURL_STDIN="$BATS_TEST_TMPDIR/curl-stdin"
  : > "$CURL_STDIN"
  export CURL_STDIN
  stub curl <<'BODY'
cat >> "$CURL_STDIN"
[ -z "${CURL_FAIL:-}" ] || exit 22
exit 0
BODY
}

teardown() {
  harness_teardown
}

# render_check APP...: renders the template for host `h` with one
# schedule per app, 25 hours each, and makes the result executable. Host `h`'s
# Gatus endpoint is http://gatus/ep and its token GATUSTOKEN.
render_check() {
  local schedules
  schedules=$(printf '{"app":"%s","freshness_hours":25},' "$@")
  render_template "$REPO_ROOT/$TEMPLATE" "$(printf '%s' '{
    "inventory_hostname": "h",
    "backup_agent_network_name": "net",
    "seaweedfs_s3_proto": "http",
    "seaweedfs_s3_endpoint": "s3:8333",
    "seaweedfs_s3_access_key": "ACCESSKEY",
    "seaweedfs_s3_secret_key": "SECRETKEY",
    "seaweedfs_s3_bucket": "b",
    "heartbeat_push_urls": {"backup-h": "http://gatus/ep"},
    "heartbeat_job_tokens": {"backup-h": "GATUSTOKEN"},
    "backup_agent_unsigned_alert_minutes": 60,
    "backup_agent_schedules": ['"${schedules%,}"']
  }')" > "$SCRIPT"
  chmod +x "$SCRIPT"
}

@test "every app fresh: one push to Gatus" {
  render_check one two
  run "$SCRIPT"
  assert_success
  assert_output --partial "every app on this host is fresh, pushing"
  assert_equal "$(calls_to curl)" "curl -fsS --max-time 10 -K -"
}

@test "the Gatus push is a POST with the bearer token, and the token is not in an argument" {
  render_check one two
  run "$SCRIPT"
  assert_success
  assert_equal "$(cat "$CURL_STDIN")" 'url = "http://gatus/ep"
request = "POST"
header = "Authorization: Bearer GATUSTOKEN"'
  run ! grep GATUSTOKEN "$CALLS"
}

@test "a failed Gatus push fails the unit" {
  render_check one two
  CURL_FAIL=1 run -1 "$SCRIPT"
  assert_output --partial "every app on this host is fresh, pushing"
  assert_equal "$(calls_to curl | wc -l)" 1
}

@test "one stale app suppresses the push without failing" {
  render_check one stale
  run "$SCRIPT"
  assert_success
  assert_output --partial "stale: no backup newer than 25h found (not an error)"
  assert_output --partial "not pushing"
  assert_equal "$(calls_to curl)" ""
}

@test "an rclone failure suppresses the push and fails, naming the app and the error" {
  render_check one infra
  run -1 "$SCRIPT"
  assert_output --partial "infra: rclone failed (exit 5): boom"
  assert_equal "$(calls_to curl)" ""
}

@test "a failure and a stale app together still fail" {
  render_check stale infra
  run -1 "$SCRIPT"
  assert_equal "$(calls_to curl)" ""
}

@test "the credentials go in a 0600 env file that is removed afterwards, and not in an argument" {
  render_check one stale infra
  run -1 "$SCRIPT"
  # The lists of one app share its env file, read at mode 600 with the secret in
  # it each time. The failing app stops after its first list.
  assert_equal "$(grep -c '^mode=600$' "$ENV_FILES")" 7
  assert_equal "$(grep -c '^has-secret$' "$ENV_FILES")" 7
  assert_equal "$(sort -u <(sed -n 's/^path=//p' "$ENV_FILES") | wc -l)" 3
  while read -r path; do
    [ ! -e "$path" ]
  done < <(sed -n 's/^path=//p' "$ENV_FILES")
  run ! grep -e SECRETKEY -e ACCESSKEY "$CALLS"
  # The stderr capture is removed too.
  assert_equal "$(ls -A "$TMPDIR")" ""
}

@test "the list runs in the app's network without capabilities" {
  render_check one
  run "$SCRIPT"
  assert_success
  # Three lists of the one app, each in its network with no capability.
  run grep -c -e '--network net .*--cap-drop ALL --security-opt no-new-privileges:true' "$CALLS"
  assert_output 3
  run grep -cF -e ' lsf :s3:b/h-one/ --max-age 25h --exclude \*.sig --files-only' "$CALLS"
  assert_output 1
}

@test "the list leaves out a .sig object, so a signature never counts as a backup" {
  render_check one
  run "$SCRIPT"
  assert_success
  run grep -cF -e '--max-age 25h --exclude \*.sig --files-only' "$CALLS"
  assert_output 1
}

@test "a host with no Gatus job fails the render instead of skipping the push" {
  run -1 render_template "$REPO_ROOT/$TEMPLATE" "$(printf '%s' '{
    "inventory_hostname": "h",
    "backup_agent_network_name": "net",
    "seaweedfs_s3_proto": "http",
    "seaweedfs_s3_endpoint": "s3:8333",
    "seaweedfs_s3_access_key": "ACCESSKEY",
    "seaweedfs_s3_secret_key": "SECRETKEY",
    "seaweedfs_s3_bucket": "b",
    "heartbeat_push_urls": {},
    "heartbeat_job_tokens": {},
    "backup_agent_unsigned_alert_minutes": 60,
    "backup_agent_schedules": []
  }')"
  assert_output --partial "no attribute 'backup-h'"
}

@test "a variable the template needs and the test leaves out fails the render" {
  run -1 render_template "$REPO_ROOT/$TEMPLATE" '{"inventory_hostname":"h"}'
  assert_output --partial "is undefined"
}

@test "an archive past the grace period with no signature suppresses the push without failing, and is named" {
  render_check one unsigned
  run "$SCRIPT"
  assert_success
  assert_output --partial "unsigned: no signature beside an archive older than 60m"
  assert_output --partial "object.tar.gz"
  assert_output --partial "not pushing"
  assert_equal "$(calls_to curl)" ""
}

@test "the grace period is the one the role sets, passed to rclone as --min-age" {
  render_check unsigned
  run "$SCRIPT"
  run grep -cF -e '--min-age 60m --exclude \*.sig --files-only' "$CALLS"
  assert_output 1
}

@test "a signature that is young but present does not count as unsigned" {
  render_check one late
  run "$SCRIPT"
  assert_success
  refute_output --partial "no signature beside"
  assert_output --partial "every app on this host is fresh, pushing"
}

@test "a listing for signatures that fails is an infrastructure failure, not a signed archive" {
  render_check listfail
  run -1 "$SCRIPT"
  assert_output --partial "listfail: rclone failed (exit 7): boom"
  assert_equal "$(calls_to curl)" ""
}

@test "a stale app and an unsigned one together still suppress the push" {
  render_check stale unsigned
  run "$SCRIPT"
  assert_success
  assert_output --partial "stale: no backup newer than 25h found"
  assert_output --partial "unsigned: no signature beside"
  assert_equal "$(calls_to curl)" ""
}
