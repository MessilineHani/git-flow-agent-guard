---
name: git-flow-agent-guard-bootstrap
description: Zero-config bootstrap for git-flow-agent-guard. Run this FIRST, then switch to the main skill. No technical knowledge required.
---

# Git Flow Agent Guard — Bootstrap Skill

> **Run this skill once.** It sets up the guard for YOUR project with YOUR stack. Then remove this skill and keep the main `git-flow-agent-guard` skill.

---

## Bootstrap Directive

### 1. Install the Guard (if needed)
If `scripts/evaluate-risk.py` already exists in the project root, skip to step 2.

Otherwise run the installer for the user's agent. The installer never overwrites existing agent rules; it appends the guard directive once.

| Agent | Command |
|-------|---------|
| **Cursor** | `curl -fsSL https://raw.githubusercontent.com/MessilineHani/git-flow-agent-guard/main/install.sh \| bash -s -- --agent cursor` |
| **Windsurf** | `curl -fsSL https://raw.githubusercontent.com/MessilineHani/git-flow-agent-guard/main/install.sh \| bash -s -- --agent windsurf` |
| **Claude Code** | `curl -fsSL https://raw.githubusercontent.com/MessilineHani/git-flow-agent-guard/main/install.sh \| bash -s -- --agent claude` |
| **Other** | `curl -fsSL https://raw.githubusercontent.com/MessilineHani/git-flow-agent-guard/main/install.sh \| bash -s -- --agent generic` |

### 2. Detect User's Stack
Ask the user **once**:

> "What's your primary tech stack? Pick one:"
> - Rust
> - Go
> - Node.js / TypeScript
> - Python
> - Java (Maven/Gradle)
> - .NET
> - Other / Monorepo

### 3. Configure `.agent-guard.json` FOR THEM
Open `.agent-guard.json` in their project root and **fill in the 4 commands** from the table below matching their stack. Do NOT use this repo's commands. Leave a command as `""` if the project has no such step; empty commands are reported as skipped.

| Stack | `lint_command` | `typecheck_command` | `test_command` | `build_command` |
|-------|----------------|---------------------|----------------|-----------------|
| **Rust** | `cargo clippy -- -D warnings` | `cargo check` | `cargo test` | `cargo build --release` |
| **Go** | `golangci-lint run` | `go vet ./...` | `go test ./...` | `go build ./...` |
| **Node/TS** | `eslint .` | `tsc --noEmit` | `vitest run` | `npm run build` |
| **Python** | `ruff check .` | `mypy .` | `pytest` | `python3 -m compileall -q -x '(^\|/)(\.venv\|venv\|node_modules)/' .` |
| **Java (Maven)** | `mvn checkstyle:check` | `mvn compile` | `mvn test` | `mvn package -DskipTests` |
| **.NET** | `dotnet format --verify-no-changes` | `dotnet build --no-restore` | `dotnet test --no-build` | `dotnet publish -c Release` |
| **Monorepo (Turborepo/Nx)** | `turbo run lint` | `turbo run typecheck` | `turbo run test` | `turbo run build` |

> **If "Other":** Ask the user for their 4 commands and write them in.

### 4. Make Sure `dev` Exists
The guard compares work against a `dev` branch. Create it locally if it is missing:
```bash
git rev-parse --verify dev || git branch dev main
```
Ask the user before pushing it (`git push -u origin dev`).

### 5. Verify Setup
Run once to confirm:
```bash
python3 scripts/evaluate-risk.py --target dev
```
- It prints JSON. On a clean tree `auto_merge_dev_allowed` is `true` when at least one verification command is configured and passes.
- If every command is empty, `auto_merge_dev_allowed` is `false` on purpose. Go back to step 3.
- If it prints `agent-guard error: ...` (exit code 2), fix the problem it names and run it again.

### 6. Handoff
Tell the user:
> "✅ Setup complete. The main `git-flow-agent-guard` skill is installed and active. You can now remove this bootstrap skill."

Where to remove it:
- **Claude Code:** delete `.claude/skills/git-flow-agent-guard-bootstrap/`
- **All agents:** delete `SKILL.bootstrap.md` from the project root

---

## What This Bootstrap Does NOT Do
- ❌ Does NOT modify your source code
- ❌ Does NOT require Python in YOUR project (only Python 3.10+ to run the guard scripts)
- ❌ Does NOT commit or push anything
- ❌ Does NOT overwrite your existing `.cursorrules` / `.windsurfrules`

## What the Main Skill DOES
After bootstrap, the main `git-flow-agent-guard` skill enforces:
1. Branch protection (no direct pushes to main/dev)
2. Dual audit logging (CHANGELOG + WORKING_TREE.log)
3. Upstream conflict detection before merge
4. **Your configured** lint/typecheck/test/build before PR
5. Risk-gated auto-merge to dev
