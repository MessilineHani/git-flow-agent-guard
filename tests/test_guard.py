"""Unit tests for git-flow-agent-guard shared utilities."""
import json
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts", "lib"))

from guard import (  # noqa: E402
    DEFAULT_REVERT_COST_PATTERNS,
    GuardError,
    auto_merge_allowed,
    branch_names,
    calculate_blast_radius,
    calculate_revert_cost,
    calculate_risk_scores,
    ensure_log_dir,
    load_config,
    run_git,
    run_shell,
    run_verification_commands,
    validate_ref,
    verification_allows_merge,
    write_log,
)

NO_DEFAULTS = {"risk": {"use_default_patterns": False}}


class TestCalculateRiskScores:
    def test_low_risk_few_files(self):
        assert calculate_risk_scores(1) == (1, 2)

    def test_medium_risk(self):
        assert calculate_risk_scores(6) == (3, 4)

    def test_high_risk_many_files(self):
        assert calculate_risk_scores(15) == (5, 5)

    def test_risk_bounds(self):
        assert calculate_risk_scores(0)[0] == 1
        assert calculate_risk_scores(100) == (5, 5)


class TestCalculateBlastRadius:
    def test_low_blast_radius(self):
        assert calculate_blast_radius(1) == "LOW"
        assert calculate_blast_radius(4) == "LOW"

    def test_medium_blast_radius(self):
        assert calculate_blast_radius(5) == "MEDIUM"
        assert calculate_blast_radius(10) == "MEDIUM"

    def test_high_blast_radius(self):
        assert calculate_blast_radius(11) == "HIGH"
        assert calculate_blast_radius(50) == "HIGH"


class TestAutoMergeAllowed:
    @pytest.mark.parametrize("risk", [1, 2, 3])
    @pytest.mark.parametrize("revert", ["LOW", "MEDIUM"])
    def test_risk_1_3_allows_unless_high_revert(self, risk, revert):
        assert auto_merge_allowed(risk, "MEDIUM", revert, "dev") is True

    @pytest.mark.parametrize("risk", [1, 2, 3])
    def test_risk_1_3_high_revert_blocks(self, risk):
        assert auto_merge_allowed(risk, "LOW", "HIGH", "dev") is False

    def test_risk_4_low_low_allows(self):
        assert auto_merge_allowed(4, "LOW", "LOW", "dev") is True

    @pytest.mark.parametrize("blast,revert", [("MEDIUM", "LOW"), ("HIGH", "LOW"), ("LOW", "MEDIUM"), ("LOW", "HIGH")])
    def test_risk_4_otherwise_blocks(self, blast, revert):
        assert auto_merge_allowed(4, blast, revert, "dev") is False

    def test_risk_5_always_blocks(self):
        assert auto_merge_allowed(5, "LOW", "LOW", "dev") is False

    def test_main_never_allows(self):
        assert auto_merge_allowed(1, "LOW", "LOW", "main") is False
        assert auto_merge_allowed(1, "LOW", "LOW", "origin/main") is False

    def test_custom_main_branch_name(self):
        assert auto_merge_allowed(1, "LOW", "LOW", "trunk", main_branch="trunk") is False
        assert auto_merge_allowed(1, "LOW", "LOW", "main", main_branch="trunk") is True


