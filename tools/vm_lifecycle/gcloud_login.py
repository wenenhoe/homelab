"""A Google login that leaves nothing behind.

`gcloud` signs in to a temporary configuration directory, the access token is read into memory, and the directory is deleted.

`gcloud` brings its own OAuth client, so no client of our own is needed
(docs/decisions/0104-which-client-library-each-external-service-uses/revision-001.md).
"""

from __future__ import annotations

import logging
import os
import shutil
import subprocess
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager

from google.auth import impersonated_credentials
from google.auth.credentials import Credentials
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials as UserCredentials

from vm_lifecycle.provider import VmError

LOG = logging.getLogger(__name__)
SCOPES = ["https://www.googleapis.com/auth/cloud-platform"]


@contextmanager
def logged_in_user() -> Iterator[UserCredentials]:
    """The signed-in user's credentials. The configuration directory is gone when the block ends, so the credentials are not used after it."""
    config_dir = tempfile.mkdtemp(prefix="gcloud-config-")
    env = {**os.environ, "CLOUDSDK_CONFIG": config_dir}
    LOG.info("signing in with gcloud, into a temporary configuration directory")
    try:
        if subprocess.run(["gcloud", "auth", "login", "--quiet"], env=env, check=False).returncode != 0:
            raise VmError("`gcloud auth login` did not finish")
        printed = subprocess.run(["gcloud", "auth", "print-access-token"], env=env, capture_output=True, text=True, check=False)
        token = printed.stdout.strip()
        if printed.returncode != 0 or not token:
            raise VmError("`gcloud auth print-access-token` gave no token")
        yield UserCredentials(token=token)
    finally:
        shutil.rmtree(config_dir, ignore_errors=True)
        LOG.info("deleted the temporary gcloud configuration directory")


def impersonate(source: Credentials, service_account: str, lifetime: int = 3600) -> impersonated_credentials.Credentials:
    """Credentials of `service_account`, which holds only the roles the run needs."""
    LOG.info("impersonating %s", service_account)
    credentials = impersonated_credentials.Credentials(source_credentials=source, target_principal=service_account, target_scopes=SCOPES, lifetime=lifetime)
    credentials.refresh(Request())
    return credentials
