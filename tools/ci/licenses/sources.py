"""Reading a licence from where a pin's publisher states it: a licence file on a code host, or a package index's metadata."""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.request

from ci.licenses.texts import identify

_ATTEMPTS = 3
_TIMEOUT = 30
# A licence file is a few tens of kilobytes; a longer response is not one.
_LIMIT = 1_000_000
# A `license` field that holds a licence's text instead of its name.
_NAME_LENGTH = 100


class SourceError(Exception):
    """A source could not be read, or has no licence in it."""


def fetch(url: str) -> str:
    """The body at an https URL, tried a few times; anything else raises SourceError."""
    if not url.startswith("https://"):
        raise SourceError(f"{url}: not an https URL")
    for attempt in range(_ATTEMPTS):
        try:
            with urllib.request.urlopen(url, timeout=_TIMEOUT) as response:  # noqa: S310 (https only, checked above)
                return response.read(_LIMIT).decode("utf-8", "replace")
        except urllib.error.HTTPError as exc:
            # A missing file is the answer, not a fault to retry.
            if exc.code in (403, 404, 410):
                raise SourceError(f"{url}: HTTP {exc.code}") from exc
            error: Exception = exc
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            error = exc
        if attempt + 1 < _ATTEMPTS:
            time.sleep(2**attempt)
    raise SourceError(f"{url}: {error}") from error


def file_licence(url: str) -> str:
    """The identifier of the licence file at the URL; a text that is not a known licence raises SourceError."""
    found = identify(fetch(url))
    if found is None:
        raise SourceError(f"{url}: the file is not a licence text this check knows")
    return found


def published(info: dict[str, object]) -> str:
    """What a package's metadata (the `info` of the index's JSON) says its licence is, as the publisher wrote it.

    The SPDX expression when there is one, else a licence name in the `license` field, else the
    licence classifiers. A `license` field that holds a licence's text is not a name.
    """
    expression = str(info.get("license_expression") or "").strip()
    if expression:
        return expression
    name = str(info.get("license") or "").strip()
    if name and len(name) <= _NAME_LENGTH and "\n" not in name:
        return name
    classifiers = info.get("classifiers")
    names = sorted(c.split(" :: ")[-1] for c in classifiers if isinstance(c, str) and c.startswith("License ::")) if isinstance(classifiers, list) else []
    return "; ".join(names)


def package_licence(url: str) -> str:
    """The licence as published for the index's JSON document at the URL; one with no licence raises SourceError."""
    document = json.loads(fetch(url))
    info = document.get("info") if isinstance(document, dict) else None
    if not isinstance(info, dict):
        raise SourceError(f"{url}: no package metadata")
    found = published(info)
    if not found:
        raise SourceError(f"{url}: the package states no licence")
    return found
