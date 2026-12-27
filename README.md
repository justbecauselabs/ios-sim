# ios-utils

Shared iOS tooling for people and agents working on one Mac.

- [ios-sim](skills/ios-sim/SKILL.md) builds Apple apps and runs iOS simulators
  without agents interfering with each other or exhausting the Mac: a pool of slim
  simulators to reserve and free, limits on builds and boots, and UI helpers.

## Install

Each tool is an agent skill with its scripts beside it. Clone the repository
once, then link its skills into `~/.agents/skills` and `~/.claude/skills`:

```sh
./scripts/link-skills.sh --dry-run   # list what it would link and remove
./scripts/link-skills.sh
```

The links point at the checkout, so `git pull` updates them. The script removes
its own links to skills that are gone, and never replaces a real folder or a link
that points elsewhere. Pass directories as arguments to use those instead.

The scripts also run on their own, from any path. [Setup](skills/ios-sim/references/setup.md)
lists the tools to install and the settings.

## Development

```sh
python3 -m unittest discover -s tests   # stubbed; runs on macOS and Linux
bash tests/smoke.sh                     # real simulator; macOS only
```
