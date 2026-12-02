#!/usr/bin/env bash
# git-flow-agent-guard installer
# Usage: curl -fsSL https://raw.githubusercontent.com/MessilineHani/git-flow-agent-guard/main/install.sh | bash
# Or: ./install.sh [--target-dir DIR] [--agent AGENT] [--force]
#
# Set GUARD_SOURCE_DIR=/path/to/checkout to copy files from a local checkout instead of GitHub.

set -euo pipefail

REPO_URL="https://github.com/MessilineHani/git-flow-agent-guard"
RAW_BASE="https://raw.githubusercontent.com/MessilineHani/git-flow-agent-guard/main"
SOURCE_DIR="${GUARD_SOURCE_DIR:-}"
TARGET_DIR="."
AGENT=""
FORCE=0
MARKER="# Git Flow Agent Guard Directive"

usage() {
    cat <<EOF
Usage: $0 [OPTIONS]

Installs git-flow-agent-guard into your project.

Options:
    --target-dir DIR    Target directory (default: current directory)
    --agent AGENT       Agent type: cursor, windsurf, claude, aider, generic (default: generic)
    --force             Overwrite guard scripts that differ from the installed version
    --help              Show this help

Examples:
    $0                          # Install to current dir
    $0 --agent cursor           # Install and append to .cursorrules
    $0 --target-dir ../my-proj  # Install to another project
EOF
}

need_value() {
    if [[ $# -lt 2 || -z "$2" || "$2" == --* ]]; then
        echo "Error: $1 requires a value" >&2
        usage >&2
        exit 1
    fi
}

while [[ $# -gt 0 ]]; do
    case $1 in
        --target-dir)
            need_value "$@"
            TARGET_DIR="$2"
            shift 2
            ;;
        --agent)
            need_value "$@"
            AGENT="$2"
            shift 2
            ;;
        --force)
            FORCE=1
            shift
            ;;
        --help)
            usage
            exit 0
            ;;
        *)
            echo "Unknown option: $1" >&2
            usage >&2
            exit 1
            ;;
    esac
done

TARGET_DIR="$(cd "$TARGET_DIR" && pwd)"
echo "Installing to: $TARGET_DIR"

TMP_DIR="$(mktemp -d)"
trap 'rm -rf "$TMP_DIR"' EXIT

# fetch <repo-relative path> <destination>
fetch() {
    if [[ -n "$SOURCE_DIR" ]]; then
        cp "$SOURCE_DIR/$1" "$2"
    else
        curl -fsSL "$RAW_BASE/$1" -o "$2"
    fi
}

# install_file <repo-relative path> <destination>: never clobbers a differing file without --force
install_file() {
    local src="$1" dest="$2" tmp
    tmp="$TMP_DIR/$(echo "$src" | tr '/' '_')"
    fetch "$src" "$tmp"
    mkdir -p "$(dirname "$dest")"
    if [[ -f "$dest" ]] && ! cmp -s "$tmp" "$dest"; then
        if [[ "$FORCE" -eq 1 ]]; then
            cp "$tmp" "$dest"
            echo "  ✓ ${dest#"$TARGET_DIR"/} (overwritten, --force)"
        else
            echo "  ⚠ ${dest#"$TARGET_DIR"/} exists and differs, skipping (use --force to overwrite)" >&2
        fi
        return 0
    fi
    cp "$tmp" "$dest"
    echo "  ✓ ${dest#"$TARGET_DIR"/}"
}

# append_rules <rules file>: append SKILL.md once, keep existing content
append_rules() {
    local rules="$TARGET_DIR/$1"
    if [[ -f "$rules" ]] && grep -qF "$MARKER" "$rules"; then
        echo "  ⊘ $1 already contains the guard directive, skipping"
        return 0
    fi
    if [[ -s "$rules" ]]; then
        printf '\n---\n' >> "$rules"
    fi
    cat "$TARGET_DIR/SKILL.md" >> "$rules"
    echo "  ✓ Added SKILL.md to $1"
}

FILES=(
    "SKILL.md"
    "SKILL.bootstrap.md"
    "scripts/analyze-pull.py"
    "scripts/evaluate-risk.py"
    "scripts/lib/guard.py"
    ".agent-guard.json.template"
)

mkdir -p "$TARGET_DIR/.agent-guard/logs"
for file in "${FILES[@]}"; do
    install_file "$file" "$TARGET_DIR/$file"
done

if [[ ! -f "$TARGET_DIR/.agent-guard.json" ]]; then
    fetch ".agent-guard.json.template" "$TARGET_DIR/.agent-guard.json"
    echo "  ✓ .agent-guard.json (from template)"
else
    echo "  ⊘ .agent-guard.json (already exists, skipping)"
fi

chmod +x "$TARGET_DIR/scripts/analyze-pull.py" "$TARGET_DIR/scripts/evaluate-risk.py"

# Keep guard logs out of commits
GITIGNORE="$TARGET_DIR/.gitignore"
if ! { [[ -f "$GITIGNORE" ]] && grep -qxF ".agent-guard/logs/" "$GITIGNORE"; }; then
    if [[ -s "$GITIGNORE" && -n "$(tail -c1 "$GITIGNORE")" ]]; then
        echo "" >> "$GITIGNORE"
    fi
    echo ".agent-guard/logs/" >> "$GITIGNORE"
    echo "  ✓ Added .agent-guard/logs/ to .gitignore"
fi

case "$AGENT" in
    cursor)
        append_rules ".cursorrules"
        ;;
    windsurf)
        append_rules ".windsurfrules"
        ;;
    claude)
        # Claude Code loads skills from .claude/skills/<name>/SKILL.md
        install_file "SKILL.md" "$TARGET_DIR/.claude/skills/git-flow-agent-guard/SKILL.md"
        install_file "SKILL.bootstrap.md" "$TARGET_DIR/.claude/skills/git-flow-agent-guard-bootstrap/SKILL.md"
        ;;
    aider)
        echo "For Aider, add to your prompt: 'Read SKILL.md and strictly follow its directives for all git operations.'"
        ;;
    generic|"")
        echo "  ✓ Generic install complete. Read SKILL.md and follow its directives."
        ;;
    *)
        echo "Warning: Unknown agent '$AGENT', using generic install" >&2
        ;;
esac

cat <<EOF

✅ Installation complete!

Next steps:
1. Fill in the verification commands in .agent-guard.json for your stack
   (auto-merge stays blocked until at least one is configured)
2. Make sure a 'dev' branch exists: git branch dev main
3. Run: python3 scripts/evaluate-risk.py --target dev
4. Read SKILL.md for the full agent directive

Repository: $REPO_URL
EOF
