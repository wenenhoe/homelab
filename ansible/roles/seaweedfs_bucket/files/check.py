#!/usr/bin/env python3
"""Exit nonzero when SeaweedFS's backup store needs attention.

The systemd unit that runs this pushes a Gatus heartbeat only when it exits zero, so a nonzero exit shows up as silence
and Gatus alerts (docs/topics/monitoring/gatus.md). Two checks, each its own unit:

    lifecycle   no version has been noncurrent for longer than `max_noncurrent_age_hours`, and no delete marker that
                is the only entry of its key is older than `max_lone_marker_age_hours`. A stopped worker removes
                nothing, so the oldest noncurrent version keeps getting older. Its age counts from the moment the
                version was superseded, which is the write time of the entry above it: the delete marker a prune
                leaves, or the next version. A marker is alone once the worker has removed the last version behind it
                and goes on the run after, and its own age counts from the prune that wrote it, so the limit is the
                days from prune to that second run, with a day over. One that stays longer is a job that removes
                versions and not markers. Each version it reports also says when its lock ends.
    free-space  the filesystem that holds the data volume has at least `min_free_percent` free.

usage: check.py lifecycle|free-space CONFIG_JSON
"""

import json
import shutil
import sys
from datetime import UTC, datetime, timedelta
from itertools import pairwise

import boto3
from botocore.config import Config


def key_entries(client, bucket):
    """Return {key: [entry, ...]} for every version and delete marker in the bucket; a marker has `Marker` set."""
    entries = {}
    for page in client.get_paginator("list_object_versions").paginate(Bucket=bucket):
        for entry in page.get("Versions", []):
            entries.setdefault(entry["Key"], []).append({**entry, "Marker": False})
        for entry in page.get("DeleteMarkers", []):
            entries.setdefault(entry["Key"], []).append({**entry, "Marker": True})
    return entries


def noncurrent_ages(entries, now):
    """Yield (key, version id, seconds noncurrent) for every version that is no longer the current one."""
    for key, versions in entries.items():
        # The current entry first, then the rest from newest to oldest.
        versions = sorted(versions, key=lambda entry: (not entry["IsLatest"], -entry["LastModified"].timestamp()))
        for newer, older in pairwise(versions):
            yield key, older["VersionId"], (now - newer["LastModified"]).total_seconds()


def lone_marker_ages(entries, now):
    """Yield (key, version id, seconds since it was written) for each delete marker that is all its key has left."""
    for key, versions in entries.items():
        if len(versions) == 1 and versions[0]["Marker"]:
            yield key, versions[0]["VersionId"], (now - versions[0]["LastModified"]).total_seconds()


def lock_note(client, bucket, key, version, now):
    """Say when a version's lock ends, so a version only its lock holds is told from one nothing holds."""
    try:
        until = client.get_object_retention(Bucket=bucket, Key=key, VersionId=version)["Retention"]["RetainUntilDate"]
    except client.exceptions.ClientError:
        return "lock not readable"
    when = f"{until.astimezone(UTC):%Y-%m-%d %H:%M} UTC"
    return f"locked until {when}" if until > now else f"lock ended {when}"


def check_lifecycle(config, now):
    client = boto3.client(
        "s3",
        endpoint_url=config["endpoint_url"],
        aws_access_key_id=config["access_key"],
        aws_secret_access_key=config["secret_key"],
        region_name="us-east-1",
        config=Config(retries={"max_attempts": 3}),
    )
    limit = timedelta(hours=config["max_noncurrent_age_hours"]).total_seconds()
    marker_limit = timedelta(hours=config["max_lone_marker_age_hours"]).total_seconds()
    entries = key_entries(client, config["bucket"])
    stuck = [(key, version, age) for key, version, age in noncurrent_ages(entries, now) if age > limit]
    alone = [(key, version, age) for key, version, age in lone_marker_ages(entries, now) if age > marker_limit]
    for key, version, age in stuck:
        note = lock_note(client, config["bucket"], key, version, now)
        print(f"{key} ({version}) has been noncurrent for {age / 3600:.1f} hours, {note}", file=sys.stderr)
    for key, version, age in alone:
        print(f"{key} ({version}) has been a delete marker with nothing behind it for {age / 3600:.1f} hours", file=sys.stderr)
    print(
        f"{len(stuck)} versions noncurrent for more than {config['max_noncurrent_age_hours']} hours, "
        f"{len(alone)} delete markers alone and older than {config['max_lone_marker_age_hours']} hours"
    )
    return not stuck and not alone


def check_free_space(config):
    usage = shutil.disk_usage(config["data_path"])
    free = 100 * usage.free / usage.total
    print(f"{free:.1f}% free on {config['data_path']}")
    if free < config["min_free_percent"]:
        print(f"below {config['min_free_percent']}% free", file=sys.stderr)
        return False
    return True


def main(argv):
    if len(argv) != 3 or argv[1] not in ("lifecycle", "free-space"):
        print(__doc__, file=sys.stderr)
        return 2
    with open(argv[2], encoding="utf-8") as handle:
        config = json.load(handle)
    if argv[1] == "lifecycle":
        return 0 if check_lifecycle(config, datetime.now(UTC)) else 1
    return 0 if check_free_space(config) else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
