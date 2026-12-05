"""Tests for ci.licenses.osi.

Run via `uv run pytest tools/tests/ -v`.
"""

from __future__ import annotations

import pytest
from ci.licenses import osi


class TestIdentifiers:
    @pytest.mark.parametrize(
        ("expression", "expected"),
        [
            pytest.param("MIT", ["MIT"], id="one"),
            pytest.param("Apache-2.0 OR MIT", ["Apache-2.0", "MIT"], id="or"),
            pytest.param("(Apache-2.0 AND BSD-3-Clause) OR MIT", ["Apache-2.0", "BSD-3-Clause", "MIT"], id="parentheses"),
            pytest.param("GPL-2.0-only WITH Classpath-exception-2.0", ["GPL-2.0-only", "Classpath-exception-2.0"], id="with"),
            pytest.param("GPL-3.0+", ["GPL-3.0+"], id="plus"),
        ],
    )
    def test_each_licence_of_an_expression_is_listed_in_order(self, expression, expected):
        assert osi.identifiers(expression) == expected

    @pytest.mark.parametrize("expression", ["", "   ", "AND", "( )", "MIT; rm", "MIT, Apache-2.0", "MIT/Apache-2.0"])
    def test_an_expression_that_is_not_one_is_refused(self, expression):
        with pytest.raises(ValueError, match="is not an SPDX expression"):
            osi.identifiers(expression)


class TestApproved:
    @pytest.mark.parametrize(
        "expression",
        ["MIT", "Apache-2.0 OR MIT", "GPL-3.0", "AGPL-3.0", "LGPL-2.1-or-later", "MPL-2.0", "curl", "MIT-0", "UPL-1.0", "Apache-2.0 AND MIT"],
    )
    def test_an_approved_licence_passes(self, expression):
        assert osi.approved(expression)

    @pytest.mark.parametrize(
        "expression",
        [
            pytest.param("PSF-2.0", id="psf"),
            pytest.param("MIT AND PSF-2.0", id="one-side-not-approved-and"),
            pytest.param("MIT OR PSF-2.0", id="one-side-not-approved-or"),
            pytest.param("BUSL-1.1", id="source-available"),
            pytest.param("LicenseRef-Mojang-EULA", id="a-reference"),
            pytest.param("mit", id="wrong-case"),
        ],
    )
    def test_a_licence_that_is_not_approved_fails_on_whichever_side_it_is(self, expression):
        assert not osi.approved(expression)

    def test_the_deprecated_gnu_identifiers_a_licence_file_reads_as_are_approved(self):
        assert {"GPL-2.0", "GPL-3.0", "AGPL-3.0", "LGPL-2.1", "LGPL-3.0"} <= osi.APPROVED
