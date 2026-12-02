"""End-to-end tests: run the guard scripts against throwaway git repos."""
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
TEMPLATE = REPO / ".agent-guard.json.template"


def git(cwd: Path, *args: str) -> str:
    result = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, check=True)
    return result.stdout.strip()


def commit_files(cwd: Path, files: dict[str, str], message: str) -> None:
    for name, content in files.items():
        path = cwd / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content)
    git(cwd, "add", "-A")
    git(cwd, "commit", "-qm", message)


def run_script(cwd: Path, name: str, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(cwd / "scripts" / name), *args], cwd=cwd, capture_output=True, text=True
    )


def evaluate(cwd: Path, *args: str) -> tuple[int, dict]:
    proc = run_script(cwd, "evaluate-risk.py", *args)
    assert proc.returncode in (0, 1), proc.stderr
    return proc.returncode, json.loads(proc.stdout.split("\nDetailed log")[0])


def set_verification(cwd: Path, **commands: str) -> None:
    config = json.loads((cwd / ".agent-guard.json").read_text())
    config["verification"].update(commands)
    (cwd / ".agent-guard.json").write_text(json.dumps(config))


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    """A repo on main with a dev branch, guard scripts installed, .agent-guard.json from template."""
    root = tmp_path / "proj"
    root.mkdir()
    git(root, "init", "-q", "-b", "main")
    git(root, "config", "user.email", "test@example.com")
    git(root, "config", "user.name", "Test")
    git(root, "config", "commit.gpgsign", "false")
    shutil.copytree(REPO / "scripts", root / "scripts", ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copy(TEMPLATE, root / ".agent-guard.json")
    (root / ".gitignore").write_text(".agent-guard/logs/\n__pycache__/\n.agent-guard.json\n")
    commit_files(root, {"README.md": "hello\n"}, "init")
    git(root, "branch", "dev")
    git(root, "checkout", "-qb", "feat/1-x", "dev")
    return root


def test_template_flags_ci_migration_compose_high(repo: Path) -> None:
    set_verification(repo, lint_command="true")
    commit_files(
        repo,
        {
            ".github/workflows/ci.yml": "x",
            "migrations/0001_init.py": "x",
            "docker-compose.yml": "x",
        },
        "risky",
    )
    code, result = evaluate(repo, "--target", "dev")
    assert result["revert_cost"] == "HIGH"
    assert result["auto_merge_dev_allowed"] is False
    assert code == 1


def test_small_safe_change_with_passing_checks_allows(repo: Path) -> None:
    set_verification(repo, lint_command="true", test_command="true")
    commit_files(repo, {"src/app.py": "print(1)\n"}, "safe")
    code, result = evaluate(repo, "--target", "dev")
    assert result["auto_merge_dev_allowed"] is True
    assert code == 0


def test_upstream_drift_not_counted(repo: Path) -> None:
    git(repo, "checkout", "-q", "dev")
    commit_files(repo, {f"up{i}.txt": str(i) for i in range(6)}, "upstream")
    git(repo, "checkout", "-q", "feat/1-x")
    commit_files(repo, {"mine.txt": "mine"}, "mine")
    _, result = evaluate(repo, "--target", "dev")
    assert result["changed_files"] == ["mine.txt"]


def test_uncommitted_and_untracked_counted(repo: Path) -> None:
    (repo / "README.md").write_text("changed\n")
    (repo / "new.txt").write_text("new\n")
    _, result = evaluate(repo, "--target", "dev")
    assert result["changed_files"] == ["README.md", "new.txt"]


def test_missing_target_branch_exits_2_cleanly(repo: Path) -> None:
    proc = run_script(repo, "evaluate-risk.py", "--target", "nope")
    assert proc.returncode == 2
    assert "Traceback" not in proc.stderr
    assert "Branch 'nope' not found" in proc.stderr


def test_target_injection_rejected(repo: Path) -> None:
    for script in ("evaluate-risk.py", "analyze-pull.py"):
        proc = run_script(repo, script, "--target", "dev; touch PWNED #")
        assert proc.returncode == 2
        assert "Invalid branch name" in proc.stderr
    assert not (repo / "PWNED").exists()


def test_empty_verification_reported_skipped_and_blocks(repo: Path) -> None:
    commit_files(repo, {"src/app.py": "x"}, "safe")
    code, result = evaluate(repo, "--target", "dev")
    assert set(result["verification"].values()) == {"skipped"}
    assert result["auto_merge_dev_allowed"] is False
    assert code == 1
    report = (repo / ".agent-guard/logs/LAST_RISK_EVALUATION.md").read_text()
    assert "SKIPPED" in report
    assert "PASS" not in report
    assert "no verification commands configured" in report


def test_failing_verification_blocks(repo: Path) -> None:
    set_verification(repo, lint_command="true", test_command="exit 1")
    commit_files(repo, {"src/app.py": "x"}, "safe")
    _, result = evaluate(repo, "--target", "dev")
    assert result["verification"]["test_command"] == "fail"
    assert result["auto_merge_dev_allowed"] is False


def test_guard_logs_never_counted(repo: Path) -> None:
    (repo / ".gitignore").write_text("")  # simulate a project that forgot to ignore logs
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "unignore")
    evaluate(repo, "--target", "dev")  # writes a log
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "commit logs")
    _, result = evaluate(repo, "--target", "dev")
    assert not any(f.startswith(".agent-guard/") for f in result["changed_files"])


