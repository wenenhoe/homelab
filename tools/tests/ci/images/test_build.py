"""Tests for ci.images.build, through a stub command runner.

The runner records every command and answers `docker compose config
--images` from a canned listing, so nothing here needs docker.

Run via `uv run pytest tools/tests/ -v`.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest
from ci.images import build
from ci.images.registry import IMAGES, ImageError


class StubRunner:
    def __init__(self, images: str = "", codes: dict[str, int] | None = None):
        self.images = images
        self.codes = codes or {}
        self.calls: list[tuple[list[str], Path, bool]] = []

    def __call__(self, args: list[str], cwd: Path, capture: bool = False) -> subprocess.CompletedProcess[str]:
        self.calls.append((args, cwd, capture))
        stdout = self.images if args[:2] == ["docker", "compose"] else ""
        return subprocess.CompletedProcess(args, self.codes.get(args[1] if args[0] == "docker" else args[0], 0), stdout=stdout)

    @property
    def commands(self) -> list[list[str]]:
        return [args for args, _, _ in self.calls]


def write(root: Path, rel: str, text: str = "x\n") -> None:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


DIGEST = "sha256:" + "a" * 64


@pytest.fixture
def wastebin_root(root):
    write(root, "docker/wastebin/Dockerfile")
    write(root, "c.yaml")
    return root


class TestShadowTag:
    def test_builds_the_context_tagged_as_the_pinned_ref(self, wastebin_root):
        runner = StubRunner("ghcr.io/wenenhoe/wastebin:3.7.2\nredis:7\n")
        compose = wastebin_root / "deployed" / "compose.yaml"
        write(wastebin_root, "deployed/compose.yaml")
        assert build.shadow_tag(wastebin_root, "wastebin", str(compose), runner) == 0
        assert runner.commands == [
            ["docker", "compose", "-f", str(compose), "config", "--images"],
            ["docker", "build", "--tag", "ghcr.io/wenenhoe/wastebin:3.7.2", "docker/wastebin"],
        ]
        assert all(cwd == wastebin_root for _, cwd, _ in runner.calls)

    def test_the_compose_listing_is_captured_and_the_build_streams(self, wastebin_root):
        runner = StubRunner("ghcr.io/wenenhoe/wastebin:3.7.2\n")
        build.shadow_tag(wastebin_root, "wastebin", "c.yaml", runner)
        assert [capture for _, _, capture in runner.calls] == [True, False]

    def test_the_same_image_listed_twice_is_tagged_once(self, wastebin_root):
        runner = StubRunner("ghcr.io/wenenhoe/wastebin:3.7.2\nghcr.io/wenenhoe/wastebin:3.7.2\n")
        build.shadow_tag(wastebin_root, "wastebin", "c.yaml", runner)
        assert runner.commands[1].count("--tag") == 1

    def test_two_tags_of_the_same_image_are_both_applied(self, wastebin_root):
        runner = StubRunner("ghcr.io/wenenhoe/wastebin:3.7.2\nghcr.io/wenenhoe/wastebin:latest\n")
        build.shadow_tag(wastebin_root, "wastebin", "c.yaml", runner)
        assert runner.commands[1] == [
            "docker",
            "build",
            "--tag",
            "ghcr.io/wenenhoe/wastebin:3.7.2",
            "--tag",
            "ghcr.io/wenenhoe/wastebin:latest",
            "docker/wastebin",
        ]

    def test_only_this_apps_image_is_shadowed_when_the_compose_file_pins_others(self, wastebin_root):
        runner = StubRunner("ghcr.io/wenenhoe/molecule-dind:latest\nghcr.io/wenenhoe/wastebin:3.7.2\n")
        build.shadow_tag(wastebin_root, "wastebin", "c.yaml", runner)
        assert runner.commands[1] == ["docker", "build", "--tag", "ghcr.io/wenenhoe/wastebin:3.7.2", "docker/wastebin"]

    def test_a_digest_is_not_part_of_the_tag_it_is_built_as(self, wastebin_root):
        runner = StubRunner(f"ghcr.io/wenenhoe/wastebin:3.7.2@{DIGEST}\nghcr.io/wenenhoe/wastebin:3.7.2\n")
        build.shadow_tag(wastebin_root, "wastebin", "c.yaml", runner)
        assert runner.commands[1] == ["docker", "build", "--tag", "ghcr.io/wenenhoe/wastebin:3.7.2", "docker/wastebin"]

    def test_the_digest_is_removed_from_the_deployed_compose_file_so_compose_runs_the_local_image(self, wastebin_root):
        write(wastebin_root, "c.yaml", f"services:\n  w:\n    image: ghcr.io/wenenhoe/wastebin:3.7.2@{DIGEST}\n  r:\n    image: redis:7@{DIGEST}\n")
        build.shadow_tag(wastebin_root, "wastebin", "c.yaml", StubRunner(f"ghcr.io/wenenhoe/wastebin:3.7.2@{DIGEST}\n"))
        assert (wastebin_root / "c.yaml").read_text() == f"services:\n  w:\n    image: ghcr.io/wenenhoe/wastebin:3.7.2\n  r:\n    image: redis:7@{DIGEST}\n"

    def test_the_compose_file_is_left_alone_when_the_build_fails(self, wastebin_root):
        text = f"    image: ghcr.io/wenenhoe/wastebin:3.7.2@{DIGEST}\n"
        write(wastebin_root, "c.yaml", text)
        build.shadow_tag(wastebin_root, "wastebin", "c.yaml", StubRunner(f"ghcr.io/wenenhoe/wastebin:3.7.2@{DIGEST}\n", codes={"build": 1}))
        assert (wastebin_root / "c.yaml").read_text() == text

    def test_the_context_comes_from_the_registry_not_the_app_name(self, wastebin_root):
        write(wastebin_root, "docker/caddy/Dockerfile")
        runner = StubRunner("ghcr.io/wenenhoe/caddy-digitalocean:2.11.4\n")
        build.shadow_tag(wastebin_root, "caddy", "c.yaml", runner)
        assert runner.commands[1][-1] == "docker/caddy"

    def test_app_without_a_dockerfile_builds_nothing(self, wastebin_root):
        runner = StubRunner("ghcr.io/wenenhoe/other:1\n")
        assert build.shadow_tag(wastebin_root, "other", "c.yaml", runner) == 0
        assert runner.calls == []

    def test_compose_file_pinning_none_of_its_image_builds_nothing(self, wastebin_root):
        runner = StubRunner("redis:7\nghcr.io/wenenhoe/molecule-dind:latest\n")
        assert build.shadow_tag(wastebin_root, "wastebin", "c.yaml", runner) == 0
        assert len(runner.calls) == 1

    def test_a_dockerfile_with_no_registry_entry_is_an_error(self, wastebin_root):
        write(wastebin_root, "docker/newapp/Dockerfile")
        with pytest.raises(ImageError, match="no image entry for 'newapp'"):
            build.shadow_tag(wastebin_root, "newapp", "c.yaml", StubRunner())

    def test_a_failing_compose_listing_stops_before_building(self, wastebin_root):
        runner = StubRunner(codes={"compose": 3})
        assert build.shadow_tag(wastebin_root, "wastebin", "c.yaml", runner) == 3
        assert len(runner.calls) == 1

    def test_a_failing_build_returns_its_code(self, wastebin_root):
        runner = StubRunner("ghcr.io/wenenhoe/wastebin:3.7.2\n", codes={"build": 1})
        assert build.shadow_tag(wastebin_root, "wastebin", "c.yaml", runner) == 1


class TestBuildCheck:
    def test_missing_smoke_test_fails_before_building(self, wastebin_root):
        runner = StubRunner()
        assert build.build_check(wastebin_root, "wastebin", runner) == 1
        assert runner.calls == []

    def test_builds_then_runs_the_smoke_test_with_the_local_ref(self, wastebin_root):
        write(wastebin_root, ".github/image-smoke-tests/wastebin.sh")
        runner = StubRunner()
        assert build.build_check(wastebin_root, "wastebin", runner) == 0
        assert runner.commands == [
            ["docker", "build", "--tag", "local/wastebin:pr-check", "docker/wastebin"],
            ["bash", ".github/image-smoke-tests/wastebin.sh", "local/wastebin:pr-check"],
        ]
        assert all(cwd == wastebin_root and not capture for _, cwd, capture in runner.calls)

    def test_an_image_with_a_variant_builds_and_smoke_tests_it_after_the_base(self, root):
        write(root, "docker/molecule-dind/Dockerfile")
        write(root, ".github/image-smoke-tests/molecule-dind.sh")
        runner = StubRunner()
        assert build.build_check(root, "molecule-dind", runner) == 0
        assert runner.commands == [
            ["docker", "build", "--tag", "local/molecule-dind:pr-check", "docker/molecule-dind"],
            ["bash", ".github/image-smoke-tests/molecule-dind.sh", "local/molecule-dind:pr-check"],
            ["docker", "build", "--target", "base", "--tag", "local/molecule-dind-base:pr-check", "docker/molecule-dind"],
            ["bash", ".github/image-smoke-tests/molecule-dind.sh", "local/molecule-dind-base:pr-check", "base"],
            ["docker", "build", "--target", "bind9", "--tag", "local/molecule-dind-bind9:pr-check", "docker/molecule-dind"],
            ["bash", ".github/image-smoke-tests/molecule-dind.sh", "local/molecule-dind-bind9:pr-check", "bind9"],
        ]

    def test_a_failing_base_smoke_test_skips_the_variant(self, root):
        write(root, "docker/molecule-dind/Dockerfile")
        write(root, ".github/image-smoke-tests/molecule-dind.sh")
        runner = StubRunner(codes={"bash": 3})
        assert build.build_check(root, "molecule-dind", runner) == 3
        assert len(runner.calls) == 2

    def test_a_failed_variant_build_skips_its_smoke_test(self, root):
        write(root, "docker/molecule-dind/Dockerfile")
        write(root, ".github/image-smoke-tests/molecule-dind.sh")

        class FailsOnTarget(StubRunner):
            def __call__(self, args, cwd, capture=False):
                result = super().__call__(args, cwd, capture)
                return subprocess.CompletedProcess(args, 5 if "--target" in args else 0, stdout=result.stdout)

        runner = FailsOnTarget()
        assert build.build_check(root, "molecule-dind", runner) == 5
        assert len(runner.calls) == 3

    def test_a_failed_build_skips_the_smoke_test(self, wastebin_root):
        write(wastebin_root, ".github/image-smoke-tests/wastebin.sh")
        runner = StubRunner(codes={"build": 1})
        assert build.build_check(wastebin_root, "wastebin", runner) == 1
        assert len(runner.calls) == 1

    def test_a_failing_smoke_test_fails_the_check(self, wastebin_root):
        write(wastebin_root, ".github/image-smoke-tests/wastebin.sh")
        runner = StubRunner(codes={"bash": 7})
        assert build.build_check(wastebin_root, "wastebin", runner) == 7


class TestRepoInvariant:
    def test_every_dockerfile_has_a_smoke_test_and_a_registry_entry(self, subtests):
        dockerfiles = sorted((build.REPO_ROOT / "docker").glob("*/Dockerfile"))
        assert dockerfiles
        for dockerfile in dockerfiles:
            app = dockerfile.parent.name
            with subtests.test(app=app):
                assert (build.REPO_ROOT / build.SMOKE_DIR / f"{app}.sh").is_file()
                assert app in IMAGES

    def test_every_registry_image_has_a_smoke_test(self, subtests):
        # Covers the images built from outside docker/, which the glob above misses.
        assert IMAGES
        for key in sorted(IMAGES):
            with subtests.test(app=key):
                assert (build.REPO_ROOT / build.SMOKE_DIR / f"{key}.sh").is_file()

    def test_every_smoke_test_has_a_dockerfile(self, subtests):
        smokes = sorted((build.REPO_ROOT / build.SMOKE_DIR).glob("*.sh"))
        assert smokes
        for smoke in smokes:
            with subtests.test(app=smoke.stem):
                assert smoke.stem in IMAGES
                assert IMAGES[smoke.stem].dockerfile(build.REPO_ROOT).is_file()
