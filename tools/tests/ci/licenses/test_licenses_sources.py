"""Tests for ci.licenses.sources.

Run via `uv run pytest tools/tests/ -v`.
"""

from __future__ import annotations

import io
import json
import urllib.error
import urllib.request
from unittest.mock import patch

import pytest
from ci.licenses import sources

URL = "https://raw.githubusercontent.com/owner/tool/HEAD/LICENSE"
MIT = (
    "MIT License\n\n"
    "Permission is hereby granted, free of charge, to any person obtaining a copy of this software.\n\n"
    "The above copyright notice and this permission notice shall be included.\n"
)


@pytest.fixture(autouse=True)
def no_waiting(monkeypatch):
    monkeypatch.setattr(sources.time, "sleep", lambda seconds: None)


def served(body: str) -> io.BytesIO:
    return io.BytesIO(body.encode())


def http_error(code: int) -> urllib.error.HTTPError:
    return urllib.error.HTTPError(URL, code, "refused", {}, None)


class TestFetch:
    def test_the_body_at_the_url_is_returned(self):
        with patch.object(urllib.request, "urlopen", autospec=True, return_value=served("text")) as urlopen:
            assert sources.fetch(URL) == "text"
        urlopen.assert_called_once_with(URL, timeout=30)

    @pytest.mark.parametrize("url", ["http://example.org/LICENSE", "file:///etc/passwd", "ftp://example.org/LICENSE", "LICENSE"])
    def test_only_https_is_fetched(self, url):
        with patch.object(urllib.request, "urlopen", autospec=True) as urlopen, pytest.raises(sources.SourceError, match="not an https URL"):
            sources.fetch(url)
        urlopen.assert_not_called()

    @pytest.mark.parametrize("code", [403, 404, 410])
    def test_a_file_that_is_not_there_is_not_asked_for_again(self, code):
        with (
            patch.object(urllib.request, "urlopen", autospec=True, side_effect=http_error(code)) as urlopen,
            pytest.raises(sources.SourceError, match=f"HTTP {code}"),
        ):
            sources.fetch(URL)
        assert urlopen.call_count == 1

    def test_a_failure_that_may_pass_is_tried_again(self):
        with patch.object(urllib.request, "urlopen", autospec=True, side_effect=[http_error(502), urllib.error.URLError("reset"), served("text")]) as urlopen:
            assert sources.fetch(URL) == "text"
        assert urlopen.call_count == 3

    def test_a_failure_that_does_not_pass_fails_after_three_tries(self):
        with (
            patch.object(urllib.request, "urlopen", autospec=True, side_effect=http_error(500)) as urlopen,
            pytest.raises(sources.SourceError, match="HTTP Error 500"),
        ):
            sources.fetch(URL)
        assert urlopen.call_count == 3


class TestFileLicence:
    def test_a_known_text_gives_its_identifier(self):
        with patch.object(urllib.request, "urlopen", autospec=True, return_value=served(MIT)):
            assert sources.file_licence(URL) == "MIT"

    def test_a_text_that_is_not_known_is_an_error_and_not_a_pass(self):
        with (
            patch.object(urllib.request, "urlopen", autospec=True, return_value=served("All rights reserved.")),
            pytest.raises(sources.SourceError, match="not a licence text"),
        ):
            sources.file_licence(URL)


class TestPublished:
    @pytest.mark.parametrize(
        ("info", "expected"),
        [
            pytest.param({"license_expression": "Apache-2.0 OR MIT", "license": "ignored"}, "Apache-2.0 OR MIT", id="expression"),
            pytest.param({"license_expression": " ", "license": "MIT"}, "MIT", id="blank-expression"),
            pytest.param({"license": "Apache 2.0", "classifiers": ["License :: OSI Approved :: MIT License"]}, "Apache 2.0", id="name"),
            pytest.param({"license": "x" * 101, "classifiers": ["License :: OSI Approved :: MIT License"]}, "MIT License", id="text-in-place-of-a-name"),
            pytest.param(
                {"license": "MIT\nand more", "classifiers": ["License :: OSI Approved :: ISC License (ISCL)"]}, "ISC License (ISCL)", id="several-lines"
            ),
            pytest.param(
                {
                    "classifiers": [
                        "Programming Language :: Python",
                        "License :: OSI Approved :: BSD License",
                        "License :: OSI Approved :: Apache Software License",
                    ]
                },
                "Apache Software License; BSD License",
                id="classifiers-in-order",
            ),
            pytest.param({"classifiers": ["Programming Language :: Python"]}, "", id="nothing"),
            pytest.param({}, "", id="empty"),
            pytest.param({"license": None, "license_expression": None, "classifiers": None}, "", id="nulls"),
        ],
    )
    def test_the_licence_is_what_the_metadata_says_in_the_order_the_publisher_prefers(self, info, expected):
        assert sources.published(info) == expected


class TestPackageLicence:
    PACKAGE = "https://pypi.org/pypi/tool/1.0/json"

    def serve(self, document: object):
        return patch.object(urllib.request, "urlopen", autospec=True, return_value=served(json.dumps(document)))

    def test_the_licence_is_the_one_the_metadata_publishes(self):
        with self.serve({"info": {"license_expression": "MIT"}}):
            assert sources.package_licence(self.PACKAGE) == "MIT"

    @pytest.mark.parametrize(
        ("document", "match"),
        [
            pytest.param({"info": {"classifiers": []}}, "states no licence", id="no-licence"),
            pytest.param({"info": []}, "no package metadata", id="info-not-an-object"),
            pytest.param([], "no package metadata", id="document-not-an-object"),
            pytest.param({}, "no package metadata", id="no-info"),
        ],
    )
    def test_metadata_with_no_licence_is_an_error(self, document, match):
        with self.serve(document), pytest.raises(sources.SourceError, match=match):
            sources.package_licence(self.PACKAGE)
