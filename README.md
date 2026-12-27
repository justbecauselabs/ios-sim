# ios-utils

Shared iOS tooling for people and agents working on one Mac.

- [ios-sim](skills/ios-sim/SKILL.md) builds Apple apps and runs iOS simulators
  without agents starving each other: one build slot, a simulator cap with a
  memory check, a simulator per checkout, UI driving, and cleanup.

## Install

Each tool is an agent skill with its scripts beside it. Link it into your
agent's skills folder, and `git pull` updates it:

```sh
git clone https://github.com/justbecauselabs/ios-utils
ln -s "$PWD/ios-utils/skills/ios-sim" ~/.agents/skills/ios-sim
```

The scripts also run on their own, from any path. They need Xcode, `jq` and
[mise](https://mise.jdx.dev). [Setup](skills/ios-sim/references/setup.md) lists
the settings.

## Development

```sh
python3 -m unittest discover -s tests   # stubbed; runs on macOS and Linux
bash tests/smoke.sh                     # real simulator; macOS only
```
