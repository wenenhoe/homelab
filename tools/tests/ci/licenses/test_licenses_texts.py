"""Tests for ci.licenses.texts.

Run via `uv run pytest tools/tests/ -v`.
"""

from __future__ import annotations

import pytest
from ci.licenses import texts

MIT = """MIT License

Copyright (c) 2025 Someone

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction.

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND.
"""

MIT_0 = """MIT No Attribution

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND.
"""

BSD_2 = """Copyright (c) 2011, Someone. All rights reserved.

Redistribution and use in source and binary forms, with or without
modification, are permitted provided that the following conditions are met:

* Redistributions of source code must retain the above copyright notice.
* Redistributions in binary form must reproduce the above copyright notice.
"""

BSD_3 = BSD_2 + "* Neither the name of the copyright holder nor the names of its contributors may be used to endorse products.\n"

BSD_4 = BSD_3 + "* All advertising materials mentioning features or use of this software must display an acknowledgement.\n"

ISC = """Permission to use, copy, modify, and/or distribute this software for any
purpose with or without fee is hereby granted, provided that the above
copyright notice and this permission notice appear in all copies.
"""

CURL = """COPYRIGHT AND PERMISSION NOTICE

Permission to use, copy, modify, and distribute this software for any purpose
with or without fee is hereby granted, provided that the above copyright
notice and this permission notice appear in all copies.

Except as contained in this notice, the name of a copyright holder shall not
be used in advertising or otherwise to promote the sale of this software.
"""

# The Python licence file carries a permission notice of the ISC kind inside it.
PSF = """A. HISTORY OF THE SOFTWARE
==========================

PYTHON SOFTWARE FOUNDATION LICENSE VERSION 2
--------------------------------------------

Permission to use, copy, modify, and/or distribute this software for any
purpose with or without fee is hereby granted.
"""

APACHE = "                                 Apache License\n                           Version 2.0, January 2004\n"

APACHE_NOTICE = """Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.

Licensed under the Apache License, Version 2.0 (the "License"). You
may not use this file except in compliance with the License.
"""

MPL = "Mozilla Public License Version 2.0\n==================================\n"

MPL_COMMA = "Copyright (c) 2015 HashiCorp, Inc.\n\nMozilla Public License, version 2.0\n\n1. Definitions\n"

UNLICENSE = "This is free and unencumbered software released into the public domain.\n"

BOOST = "Boost Software License - Version 1.0 - August 17th, 2003\n"


def gnu(title: str, version: str, body: str = "") -> str:
    return f"                    {title}\n                       Version {version}, 29 June 2007\n\n{body}"


class TestIdentify:
    @pytest.mark.parametrize(
        ("text", "expected"),
        [
            pytest.param(MIT, "MIT", id="mit"),
            pytest.param(MIT_0, "MIT-0", id="mit-0"),
            pytest.param(BSD_2, "BSD-2-Clause", id="bsd-2-clause"),
            pytest.param(BSD_3, "BSD-3-Clause", id="bsd-3-clause"),
            pytest.param(ISC, "ISC", id="isc"),
            pytest.param(CURL, "curl", id="curl"),
            pytest.param(PSF, "PSF-2.0", id="psf-with-an-isc-notice-inside"),
            pytest.param(APACHE, "Apache-2.0", id="apache"),
            pytest.param(APACHE_NOTICE, "Apache-2.0", id="apache-notice-only"),
            pytest.param(MPL, "MPL-2.0", id="mpl"),
            pytest.param(MPL_COMMA, "MPL-2.0", id="mpl-with-a-comma"),
            pytest.param(UNLICENSE, "Unlicense", id="unlicense"),
            pytest.param(BOOST, "BSL-1.0", id="boost"),
            pytest.param(gnu("GNU GENERAL PUBLIC LICENSE", "3"), "GPL-3.0", id="gpl-3"),
            pytest.param(gnu("GNU GENERAL PUBLIC LICENSE", "2"), "GPL-2.0", id="gpl-2"),
            pytest.param(gnu("GNU AFFERO GENERAL PUBLIC LICENSE", "3"), "AGPL-3.0", id="agpl-3"),
            pytest.param(gnu("GNU LESSER GENERAL PUBLIC LICENSE", "3"), "LGPL-3.0", id="lgpl-3"),
            pytest.param(gnu("GNU LESSER GENERAL PUBLIC LICENSE", "2.1"), "LGPL-2.1", id="lgpl-2.1"),
            pytest.param(gnu("GNU LIBRARY GENERAL PUBLIC LICENSE", "2"), "LGPL-2.0", id="library-gpl-2"),
        ],
    )
    def test_a_known_text_is_its_identifier(self, text, expected):
        assert texts.identify(text) == expected

    def test_a_gnu_licence_is_read_from_its_title_and_not_from_the_licences_its_body_names(self):
        body = "13. Use with the GNU Affero General Public License. Version 3 of the GNU Lesser General Public License."
        assert texts.identify(gnu("GNU GENERAL PUBLIC LICENSE", "3", body)) == "GPL-3.0"

    def test_a_notice_ahead_of_the_title_does_not_hide_it(self):
        text = "Renovate versions 12.0.0 and onwards are released under the GNU Affero General Public License.\n\n" + gnu(
            "GNU AFFERO GENERAL PUBLIC LICENSE", "3"
        )
        assert texts.identify(text) == "AGPL-3.0"

    @pytest.mark.parametrize(
        "text",
        [
            pytest.param("", id="empty"),
            pytest.param("All rights reserved.", id="no-licence"),
            pytest.param(BSD_4, id="bsd-with-the-advertising-clause"),
            pytest.param(gnu("GNU GENERAL PUBLIC LICENSE", "").replace("Version , ", ""), id="gnu-title-without-a-version"),
            pytest.param("Permission to use, copy, modify, and distribute this software for any purpose is granted.", id="a-permission-no-known-text-has"),
        ],
    )
    def test_a_text_that_is_not_known_is_not_identified(self, text):
        assert texts.identify(text) is None

    def test_a_comment_prefix_and_the_spacing_do_not_matter(self):
        commented = "\n".join(f"# {line}" for line in MIT.splitlines())
        assert texts.identify(commented.replace(" ", "  ")) == "MIT"


class TestNormalise:
    def test_case_spacing_and_curly_quotes_are_flattened(self):
        assert texts.normalise("  The  “Software”\n\tIS  here ") == 'the "software" is here'
