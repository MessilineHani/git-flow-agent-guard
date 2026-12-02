"""Tests for install.sh, using GUARD_SOURCE_DIR so no network is needed."""
import os
import shutil
import subprocess
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
MARKER = "# Git Flow Agent Guard Directive"

pytestmark = pytest.mark.skipif(shutil.which("bash") is None, reason="bash not available")


def install(target: Path, *args: str) -> subprocess.CompletedProcess[str]:
    env = {**os.environ, "GUARD_SOURCE_DIR": str(REPO)}
    return subprocess.run(
        ["bash", str(REPO / "install.sh"), "--target-dir", str(target), *args],
        capture_output=True,
        text=True,
        env=env,
    )


def test_claude_installs_skill_directories(tmp_path: Path) -> None:
    proc = install(tmp_path, "--agent", "claude")
    assert proc.returncode == 0, proc.stderr
    main_skill = tmp_path / ".claude/skills/git-flow-agent-guard/SKILL.md"
    bootstrap = tmp_path / ".claude/skills/git-flow-agent-guard-bootstrap/SKILL.md"
    assert main_skill.read_text() == (REPO / "SKILL.md").read_text()
    assert bootstrap.read_text() == (REPO / "SKILL.bootstrap.md").read_text()
    assert not (tmp_path / ".claude/skills/git-flow-agent-guard.md").exists()
    for f in ("scripts/evaluate-risk.py", "scripts/analyze-pull.py", "scripts/lib/guard.py", ".agent-guard.json"):
        assert (tmp_path / f).is_file(), f


def test_gitignore_entry_added_once(tmp_path: Path) -> None:
    (tmp_path / ".gitignore").write_text("node_modules/")  # no trailing newline
    install(tmp_path)
    install(tmp_path)
    lines = (tmp_path / ".gitignore").read_text().splitlines()
    assert lines == ["node_modules/", ".agent-guard/logs/"]


def test_cursor_rules_preserved_and_appended_once(tmp_path: Path) -> None:
    rules = tmp_path / ".cursorrules"
    rules.write_text("Always use tabs.\n")
    assert install(tmp_path, "--agent", "cursor").returncode == 0
    assert install(tmp_path, "--agent", "cursor").returncode == 0
    content = rules.read_text()
    assert content.startswith("Always use tabs.\n")
    assert content.count(MARKER) == 1


def test_existing_differing_script_not_clobbered_without_force(tmp_path: Path) -> None:
    custom = tmp_path / "scripts/lib/guard.py"
    custom.parent.mkdir(parents=True)
    custom.write_text("# my own guard.py\n")
    proc = install(tmp_path)
    assert proc.returncode == 0, proc.stderr
    assert custom.read_text() == "# my own guard.py\n"
    assert "exists and differs" in proc.stderr

    assert install(tmp_path, "--force").returncode == 0
    assert custom.read_text() == (REPO / "scripts/lib/guard.py").read_text()


def test_existing_config_kept(tmp_path: Path) -> None:
    (tmp_path / ".agent-guard.json").write_text('{"mine": true}')
    install(tmp_path)
    assert (tmp_path / ".agent-guard.json").read_text() == '{"mine": true}'


@pytest.mark.parametrize("flag", ["--agent", "--target-dir"])
def test_missing_option_value_is_clear_error(tmp_path: Path, flag: str) -> None:
    proc = subprocess.run(["bash", str(REPO / "install.sh"), flag], capture_output=True, text=True)
    assert proc.returncode == 1
    assert f"{flag} requires a value" in proc.stderr
    assert "unbound variable" not in proc.stderr
