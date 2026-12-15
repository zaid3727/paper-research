# paper-research

A Claude Code skill for researching a topic from scientific papers. It shortlists papers by
abstract, then reads every shortlisted paper in full before using it.

## Install on a computer

Needs: Claude Code, Python 3.8+, and git.

macOS / Linux:
```bash
git clone https://github.com/zaid3727/paper-research ~/.claude/skills/paper-research
```

Windows (PowerShell):
```powershell
git clone https://github.com/zaid3727/paper-research "$HOME\.claude\skills\paper-research"
pip install pypdf
```

Optional on macOS / Linux, for better PDF text: `brew install poppler` or
`sudo apt install poppler-utils` (otherwise `pip install pypdf`).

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
