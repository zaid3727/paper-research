# paper-research

A Claude Code skill for researching a topic from scientific papers. It shortlists papers by
abstract, then reads every shortlisted paper in full before using it.

## Install on a computer

Needs: Claude Code, Python 3.8+, and git. Built and tested on Linux (Ubuntu 24.04).

### Linux

```bash
git clone https://github.com/zaid3727/paper-research ~/.claude/skills/paper-research
```

For papers that only exist as PDF, install poppler (gives the best text):

| Distro | Command |
|---|---|
| Ubuntu / Debian / Mint / Pop!_OS | `sudo apt install poppler-utils` |
| Fedora / RHEL / Rocky | `sudo dnf install poppler-utils` |
| Arch / Manjaro / EndeavourOS | `sudo pacman -S poppler` |
| openSUSE | `sudo zypper install poppler-tools` |
| No root access | `pip install --user pypdf` |

### macOS

```bash
git clone https://github.com/zaid3727/paper-research ~/.claude/skills/paper-research
brew install poppler
```

### Windows (PowerShell)

```powershell
git clone https://github.com/zaid3727/paper-research "$HOME\.claude\skills\paper-research"
pip install pypdf
```

Check the install (any OS): `python3 ~/.claude/skills/paper-research/papers.py 1706.03762`
should print the "Attention Is All You Need" abstract.

Restart Claude Code, then type `/paper-research <topic>` or just ask it to research something.

## Update

```bash
git -C ~/.claude/skills/paper-research pull
```

## Phone

Use Remote Control: start or keep a Claude Code session on one of the laptops with Remote
Control on, then open that session from the Claude app on the phone. The skill runs on the laptop.

## Files

- `SKILL.md`: the workflow Claude follows
- `papers.py`: fetches metadata, abstracts and full text (`python3 papers.py -h`)
