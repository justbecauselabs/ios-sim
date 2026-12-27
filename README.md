<p align="center">
  <img src="assets/banner.svg" alt="ios-sim: don't let agents hog your CPU. Reasonable iOS simulator management for coding agents. Three agents control four simulators on one Mac." width="100%">
</p>

Run several coding agents on one Mac, each with its own iOS simulator. `ios-sim` is
an [agent skill](skills/ios-sim/SKILL.md) and a few bash scripts that keep agents out
of each other's simulators and keep the Mac usable.

## What it does

- **One agent per simulator.** An agent reserves a simulator, uses it, then frees it
  for the next one.
- **Limits on what runs.** By default, two simulators can be booted at once, and
  builds run one at a time.
- **Slim simulators.** Background services that most apps don't need are turned off.
- **Helpers for agents.** Build, install, launch, tap, type, take screenshots, open
  links, send pushes and read logs.
- **Cleanup for old simulators.** Ask your agent to clean up. It lists simulators
  with their size and last use, and deletes the ones you choose.

## How it saves

<img src="assets/how-it-works.svg" alt="Three agents each hold one simulator. Two are booted, and the third agent waits to boot its own until there is room." width="100%">

A simulator boots only when there is room for it. Idle ones are shut down to make
room, and go to another agent if they stay unused. Every limit in the picture except
the last is [a setting](skills/ios-sim/references/setup.md#settings).

This works for agents that use the skill. One that runs `xcodebuild` or `simctl`
directly goes around the limits.

## How much it saves

<img src="assets/slimming.svg" alt="Before and after slimming. One simulator goes from 3.2 GB of memory to 1.3 GB, and from about 230 processes to about 100. CPU time in the first 5 minutes after boot goes from 505 seconds to 113. Four simulators would go from 13.0 GB to 5.0 GB." width="100%">

<sub>Measured on an M5 MacBook with 32 GB and iOS 27.2, with other work running. Memory
and processes are from 4 boots, and CPU is from 6. Stock memory varies: an earlier run
saw 3.8 to 3.9 GB.</sub>

The CPU saving is at startup. Once a simulator settles, it uses little CPU either way.

Some iOS features, such as Siri and widgets, don't work on a slim simulator.
[The setup guide](skills/ios-sim/references/setup.md#slimming) shows how to keep the
ones you need.

## Get started

You need an Apple silicon Mac with Xcode and [Homebrew](https://brew.sh).

```sh
brew install jq xcbeautify cameroncooke/axe/axe mobai-app/tap/simslim
git clone https://github.com/justbecauselabs/ios-sim
cd ios-sim
./scripts/link-skills.sh   # links the skill into ~/.agents/skills and ~/.claude/skills
```

Then ask an agent in your app's repository:

> Build the app, open it on a simulator, and send me a screenshot of the settings
> screen in dark mode.

[The setup guide](skills/ios-sim/references/setup.md) covers the settings.
[AGENTS.md](AGENTS.md) is for working on this repository.

## Built on

- [simslim](https://github.com/MobAI-App/simslim) by MobAI turns off the background
  services. All of the savings above come from it.
- [AXe](https://github.com/cameroncooke/AXe) by Cameron Cooke does every tap, swipe
  and keystroke, and reads what is on screen.
- [xcbeautify](https://github.com/cpisciotta/xcbeautify) by cpisciotta shortens
  `xcodebuild` output to warnings and errors.

You install these separately, and each has its own license. `ios-sim` is
[MIT](LICENSE).
