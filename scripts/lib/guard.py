"""Shared utilities for git-flow-agent-guard scripts."""
from __future__ import annotations

import fnmatch
import json
import subprocess
from pathlib import Path, PurePosixPath
from typing import Any

LOG_ROOT = ".agent-guard"

# Built-in revert-cost patterns. User patterns in .agent-guard.json are merged
# with these unless "risk": {"use_default_patterns": false} is set.
DEFAULT_REVERT_COST_PATTERNS: dict[str, list[str]] = {
    "HIGH": [
        # Database
        "*migration*", "schema", "schema.*", "*.sql", "*.prisma",
        # Interfaces
        "*.proto",
        # Infrastructure and CI/CD
        "docker-compose*", "compose.yaml", "compose.yml",
        ".github/workflows/*", "terraform/*", "*.tf",
        "kubernetes/*", "k8s/*", "helm/*",
        # Lockfiles and dependency manifests
        "package-lock.json", "yarn.lock", "pnpm-lock.yaml", "bun.lockb",
        "Cargo.lock", "go.sum", "go.mod",
        "requirements*.txt", "pyproject.toml", "Pipfile.lock", "poetry.lock", "uv.lock",
        "pom.xml", "build.gradle*", "*.csproj",
        "composer.lock", "Gemfile.lock", "mix.lock", "rebar.lock",
    ],
    "MEDIUM": [
        "config*", "settings*", "*.yaml", "*.yml", "*.toml", "*.ini",
        ".env*", "Dockerfile*", ".dockerignore", ".gitignore", ".editorconfig",
        "Makefile*", "*.mk",
    ],
}

class GuardError(Exception):
    """A setup or input problem the user must fix. Scripts exit 2 on it."""


def run_git(args: list[str]) -> str:
    """Run a git command without a shell and return stripped stdout."""
    try:
        result = subprocess.run(["git", *args], capture_output=True, text=True)
    except FileNotFoundError as exc:
        raise GuardError("git is not installed or not on PATH") from exc
    if result.returncode != 0:
        detail = result.stderr.strip().splitlines()
        reason = detail[-1] if detail else f"exit code {result.returncode}"
        raise GuardError(f"git {' '.join(args)} failed: {reason}")
    return result.stdout.strip()


def run_shell(cmd: str) -> bool:
    """Run a user-configured verification command through the shell. Return success."""
    result = subprocess.run(cmd, shell=True, capture_output=True, text=True)
    return result.returncode == 0


def ensure_log_dir() -> Path:
    """Ensure .agent-guard/logs exists and return Path."""
    log_dir = Path(LOG_ROOT) / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    return log_dir


def load_config() -> dict[str, Any]:
    """Load .agent-guard.json from repo root."""
    config_path = Path(".agent-guard.json")
    if not config_path.exists():
        return {}
    try:
        with open(config_path, encoding="utf-8") as f:
            data = json.load(f)
    except json.JSONDecodeError as exc:
        raise GuardError(f".agent-guard.json is not valid JSON: {exc}") from exc
    if not isinstance(data, dict):
        raise GuardError(".agent-guard.json must contain a JSON object")
    return data


def branch_names(config: dict[str, Any]) -> tuple[str, str]:
    """Return (main_branch, dev_branch) from config, with defaults."""
    branches = config.get("branches", {})
    return branches.get("main", "main"), branches.get("dev", "dev")


def validate_ref(name: str) -> str:
    """Reject anything that is not a valid branch name. Return the name."""
    if not name or name.startswith("-"):
        raise GuardError(f"Invalid branch name: {name!r}")
    try:
        run_git(["check-ref-format", "--branch", name])
    except GuardError as exc:
        raise GuardError(f"Invalid branch name: {name!r}") from exc
    return name


def _ref_exists(ref: str) -> bool:
    try:
        run_git(["rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}"])
        return True
    except GuardError:
        return False


def resolve_target(name: str) -> str:
    """Return a ref for the target branch: local branch first, then origin/<name>."""
    validate_ref(name)
    if _ref_exists(name):
        return name
    if _ref_exists(f"origin/{name}"):
        return f"origin/{name}"
    raise GuardError(
        f"Branch '{name}' not found locally or on origin. "
        f"Create it first, for example: git branch {name} main"
    )


def merge_base(target_ref: str) -> str:
    """Return the merge-base of HEAD and the target ref."""
    try:
        return run_git(["merge-base", target_ref, "HEAD"])
    except GuardError as exc:
        raise GuardError(f"No common history between HEAD and '{target_ref}'") from exc


