#!/usr/bin/env bash
# paper-research installer: installs or updates the Claude Code skill for the current user.
#   curl -fsSL https://raw.githubusercontent.com/zaid3727/paper-research/main/install.sh | bash
#   ... | bash -s -- --uninstall
# No root needed. Works on any Linux distro and macOS.
set -euo pipefail

REPO_URL="${PAPER_RESEARCH_REPO:-https://github.com/zaid3727/paper-research}"
SKILLS_DIR="${CLAUDE_SKILLS_DIR:-$HOME/.claude/skills}"
DEST="$SKILLS_DIR/paper-research"
BIN_DIR="$HOME/.local/bin"

if [[ -t 1 ]]; then B=$'\033[1m' Y=$'\033[33m' R=$'\033[31m' N=$'\033[0m'; else B= Y= R= N=; fi
say()  { printf '%s==>%s %s\n' "$B" "$N" "$*"; }
warn() { printf '%s!!%s %s\n' "$Y" "$N" "$*"; }
die()  { printf '%sxx%s %s\n' "$R" "$N" "$*" >&2; exit 1; }

if [[ "${1:-}" == "--uninstall" ]]; then
    rm -rf "$DEST"
    [[ -L "$BIN_DIR/papers" ]] && rm -f "$BIN_DIR/papers"
    say "Removed $DEST (cached papers in ~/.cache/papers were kept)."
    exit 0
fi

command -v python3 >/dev/null || die "python3 is required. Install it with your package manager, then re-run."
python3 -c 'import sys; sys.exit(sys.version_info < (3, 8))' || die "Python 3.8 or newer is required."
command -v git >/dev/null || die "git is required. Install it with your package manager, then re-run."

mkdir -p "$SKILLS_DIR"
if [[ -d "$DEST/.git" ]]; then
    say "Updating $DEST"
    git -C "$DEST" pull --ff-only --quiet
elif [[ -e "$DEST" ]]; then
    die "$DEST exists but is not a git checkout. Move it away, then re-run."
else
    say "Installing into $DEST"
    git clone --quiet --depth 1 "$REPO_URL" "$DEST"
fi
chmod +x "$DEST/papers.py"

# `papers` command for use outside Claude Code too.
mkdir -p "$BIN_DIR"
ln -sf "$DEST/papers.py" "$BIN_DIR/papers"
case ":$PATH:" in
    *":$BIN_DIR:"*) ;;
    *) warn "$BIN_DIR is not on your PATH; add it to use the 'papers' command directly." ;;
esac

# PDF text extraction: poppler gives the best results; pypdf is the fallback.
if ! command -v pdftotext >/dev/null && ! python3 -c 'import pypdf' 2>/dev/null; then
    hint="pip install --user pypdf"
    if [[ "$(uname)" == "Darwin" ]]; then
        hint="brew install poppler"
    elif [[ -r /etc/os-release ]]; then
        . /etc/os-release
        case " ${ID:-} ${ID_LIKE:-} " in
            *" debian "*|*" ubuntu "*) hint="sudo apt install poppler-utils" ;;
            *" fedora "*|*" rhel "*)   hint="sudo dnf install poppler-utils" ;;
            *" arch "*)                hint="sudo pacman -S poppler" ;;
            *" suse "*|*" opensuse "*) hint="sudo zypper install poppler-tools" ;;
            *" alpine "*)              hint="sudo apk add poppler-utils" ;;
        esac
    fi
    warn "No PDF text extractor found. arXiv papers still work; for PDF-only papers run:  $hint"
fi

say "Checking the tool"
if python3 "$DEST/papers.py" --max-abstract 1 1706.03762 2>/dev/null | grep -q "Attention Is All You Need"; then
    say "Works."
else
    warn "Self-test could not reach arXiv (offline or firewalled?). The install itself is complete."
fi

say "Done. Restart Claude Code, then type:  /paper-research <your topic>"
