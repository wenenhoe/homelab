#!/usr/bin/env python3
"""Write one key twice, which leaves its first version noncurrent from the moment the second was written.

usage: put_twice.py ENDPOINT BUCKET ACCESS_KEY SECRET_KEY KEY
"""

import sys

import boto3

endpoint, bucket, access_key, secret_key, key = sys.argv[1:6]
s3 = boto3.client("s3", endpoint_url=endpoint, aws_access_key_id=access_key, aws_secret_access_key=secret_key, region_name="us-east-1")
for body in (b"first", b"second"):
    s3.put_object(Bucket=bucket, Key=key, Body=body)
