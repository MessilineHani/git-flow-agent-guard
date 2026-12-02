#!/usr/bin/env python3
"""Risk Evaluation Engine - scores change risk and gates auto-merging per SKILL.md matrix.

Exit codes: 0 = auto-merge allowed, 1 = human review required, 2 = setup or input error.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from typing import Any

# Don't leave __pycache__ in the user's project (it would count as a changed file)
sys.dont_write_bytecode = True

# Add lib to path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "lib"))

from guard import (  # noqa: E402
    GuardError,
    auto_merge_allowed,
    branch_names,
    calculate_blast_radius,
    calculate_revert_cost,
    calculate_risk_scores,
    ensure_log_dir,
    get_changed_files,
    get_git_diff_stat,
    load_config,
    resolve_target,
    run_verification_commands,
    verification_allows_merge,
    write_log,
)

STATUS_LABELS = {"pass": "✅ PASS", "fail": "❌ FAIL", "skipped": "⏭ SKIPPED (not configured)"}


def evaluate_diff(target_branch: str | None) -> dict[str, Any]:
    config = load_config()
    main_branch, dev_branch = branch_names(config)
    target = target_branch or dev_branch
    target_ref = resolve_target(target)

    diff_stat = get_git_diff_stat(target_ref)
    changed_files = get_changed_files(target_ref)
    files_changed = len(changed_files)

    dev_risk, main_risk = calculate_risk_scores(files_changed)
    blast_radius = calculate_blast_radius(files_changed)
    revert_cost = calculate_revert_cost(changed_files, config)
    matrix_allows = auto_merge_allowed(dev_risk, blast_radius, revert_cost, target, main_branch)

    verification_results = run_verification_commands(config)
    verification_ok = verification_allows_merge(verification_results)

    result: dict[str, Any] = {
        "target": target,
        "dev_risk_score": dev_risk,
        "main_risk_score": main_risk,
        "blast_radius": blast_radius,
        "revert_cost": revert_cost,
        "auto_merge_dev_allowed": matrix_allows and verification_ok,
        "verification": verification_results,
        "files_changed": files_changed,
        "changed_files": changed_files,
    }

    verification_md = "\n## Verification Results\n"
    if verification_results:
        for name, status in verification_results.items():
            verification_md += f"- **{name}:** {STATUS_LABELS.get(status, status)}\n"
    else:
        verification_md += "- No `verification` section in `.agent-guard.json`\n"
    if any(v == "fail" for v in verification_results.values()):
        verification_md += "\n⚠️ **Auto-merge blocked: verification failed**\n"
    elif not verification_ok:
        verification_md += "\n⚠️ **Auto-merge blocked: no verification commands configured**\n"

    changed_md = "\n".join(f"- `{f}`" for f in changed_files) if changed_files else "No changes"
    decision = "✅ YES" if result["auto_merge_dev_allowed"] else "❌ NO (requires human review)"

    report = f"""# Risk Evaluation Report

## Target Branch
- `{target}` (compared from merge-base with `{target_ref}`)

## Change Metrics
- Files Changed: {files_changed}
- Diff Stat:
```
{diff_stat or "(no changes)"}
```

## Changed Files
{changed_md}

## Risk Scores
- **Dev Risk (1-5):** {dev_risk}
- **Main Risk (1-5):** {main_risk}
- **Blast Radius:** {blast_radius}
- **Revert Cost:** {revert_cost}

## Auto-Merge Decision
- **Auto-merge to `{target}` allowed:** {decision}
{verification_md}
## Decision Matrix Reference (SKILL.md)
| Dev Risk | Blast Radius  | Revert Cost   | Action |
|----------|---------------|---------------|--------|
| 1–3      | ANY           | LOW / MEDIUM  | Auto-merge allowed |
| 1–3      | ANY           | HIGH          | Human review required |
| 4        | LOW           | LOW           | Auto-merge allowed |
| 4        | MEDIUM / HIGH | ANY           | Human review required |
| 4        | ANY           | MEDIUM / HIGH | Human review required |
| 5        | ANY           | ANY           | Human review required |

> **Note:** `{main_branch}` never auto-merges (requires human sign-off, remote CI, release candidate).
> Auto-merge also requires every configured verification command to pass, and at least one to be configured.
"""

    log_path = write_log(ensure_log_dir(), "LAST_RISK_EVALUATION.md", report)

    print(json.dumps(result, indent=2))
    print(f"\nDetailed log written to {log_path}")
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description="Evaluate change risk for auto-merge gating")
    parser.add_argument(
        "--target", default=None, help="Target branch (default: branches.dev from config, else 'dev')"
    )
    args = parser.parse_args()
    try:
        result = evaluate_diff(args.target)
    except GuardError as exc:
        print(f"agent-guard error: {exc}", file=sys.stderr)
        return 2
    return 0 if result["auto_merge_dev_allowed"] else 1


if __name__ == "__main__":
    sys.exit(main())
