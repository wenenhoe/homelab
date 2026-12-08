"""Fixtures shared across the tools/ test directories."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import create_autospec

import hvac
import paramiko
import pytest
import requests
from _b2_objects import stubbed_b2_api
from _hvac_clients import stubbed_hvac_client
from _oci_objects import stubbed_identity_domains_client
from _sessions import stubbed_session
from _ssh_objects import stubbed_ssh_client
from b2sdk.v2 import B2Api
from oci.identity_domains import IdentityDomainsClient


class SecretsDir:
    def __init__(self, path: Path) -> None:
        self.path = path

    def seed(self, name: str, value: str) -> None:
        (self.path / name).write_text(value)


@pytest.fixture
def secrets_dir(tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch) -> SecretsDir:
    """An empty stand-in for utils.repo.SECRETS_DIR, where main-domain and the AppRole files are always read from.

    Not `tmp_path`: that embeds the test's name in the path, and error messages quote the path, so a `match=` regex
    can pass on the path instead of the message.
    """
    from utils import repo

    path = tmp_path_factory.mktemp("secrets")
    monkeypatch.setattr(repo, "SECRETS_DIR", path)
    return SecretsDir(path)


@pytest.fixture
def http_session() -> requests.Session:
    """A real `requests.Session` with its network calls stubbed (see `_sessions.py`)."""
    return stubbed_session()


@pytest.fixture
def session_class(http_session: requests.Session, monkeypatch: pytest.MonkeyPatch) -> object:
    """`requests.Session` replaced, for every module, by a class bound to the real constructor that returns `http_session`."""
    cls = create_autospec(requests.Session, return_value=http_session)
    monkeypatch.setattr(requests, "Session", cls)
    return cls


@pytest.fixture
def hvac_client() -> hvac.Client:
    """A real `hvac.Client` with its network calls stubbed (see `_hvac_clients.py`)."""
    return stubbed_hvac_client()


@pytest.fixture
def ssh_client() -> paramiko.SSHClient:
    """A real `paramiko.SSHClient` with its network and file calls stubbed (see `_ssh_objects.py`)."""
    return stubbed_ssh_client()


@pytest.fixture
def b2_api() -> B2Api:
    """A real `B2Api` over an in-memory account, its network calls stubbed (see `_b2_objects.py`)."""
    return stubbed_b2_api()


@pytest.fixture
def identity_domains_client() -> IdentityDomainsClient:
    """A real OCI `IdentityDomainsClient` with its service calls stubbed (see `_oci_objects.py`)."""
    return stubbed_identity_domains_client()


@pytest.fixture(autouse=True)
def remembered_passes_in_a_scratch_cache(monkeypatch: pytest.MonkeyPatch, tmp_path_factory: pytest.TempPathFactory) -> None:
    """`land_series` remembers passed checks under the user's cache; a test that replays must not read or write the real one."""
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path_factory.mktemp("cache")))
