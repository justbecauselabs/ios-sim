# Working on ios-sim

This file is for changing this repository. To use a simulator, read
[the ios-sim skill](skills/ios-sim/SKILL.md) instead.

The goal is that many agents share one Mac without driving each other's simulators
or using up its CPU and memory. Judge a change by that.

## Layout

- `skills/ios-sim/SKILL.md` is what an agent reads first. It loads the files in
  `references/` only when it needs them, so keep it short.
- `skills/ios-sim/scripts/` holds the helpers. `common.sh` has the settings, locks
  and memory check that the others share.
  - `sim-pool.sh` reserves, frees, lists, adds and deletes simulators.
  - `sim-boot.sh` boots one when there is room, and slims it.
  - `sim-ui.sh` drives an app.
  - `sim-sweep.sh` shuts down idle simulators.
  - `sim-clean.sh` lists simulators outside the pool, and deletes them when told to.
  - `xcb.sh` runs `xcodebuild`, one build at a time.
- `scripts/link-skills.sh` links the skills into an agent's skills folders.
- `tests/` holds the tests.
- `assets/` holds the logo, banner, diagrams and chart for the README.

## Test

```sh
python3 -m unittest discover -s tests
```

These tests replace Xcode's tools with stand-ins, so they run on macOS and Linux
and touch no real simulator.

`bash tests/smoke.sh` uses a real simulator on a Mac. It creates one and deletes
it at the end, so ask the person before you run it. It keeps its state in a
temporary folder and can't see what other agents reserved.

There is no CI. Run the tests yourself, and say in the pull request which ones ran
and whether a real Mac was involved.

## Rules

- Write for macOS's `/bin/bash` 3.2. It has no associative arrays, `mapfile` or
  `{fd}` redirections.
- Don't install tools from a script. Check with `need_tool`, which prints the
  install command.
- Give every new limit an `IOS_SIM_*` setting. Put its default in `common.sh` and
  describe it in `references/setup.md`.
- Exit 75 when something is busy and worth trying again later. Exit 64 for a value
  or path the scripts can't use.
- When a simulator's state can't be read, refuse. An unreadable list doesn't mean
  that nothing is booted.
- Never shut down, erase or delete a simulator that someone outside the pool may
  be using.
- Take the pool lock before you read or change a reservation. Close its descriptor
  in child processes, or they keep the lock.
- This repository is public. Keep machine names, private paths, bundle ids and the
  names of private projects out of files and commit messages.

## When behavior changes

Change these in the same pull request:

- the comment at the top of the script
- `SKILL.md`, and the reference file that covers it
- the README, if it mentions what changed. Keep it short: what the tool does, how it
  saves, how much, and credits. Details go in the skill's reference files.
- the limits in `assets/how-it-works.svg`. Its labels are plain text, so edit them by
  hand.
- the numbers in the README and `assets/slimming.svg`, when the slimming profile
  changes. Measure again on a real Mac first.
