<p align="center">
  <img src="assets/banner.svg" alt="ios-sim: don't let agents hog your CPU. Reasonable iOS simulator management for coding agents. Three agents control four simulators on one Mac." width="100%">
</p>

Run several coding agents on one Mac, each with its own iOS simulator.

Without coordination, agents tap through each other's apps, start builds on top of
each other, and boot simulators until the Mac slows down. `ios-sim` is a set of bash
scripts that prevents that, plus an [agent skill](skills/ios-sim/SKILL.md) that
teaches your agents to use them.

- **One agent per simulator.** An agent reserves a simulator before it uses it. The
  scripts refuse everyone else until it is free again.
- **Limits you set.** You choose how many simulators run at once and how much memory
  stays free. Builds run one at a time.
- **Slim simulators.** Background services that most apps don't need are turned
  off the first time a simulator boots.
- **Helpers for common jobs.** Install, launch, tap, type, take a screenshot, open
  a link, grant a permission, send a push, read logs.

## What it saves

<img src="assets/slimming.svg" alt="Before and after slimming. One simulator goes from 3.2 GB of memory to 1.3 GB, and from about 230 processes to about 100. Four simulators would go from 13.0 GB to 5.0 GB." width="100%">

| One iPhone 17 simulator | Before | After |
| --- | --- | --- |
| Memory | 3.2 GB | 1.3 GB |
| Processes | about 230 | about 100 |

<sub>Measured on an M5 MacBook with 32 GB, iOS 27.2 and simslim 0.16.0, with
`simslim measure`: 4 boots, alternating stock and slim, 5 samples each after 5 idle
minutes. It varies by boot: an earlier run saw 3.8 to 3.9 GB before slimming. The
totals for several simulators multiply the result for one.</sub>

## Quick start

