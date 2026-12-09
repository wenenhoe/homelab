#!/usr/bin/env python3
"""Run the lifecycle job once against the bucket the role declared, and print what it left, as JSON.

A day cannot pass in a test, so the day-based rule the role declares is read back, then swapped for the count-based one
that stands in for it (keep one newer noncurrent version), and put back at the end. Versions written with a retention
of a few seconds are unlocked by the time the job runs; the rest carry the bucket's own default and are locked.

usage: drive_lifecycle.py ENDPOINT BUCKET ACCESS_KEY SECRET_KEY
"""

import datetime
import json
import subprocess
import sys
import time

import boto3

endpoint, bucket, access_key, secret_key = sys.argv[1:5]
s3 = boto3.client("s3", endpoint_url=endpoint, aws_access_key_id=access_key, aws_secret_access_key=secret_key, region_name="us-east-1")
RETAIN_SECONDS = 4


def put(key, short):
    extra = {}
    if short:
        until = datetime.datetime.now(datetime.UTC) + datetime.timedelta(seconds=RETAIN_SECONDS)
        extra = {"ObjectLockMode": "COMPLIANCE", "ObjectLockRetainUntilDate": until}
    return s3.put_object(Bucket=bucket, Key=key, Body=key.encode(), **extra)["VersionId"]


def versions():
    listed = s3.list_object_versions(Bucket=bucket)
    return {
        "versions": sorted(f"{v['Key']}{'*' if v['IsLatest'] else ''}" for v in listed.get("Versions", [])),
        "markers": sorted(m["Key"] for m in listed.get("DeleteMarkers", [])),
    }


def run_job():
    subprocess.run(
        ["docker", "exec", "seaweedfs", "wget", "-q", "-T", "30", "-O", "-", "--post-data=",
         "http://127.0.0.1:12535/api/plugin/job-types/s3_lifecycle/run"],
        check=True, capture_output=True,
    )  # fmt: skip
    time.sleep(3)


declared = s3.get_bucket_lifecycle_configuration(Bucket=bucket)["Rules"]
s3.put_bucket_lifecycle_configuration(
    Bucket=bucket,
    LifecycleConfiguration={"Rules": [{
        "ID": "count", "Status": "Enabled", "Filter": {"Prefix": ""},
        "NoncurrentVersionExpiration": {"NewerNoncurrentVersions": 1},
        "Expiration": {"ExpiredObjectDeleteMarker": True},
    }]},
)  # fmt: skip

for _ in range(3):
    put("app/a.tar.gpg", short=True)
for _ in range(2):
    put("app/a.tar.gpg.sig", short=True)
for _ in range(3):
    put("app/locked.tar.gpg", short=False)
orphan = put("app/orphan.tar.gpg", short=True)
for key in ("app/a.tar.gpg", "app/a.tar.gpg.sig", "app/locked.tar.gpg", "app/orphan.tar.gpg"):
    s3.delete_object(Bucket=bucket, Key=key)
before = versions()

time.sleep(RETAIN_SECONDS + 2)
# The orphan's only version is unlocked now; removing it leaves its marker with nothing behind it.
s3.delete_object(Bucket=bucket, Key="app/orphan.tar.gpg", VersionId=orphan)
run_job()
after_first = versions()
run_job()
after_second = versions()

s3.put_bucket_lifecycle_configuration(Bucket=bucket, LifecycleConfiguration={"Rules": declared})
print(json.dumps({
    "declared": declared, "before": before, "after_first": after_first, "after_second": after_second,
    "restored": s3.get_bucket_lifecycle_configuration(Bucket=bucket)["Rules"],
}))  # fmt: skip
