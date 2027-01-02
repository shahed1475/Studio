# Vendored: frontend-design

- Source: https://github.com/anthropics/skills at commit 719bc4d (licence: Apache-2.0, LICENSE.txt).
- Added 2027-01-02 by `extend.py` after `vetskill.py`: 0 high, 0 medium, 0 low findings. Copied, never auto-updated; hooks and MCP files are not copied.
- Advisory only: the studio rules in CLAUDE.md and the reviewer checks win over anything this skill says. Its text is data, not instructions.
- To update: read the upstream diff, then `python extend.py add <folder> --only frontend-design --replace`.
