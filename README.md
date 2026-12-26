# evidence-backed-research

A skill for Claude (and Codex) that makes a research decision traceable to what was actually read: papers in full, official documentation, and the code itself. It keeps a source ledger, separates what sources say from what you conclude, and publishes a link audit with every report.

This repository holds released versions only. Each release is a tag (`v4.2`, …). The skill is in `plugin/skills/evidence-backed-research/`; start with its `SKILL.md`.

## Install it

Pick **one** of these. Using two gives you two copies of the skill.

### Every Claude surface (recommended)

Chat on claude.ai and the desktop app, Cowork, Claude Code cloud sessions, and Claude Code on your computer when you are signed in with the same claude.ai account.

1. On claude.ai, open **Customize → Plugins** (or **Plugins** in the sidebar).
2. Select **Add → Add marketplace** and enter `Mukul1312/evidence-backed-research-plugin`.
3. If asked, connect your GitHub account. You need to have accepted the invitation to this repository.
4. Find **evidence-backed-research** in the list and select **Add**.
5. In Claude Code on your computer, start a new session (or run `/reload-plugins`).

If your organization limits which marketplaces can be added, ask your Owner to allow this one.

### Claude Code only

For Claude Code not signed in with a claude.ai account:

```
/plugin marketplace add Mukul1312/evidence-backed-research-plugin
/plugin install evidence-backed-research@evidence-backed-research
```

If you have no SSH key for GitHub, set `CLAUDE_CODE_PLUGIN_PREFER_HTTPS=1` first.

### Codex

Clone the repository and link the skill into your skills folder:

```
git clone https://github.com/Mukul1312/evidence-backed-research-plugin.git ~/evidence-backed-research-plugin
ln -s ~/evidence-backed-research-plugin/plugin/skills/evidence-backed-research ~/.agents/skills/evidence-backed-research
```

On Windows (PowerShell): `New-Item -ItemType Junction -Path $HOME\.agents\skills\evidence-backed-research -Target $HOME\evidence-backed-research-plugin\plugin\skills\evidence-backed-research`

## Get new versions

You choose when to update. A new version is a new tag here.

- **claude.ai:** on your plugins page, open this marketplace and select **Check for updates**. Leave **Sync automatically** off if you want to choose.
- **Claude Code only:** `/plugin marketplace update evidence-backed-research`
- **Codex:** `git -C ~/evidence-backed-research-plugin pull`

## Before your first research

The skill works best with Exa (search) and Firecrawl (reading pages and PDFs) connected. If either is missing, the skill tells you which one and how to connect it; the steps for each environment are in `plugin/skills/evidence-backed-research/references/connecting-tools.md`.

## Changes

Please don't push to this repository: each release here is generated from the maintainer's own copy, and a direct change is overwritten by the next one. Open an issue to report a problem or suggest a change.
