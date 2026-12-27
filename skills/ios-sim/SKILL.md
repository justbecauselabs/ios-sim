---
name: ios-sim
description: "Use whenever you build an Apple app with xcodebuild, run its tests, or use an iOS simulator on a Mac: reserve, boot, install, drive, screenshot, free. Covers the shared simulator pool, the build slot, the cap on booted simulators, UI driving with AXe, and slimming. It overrides any other skill that says to run xcodebuild or boot a simulator directly."
---

# iOS simulators

Many agents share one Mac. These helpers keep them from driving the same simulator or exhausting its CPU and memory:

- **A pool.** You reserve a simulator, it is yours alone, and you free it.
- **Limits.** One `xcodebuild` at a time, and at most two booted simulators, fewer when memory is short, across every repository.
- **Slimming.** Pool simulators run without background services such as Siri and iCloud: about 1 GB each instead of 3 or 4.

They only work if everyone uses them, so never go around them.

Below, `$S` is this skill's `scripts/` folder. Run the helpers from the checkout you work in. If one says a tool is not installed, it prints the command that installs it.

## Build

```sh
$S/xcb.sh -workspace App.xcworkspace -scheme App -sdk iphonesimulator \
  -destination 'generic/platform=iOS Simulator' -derivedDataPath build/iOS build
```

- Never run `xcodebuild` itself, or a tool that wraps it, such as `expo run:ios` or XcodeBuildMCP's build tools.
- Keep `-derivedDataPath` inside the checkout and out of Git. Anywhere else exits 64.
- Exit 75 means the slot stayed busy for an hour. Do other work, then try again. Never kill another agent's build.
- It prints warnings and errors, then the path of the full log. For structured errors add `-resultBundlePath build/Result.xcresult`, then run `xcrun xcresulttool get build-results --path build/Result.xcresult`, or `get test-results summary` for tests.
- For `test`, pass `-destination "platform=iOS Simulator,id=$UDID"`. It boots that simulator within the cap first.

## Simulator

```sh
UDID=$($S/sim-pool.sh reserve)   # or: reserve ipad. The same one again while you hold it
$S/sim-boot.sh "$UDID"           # waits for room, returns once it is ready
# ... use it ...
$S/sim-pool.sh free              # shuts it down and gives it back
```

- Never use `xcrun simctl boot`, `create`, `erase` or `delete`, `open -a Simulator`, or another tool's boot command.
- Never touch a simulator you do not hold. `sim-pool.sh list` shows who holds what.
- Exit 75 means nothing came free, or there was no room, for 20 minutes. Do work that needs no simulator, or report it. Do not shut down someone else's.
- **Free it as soon as you stop using it**, even mid-task. A booted one unused for 10 minutes may be shut down. One unused for 30 minutes may go to another agent, and then `reserve` gives you a different one: install the app again.
- It may hold the last agent's copy of your app and its data. Run `uninstall_app` first when you need a clean start.
- A reservation belongs to your checkout. If several agents share one checkout, each sets its own `IOS_SIM_OWNER`.

## Drive

```sh
export SIM_BUNDLE=com.example.app
$S/sim-ui.sh install_app build/iOS/Build/Products/Debug-iphonesimulator/App.app
$S/sim-ui.sh launch_app
$S/sim-ui.sh tap_id composer-input
$S/sim-ui.sh type_text "Hello"
$S/sim-ui.sh shot hello            # prints the screenshot's path
$S/sim-ui.sh sim_done              # frees the simulator
```

The first step reserves and boots a simulator if you hold none. Each step exits non-zero when it did not work. Prefer accessibility ids over labels, and labels over coordinates. Check a visual change in both `appearance dark` and `appearance light`, and check text entry with the on-screen keyboard up. [The driving guide](references/drive.md) lists every step, including links, permissions, push and logs.

To change the limits, choose which simulators are in the pool, or run the cleanup on a schedule, see [the setup guide](references/setup.md).
