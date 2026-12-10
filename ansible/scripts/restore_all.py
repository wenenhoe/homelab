#!/usr/bin/env python3
"""Restore all in-scope apps from their latest backup, no arguments needed.

Discovers each app's newest backup object (SeaweedFS first, falling
back to that app's own cloud target(s) if SeaweedFS is unreachable or
holds nothing for that app),
downloads it, decrypts it with the controller's GPG key, prints one
batch confirmation summary, then runs the existing per-app
`playbooks/restore.yaml` for each app in order — step-ca first (see
docs/topics/disaster-recovery/restore.md's batch-restore section for why), the rest after. A
step-ca failure — discovery or restore — aborts the whole batch; a
failure in any other app is independent and doesn't block the rest.

This never touches GPG/SeaweedFS/cloud credentials directly in Python —
it shells out to `rclone` (against a controller-local rclone.conf
rendered by the `restore_discovery` role) and to `gpg`, and delegates
the actual stop/extract/redeploy to the already-tested `restore` role
via `ansible-playbook`, the same as a manual per-app restore would. See
docs/topics/disaster-recovery/restore.md's batch-restore section for the full design, and
docs/topics/disaster-recovery/fire-drill.md for how to validate this against real infrastructure
(a real fire drill is a manual step, not run by CI or by this script
itself).

Requires, on the controller (see docs/topics/disaster-recovery/backup-threat-model.md for why this
only ever runs on a dedicated/hardened admin machine):
  - `rclone` and `gpg` on PATH.
  - The backup GPG private key imported, with gpg-agent able to decrypt
    non-interactively (already unlocked, or a passphrase-less key) —
    this script never prompts for a GPG passphrase itself.
  - Every secret in secret_catalog.yaml already populated (see
    docs/topics/security/cloud-credentials/creation.md) — this script doesn't create or
    rotate any credential.

Usage:
    python3 ansible/scripts/restore_all.py       # interactive: prints a
                                                   # summary, asks for a
                                                   # single 'yes'
    python3 ansible/scripts/restore_all.py --yes  # unattended: skips the
                                                   # confirmation prompt
    python3 ansible/scripts/restore_all.py --host security --skip step-ca
                                                   # one rebuilt host only,
                                                   # without an app already
                                                   # restored by hand

With no --host every host's apps are in scope, which is the lost-everything
case. After a rebuild of one host, name it: the apps of the others are live and
a restore overwrites them. --host and --skip may each be repeated, and a name
the manifest does not hold is an error before anything is discovered.

    python3 ansible/scripts/restore_all.py --check [--host HOST] [--max-age-hours N]
                                                   # read-only: the newest backup
                                                   # of each app on every source
                                                   # and its age; downloads and
                                                   # restores nothing

--check is the pre-flight before destroying a host: it exits non-zero when an
app has no source whose newest backup is within the window (30 hours by
default, one nightly run and some slack). It also flags a source whose
modification time is more than an hour from the instant the archive's name
stamps, which says the archive was copied without its original time; that is a
warning and does not change the exit status.

    python3 ansible/scripts/restore_all.py --only kms
                                                   # one app, the single-app
                                                   # restore: same download,
                                                   # verification and decrypt

--only names the apps to restore and is the single-app restore: it downloads,
verifies and decrypts the archive the same way a batch does, then runs
`playbooks/restore.yaml` for it.

Every archive's signature is verified before it is decrypted or applied
(docs/topics/disaster-recovery/backup.md, "Archive signing"). An archive is a
candidate only when its `<name>.sig` is listed beside it; a newer archive with
no `.sig` is skipped and named. The signature is checked with
`ssh-keygen -Y verify` against the line for the archive's host in
`ansible/roles/restore_discovery/files/allowed_signers` in this checkout, never
a file fetched with the archives, at the time the archive's name stamps, so a
replaced host's retired key (a line with `valid-before`) still verifies what it
signed before the replacement. The newest candidate failing the check stops
that app's restore: no older archive is chosen in its place. An archive written
before signing was introduced carries no signature and is let through only when
named, with --allow-unsigned OBJECT, which is printed and written to the audit
log.

Exit status: 0 if every in-scope app restored successfully, 1 otherwise
(including an aborted batch).
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
ANSIBLE_DIR = PROJECT_ROOT / "ansible"
RESTORE_DIR = ANSIBLE_DIR / "files/restore"
MANIFEST_PATH = RESTORE_DIR / "manifest.json"
RCLONE_CONF_PATH = RESTORE_DIR / "rclone.conf"
SCRATCH_DIR = RESTORE_DIR / "scratch"
AUDIT_LOG_PATH = RESTORE_DIR / "audit-log.jsonl"
# Read from the checkout the restore runs from and never from RESTORE_DIR or an
# archive store, so an object someone can write to a bucket cannot vouch for itself.
ALLOWED_SIGNERS_PATH = ANSIBLE_DIR / "roles/restore_discovery/files/allowed_signers"
# What the signing unit passes to `ssh-keygen -Y sign -n`.
SIGNATURE_NAMESPACE = "homelab-backup"
# Passed with -i rather than left to ansible.cfg, so an ANSIBLE_INVENTORY in the
# environment cannot point a restore at another inventory. Both files, because
# a rebuilt host's address and login user come from the second.
INVENTORY_ARGS = ["-i", "inventory/inventory.yaml", "-i", "inventory/tofu-hosts.yaml"]

# BACKUP_FILENAME (backup_agent/templates/schedule.env.j2) is always
# "<host>-<app>-%Y-%m-%dT%H-%M-%S.<ext>", then docker-volume-backup
# appends ".gpg" on top when GPG_PUBLIC_KEY_RING_FILE is set (confirmed
# against offen/docker-volume-backup's own "Encrypting backups" docs —
# "the backup archive will be ... saved as a .gpg file instead"). <ext>
# varies by app (tar.gz/tar/tar.zst per BACKUP_COMPRESSION), so this
# only anchors on the timestamp, not the full filename. The agent formats the
# timestamp in its container's TZ, the host's server_timezone
# (backup_agent/templates/env.j2), so it is wall-clock time in that zone and
# the manifest carries the zone per host.
_TIMESTAMP_RE = r"(\d{4}-\d{2}-\d{2}T\d{2}-\d{2}-\d{2})"
_TIMESTAMP_FORMAT = "%Y-%m-%dT%H-%M-%S"
# A signature object sits beside its archive under the same name plus this
# suffix and is never an archive itself.
_SIGNATURE_SUFFIX = ".sig"


class RestoreAllError(RuntimeError):
    """A per-app problem that should be reported and skipped, not raised past main()."""


@dataclass
class AppManifestEntry:
    app: str
    host: str
    seaweedfs_path: str
    volumes: list[str]
    cloud_targets: list[dict[str, str]]
    timezone: str


@dataclass
class DiscoveryResult:
    entry: AppManifestEntry
    source: str
    object_name: str
    backup_timestamp: datetime
    decrypted_path: Path
    # "verified", or "unsigned (named with --allow-unsigned)" for an archive the operator let through.
    signature: str = "verified"
    # Archives newer than object_name that were passed over because no .sig was listed beside them.
    skipped_unsigned: list[str] = field(default_factory=list)


def select_entries(entries: list[AppManifestEntry], hosts: list[str], skip: list[str], only: list[str] | None = None) -> list[AppManifestEntry]:
    """The manifest entries a run covers: those on `hosts` (every host when none is named), without the apps in `skip`.

    `only` narrows the run to the apps it names, which is the single-app restore.
    A name the manifest does not hold is an error, not an empty selection: a typo would otherwise restore
    nothing, or, for --skip, everything the run meant to leave out.
    """
    only = only or []
    known_hosts = sorted({entry.host for entry in entries})
    known_apps = sorted({entry.app for entry in entries})
    unknown_hosts = sorted(set(hosts) - set(known_hosts))
    unknown_apps = sorted((set(skip) | set(only)) - set(known_apps))
    if unknown_hosts:
        raise SystemExit(f"unknown host(s) {', '.join(unknown_hosts)}; the manifest has: {', '.join(known_hosts)}")
    if unknown_apps:
        raise SystemExit(f"unknown app(s) {', '.join(unknown_apps)}; the manifest has: {', '.join(known_apps)}")
    selected = [entry for entry in entries if (not hosts or entry.host in hosts) and entry.app not in skip and (not only or entry.app in only)]
    if not selected:
        raise SystemExit("nothing is left to restore after --host, --only and --skip")
    return selected


@dataclass
class SourceStatus:
    app: str
    host: str
    source: str
    newest: str
    age_hours: float | None
    state: str  # ok, stale, empty or unreachable
    mtime_skew_hours: float | None = None  # the object's modification time minus the instant its name stamps


# Longer than the upload of a nightly archive takes, shorter than any copy that is not the backup itself.
MODTIME_TOLERANCE_HOURS = 1.0


def modtime_skew_hours(objects: list[dict], name: str, stamp: datetime) -> float | None:
    """How far `name`'s modification time in the listing is from the instant its own name stamps, in hours.

    Age-based rules read the modification time, not the name: the relay's --max-age and a bucket's
    lifecycle. An object copied without its original time carries the copy time instead, which looks
    young to both. None means the listing gave no usable time.
    """
    for obj in objects:
        if obj.get("Name") == name:
            try:
                modified = datetime.fromisoformat(obj["ModTime"])
            except KeyError, ValueError, TypeError:
                return None
            if modified.tzinfo is None:
                return None
            return (modified - stamp).total_seconds() / 3600
    return None


def check_sources(entries: list[AppManifestEntry], seaweedfs_bucket: str, max_age_hours: float, now: datetime) -> list[SourceStatus]:
    """For each app and each source that could restore it, the newest backup there and its age. Lists only."""
    rows: list[SourceStatus] = []
    for entry in entries:
        remotes = [("seaweedfs", seaweedfs_bucket), *((target["name"], target["bucket"]) for target in entry.cloud_targets)]
        for remote, bucket in remotes:
            listing = rclone_lsjson(remote, bucket, entry.seaweedfs_path)
            if listing is None:
                rows.append(SourceStatus(entry.app, entry.host, remote, "-", None, "unreachable"))
                continue
            latest = pick_latest(listing, entry.host, entry.app, entry.timezone)
            if latest is None:
                rows.append(SourceStatus(entry.app, entry.host, remote, "-", None, "empty"))
                continue
            name, stamp = latest
            age = (now - stamp).total_seconds() / 3600
            skew = modtime_skew_hours(listing, name, stamp)
            rows.append(SourceStatus(entry.app, entry.host, remote, name, age, "ok" if age <= max_age_hours else "stale", skew))
    return rows


def _skewed(row: SourceStatus) -> bool:
    return row.mtime_skew_hours is not None and abs(row.mtime_skew_hours) > MODTIME_TOLERANCE_HOURS


def _skew_cell(row: SourceStatus) -> str:
    if row.mtime_skew_hours is None:
        return "-"
    return f"{row.mtime_skew_hours:+.1f}h" if _skewed(row) else "ok"


def run_check(entries: list[AppManifestEntry], seaweedfs_bucket: str, max_age_hours: float) -> int:
    rows = check_sources(entries, seaweedfs_bucket, max_age_hours, datetime.now(UTC))
    table = [("APP", "HOST", "SOURCE", "STATE", "AGE (h)", "MTIME", "NEWEST")]
    table += [(r.app, r.host, r.source, r.state, "-" if r.age_hours is None else f"{r.age_hours:.1f}", _skew_cell(r), r.newest) for r in rows]
    widths = [max(len(row[i]) for row in table) for i in range(7)]
    for row in table:
        print("  ".join(cell.ljust(width) for cell, width in zip(row, widths, strict=True)))
    skewed = [r for r in rows if _skewed(r)]
    if skewed:
        print(
            f"\nThe modification time differs from the archive's own timestamp by more than {MODTIME_TOLERANCE_HOURS:g} hours on: "
            + ", ".join(f"{r.app}@{r.source}" for r in skewed)
            + ".\nThe relay's --max-age and a bucket's lifecycle go by the modification time, so these were copied without it."
        )
    uncovered = sorted({e.app for e in entries} - {r.app for r in rows if r.state == "ok"})
    if uncovered:
        print(f"\nNo source holds a backup within {max_age_hours:g} hours of: {', '.join(uncovered)}")
        return 1
    print(f"\nEvery app has a backup within {max_age_hours:g} hours on at least one source.")
    return 0


def load_manifest() -> tuple[str, list[AppManifestEntry]]:
    if not MANIFEST_PATH.exists():
        raise SystemExit(
            f"{MANIFEST_PATH} not found — run this script again after "
            "playbooks/restore-discovery-setup.yaml has rendered it (this "
            "script normally runs that step itself; see docs/topics/disaster-recovery/restore.md)."
        )
    data = json.loads(MANIFEST_PATH.read_text())
    entries = [AppManifestEntry(**app) for app in data["apps"]]
    return data["seaweedfs_bucket"], entries


def run_discovery_setup() -> None:
    print("Rendering the batch-restore manifest and rclone.conf...")
    result = subprocess.run(
        [
            "ansible-playbook",
            "playbooks/bootstrap-secrets.yaml",
            "playbooks/restore-discovery-setup.yaml",
            *INVENTORY_ARGS,
            "--limit",
            "localhost",
        ],
        cwd=ANSIBLE_DIR,
        check=False,
    )
    if result.returncode != 0:
        raise SystemExit("restore-discovery-setup.yaml failed — see the output above.")


def _run_rclone(args: list[str], timeout: int) -> subprocess.CompletedProcess | None:
    """Run an rclone subcommand. None means it didn't complete cleanly (unreachable or hung).

    --contimeout/--timeout/--low-level-retries=1 make rclone fail fast on
    a genuinely dead endpoint — confirmed live that a closed port doesn't
    always refuse instantly (depends on the network path: a dropped SYN
    hangs until something's own connect timeout fires, rather than an
    immediate RST), so without these an unreachable SeaweedFS could stall
    the whole batch restore for rclone's own default retry/backoff
    duration before ever reaching the cloud fallback. `timeout=` below is
    a hard Python-level backstop on top of that, in case even those flags
    don't bound it — never raises past this function; a stall of any kind
    is folded into "treat this remote as unreachable," the same as a
    non-zero exit.
    """
    cmd = ["rclone", "--config", str(RCLONE_CONF_PATH), "--contimeout", "5s", "--timeout", "20s", "--low-level-retries", "1", *args]
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, check=False)
    except subprocess.TimeoutExpired:
        return None


def rclone_lsjson(remote: str, bucket: str, prefix: str) -> list[dict] | None:
    """List objects under remote:bucket/prefix. None means the listing failed.

    rclone exits 0 with `[]` for a prefix that holds no objects in an
    existing bucket, and exits non-zero only for a missing bucket or an
    unreachable endpoint. A caller therefore has to treat None and `[]`
    alike when deciding whether a remote has anything to restore from.
    """
    result = _run_rclone(["lsjson", f"{remote}:{bucket}/{prefix}"], timeout=45)
    if result is None or result.returncode != 0:
        return None
    try:
        return json.loads(result.stdout)
    except json.JSONDecodeError:
        return None


def pick_latest(objects: list[dict], host: str, app: str, timezone: str) -> tuple[str, datetime] | None:
    """The newest archive named for the app, never a `.sig`. A key such as `<name>.gpg/part` is listed as a directory entry, which is skipped."""
    pattern = re.compile(r"^" + re.escape(f"{host}-{app}-") + _TIMESTAMP_RE + r"\.")
    zone = ZoneInfo(timezone)
    best: tuple[str, datetime] | None = None
    for obj in objects:
        if obj.get("IsDir"):
            continue
        name = obj.get("Name", "")
        match = pattern.match(name)
        if not match or name.endswith(_SIGNATURE_SUFFIX):
            continue
        timestamp = datetime.strptime(match.group(1), _TIMESTAMP_FORMAT).replace(tzinfo=zone)
        if best is None or timestamp > best[1]:
            best = (name, timestamp)
    return best


def pick_signed(
    objects: list[dict], host: str, app: str, timezone: str, allow_unsigned: frozenset[str] = frozenset()
) -> tuple[tuple[str, datetime] | None, list[str]]:
    """The newest archive that has a `.sig` listed beside it, and the newer archives that have none.

    An archive named in `allow_unsigned` is a candidate without one. The skipped names are newest first.
    """
    listed = {obj.get("Name", "") for obj in objects if not obj.get("IsDir")}
    pattern = re.compile(r"^" + re.escape(f"{host}-{app}-") + _TIMESTAMP_RE + r"\.")
    zone = ZoneInfo(timezone)
    archives: list[tuple[datetime, str]] = []
    for name in listed:
        match = pattern.match(name)
        if match and not name.endswith(_SIGNATURE_SUFFIX):
            archives.append((datetime.strptime(match.group(1), _TIMESTAMP_FORMAT).replace(tzinfo=zone), name))
    skipped: list[str] = []
    for timestamp, name in sorted(archives, reverse=True):
        if name + _SIGNATURE_SUFFIX in listed or name in allow_unsigned:
            return (name, timestamp), skipped
        skipped.append(name)
    return None, skipped


def verify_signature(archive_path: Path, signature_path: Path, host: str, signed_at: datetime) -> None:
    """Raises RestoreAllError unless the signature on the archive's bytes is by `host`'s pinned key.

    The principal is the host the manifest gives the app, so an archive another host signed and
    filed under this host's prefix fails here. The key is judged at `signed_at`, the instant the
    archive's name stamps, so the line of a replaced host's retired key, which carries
    `valid-before` set to the replacement time, still verifies what it signed before that time and
    nothing stamped after it.
    """
    if not ALLOWED_SIGNERS_PATH.is_file():
        raise RestoreAllError(f"{ALLOWED_SIGNERS_PATH} not found, so no signature can be verified")
    verify_time = signed_at.astimezone(UTC).strftime("%Y%m%d%H%M%SZ")
    command = [
        "ssh-keygen",
        "-Y",
        "verify",
        "-f",
        str(ALLOWED_SIGNERS_PATH),
        "-I",
        host,
        "-n",
        SIGNATURE_NAMESPACE,
        "-O",
        f"verify-time={verify_time}",
        "-s",
        str(signature_path),
    ]
    try:
        with archive_path.open("rb") as archive:
            result = subprocess.run(command, stdin=archive, capture_output=True, text=True, timeout=300, check=False)
    except FileNotFoundError:
        raise RestoreAllError("ssh-keygen is not on PATH, so no signature can be verified") from None
    except subprocess.TimeoutExpired:
        raise RestoreAllError(f"ssh-keygen -Y verify of {archive_path.name} timed out") from None
    if result.returncode != 0:
        reason = "; ".join((result.stderr.strip() or result.stdout.strip() or f"exit {result.returncode}").splitlines())
        raise RestoreAllError(
            f"{archive_path.name}: the signature does not verify against the key pinned for {host} ({reason}); "
            "nothing was decrypted and no older archive was chosen in its place"
        )


def discover_and_decrypt(entry: AppManifestEntry, seaweedfs_bucket: str, allow_unsigned: frozenset[str] = frozenset()) -> DiscoveryResult:
    prefix = entry.seaweedfs_path
    remotes = [("seaweedfs", seaweedfs_bucket), *((target["name"], target["bucket"]) for target in entry.cloud_targets)]
    source = bucket = None
    objects: list[dict] = []
    chosen: tuple[str, datetime] | None = None
    skipped: list[str] = []
    outcomes: list[str] = []
    for remote, remote_bucket in remotes:
        listing = rclone_lsjson(remote, remote_bucket, prefix)
        if not listing:
            outcomes.append(f"{remote} ({'unreachable' if listing is None else 'empty'})")
            continue
        if pick_latest(listing, entry.host, entry.app, entry.timezone) is None:
            raise RestoreAllError(
                f"none of the {len(listing)} object(s) under {prefix}/ on {remote} match the expected '{entry.host}-{entry.app}-<timestamp>.*' filename pattern"
            )
        chosen, skipped = pick_signed(listing, entry.host, entry.app, entry.timezone, allow_unsigned)
        if chosen is not None:
            source, bucket, objects = remote, remote_bucket, listing
            break
        outcomes.append(f"{remote} (no signed archive; unsigned: {', '.join(skipped)})")
    if source is None or bucket is None or chosen is None:
        what = "no signed archive" if any("no signed archive" in outcome for outcome in outcomes) else "no objects"
        raise RestoreAllError(f"{what} found under {prefix}/ on any of: {', '.join(outcomes)}")
    name, backup_timestamp = chosen
    for unsigned in skipped:
        print(f"  {entry.app}: skipping {unsigned}, it has no .sig beside it")

    if not name.endswith(".gpg"):
        raise RestoreAllError(
            f"{name} has no .gpg suffix — every backup_agent archive is GPG-encrypted "
            "(GPG_PUBLIC_KEY_RING_FILE); refusing to hand an unexpected file to gpg --decrypt"
        )

    SCRATCH_DIR.mkdir(parents=True, mode=0o700, exist_ok=True)
    encrypted_path = SCRATCH_DIR / name
    signature_path = SCRATCH_DIR / (name + _SIGNATURE_SUFFIX)
    decrypted_path = SCRATCH_DIR / name[: -len(".gpg")]
    # Neither the ciphertext nor a half-written plaintext may outlive a
    # failed or interrupted download or decrypt.
    try:
        # A real download, not a listing — a generous overall backstop
        # since archives can be large (e.g. minecraft's); --contimeout/
        # --low-level-retries above (via _run_rclone) still fail fast if the
        # connection itself never comes up. NEEDS LIVE VERIFICATION for
        # slow/high-latency links — see docs/topics/disaster-recovery/restore.md's batch-restore
        # section.
        copy_result = _run_rclone(["copyto", f"{source}:{bucket}/{prefix}/{name}", str(encrypted_path)], timeout=1800)
        if copy_result is None:
            raise RestoreAllError(f"rclone copyto from {source} timed out or was interrupted")
        if copy_result.returncode != 0:
            raise RestoreAllError(f"rclone copyto from {source} failed: {copy_result.stderr.strip()}")

        # The signature is on the encrypted bytes, so it is checked before gpg reads them.
        signature = "verified"
        if name + _SIGNATURE_SUFFIX not in {obj.get("Name") for obj in objects}:
            signature = "unsigned (named with --allow-unsigned)"
            print(f"  {entry.app}: {name} has no signature and is let through because --allow-unsigned names it")
        else:
            sig_result = _run_rclone(["copyto", f"{source}:{bucket}/{prefix}/{name}{_SIGNATURE_SUFFIX}", str(signature_path)], timeout=300)
            if sig_result is None:
                raise RestoreAllError(f"rclone copyto of the signature of {name} from {source} timed out or was interrupted")
            if sig_result.returncode != 0:
                raise RestoreAllError(f"rclone copyto of the signature of {name} from {source} failed: {sig_result.stderr.strip()}")
            verify_signature(encrypted_path, signature_path, entry.host, backup_timestamp)

        # --batch --yes, no --passphrase/--pinentry-mode: relies entirely on
        # gpg-agent already holding the unlocked private key (see this
        # script's module docstring) — never prompts. Generous timeout for
        # the same reason as the copy above (large archives); a hang here
        # would mean gpg-agent itself is stuck, not a network condition.
        try:
            gpg_result = subprocess.run(
                ["gpg", "--batch", "--yes", "-o", str(decrypted_path), "-d", str(encrypted_path)],
                capture_output=True,
                text=True,
                timeout=600,
                check=False,
            )
        except subprocess.TimeoutExpired:
            raise RestoreAllError(
                "gpg --decrypt hung for 10 minutes — is gpg-agent waiting on a passphrase prompt "
                "with no tty to answer it on? See this script's module docstring."
            ) from None
        if gpg_result.returncode != 0:
            raise RestoreAllError(f"gpg --decrypt failed: {gpg_result.stderr.strip()} — is the private key loaded and gpg-agent unlocked non-interactively?")
    except BaseException:
        decrypted_path.unlink(missing_ok=True)
        raise
    finally:
        encrypted_path.unlink(missing_ok=True)
        signature_path.unlink(missing_ok=True)

    return DiscoveryResult(
        entry=entry,
        source=source,
        object_name=name,
        backup_timestamp=backup_timestamp,
        decrypted_path=decrypted_path,
        signature=signature,
        skipped_unsigned=skipped,
    )


def print_summary(results: dict[str, DiscoveryResult], errors: dict[str, str]) -> None:
    print("\n--- Batch restore summary ---")
    rows = [("APP", "HOST", "SOURCE", "OBJECT", "TIMESTAMP", "SIGNATURE")]
    for entry_app, result in results.items():
        rows.append(
            (
                entry_app,
                result.entry.host,
                result.source,
                result.object_name,
                result.backup_timestamp.isoformat(),
                result.signature,
            )
        )
    widths = [max(len(row[i]) for row in rows) for i in range(6)]
    for row in rows:
        print("  ".join(cell.ljust(width) for cell, width in zip(row, widths, strict=True)))
    skipped = [(app, name) for app, result in results.items() for name in result.skipped_unsigned]
    if skipped:
        print("\nSKIPPED, newer than the archive chosen and with no .sig beside them:")
        for app, name in skipped:
            print(f"  {app}: {name}")
    if errors:
        print("\nFAILED DISCOVERY (will not be restored):")
        for app, message in errors.items():
            print(f"  {app}: {message}")


def append_audit_log(entries: list[dict]) -> None:
    RESTORE_DIR.mkdir(parents=True, mode=0o700, exist_ok=True)
    with AUDIT_LOG_PATH.open("a") as f:
        for entry in entries:
            f.write(json.dumps(entry) + "\n")


def audit_entry(result: DiscoveryResult, ok: bool) -> dict:
    return {
        "restored_at": datetime.now(UTC).isoformat(),
        "app": result.entry.app,
        "host": result.entry.host,
        "source": result.source,
        "object": result.object_name,
        "backup_timestamp": result.backup_timestamp.isoformat(),
        "signature": result.signature,
        "skipped_unsigned": result.skipped_unsigned,
        "status": "success" if ok else "failed",
    }


def run_app_restore(result: DiscoveryResult) -> bool:
    # A single JSON-object -e argument, not separate -e key=value pairs —
    # confirmed live: -e restore_volumes='["x"]' (key=value form) leaves
    # restore_volumes as the literal 17-character STRING '["x"]', not a
    # list — the restore role's own `| join(', ')` on it then iterates
    # per character (visible directly in the pause prompt: "[, ", x, ",
    # ]"), and its `loop: "{{ restore_volumes }}"` would do the same
    # against real volume names. `restore_confirm` happens to survive
    # the same string-typing because the role applies `| bool` to it;
    # `restore_volumes` has no such filter and needs to actually be a
    # list. A single JSON-object -e argument (confirmed live, see above)
    # gets every value's real type instead.
    extra_vars = {
        "restore_app": result.entry.app,
        "restore_archive_local_path": str(result.decrypted_path),
        "restore_volumes": result.entry.volumes,
        "restore_confirm": True,
    }
    cmd = [
        "ansible-playbook",
        "playbooks/bootstrap-secrets.yaml",
        "playbooks/restore.yaml",
        *INVENTORY_ARGS,
        "--limit",
        f"{result.entry.host},localhost",
        "-e",
        json.dumps(extra_vars),
    ]
    print(f"\n=== Restoring {result.entry.app} on {result.entry.host} ===")
    return subprocess.run(cmd, cwd=ANSIBLE_DIR, check=False).returncode == 0


def run_minecraft_world_restore() -> bool:
    cmd = [
        "ansible-playbook",
        "playbooks/bootstrap-secrets.yaml",
        "playbooks/restore-minecraft-world.yaml",
        *INVENTORY_ARGS,
        "--limit",
        "play,localhost",
        "-e",
        json.dumps({"restore_world_confirm": True}),
    ]
    print("\n=== Unpacking the restored backup into minecraft's live world ===")
    return subprocess.run(cmd, cwd=ANSIBLE_DIR, check=False).returncode == 0


def discard_plaintext(results: dict[str, DiscoveryResult]) -> None:
    for result in results.values():
        result.decrypted_path.unlink(missing_ok=True)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument(
        "--yes",
        action="store_true",
        help="skip the confirmation prompt (for unattended/fire-drill automation)",
    )
    parser.add_argument(
        "--host",
        action="append",
        default=[],
        metavar="HOST",
        help="restore only the apps on this host; repeat for several. Without it every host's apps are in scope",
    )
    parser.add_argument(
        "--skip",
        action="append",
        default=[],
        metavar="APP",
        help="leave this app out, such as one already restored by hand; repeat for several",
    )
    parser.add_argument("--check", action="store_true", help="list the newest backup of each app on every source and its age, and restore nothing")
    parser.add_argument("--max-age-hours", type=float, default=30, metavar="N", help="with --check, how old the newest backup may be (default 30)")
    parser.add_argument(
        "--only",
        action="append",
        default=[],
        metavar="APP",
        help="restore only this app, the single-app restore; repeat for several",
    )
    parser.add_argument(
        "--allow-unsigned",
        action="append",
        default=[],
        metavar="OBJECT",
        help="let this exact archive through with no signature, for one written before signing; repeat for several. It is printed and logged",
    )
    args = parser.parse_args()

    run_discovery_setup()
    seaweedfs_bucket, manifest_entries = load_manifest()
    manifest_entries = select_entries(manifest_entries, args.host, args.skip, args.only)
    if args.check:
        return run_check(manifest_entries, seaweedfs_bucket, args.max_age_hours)

    # Every decrypted archive is removed on the way out, whatever the exit
    # path: an abort, a declined prompt, an exception or Ctrl-C would
    # otherwise leave the rest of the batch's plaintext in the scratch
    # directory.
    results: dict[str, DiscoveryResult] = {}
    try:
        return run_batch(args, seaweedfs_bucket, manifest_entries, results)
    finally:
        discard_plaintext(results)


def run_batch(args: argparse.Namespace, seaweedfs_bucket: str, manifest_entries: list[AppManifestEntry], results: dict[str, DiscoveryResult]) -> int:
    errors: dict[str, str] = {}
    for entry in manifest_entries:
        print(f"Discovering {entry.app} ({entry.host})...")
        try:
            results[entry.app] = discover_and_decrypt(entry, seaweedfs_bucket, frozenset(args.allow_unsigned))
        except RestoreAllError as exc:
            errors[entry.app] = str(exc)

    print_summary(results, errors)
    unused = sorted(set(args.allow_unsigned) - {result.object_name for result in results.values()})
    if unused:
        print(f"\n--allow-unsigned names an object that was not chosen for any app: {', '.join(unused)}. Nothing has been restored.")
        return 1
    print(f"Hosts in scope: {', '.join(sorted({entry.host for entry in manifest_entries}))}")

    # step-ca gates the rest only when this run covers it.
    step_ca_selected = any(entry.app == "step-ca" for entry in manifest_entries)
    if step_ca_selected and "step-ca" not in results:
        print(
            "\nstep-ca could not be discovered/decrypted — aborting the whole batch "
            "(lldap and tinyauth read its root cert on deploy, see deploy.yaml Play 6). "
            "Nothing has been restored."
        )
        return 1

    if not args.yes:
        answer = input("\nType 'yes' to STOP and overwrite all apps listed above: ")
        if answer != "yes":
            print("Aborted — confirmation not given. Nothing has been restored.")
            return 1

    audit_entries = []
    overall_ok = True

    # step-ca first, and its failure aborts everything else — see this
    # script's module docstring.
    if step_ca_selected:
        step_ca_result = results["step-ca"]
        step_ca_ok = run_app_restore(step_ca_result)
        audit_entries.append(audit_entry(step_ca_result, step_ca_ok))
        step_ca_result.decrypted_path.unlink(missing_ok=True)
        append_audit_log(audit_entries)

        if not step_ca_ok:
            print("\nstep-ca restore failed — aborting the rest of the batch.")
            return 1

    for app, result in results.items():
        if app == "step-ca":
            continue
        ok = run_app_restore(result)
        if ok and app == "minecraft":
            ok = run_minecraft_world_restore()
        overall_ok = overall_ok and ok
        append_audit_log([audit_entry(result, ok)])
        result.decrypted_path.unlink(missing_ok=True)

    if errors:
        overall_ok = False
        print(f"\n{len(errors)} app(s) were never restored — see FAILED DISCOVERY above: {', '.join(errors)}")

    print(f"\nAudit log: {AUDIT_LOG_PATH}")
    return 0 if overall_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
