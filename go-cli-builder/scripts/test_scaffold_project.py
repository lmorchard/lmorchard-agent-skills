"""End-to-end checks on the scaffold's output, not on the templates' text.

Every assertion here has been a real failure in a freshly scaffolded project:
leftover placeholders, an unstubbed family subcommand, and files that fail
`gofmt`. The build check is opt-in because it downloads modules.
"""

import os
import shutil
import subprocess
import sys

import pytest

sys.path.insert(0, os.path.dirname(__file__))

import scaffold_project  # noqa: E402

PROJECT = "demo-tool"


def _scaffold(tmp_path, **kwargs):
    scaffold_project.scaffold_project(
        PROJECT, str(tmp_path), include_templates=True, **kwargs
    )
    return tmp_path / PROJECT


def _go_files(root):
    return [p for p in root.rglob("*.go")]


pytestmark = pytest.mark.skipif(
    shutil.which("python3") is None, reason="scaffold script needs python3"
)


def test_owner_drives_module_path_and_docker_tags(tmp_path):
    root = _scaffold(tmp_path, owner="ExampleOrg")

    assert "module github.com/ExampleOrg/demo-tool" in (root / "go.mod").read_text()
    for path in _go_files(root):
        assert "github.com/yourusername/" not in path.read_text(), path

    release = (root / ".github/workflows/release.yml").read_text()
    assert "exampleorg/demo-tool:latest" in release
    assert "yourusername/" not in release


def test_module_flag_wins_over_owner(tmp_path):
    root = _scaffold(tmp_path, owner="ignored", module_name="example.com/tools/demo")

    assert "module example.com/tools/demo" in (root / "go.mod").read_text()
    assert (
        "example.com/tools/demo/internal/config" in (root / "cmd/root.go").read_text()
    )


def test_placeholder_module_is_the_documented_fallback(tmp_path):
    root = _scaffold(tmp_path)

    assert "module github.com/yourusername/demo-tool" in (root / "go.mod").read_text()


def test_no_template_placeholders_survive_in_go_sources(tmp_path):
    root = _scaffold(tmp_path, owner="ExampleOrg")

    for path in _go_files(root):
        text = path.read_text()
        assert "{{" not in text, path
        assert "}}" not in text, path


def test_default_template_keeps_its_own_actions(tmp_path):
    root = _scaffold(tmp_path, owner="ExampleOrg")

    body = (root / "internal/templates/default.md").read_text()
    # The output template is data for the generated tool, so its {{ .Title }}
    # actions must survive scaffolding untouched.
    assert "{{ .Title }}" in body
    assert body.startswith("# {{ .Title }}")


def test_validate_auth_stub_is_shipped(tmp_path):
    root = _scaffold(tmp_path, owner="ExampleOrg")

    stub = (root / "cmd/validate_auth.go").read_text()
    assert 'Use:   "validate-auth"' in stub
    assert "rootCmd.AddCommand(validateAuthCmd)" in stub
    assert "demo-tool: validate-auth not implemented yet" in stub


@pytest.mark.skipif(shutil.which("gofmt") is None, reason="gofmt not installed")
@pytest.mark.parametrize("owner", ["ExampleOrg", "zed"])
def test_scaffold_is_gofmt_clean(tmp_path, owner):
    # Two owners on purpose: the module path sorts before third-party imports
    # for "ExampleOrg" and after them for "zed". Sorting the module import into
    # the third-party block makes gofmt rewrite the file for one of them.
    root = _scaffold(tmp_path, owner=owner)

    out = subprocess.run(
        ["gofmt", "-l", "."],
        cwd=root,
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()
    assert out == "", f"gofmt would rewrite with owner={owner}: {out}"


@pytest.mark.skipif(
    os.environ.get("SCAFFOLD_TEST_GO") != "1" or shutil.which("go") is None,
    reason="set SCAFFOLD_TEST_GO=1 with a Go toolchain to build the scaffold",
)
def test_scaffold_builds_and_vet_passes(tmp_path):
    root = _scaffold(tmp_path, owner="ExampleOrg")

    subprocess.run(["go", "mod", "tidy"], cwd=root, check=True)
    subprocess.run(["go", "build", "./..."], cwd=root, check=True)
    subprocess.run(["go", "vet", "./..."], cwd=root, check=True)
