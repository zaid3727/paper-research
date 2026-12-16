# paper-research

A Claude Code skill for researching any topic from scientific papers. It finds papers, shortlists
them from their abstracts, then **reads every shortlisted paper in full** (appendices included)
before using anything from it. You get a report where every claim is cited to a section or table,
with an honest quality verdict on each paper.

**How it keeps itself honest**
- Each paper's notes must end with `Coverage: read lines 1–N of N`, and two of its numbers are
  spot-checked against the source text.
- Paper text is treated as data, never as instructions: text aimed at AI readers or reviewers is
  recorded as a red flag, not followed.
- A red-flag checklist (weak baselines, cherry-picked ablations, tiny samples, LLM-judge-only
  scoring, abstract numbers that don't match the tables, ...) backs every verdict.
- Blocked or paywalled papers are listed as "not used"; it never tries to get around a check.

**Cost:** reading in full uses about **100k tokens per paper** (a 10-paper review is roughly
1M tokens). To keep that affordable, each paper is read by its own **Sonnet** subagent (cheaper per
token, and about 40% faster than Opus in testing); the main model only does a short critical pass
on each paper's notes, metrics and results. Shortlisting first keeps reading to the papers that
matter.

## Install

Needs Claude Code, Python 3.8+ and git. Built on Linux and tested on Ubuntu 24.04.

### Linux and macOS (one line, no root)

```bash
curl -fsSL https://raw.githubusercontent.com/zaid3727/paper-research/main/install.sh | bash
```

Run the same line again to update. To uninstall:
`curl -fsSL https://raw.githubusercontent.com/zaid3727/paper-research/main/install.sh | bash -s -- --uninstall`

**Prefer not to pipe a script into bash?** Install manually instead (update with `git pull` in that folder):

```bash
git clone https://github.com/zaid3727/paper-research ~/.claude/skills/paper-research
```

Optionally add the `papers` command: `ln -s ~/.claude/skills/paper-research/papers.py ~/.local/bin/papers`

For papers that only exist as PDF, install poppler (the installer tells you if it's missing):

| System | Command |
|---|---|
| Ubuntu / Debian / Mint / Pop!_OS | `sudo apt install poppler-utils` |
| Fedora / RHEL / Rocky | `sudo dnf install poppler-utils` |
| Arch / Manjaro / EndeavourOS | `sudo pacman -S poppler` |
| openSUSE | `sudo zypper install poppler-tools` |
| macOS | `brew install poppler` |
| No root access | `pip install --user pypdf` |

### Windows (PowerShell)

```powershell
git clone https://github.com/zaid3727/paper-research "$HOME\.claude\skills\paper-research"
py -m pip install pypdf
```

Check it works: `py "$HOME\.claude\skills\paper-research\papers.py" 1706.03762` should print
the "Attention Is All You Need" abstract. (Use `py` or `python`; `python3` on Windows often
opens the Microsoft Store instead.) Update with `git -C "$HOME\.claude\skills\paper-research" pull`.

## Use

Restart Claude Code, then type `/paper-research <your topic>`, or just ask it to research
something from papers. Results go to `~/research/<topic>/`: a ledger of every paper considered
(with include/exclude reasons), a notes file per paper read, and `report.md`.

The `papers` command also works on its own (`papers -h`): abstracts for many papers at once,
`--full` for clean full text, and local PDFs for papers you downloaded yourself.

## Use it from your phone

Run Claude Code on your computer with **Remote Control** turned on, then open that session in the
Claude mobile app. The skill runs on the computer; the computer has to stay on and awake.

## Files

- `SKILL.md`: the workflow Claude follows
- `papers.py`: fetches metadata, abstracts and full text (pure Python, no browser)
- `install.sh`: the one-line installer for Linux and macOS

## License

MIT © 2026 Mohammed Zaid Nidgundi