def test_no_bytecode_left_in_project(repo: Path) -> None:
    (repo / ".gitignore").write_text(".agent-guard/logs/\n.agent-guard.json\n")  # no __pycache__ rule
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "gitignore")
    evaluate(repo, "--target", "dev")
    _, result = evaluate(repo, "--target", "dev")
    assert not list(repo.rglob("__pycache__"))
    assert result["changed_files"] == [".gitignore"]


def test_default_target_from_config(repo: Path) -> None:
    git(repo, "branch", "develop", "dev")
    config = json.loads((repo / ".agent-guard.json").read_text())
    config["branches"]["dev"] = "develop"
    (repo / ".agent-guard.json").write_text(json.dumps(config))
    _, result = evaluate(repo)
    assert result["target"] == "develop"


def test_main_target_never_allows(repo: Path) -> None:
    set_verification(repo, lint_command="true")
    code, result = evaluate(repo, "--target", "main")
    assert result["auto_merge_dev_allowed"] is False
    assert code == 1


class TestAnalyzePull:
    @pytest.fixture
    def with_remote(self, repo: Path, tmp_path: Path) -> Path:
        remote = tmp_path / "remote.git"
        git(tmp_path, "init", "-q", "--bare", str(remote))
        git(repo, "remote", "add", "origin", str(remote))
        git(repo, "push", "-q", "origin", "dev")
        return remote

    def test_no_remote_exits_2(self, repo: Path) -> None:
        proc = run_script(repo, "analyze-pull.py", "--target", "dev")
        assert proc.returncode == 2
        assert "No 'origin' remote" in proc.stderr
        assert "Traceback" not in proc.stderr

    def test_no_overlap_exits_0(self, repo: Path, with_remote: Path) -> None:
        commit_files(repo, {"mine.txt": "x"}, "mine")
        proc = run_script(repo, "analyze-pull.py", "--target", "dev")
        assert proc.returncode == 0, proc.stderr
        assert "Overlaps: 0" in proc.stdout

    def test_overlap_exits_1(self, repo: Path, with_remote: Path) -> None:
        git(repo, "checkout", "-q", "dev")
        commit_files(repo, {"README.md": "upstream\n"}, "upstream")
        git(repo, "push", "-q", "origin", "dev")
        git(repo, "checkout", "-q", "feat/1-x")
        commit_files(repo, {"README.md": "mine\n"}, "mine")
        proc = run_script(repo, "analyze-pull.py", "--target", "dev")
        assert proc.returncode == 1, proc.stderr
        assert "Overlaps: 1" in proc.stdout
