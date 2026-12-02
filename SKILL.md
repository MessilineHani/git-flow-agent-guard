---
name: git-flow-agent-guard
description: Stack-agnostic agent skill enforcing strict branch protection, local CI pre-flight verification, dual-tier risk scoring, atomic release tracking, audit logging, and upstream synchronization mapping. Works with ANY tech stack (Rust, Go, Node, Python, Java, .NET, etc.) — configure your own verification commands in .agent-guard.json.
---

# Git Flow Agent Guard Directive

> **Stack-Agnostic:** This skill does not assume any programming language or framework. The evaluation scripts (`scripts/analyze-pull.py`, `scripts/evaluate-risk.py`) run on Python 3.10+ but analyze YOUR repository using YOUR configured commands. Configure `.agent-guard.json` for your stack.

## 1. Branching & Scope Isolation
- Inspect `.agent-guard.json` at project root for configuration.
- **Strict Prohibition:** NEVER commit or push directly to `main` or `dev`.
- All work MUST originate from `dev`.
- Branch naming format: `<prefix>/<issue-id>-<short-description>` (e.g., `feat/102-auth-middleware`, `fix/404-null-pointer`).

## 2. Dual Audit Logging (`.agent-guard/logs/`)
Maintain two persistent local log files before staging or committing:

1. **`AGENT_CHANGELOG.md` (Functional & Technical Log):**
   - Appends entry detailing: **Intent** (what changed), **Mechanism** (how it works technically), and **Side Effects / Boundaries** (modules touched).

2. **`AGENT_WORKING_TREE.log` (State & Rollback Map):**
   - Appends raw execution snapshot: `Pre-State HEAD`, `Branch`, `Modified Files`, `Stash ID`, `Post-State HEAD`, and exact `Rollback Command`.

## 3. Upstream Pull Synchronization Protocol
When fetching or pulling remote updates (`dev` or peer branches):
1. Execute `python3 scripts/analyze-pull.py --target <branch>` prior to merging/rebasing.
   - Exit `0`: no overlapping files. Exit `1`: overlapping files found, reconcile them. Exit `2`: setup error (no remote, bad branch name). Stop and fix the setup.
2. Review generated `.agent-guard/logs/LAST_PULL_ANALYSIS.md` for interface breaks, schema updates, or overlapping modified files.
3. Apply reconciliation adjustments based on the analysis before proceeding.

## 4. Local CI Pre-Flight Verification
Run configured verification commands from `.agent-guard.json` (`lint`, `typecheck`, `test`, `build`).
- **Hard Blocker:** If ANY check fails, fix the issue locally and re-run. DO NOT push broken code or create pull requests.
- Empty commands are reported as `skipped`, never as passed. If no command is configured, auto-merge is blocked.

## 5. Dual-Tier Risk Review & Conditional Merging
Execute `python3 scripts/evaluate-risk.py --target dev` to evaluate your changes against `dev`. The script evaluates one target per run; run it again with `--target main` before proposing a release.
- Changes are measured from the merge-base with the target, so upstream commits on `dev` are not counted as yours.
- Exit `0`: auto-merge allowed. Exit `1`: human review required. Exit `2`: setup error (missing branch, invalid config). Stop and fix the setup.

### Decision Matrix for Auto-Merging into `dev`
- **Squash and Merge Policy:** All merges to `dev` MUST be squashed into a single commit formatted as: `<type>(<scope>): <summary> (#<issue-id>)`.
- Auto-merge also requires every configured verification command to pass, and at least one to be configured.

| Dev Risk (1-5) | Blast Radius | Revert Cost | Merge Action (`dev`) |
| :--- | :--- | :--- | :--- |
| **1 – 3** | ANY | LOW / MEDIUM | **Auto-Merge Allowed** |
| **1 – 3** | ANY | HIGH | **REQUIRES HUMAN REVIEW** |
| **4** | LOW | LOW | **Auto-Merge Allowed** |
| **4** | MEDIUM / HIGH | ANY | **REQUIRES HUMAN REVIEW** |
| **4** | ANY | MEDIUM / HIGH | **REQUIRES HUMAN REVIEW** |
| **5** | ANY | ANY | **REQUIRES HUMAN REVIEW** |

> **`main` Direct Push Prohibition:** Merging into `main` requires human sign-off, passing remote CI, and promotion via Release Candidate (`release/vX.Y.Z`) or Feature Flags. `evaluate-risk.py --target main` never allows auto-merge.