class TestCalculateRevertCost:
    @pytest.mark.parametrize(
        "path",
        [
            ".github/workflows/ci.yml",
            "migrations/0001_init.py",
            "db/migrations/001.rb",
            "docker-compose.yml",
            "schema.prisma",
            "db/seed.sql",
            "terraform/main.tf",
            "package-lock.json",
            "requirements-dev.txt",
        ],
    )
    def test_defaults_flag_high(self, path):
        assert calculate_revert_cost([path], {}) == "HIGH"

    @pytest.mark.parametrize("path", ["settings.py", "config/app.py", ".env", "Dockerfile", "app.yaml"])
    def test_defaults_flag_medium(self, path):
        assert calculate_revert_cost([path], {}) == "MEDIUM"

    def test_low_cost_default(self):
        assert calculate_revert_cost(["src/main.py"], {}) == "LOW"
        assert calculate_revert_cost([], {}) == "LOW"

    def test_user_patterns_merge_with_defaults(self):
        config = {"risk": {"revert_cost_patterns": {"HIGH": ["db/seeds/*"], "MEDIUM": []}}}
        assert calculate_revert_cost(["db/seeds/users.json"], config) == "HIGH"
        assert calculate_revert_cost([".github/workflows/ci.yml"], config) == "HIGH"

    def test_defaults_opt_out(self):
        assert calculate_revert_cost([".github/workflows/ci.yml"], NO_DEFAULTS) == "LOW"

    def test_bare_directory_pattern_matches_children(self):
        config = {"risk": {"use_default_patterns": False, "revert_cost_patterns": {"HIGH": [".github/workflows"]}}}
        assert calculate_revert_cost([".github/workflows/ci.yml"], config) == "HIGH"

    def test_high_priority_over_medium(self):
        config = {"risk": {"use_default_patterns": False, "revert_cost_patterns": {"HIGH": ["*.sql"], "MEDIUM": ["*.sql"]}}}
        assert calculate_revert_cost(["data.sql"], config) == "HIGH"

    def test_default_lists_not_mutated(self):
        before = {k: list(v) for k, v in DEFAULT_REVERT_COST_PATTERNS.items()}
        calculate_revert_cost(["x"], {"risk": {"revert_cost_patterns": {"HIGH": ["new*"]}}})
        assert before == DEFAULT_REVERT_COST_PATTERNS


class TestCommands:
    def test_run_shell(self):
        assert run_shell("true") is True
        assert run_shell("exit 1") is False

    def test_run_git_success(self):
        assert run_git(["--version"]).startswith("git version")

    def test_run_git_failure_raises_guard_error(self):
        with pytest.raises(GuardError):
            run_git(["no-such-subcommand"])


class TestValidateRef:
    @pytest.mark.parametrize("name", ["dev", "feat/1-x", "release/v1.2.3"])
    def test_valid(self, name):
        assert validate_ref(name) == name

    @pytest.mark.parametrize("name", ["", "dev; touch PWNED #", "a..b", "-rf", "x y", "a~b", "a:b"])
    def test_invalid(self, name):
        with pytest.raises(GuardError):
            validate_ref(name)


class TestLogsAndConfig:
    def test_ensure_log_dir(self, tmp_path, monkeypatch):
        monkeypatch.chdir(tmp_path)
        log_dir = ensure_log_dir()
        assert log_dir.is_dir()
        assert log_dir.parts[-2:] == (".agent-guard", "logs")

    def test_write_log(self, tmp_path, monkeypatch):
        monkeypatch.chdir(tmp_path)
        path = write_log(ensure_log_dir(), "TEST.md", "# Test\n\nContent")
        assert path.read_text() == "# Test\n\nContent"

    def test_load_existing(self, tmp_path, monkeypatch):
        monkeypatch.chdir(tmp_path)
        (tmp_path / ".agent-guard.json").write_text(json.dumps({"test": "value"}))
        assert load_config() == {"test": "value"}

    def test_missing_returns_empty(self, tmp_path, monkeypatch):
        monkeypatch.chdir(tmp_path)
        assert load_config() == {}

    def test_invalid_json_raises_guard_error(self, tmp_path, monkeypatch):
        monkeypatch.chdir(tmp_path)
        (tmp_path / ".agent-guard.json").write_text("{not json")
        with pytest.raises(GuardError):
            load_config()

    def test_branch_names(self):
        assert branch_names({}) == ("main", "dev")
        assert branch_names({"branches": {"main": "trunk", "dev": "develop"}}) == ("trunk", "develop")


class TestVerification:
    def test_statuses(self):
        results = run_verification_commands(
            {"verification": {"lint_command": "true", "test_command": "exit 1", "build_command": "  "}}
        )
        assert results == {"lint_command": "pass", "test_command": "fail", "build_command": "skipped"}

    def test_allows_merge_when_configured_and_passing(self):
        assert verification_allows_merge({"lint_command": "pass", "test_command": "skipped"}) is True

    def test_blocks_on_failure(self):
        assert verification_allows_merge({"lint_command": "pass", "test_command": "fail"}) is False

    def test_blocks_when_nothing_configured(self):
        assert verification_allows_merge({"lint_command": "skipped", "test_command": "skipped"}) is False
        assert verification_allows_merge({}) is False