def _is_guard_path(path: str) -> bool:
    return PurePosixPath(path).parts[:1] == (LOG_ROOT,)


def get_git_diff_stat(target_ref: str) -> str:
    """Diff stat of the working tree against the merge-base with the target."""
    return run_git(["diff", merge_base(target_ref), "--stat", "--", ".", f":(exclude){LOG_ROOT}"])


def get_changed_files(target_ref: str) -> list[str]:
    """Files changed since the merge-base with the target, plus untracked files.

    Upstream changes on the target branch are not counted. Files under
    .agent-guard/ are never counted.
    """
    tracked = run_git(["diff", "--name-only", merge_base(target_ref)]).splitlines()
    untracked = run_git(["ls-files", "--others", "--exclude-standard"]).splitlines()
    files = {f for f in tracked + untracked if f and not _is_guard_path(f)}
    return sorted(files)


def _matches(path: str, pattern: str) -> bool:
    """Match a pattern against the full path, any path part, or a directory prefix."""
    if fnmatch.fnmatch(path, pattern):
        return True
    parts = PurePosixPath(path).parts
    if any(fnmatch.fnmatch(part, pattern) for part in parts):
        return True
    # A bare directory pattern such as "terraform" or ".github/workflows"
    # also matches everything below it.
    prefix = pattern.rstrip("/")
    return bool(prefix) and path.startswith(prefix + "/")


def revert_cost_patterns(config: dict[str, Any]) -> dict[str, list[str]]:
    """Merge built-in patterns with the user's patterns (union, order kept)."""
    risk = config.get("risk", {})
    user = risk.get("revert_cost_patterns", {})
    use_defaults = risk.get("use_default_patterns", True)
    merged: dict[str, list[str]] = {}
    for level in ("HIGH", "MEDIUM"):
        base = list(DEFAULT_REVERT_COST_PATTERNS[level]) if use_defaults else []
        for pattern in user.get(level, []):
            if pattern not in base:
                base.append(pattern)
        merged[level] = base
    return merged


def calculate_revert_cost(changed_files: list[str], config: dict[str, Any]) -> str:
    """Calculate revert cost based on file patterns."""
    patterns = revert_cost_patterns(config)
    for level in ("HIGH", "MEDIUM"):
        for f in changed_files:
            if any(_matches(f, p) for p in patterns[level]):
                return level
    return "LOW"


def calculate_risk_scores(files_changed: int) -> tuple[int, int]:
    """Calculate dev_risk and main_risk from file count."""
    dev_risk = min(5, max(1, files_changed // 3 + 1))
    main_risk = min(5, dev_risk + 1)
    return dev_risk, main_risk


def calculate_blast_radius(files_changed: int) -> str:
    """Calculate blast radius from file count."""
    if files_changed > 10:
        return "HIGH"
    if files_changed > 4:
        return "MEDIUM"
    return "LOW"


def auto_merge_allowed(
    dev_risk: int, blast_radius: str, revert_cost: str, target_branch: str, main_branch: str = "main"
) -> bool:
    """Decision matrix (SKILL.md section 5).

    - main never auto-merges.
    - Risk 1-3: allowed unless revert cost is HIGH.
    - Risk 4: allowed only with LOW blast radius and LOW revert cost.
    - Risk 5: never.
    """
    if target_branch in (main_branch, f"origin/{main_branch}"):
        return False
    if dev_risk <= 3:
        return revert_cost != "HIGH"
    if dev_risk == 4:
        return blast_radius == "LOW" and revert_cost == "LOW"
    return False


def write_log(log_dir: Path, filename: str, content: str) -> Path:
    """Write log file and return path."""
    log_path = log_dir / filename
    with open(log_path, "w", encoding="utf-8") as f:
        f.write(content)
    return log_path


def run_verification_commands(config: dict[str, Any]) -> dict[str, str]:
    """Run configured verification commands. Each result is "pass", "fail" or "skipped"."""
    verification = config.get("verification", {})
    results: dict[str, str] = {}
    for name, cmd in verification.items():
        if not cmd or not str(cmd).strip():
            results[name] = "skipped"
        else:
            results[name] = "pass" if run_shell(str(cmd)) else "fail"
    return results


def verification_allows_merge(results: dict[str, str]) -> bool:
    """False if any check failed, or if no check was configured at all."""
    if any(v == "fail" for v in results.values()):
        return False
    return any(v == "pass" for v in results.values())
