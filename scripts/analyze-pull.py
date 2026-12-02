#!/usr/bin/env python3
"""Upstream Pull Reconciliation Analysis - detects overlapping file conflicts before merge/rebase.

Exit codes: 0 = no overlaps, 1 = overlapping files found, 2 = setup or input error.
"""
from __future__ import annotations

import argparse
import os
import sys

# Don't leave __pycache__ in the user's project (it would count as a changed file)
sys.dont_write_bytecode = True

# Add lib to path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "lib"))

from guard import (  # noqa: E402
    GuardError,
    branch_names,
    ensure_log_dir,
    load_config,
    run_git,
    validate_ref,
    write_log,
)


def analyze(target_branch: str, remote: str = "origin") -> list[str]:
    validate_ref(target_branch)
    try:
        run_git(["remote", "get-url", remote])
    except GuardError as exc:
        raise GuardError(
            f"No '{remote}' remote configured. Add one with: git remote add {remote} <url>"
        ) from exc

    upstream_ref = f"{remote}/{target_branch}"
    try:
        run_git(["fetch", remote, target_branch])
    except GuardError as exc:
        raise GuardError(f"Could not fetch '{target_branch}' from '{remote}': {exc}") from exc

    base_hash = run_git(["merge-base", "HEAD", upstream_ref])
    local_hash = run_git(["rev-parse", "HEAD"])
    upstream_hash = run_git(["rev-parse", upstream_ref])

    local_files = set(run_git(["diff", "--name-only", base_hash, "HEAD"]).splitlines())
    upstream_files = set(run_git(["diff", "--name-only", base_hash, upstream_ref]).splitlines())
    local_files.discard("")
    upstream_files.discard("")

    overlapping = sorted(local_files & upstream_files)

    report = f"""# Upstream Pull Reconciliation Analysis

## Synchronization Metadata
- Local HEAD: `{local_hash[:7]}`
- Upstream (`{upstream_ref}`): `{upstream_hash[:7]}`
- Common Ancestor Base: `{base_hash[:7]}`

## Divergence Metrics
- Local Modified Files: {len(local_files)}
- Upstream Modified Files: {len(upstream_files)}
- **Overlapping/Conflicting Files:** {len(overlapping)}

## Overlapping File Paths
"""
    if overlapping:
        for f in overlapping:
            report += f"- ⚠️ `{f}` (Requires agent reconciliation pass)\n"
    else:
        report += "No file overlaps detected. Clean rebase/merge expected.\n"

    log_path = write_log(ensure_log_dir(), "LAST_PULL_ANALYSIS.md", report)
    print(f"Analysis written to {log_path} | Overlaps: {len(overlapping)}")
    return overlapping


def main() -> int:
    parser = argparse.ArgumentParser(description="Analyze upstream pull for conflicts")
    parser.add_argument(
        "--target", default=None, help="Target branch (default: branches.dev from config, else 'dev')"
    )
    args = parser.parse_args()
    try:
        target = args.target or branch_names(load_config())[1]
        overlapping = analyze(target)
    except GuardError as exc:
        print(f"agent-guard error: {exc}", file=sys.stderr)
        return 2
    return 1 if overlapping else 0


if __name__ == "__main__":
    sys.exit(main())
