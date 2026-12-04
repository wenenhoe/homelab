"""Tests for ci.images.registry: tag derivation, refs, and the pin check.

Tag sources run against Dockerfile text; the pin check runs against a
scratch tree with one drifting file at a time, so each error is shown to
fire; the last class checks what the check reads of the real repo.

Run via `uv run pytest tools/tests/ -v`.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from ci.images import registry as reg

DIGEST = "@sha256:" + "a" * 64


class TestFinalFrom:
    SOURCE = staticmethod(reg.final_from("caddy"))

    @pytest.mark.parametrize(
        ("text", "tag"),
        [
            pytest.param("FROM caddy:2.11.4-builder AS builder\nRUN x\nFROM caddy:2.11.4\nCOPY a b\n", "2.11.4", id="last-from"),
            pytest.param("FROM --platform=linux/amd64 caddy:2.11 AS final\n", "2.11", id="as-alias-and-platform-flag"),
            pytest.param("from caddy:2.1.0 as x\n", "2.1.0", id="lowercase-keywords"),
            pytest.param(f"FROM caddy:2.11.4-builder{DIGEST} AS builder\nFROM caddy:2.11.4{DIGEST}\n", "2.11.4", id="digest-pinned-froms"),
        ],
    )
    def test_takes_the_tag_of_the_final_from(self, text, tag):
        assert self.SOURCE(text) == tag

    @pytest.mark.parametrize(
        ("text", "message"),
        [
            pytest.param("FROM caddy:2.11.4 AS b\nFROM alpine:3.20\n", "final FROM is 'alpine'", id="a-different-final-image"),
            pytest.param("# nothing\n", "no FROM", id="no-from"),
        ],
    )
    def test_a_final_from_that_is_not_the_image_is_an_error(self, text, message):
        with pytest.raises(reg.ImageError, match=message):
            self.SOURCE(text)

    @pytest.mark.parametrize(
        "line",
        [
            pytest.param("FROM caddy\n", id="untagged"),
            pytest.param("FROM caddy:latest\n", id="latest"),
            pytest.param("FROM caddy:2.11.4-alpine\n", id="variant-suffix"),
        ],
    )
    def test_an_untagged_or_odd_tag_is_an_error(self, line):
        with pytest.raises(reg.ImageError, match="must be a version"):
            self.SOURCE(line)

    def test_a_registry_port_is_not_mistaken_for_a_tag(self):
        with pytest.raises(reg.ImageError, match="must be a version"):
            reg.final_from("registry:5000/caddy")("FROM registry:5000/caddy\n")

    def test_a_digest_is_not_mistaken_for_a_tag(self):
        with pytest.raises(reg.ImageError, match="must be a version"):
            self.SOURCE(f"FROM caddy{DIGEST}\n")


class TestFromImage:
    SOURCE = staticmethod(reg.from_image("quxfoo/wastebin"))

    def test_finds_the_one_matching_from_among_others(self):
        assert self.SOURCE("FROM busybox:1.38.0-musl AS d\nFROM quxfoo/wastebin:3.7.2\nCOPY --from=busybox:1.38.0-musl /a /b\n") == "3.7.2"

    def test_finds_it_when_every_from_is_pinned_to_a_digest(self):
        assert self.SOURCE(f"FROM busybox:1.38.0-musl{DIGEST} AS d\nFROM quxfoo/wastebin:3.7.2{DIGEST}\n") == "3.7.2"

    @pytest.mark.parametrize(
        "text",
        [
            pytest.param("FROM busybox:1.38.0\n", id="no-match"),
            pytest.param("FROM quxfoo/wastebin:1.0.0\nFROM quxfoo/wastebin:2.0.0\n", id="two-matches"),
        ],
    )
    def test_zero_or_two_matches_is_an_error(self, text):
        with pytest.raises(reg.ImageError, match="exactly one"):
            self.SOURCE(text)

    def test_a_v_prefixed_tag_is_not_a_version_without_a_prefix(self):
        with pytest.raises(reg.ImageError, match="must be a version"):
            self.SOURCE("FROM quxfoo/wastebin:v3.7.2\n")


class TestFromImageWithPrefix:
    SOURCE = staticmethod(reg.from_image("twinproduction/gatus", tag_prefix="v"))

    def test_the_prefix_is_dropped_from_the_tag(self):
        assert self.SOURCE("FROM busybox:1.38.0-musl AS d\nFROM twinproduction/gatus:v5.37.0\nCOPY --from=busybox:1.38.0-musl /a /b\n") == "5.37.0"

    @pytest.mark.parametrize(
        ("line", "message"),
        [
            pytest.param("FROM twinproduction/gatus:5.37.0\n", "must start with 'v', got '5.37.0'", id="no-prefix"),
            pytest.param("FROM twinproduction/gatus\n", "must be a version like 1.2.3, got None", id="untagged"),
            pytest.param(
                "FROM twinproduction/gatus:vlatest\n", r"\(after its 'v' prefix\) must be a version like 1.2.3, got 'latest'", id="prefixed-non-version"
            ),
            pytest.param("FROM twinproduction/gatus:vv5.37.0\n", r"\(after its 'v' prefix\) must be a version like 1.2.3, got 'v5.37.0'", id="prefix-twice"),
            pytest.param("FROM twinproduction/gatus:v5.37.0-alpine\n", "must be a version like 1.2.3", id="variant-suffix"),
        ],
    )
    def test_a_tag_that_is_not_the_prefix_and_a_version_is_an_error(self, line, message):
        with pytest.raises(reg.ImageError, match=message):
            self.SOURCE(line)

    def test_zero_or_two_matches_is_still_an_error(self):
        with pytest.raises(reg.ImageError, match="exactly one"):
            self.SOURCE("FROM busybox:1.38.0\n")


class Tree:
    def __init__(self, root: Path) -> None:
        self.root = root

    def write(self, rel: str, text: str) -> None:
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)


@pytest.fixture
def tree(root):
    """A repo with one image of each shape, all in agreement."""
    tree = Tree(root)
    tree.write("docker/caddy/Dockerfile", "FROM caddy:2.11.4-builder AS builder\nFROM caddy:2.11.4\n")
    tree.write("docker/caddy/compose.yaml", "services:\n  caddy:\n    image: ghcr.io/wenenhoe/caddy-digitalocean:2.11.4\n")
    tree.write("docker/wastebin/Dockerfile", "FROM busybox:1.38.0 AS d\nFROM quxfoo/wastebin:3.7.2\n")
    tree.write("docker/wastebin/compose.yaml.j2", "services:\n  w:\n    image: ghcr.io/wenenhoe/wastebin:3.7.2\n")
    tree.write("docker/gatus/Dockerfile", "FROM busybox:1.38.0 AS d\nFROM twinproduction/gatus:v5.37.0\n")
    tree.write("docker/gatus/compose.yaml", "services:\n  g:\n    image: ghcr.io/wenenhoe/gatus:5.37.0\n")
    tree.write("docker/molecule-dind/Dockerfile", "FROM geerlingguy/x:latest AS general\nFROM general AS bind9\nFROM general\n")
    tree.write("ansible/roles/r/molecule/default/molecule.yml", "platforms:\n  - name: x\n    image: ghcr.io/wenenhoe/molecule-dind:latest\n")
    return tree


class TestRefs:
    def test_a_prefixed_upstream_tag_is_published_without_the_prefix(self, tree):
        assert reg.refs(tree.root, reg.IMAGES["gatus"]) == ["ghcr.io/wenenhoe/gatus:5.37.0"]

    def test_the_image_name_is_not_the_directory_name(self, tree):
        assert reg.refs(tree.root, reg.IMAGES["caddy"]) == ["ghcr.io/wenenhoe/caddy-digitalocean:2.11.4"]

    def test_a_constant_tag_is_published_as_given_with_the_tags_it_also_carries(self, tree):
        assert reg.refs(tree.root, reg.IMAGES["molecule-dind"]) == ["ghcr.io/wenenhoe/molecule-dind:general", "ghcr.io/wenenhoe/molecule-dind:latest"]

    def test_a_variant_is_published_under_its_own_tag_beside_the_base_tag(self, tree):
        image = reg.IMAGES["molecule-dind"]
        assert reg.published_refs(tree.root, image) == [
            "ghcr.io/wenenhoe/molecule-dind:general",
            "ghcr.io/wenenhoe/molecule-dind:latest",
            "ghcr.io/wenenhoe/molecule-dind:bind9",
        ]

    def test_an_image_without_variants_publishes_only_its_base_tag(self, tree):
        assert reg.published_refs(tree.root, reg.IMAGES["gatus"]) == reg.refs(tree.root, reg.IMAGES["gatus"])

    def test_a_variant_the_image_does_not_have_is_an_error(self, tree):
        with pytest.raises(reg.ImageError, match=r"gatus has no variant 'bind9' \(variants: none\)"):
            reg.variant_ref(reg.IMAGES["gatus"], "bind9")

    def test_error_names_the_image_and_file(self, tree):
        tree.write("docker/wastebin/Dockerfile", "FROM busybox:1.38.0\n")
        with pytest.raises(reg.ImageError, match=r"wastebin: docker/wastebin/Dockerfile: expected exactly one FROM quxfoo/wastebin"):
            reg.resolve_version(tree.root, reg.IMAGES["wastebin"])

    def test_missing_dockerfile_is_an_error(self, tree):
        (tree.root / "docker/wastebin/Dockerfile").unlink()
        with pytest.raises(reg.ImageError, match="can't read"):
            reg.resolve_version(tree.root, reg.IMAGES["wastebin"])

    def test_lookup_of_an_unknown_image_lists_the_known_ones(self):
        with pytest.raises(reg.ImageError, match="known: caddy"):
            reg.lookup("nope")


class TestCheckPins:
    def test_agreeing_tree_has_no_errors(self, tree):
        assert reg.check_pins(tree.root) == []

    @pytest.mark.parametrize(
        ("path", "content", "fragment"),
        [
            pytest.param(
                "docker/caddy/compose.yaml",
                "    image: ghcr.io/wenenhoe/caddy-digitalocean:2.12.0\n",
                "docker/caddy/compose.yaml: pins ghcr.io/wenenhoe/caddy-digitalocean:2.12.0, but the Dockerfile publishes 2.11.4",
                id="compose-pin-ahead-of-the-dockerfile",
            ),
            pytest.param("docker/wastebin/compose.yaml.j2", "    image: ghcr.io/wenenhoe/wastebin:3.8.0\n", "compose.yaml.j2", id="templated-compose-file"),
            pytest.param("docker/wastebin/compose.yaml.j2", "    image: ghcr.io/wenenhoe/wastebin\n", "(no tag)", id="compose-pin-with-no-tag"),
            pytest.param(
                "docker/gatus/compose.yaml",
                "    image: ghcr.io/wenenhoe/gatus:v5.37.0\n",
                "pins ghcr.io/wenenhoe/gatus:v5.37.0, but the Dockerfile publishes 5.37.0",
                id="compose-pin-with-the-upstream-prefix",
            ),
            pytest.param(
                "docker/wastebin/compose.yaml.j2", "    image: ghcr.io/wenenhoe/wastebin:latest\n", "wastebin:latest", id="compose-pin-on-a-non-version-tag"
            ),
            pytest.param(
                "docker/wastebin/compose.yaml.j2",
                "    image: ghcr.io/wenenhoe/mystery:1.0.0\n",
                "pins ghcr.io/wenenhoe/mystery, which no image entry publishes",
                id="self-built-image-with-no-entry",
            ),
            pytest.param("docker/newapp/Dockerfile", "FROM alpine:3.20\n", "docker/newapp/Dockerfile has no entry", id="dockerfile-with-no-entry"),
            pytest.param("docker/gatus/Dockerfile", "FROM twinproduction/gatus:vlatest\n", "gatus: docker/gatus/Dockerfile", id="unresolvable-dockerfile"),
            pytest.param(
                "ansible/roles/r/molecule/default/molecule.yml",
                "    image: ghcr.io/wenenhoe/molecule-dind:v2\n",
                "molecule.yml: uses ghcr.io/wenenhoe/molecule-dind:v2",
                id="molecule-scenario-on-an-unpublished-tag",
            ),
            pytest.param(
                "ansible/roles/r/molecule/default/molecule.yml",
                "    image: ghcr.io/wenenhoe/other:latest\n",
                "which no image entry publishes",
                id="molecule-scenario-on-an-unknown-image",
            ),
        ],
    )
    def test_one_drifting_file_is_one_error_naming_the_cause(self, tree, path, content, fragment):
        tree.write(path, content)
        (error,) = reg.check_pins(tree.root)
        assert fragment in error

    def test_a_digest_after_the_tag_is_not_part_of_it(self, tree):
        tree.write("docker/caddy/compose.yaml", f"    image: ghcr.io/wenenhoe/caddy-digitalocean:2.11.4{DIGEST}\n")
        tree.write("docker/wastebin/compose.yaml.j2", f'    image: "ghcr.io/wenenhoe/wastebin:3.7.2{DIGEST}"\n')
        tree.write("ansible/roles/r/molecule/default/molecule.yml", f"    image: ghcr.io/wenenhoe/molecule-dind:latest{DIGEST}\n")
        assert reg.check_pins(tree.root) == []

    @pytest.mark.parametrize(
        ("path", "content", "fragment"),
        [
            pytest.param(
                "docker/caddy/compose.yaml",
                f"    image: ghcr.io/wenenhoe/caddy-digitalocean:2.12.0{DIGEST}\n",
                "pins ghcr.io/wenenhoe/caddy-digitalocean:2.12.0, but the Dockerfile publishes 2.11.4",
                id="compose-pin-ahead-of-the-dockerfile",
            ),
            pytest.param(
                "docker/wastebin/compose.yaml.j2", f"    image: ghcr.io/wenenhoe/wastebin{DIGEST}\n", "(no tag)", id="compose-pin-by-digest-alone-has-no-tag"
            ),
            pytest.param(
                "ansible/roles/r/molecule/default/molecule.yml",
                f"    image: ghcr.io/wenenhoe/molecule-dind:v2{DIGEST}\n",
                "uses ghcr.io/wenenhoe/molecule-dind:v2, but the published tags are",
                id="molecule-scenario-on-an-unpublished-tag",
            ),
        ],
    )
    def test_a_digest_pinned_pin_is_judged_by_its_tag(self, tree, path, content, fragment):
        tree.write(path, content)
        (error,) = reg.check_pins(tree.root)
        assert fragment in error

    @pytest.mark.parametrize("tag", ["general", "latest"])
    def test_a_scenario_may_pin_the_base_tag_or_one_the_base_build_also_pushes(self, tree, tag):
        tree.write("ansible/roles/r/molecule/default/molecule.yml", f"    image: ghcr.io/wenenhoe/molecule-dind:{tag}{DIGEST}\n")
        assert reg.check_pins(tree.root) == []

    def test_a_scenario_may_pin_a_variants_tag(self, tree):
        tree.write("ansible/roles/r/molecule/default/molecule.yml", f"    image: ghcr.io/wenenhoe/molecule-dind:bind9{DIGEST}\n")
        assert reg.check_pins(tree.root) == []

    def test_a_compose_pin_may_lag_the_dockerfile_until_its_tag_is_published(self, tree):
        tree.write("docker/caddy/Dockerfile", "FROM caddy:2.12.0-builder AS builder\nFROM caddy:2.12.0\n")
        assert reg.check_pins(tree.root) == []

    @pytest.mark.parametrize(
        ("pin", "dockerfile", "ahead"),
        [
            pytest.param("2.9.0", "2.10.0", False, id="minor-compared-as-a-number-not-text"),
            pytest.param("2.10.0", "2.9.0", True, id="two-digit-minor-is-ahead-of-a-one-digit-one"),
            pytest.param("2.11.3", "2.11.4", False, id="patch-behind"),
            pytest.param("2.11.5", "2.11.4", True, id="patch-ahead"),
            pytest.param("2.11", "2.11.1", False, id="two-part-pin-behind-a-three-part-version"),
            pytest.param("2.11.1", "2.11", True, id="three-part-pin-ahead-of-a-two-part-version"),
        ],
    )
    def test_versions_are_compared_by_their_numbers(self, tree, pin, dockerfile, ahead):
        tree.write("docker/wastebin/Dockerfile", f"FROM busybox:1.38.0 AS d\nFROM quxfoo/wastebin:{dockerfile}\n")
        tree.write("docker/wastebin/compose.yaml.j2", f"    image: ghcr.io/wenenhoe/wastebin:{pin}\n")
        assert bool(reg.check_pins(tree.root)) is ahead

    def test_a_quoted_image_is_still_read(self, tree):
        tree.write("docker/wastebin/compose.yaml.j2", "    image: 'ghcr.io/wenenhoe/wastebin:9.0.0'\n")
        assert len(reg.check_pins(tree.root)) == 1

    def test_a_commented_out_pin_is_ignored(self, tree):
        tree.write("docker/wastebin/compose.yaml.j2", "    # image: ghcr.io/wenenhoe/wastebin:0.0.1\n    image: ghcr.io/wenenhoe/wastebin:3.7.2\n")
        assert reg.check_pins(tree.root) == []

    def test_third_party_images_are_not_this_checks_business(self, tree):
        tree.write("docker/caddy/compose.yaml", "    image: redis:7\n    image: ghcr.io/other/thing:1\n")
        assert reg.check_pins(tree.root) == []

    def test_an_entry_with_no_dockerfile_is_an_error(self, tree):
        (tree.root / "docker/molecule-dind/Dockerfile").unlink()
        (error,) = reg.check_pins(tree.root)
        assert "molecule-dind: docker/molecule-dind/Dockerfile doesn't exist" in error

    def test_every_disagreement_is_reported_not_just_the_first(self, tree):
        tree.write("docker/wastebin/compose.yaml.j2", "    image: ghcr.io/wenenhoe/wastebin:9.0.0\n")
        tree.write("docker/caddy/compose.yaml", "    image: ghcr.io/wenenhoe/caddy-digitalocean:9.0.0\n")
        assert len(reg.check_pins(tree.root)) == 2


@pytest.fixture
def run_main(tree, monkeypatch):
    def run(*argv: str) -> tuple[int, str]:
        out = tree.root / "out.txt"
        monkeypatch.setattr(reg, "REPO_ROOT", tree.root)
        monkeypatch.setenv("GITHUB_OUTPUT", str(out))
        code = reg.main(list(argv))
        return code, out.read_text() if out.exists() else ""

    return run


class TestCli:
    def test_tags_writes_the_version_and_the_published_tag(self, run_main):
        code, out = run_main("tags", "caddy")
        assert code == 0
        assert out.splitlines() == ["version=2.11.4", "tags=ghcr.io/wenenhoe/caddy-digitalocean:2.11.4"]

    def test_tags_for_a_prefixed_upstream_tag_carry_no_prefix(self, run_main):
        code, out = run_main("tags", "gatus")
        assert code == 0
        assert out.splitlines() == ["version=5.37.0", "tags=ghcr.io/wenenhoe/gatus:5.37.0"]

    def test_tags_of_an_image_with_an_extra_tag_name_both(self, run_main):
        code, out = run_main("tags", "molecule-dind")
        assert code == 0
        assert out.splitlines() == ["version=general", "tags=ghcr.io/wenenhoe/molecule-dind:general,ghcr.io/wenenhoe/molecule-dind:latest"]

    def test_tags_of_a_variant_are_its_own_ref_only(self, run_main):
        code, out = run_main("tags", "molecule-dind", "--variant", "bind9")
        assert code == 0
        assert out.splitlines() == ["version=bind9", "tags=ghcr.io/wenenhoe/molecule-dind:bind9"]

    def test_tags_of_a_variant_the_image_lacks_fails_the_job(self, run_main):
        assert run_main("tags", "gatus", "--variant", "bind9")[0] == 1

    def test_tags_for_an_unresolvable_image_fails_the_job(self, tree, run_main):
        tree.write("docker/wastebin/Dockerfile", "FROM busybox:1\n")
        assert run_main("tags", "wastebin")[0] == 1

    def test_tags_for_an_unknown_image_fails_the_job(self, run_main):
        assert run_main("tags", "nope")[0] == 1

    def test_check_pins_exit_codes(self, tree, run_main):
        assert run_main("check-pins")[0] == 0
        tree.write("docker/caddy/compose.yaml", "    image: ghcr.io/wenenhoe/caddy-digitalocean:9.9.9\n")
        assert run_main("check-pins")[0] == 1


class TestRealTree:
    def test_every_entry_resolves(self, subtests):
        for key, image in reg.IMAGES.items():
            with subtests.test(image=key):
                assert reg.refs(reg.REPO_ROOT, image)

    def test_every_variant_is_a_stage_of_its_dockerfile_and_the_last_stage_builds_the_base_image(self, subtests):
        for key, image in reg.IMAGES.items():
            if not image.variants:
                continue
            with subtests.test(image=key):
                text = image.dockerfile(reg.REPO_ROOT).read_text()
                stages = [m.group(1) for m in re.finditer(r"^FROM\s+\S+\s+AS\s+(\S+)\s*$", text, re.IGNORECASE | re.MULTILINE)]
                assert set(image.variants) <= set(stages)
                last = [line for line in text.splitlines() if line.upper().startswith("FROM ")][-1]
                assert " AS " not in last.upper()
