"""Reading a licence file: which SPDX identifier a licence text is.

A text is matched on wording the licence itself fixes, after case and spacing
are normalised, so a copyright line or a project's name in the text does not
matter. Only the common texts are known. Anything else, a text with a clause
added or removed included, is not identified, and an unidentified text does
not pass (docs/decisions/0090-licences-of-adopted-software/revision-000.md).
"""

from __future__ import annotations

import re

_SPACE = re.compile(r"\s+")
# The title of a GNU licence sits in the opening of the file, and its body names the other GNU licences.
_GNU_TITLE_SPAN = 400


def normalise(text: str) -> str:
    """Lower case, with every run of whitespace, and the comment and quotation marks around a text, as one space."""
    cleaned = re.sub(r"^[ \t]*(?:#|//|\*|>)[ \t]?", "", text, flags=re.MULTILINE)
    return _SPACE.sub(" ", cleaned.replace("\u201c", '"').replace("\u201d", '"').replace("\u2019", "'")).strip().lower()


_GNU_TITLES = (
    ("gnu affero general public license", "AGPL"),
    ("gnu lesser general public license", "LGPL"),
    ("gnu library general public license", "LGPL"),
    ("gnu general public license", "GPL"),
)


def _gnu(text: str) -> str | None:
    """The GNU licence the file opens with: the first of the titles in its opening, whichever others its body names."""
    opening = text[:_GNU_TITLE_SPAN]
    found = [(opening.find(title), title, prefix) for title, prefix in _GNU_TITLES if title in opening]
    if not found:
        return None
    position, title, prefix = min(found)
    version = re.search(r"version (\d(?:\.\d)?)", opening[position + len(title) :])
    if version is None:
        return None
    number = version.group(1)
    return f"{prefix}-{number if '.' in number else number + '.0'}"


def _bsd(text: str) -> str | None:
    if "redistributions of source code must retain" not in text or "redistributions in binary form must reproduce" not in text:
        return None
    if "all advertising materials mentioning features" in text:
        return None
    named = "neither the name of" in text or "the names of its contributors may not be used" in text
    return "BSD-3-Clause" if named else "BSD-2-Clause"


_PERMISSION_MIT = "permission is hereby granted, free of charge, to any person obtaining a copy"
_PERMISSION_FEE = "permission to use, copy, modify, and"


def identify(text: str) -> str | None:
    """The SPDX identifier of the licence text, or None when it is not one of the known texts."""
    body = normalise(text)
    if gnu := _gnu(body):
        return gnu
    if "apache license version 2.0, january 2004" in body:
        return "Apache-2.0"
    # HashiCorp's copy of the text writes a comma after the name, and BIND's follows it.
    if "mozilla public license version 2.0" in body or "mozilla public license, version 2.0" in body:
        return "MPL-2.0"
    if "this is free and unencumbered software released into the public domain" in body:
        return "Unlicense"
    # Before the permission notices: Python's licence file carries a BSD-style permission notice of its own.
    if "python software foundation license version 2" in body or "psf license agreement for python" in body:
        return "PSF-2.0"
    if "boost software license - version 1.0" in body:
        return "BSL-1.0"
    if bsd := _bsd(body):
        return bsd
    # A file that is the licence's own notice, as the AWS CLI keeps it, names the licence without carrying the text.
    if 'licensed under the apache license, version 2.0 (the "license")' in body:
        return "Apache-2.0"
    if _PERMISSION_MIT in body:
        # MIT-0 drops the sentence that requires the notice to be kept.
        return "MIT" if "the above copyright notice and this permission notice" in body else "MIT-0"
    if _PERMISSION_FEE in body:
        return "curl" if "except as contained in this notice" in body else _fee_licence(body)
    return None


def _fee_licence(body: str) -> str | None:
    if "permission to use, copy, modify, and/or distribute this software for any purpose with or without fee" in body:
        return "ISC"
    return None