You need an Apple silicon Mac with Xcode and [Homebrew](https://brew.sh).

```sh
brew install jq xcbeautify cameroncooke/axe/axe mobai-app/tap/simslim
git clone https://github.com/justbecauselabs/ios-utils ios-sim
cd ios-sim
./scripts/link-skills.sh
```

The last command links the skill into `~/.agents/skills` and `~/.claude/skills`.
Add `--dry-run` to see what it would do first. The links point at your clone, so
`git pull` updates them.

Then ask an agent to do something in your app's repository:

> Build the app, open it on a simulator, and send me a screenshot of the settings
> screen in dark mode.

## How it works

<img src="assets/how-it-works.svg" alt="Three agents each hold one simulator. Two are booted, and the third agent waits to boot its own." width="100%">

Two simulators can be booted at once by default. To run more, like the four at the
top of this page, raise `IOS_SIM_CAP` in [the settings](#settings).

Simulators are shared across every repository on the Mac. An agent holds one until
it frees it:

<img src="assets/lifecycle.svg" alt="Reserve, boot, drive, free. A simulator unused for 10 minutes can be shut down to make room, and after 30 minutes it can go to an agent that is waiting." width="100%">

In a terminal, that is:

```sh
S=~/.agents/skills/ios-sim/scripts

UDID=$($S/sim-pool.sh reserve)     # or: reserve ipad
$S/sim-boot.sh "$UDID"             # waits until there is room

export SIM_BUNDLE=com.example.app
$S/sim-ui.sh install_app path/to/App.app
$S/sim-ui.sh launch_app
$S/sim-ui.sh tap_id login-button
$S/sim-ui.sh shot after-login      # prints the screenshot's path

$S/sim-pool.sh free
```

Run these from your app's Git checkout, because a reservation belongs to a
checkout. Agents that share one checkout each set their own `IOS_SIM_OWNER`.

### What happens on a boot

```mermaid
flowchart LR
    start([sim-boot.sh]) --> mine{Did you<br>reserve it?}
    mine -- no --> refused[Refused]
    mine -- yes --> cap{Fewer than<br>2 booted?}
    cap -- yes --> memory{5.5 GB<br>free?}
    memory -- yes --> boot[Slim it if needed,<br>then boot]
    cap -- no --> wait[Shut down idle ones<br>and check again]
    memory -- no --> wait
    wait --> cap
    wait -- after 20 minutes --> later[Exit 75:<br>try again later]
```

### Other devices

The scripts keep a small shared pool of simulators and create them as needed. An
agent that needs another device, or a service that slimming turns off, can add one:

```sh
$S/sim-pool.sh list
$S/sim-pool.sh delete <UDID>
$S/sim-pool.sh add --device "iPhone 17 Pro" --keep health,pim
```

When the pool is full, the agent deletes a free one first. `delete` refuses a
simulator that another agent holds. It also refuses one that you put in the pool
yourself.

### Builds take turns

`xcb.sh` takes the same arguments as `xcodebuild` and runs one build at a time
across every repository on the Mac. It prints warnings and errors, and saves the
full log to a file.

```sh
$S/xcb.sh -workspace App.xcworkspace -scheme App \
  -destination 'generic/platform=iOS Simulator' -derivedDataPath build/iOS build
```

### Slimming

[simslim](https://github.com/MobAI-App/simslim) turns off background services
inside the simulator, and they stay off until you undo it.

App Store, push, photo, iCloud, keychain sync and universal link services stay on.
Some iOS features don't work on a slim simulator. [The setup guide](skills/ios-sim/references/setup.md#slimming)
lists them and shows how to keep the ones your app needs.

## Settings

Put your Mac's settings in `~/.config/ios-sim/config`. For example, a Mac with
64 GB of memory might use:

```
IOS_SIM_POOL_SIZE=8
IOS_SIM_CAP=5
IOS_SIM_RESERVE_MB=8192
```

| Setting | Default | Meaning |
| --- | --- | --- |
| `IOS_SIM_POOL_SIZE` | `4` | Most simulators in the pool |
| `IOS_SIM_CAP` | `2` | Most simulators booted at once |
| `IOS_SIM_NEED_MB` | `1536` | Free memory that one more simulator needs |
| `IOS_SIM_RESERVE_MB` | `4096` | Free memory to keep on top of that |
| `IOS_SIM_IDLE_MINUTES` | `10` | Unused for this long, a simulator can be shut down |
| `IOS_SIM_LEASE_MINUTES` | `30` | Unused for this long, it can go to another agent |
| `IOS_SIM_WAIT` | `1200` | Seconds to wait for a simulator, or for room to boot one |
| `IOS_SIM_IPHONE` | `iPhone 17` | The iPhone it creates |
| `IOS_SIM_IPAD` | `iPad Pro 13-inch (M5)` | The iPad it creates |
| `IOS_SIM_SLIM` | `1` | `0` turns slimming off |

An environment variable of the same name wins over the file.
[The setup guide](skills/ios-sim/references/setup.md) has every setting, and shows
how to put simulators you already have in the pool.

## What it can't do

The limits only cover agents that use these scripts. One that runs `xcodebuild` or
`xcrun simctl boot` itself goes around them. The skill tells agents not to, but
nothing blocks them.

## More

- [The skill](skills/ios-sim/SKILL.md) is what your agents read.
- [The driving guide](skills/ios-sim/references/drive.md) lists every step of
  `sim-ui.sh`.
- [AGENTS.md](AGENTS.md) is for working on this repository.

## Credits

`ios-sim` is built on these open source tools:

- [AXe](https://github.com/cameroncooke/AXe) by Cameron Cooke drives the simulator.
  Every tap, swipe and keystroke goes through it, and so does reading what is on
  screen.
- [simslim](https://github.com/MobAI-App/simslim) by MobAI turns off a simulator's
  background services. All of the memory savings above come from it.
- [xcbeautify](https://github.com/cpisciotta/xcbeautify) by cpisciotta turns
  `xcodebuild` output into a short list of warnings and errors.

You install them with Homebrew, and the scripts run them as separate programs. Each
has its own license: AXe is GPL-3.0, and simslim and xcbeautify are MIT.

## License

[MIT](LICENSE)
