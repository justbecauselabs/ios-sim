from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1] / "skills/ios-sim/scripts"


def udid(letter: str) -> str:
    # Unique to this process: the scripts look for the UDID in every running command, a parallel test run's included.
    return f"{letter * 8}-AAAA-4AAA-AAAA-{os.getpid():012X}"


# Keeps the simulators in devices.json and logs every call that changes one.
XCRUN = """#!/usr/bin/env python3
import json, os, sys
root = os.environ["STUB_ROOT"]
path = root + "/devices.json"
if not os.path.exists(path): sys.exit(1)
devices = json.load(open(path))
command, args = sys.argv[2], sys.argv[3:]
if command == "list":
    print(json.dumps({"devices": {"iOS": devices}})); sys.exit()
open(root + "/calls", "a").write(" ".join([command, *args]) + "\\n")
if command == "create":
    devices.append({"udid": "%08X-AAAA-4AAA-AAAA-AAAAAAAAAAAA" % len(devices), "name": args[0], "state": "Shutdown"})
    print(devices[-1]["udid"])
for device in devices:
    if args and device["udid"] == args[0]:
        if command in ("boot", "shutdown"): device["state"] = {"boot": "Booted", "shutdown": "Shutdown"}[command]
        if command == "delete": devices = [d for d in devices if d is not device]
json.dump(devices, open(path, "w"))
"""
LOCKF = """#!/usr/bin/env python3
import fcntl, sys
try: fcntl.flock(int(sys.argv[-1]), fcntl.LOCK_EX | fcntl.LOCK_NB)
except BlockingIOError: sys.exit(75)
"""
AXE = """#!/bin/bash
echo "$*" >> "$STUB_ROOT/axe"
[[ $1 != describe-ui ]] || cat "$STUB_ROOT/screen"
[[ "$*" != *missing* ]]
"""
XCODEBUILD = """#!/bin/bash
echo "xcodebuild $*" >> "$STUB_ROOT/calls"
echo "error: broken"
exit "${XCODEBUILD_EXIT:-0}"
"""


class IosSimTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.home = self.root / "state"
        self.repo = self.root / "code/repo"
        self.repo.mkdir(parents=True)
        self.git("init", "-q")
        self.git("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "--allow-empty", "-m", "init")
        stubs = self.root / "stubs"
        stubs.mkdir()
        for name, body in {"xcrun": XCRUN, "lockf": LOCKF, "axe": AXE, "xcodebuild": XCODEBUILD,
                           "xcbeautify": "#!/bin/bash\ncat\n", "simslim": '#!/bin/bash\necho "$1 $2" >> "$STUB_ROOT/slimmed"\nexit 1\n'}.items():
            (stubs / name).write_text(body)
            (stubs / name).chmod(0o755)
        self.env = {
            "HOME": str(self.root), "PATH": f"{stubs}:/usr/bin:/bin:/usr/sbin:/sbin", "STUB_ROOT": str(self.root),
            "IOS_SIM_HOME": str(self.home), "IOS_SIM_WAIT": "0", "IOS_SIM_AVAILABLE_MB": "50000", "IOS_SIM_SLIM": "0",
        }
        self.devices()

    def git(self, *args: str):
        subprocess.run(["git", "-C", str(self.repo), *args], check=True, capture_output=True)

    def devices(self, *devices: tuple[str, str, str], booted_minutes_ago: int = 60):
        used = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - booted_minutes_ago * 60))
        rows = [{"udid": udid(i), "name": n, "state": s, "lastUsedAt": used} for i, n, s in devices]
        (self.root / "devices.json").write_text(json.dumps(rows))

    def run_script(self, script: str, *args: str, cwd: Path | None = None, **env: str):
        return subprocess.run(["/bin/bash", str(SCRIPTS / script), *args], cwd=cwd or self.repo,
                              env={**self.env, **env}, capture_output=True, text=True)

    def calls(self) -> list[str]:
        path = self.root / "calls"
        return path.read_text().splitlines() if path.exists() else []

    def pool(self, *letters: str, kind: str = "iphone"):
        self.home.mkdir(exist_ok=True)
        with (self.home / "shared-simulators").open("a") as file:
            file.writelines(f"{udid(letter)} {kind} {letter}\n" for letter in letters)

    def reserve(self, owner: str = "me", *args: str, **env: str):
        return self.run_script("sim-pool.sh", "reserve", *args, IOS_SIM_OWNER=owner, **env)

    def holder(self, letter: str) -> str | None:
        path = self.home / "reservations" / udid(letter)
        return path.read_text().strip() if path.exists() else None

    def unused_for(self, letter: str, minutes: int):
        then = time.time() - minutes * 60
        for folder in ("reservations", "simulator-use"):
            os.utime(self.home / folder / udid(letter), (then, then))

    # Room

    def test_boots_when_there_is_room(self):
        self.devices(("A", "One", "Booted"), ("B", "Two", "Shutdown"))
        result = self.run_script("sim-boot.sh", "Two")
        self.assertEqual((result.returncode, result.stdout.strip()), (0, udid("B")), result.stderr)
        self.assertIn(f"boot {udid('B')}", self.calls())

    def test_full_or_short_of_memory_or_unreadable_boots_nothing(self):
        self.devices(("A", "One", "Booted"), ("B", "Two", "Booted"), ("C", "Three", "Shutdown"))
        full = self.run_script("sim-boot.sh", "Three")
        self.assertEqual(full.returncode, 75)
        self.assertIn("2 of 2 simulators are booted: One (not reserved); Two", full.stderr)
        short = self.run_script("sim-boot.sh", "Three", IOS_SIM_CAP="9", IOS_SIM_AVAILABLE_MB="5631")
        self.assertEqual(short.returncode, 75)
        self.assertIn("Only 5631 MB of memory is free", short.stderr)
        (self.root / "devices.json").unlink()
        self.assertEqual(self.run_script("sim-boot.sh", "Three").returncode, 75)
        self.assertEqual(self.calls(), [])

    def test_a_full_mac_sweeps_an_idle_simulator_to_make_room(self):
        self.devices(("A", "A", "Shutdown"), ("B", "Two", "Booted"), ("C", "Three", "Shutdown"))
        self.pool("A")
        self.reserve()
        self.devices(("A", "A", "Booted"), ("B", "Two", "Booted"), ("C", "Three", "Shutdown"))
        self.unused_for("A", 11)
        self.assertEqual(self.run_script("sim-boot.sh", "Three").returncode, 0)
        self.assertEqual(self.calls()[:2], [f"shutdown {udid('A')}", f"boot {udid('C')}"])

    def test_the_boot_slot_is_exclusive(self):
        self.devices(("A", "One", "Shutdown"))
        (self.home / "locks").mkdir(parents=True)
        holder = subprocess.Popen(["bash", "-c", f'exec 8>>"{self.home}/locks/simulator-boot.lock"; lockf -s -t 0 8; echo held; read -r'],
                                  env=self.env, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
        self.addCleanup(holder.communicate)
        self.assertEqual(holder.stdout.readline(), "held\n")
        result = self.run_script("sim-boot.sh", "One")
        self.assertEqual(result.returncode, 75)
        self.assertIn("simulator-boot slot stayed busy", result.stderr)
        self.assertEqual(self.calls(), [])

    def test_only_pool_simulators_are_slimmed(self):
        self.devices(("A", "A", "Shutdown"), ("B", "Theirs", "Shutdown"))
        self.pool("A")
        self.reserve()
        for name in ["A", "Theirs"]:
            self.assertEqual(self.run_script("sim-boot.sh", name, IOS_SIM_SLIM="1", IOS_SIM_OWNER="me").returncode, 0)
        self.assertEqual((self.root / "slimmed").read_text(), f"on {udid('A')}\n")

    # Pool

    def test_a_simulator_has_one_holder_until_it_is_freed(self):
        self.devices(("A", "A", "Shutdown"), ("B", "B", "Shutdown"), ("F", "F", "Shutdown"))
        self.pool("A", "B")
        self.pool("F", kind="ipad")
        self.assertEqual(self.reserve("one").stdout.strip(), udid("A"))
        self.assertEqual(self.reserve("one").stdout.strip(), udid("A"))
        self.assertEqual(self.reserve("two").stdout.strip(), udid("B"))
        self.assertEqual(self.reserve("one", "ipad").stdout.strip(), udid("F"))
        full = self.reserve("three")
        self.assertEqual((full.returncode, full.stdout), (75, ""))
        self.assertIn("reserved by one", full.stderr)
        denied = self.run_script("sim-pool.sh", "free", udid("A"), IOS_SIM_OWNER="two")
        self.assertEqual((denied.returncode, self.holder("A")), (1, "one"))
        self.assertEqual(self.run_script("sim-pool.sh", "free", IOS_SIM_OWNER="one").returncode, 0)
        self.assertEqual((self.holder("A"), self.holder("F"), self.holder("B")), (None, None, "two"))
        self.assertEqual(self.reserve("three").stdout.strip(), udid("A"))
        self.assertFalse([call for call in self.calls() if call.startswith(("create", "delete", "erase"))])

    def test_agents_racing_never_share_a_simulator(self):
        letters = "ABCDEF"
        self.devices(*((letter, letter, "Shutdown") for letter in letters))
        self.pool(*letters)
        racers = [subprocess.Popen(["/bin/bash", str(SCRIPTS / "sim-pool.sh"), "reserve"], stdout=subprocess.PIPE,
                                   stderr=subprocess.DEVNULL, text=True, env={**self.env, "IOS_SIM_OWNER": str(n)})
                  for n in range(len(letters))]
        self.assertEqual({racer.communicate()[0].strip() for racer in racers}, {udid(letter) for letter in letters})

    def test_only_the_holder_can_boot_or_drive_a_pool_simulator(self):
        self.devices(("A", "A", "Shutdown"))
        self.pool("A")
        self.reserve("one")
        for script, *args in [("sim-boot.sh", udid("A")), ("sim-boot.sh", "A"), ("sim-ui.sh", "shot", "x")]:
            result = self.run_script(script, *args, IOS_SIM_OWNER="two", SIM_DEVICE=udid("A"))
            self.assertEqual(result.returncode, 1, script)
            self.assertIn("reserved by one, not by you", result.stderr)
        self.assertEqual(self.calls(), [])
        self.assertEqual(self.run_script("sim-boot.sh", "A", IOS_SIM_OWNER="one").returncode, 0)

    def test_an_abandoned_simulator_is_taken_over_only_after_its_lease(self):
        self.devices(("A", "A", "Shutdown"))
        self.pool("A")
        self.reserve("one")
        self.devices(("A", "A", "Booted"))
        self.unused_for("A", 29)
        self.assertEqual(self.reserve("two").returncode, 75)
        self.unused_for("A", 31)
        user = subprocess.Popen(["bash", "-c", "read -r", udid("A")], stdin=subprocess.PIPE)
        self.assertEqual(self.reserve("two").returncode, 75)  # A process still names it.
        user.communicate()
        taken = self.reserve("two")
        self.assertEqual(taken.stdout.strip(), udid("A"), taken.stderr)
        self.assertIn("reserved by one and unused", taken.stderr)
        self.assertEqual((self.calls(), self.holder("A")), ([f"shutdown {udid('A')}"], "two"))

    def test_a_checkout_that_is_gone_holds_nothing(self):
        self.devices(("A", "A", "Shutdown"))
        self.pool("A")
        self.assertEqual(self.run_script("sim-pool.sh", "reserve").stdout.strip(), udid("A"))
        self.assertEqual(self.holder("A"), f"{self.repo}/.git")
        self.devices(("A", "A", "Booted"))
        shutil.rmtree(self.repo / ".git")
        self.assertEqual(self.reserve("two").stdout.strip(), udid("A"))
        self.assertEqual(self.calls(), [f"shutdown {udid('A')}"])

    def test_a_simulator_booted_outside_the_pool_is_never_handed_out(self):
        self.devices(("A", "A", "Booted"), booted_minutes_ago=600)
        self.pool("A")
        result = self.reserve()
        self.assertEqual(result.returncode, 75)
        self.assertIn("not reserved", result.stderr)
        self.assertEqual(self.calls(), [])

    def test_a_chosen_pool_never_grows(self):
        self.pool("A")
        self.assertEqual(self.reserve("one", "ipad").returncode, 1)
        self.assertEqual(self.reserve("one").returncode, 75)  # Listed, but the simulator no longer exists.
        self.assertEqual(self.calls(), [])

    def test_without_a_chosen_pool_simulators_are_created_up_to_its_size(self):
        self.env["IOS_SIM_POOL_SIZE"] = "2"
        got = [self.reserve(owner).stdout.strip() for owner in ("one", "two")]
        self.assertEqual(len(set(got)), 2)
        self.assertEqual(self.reserve("three").returncode, 75)
        self.assertEqual(self.calls(), ["create Pool iphone 1 iPhone 17", "create Pool iphone 2 iPhone 17"])
        self.run_script("sim-pool.sh", "free", IOS_SIM_OWNER="one")
        self.assertEqual(self.reserve("three").stdout.strip(), got[0])

    def pool_script(self, *args: str, owner: str = "me"):
        return self.run_script("sim-pool.sh", *args, IOS_SIM_OWNER=owner)

    def test_an_agent_can_add_a_simulator_beside_a_chosen_list(self):
        self.devices(("A", "A", "Shutdown"))
        self.pool("A")
        added = self.pool_script("add", "ipad", "--device", "iPad mini", "--runtime", "iOS-26", "--keep", "health,pim")
        new = added.stdout.strip()
        self.assertEqual(added.returncode, 0, added.stderr)
        self.assertEqual(self.calls(), ["create Pool ipad 2 iPad mini iOS-26"])
        self.assertEqual(self.pool_script("reserve", "ipad").stdout.strip(), new)
        self.assertIn("keeps health,pim", self.pool_script("list").stdout)
        self.assertEqual(self.pool_script("reserve", new, owner="two").returncode, 75)
        self.assertEqual(self.pool_script("reserve", udid("A"), owner="two").stdout.strip(), udid("A"))
        profile = json.loads((self.home / f"profiles/{new}.json").read_text())
        self.assertLessEqual({"health", "pim", "icloud", "web", "photos", "store"}, set(profile["except"]))
        self.assertEqual(self.pool_script("add", "--keep", "health,typo").returncode, 2)

    def test_a_full_pool_takes_another_kind_only_after_a_delete(self):
        self.env["IOS_SIM_POOL_SIZE"] = "2"
        self.devices(("A", "A", "Shutdown"))
        self.pool("A", "B")  # B no longer exists, so it does not count.
        phone = self.pool_script("add").stdout.strip()
        full = self.pool_script("add", "ipad")
        self.assertEqual((full.returncode, full.stdout), (1, ""))
        self.assertIn("The pool is full (2)", full.stderr)
        self.assertIn("The pool has no ipad", self.reserve("two", "ipad").stderr)
        self.pool_script("delete", phone)
        self.assertEqual(self.pool_script("add", "ipad").returncode, 0)

    def test_delete_spares_simulators_that_are_not_the_agents_to_delete(self):
        self.devices(("A", "A", "Shutdown"), ("B", "Not pooled", "Shutdown"))
        self.pool("A")
        new = self.pool_script("add").stdout.strip()
        before = self.calls()
        for target, owner, why in [(udid("A"), "me", "by a person"), (udid("B"), "me", "not a pool simulator"),
                                   (new, "two", "reserved by me, not by you")]:
            result = self.pool_script("delete", target, owner=owner)
            self.assertEqual(result.returncode, 1, why)
            self.assertIn(why, result.stderr)
        self.pool_script("free")
        devices = json.loads((self.root / "devices.json").read_text())
        devices[-1]["state"] = "Booted"
        (self.root / "devices.json").write_text(json.dumps(devices))
        self.assertIn("without a reservation", self.pool_script("delete", new).stderr)
        self.assertFalse([call for call in self.calls() if call.startswith("delete")], before)

    def test_delete_removes_the_simulator_and_its_records(self):
        first, second = (self.pool_script("add", "--keep", "health").stdout.strip() for _ in range(2))
        self.assertEqual(self.pool_script("delete", first).returncode, 0)
        self.assertIn(f"delete {first}", self.calls())
        self.assertEqual([p.name for p in self.home.rglob(f"{first}*")], [])
        self.assertEqual([line.split()[0] for line in (self.home / "pool").read_text().splitlines()], [second])
        self.assertEqual(self.pool_script("delete", second).returncode, 0)
        self.assertEqual((self.home / "pool").read_text(), "")

    def test_outside_a_checkout_an_owner_is_needed(self):
        self.assertEqual(self.run_script("sim-pool.sh", "reserve", cwd=self.root).returncode, 1)
        self.assertEqual(self.calls(), [])

    def test_every_limit_can_be_set_in_the_config_file(self):
        config = self.root / ".config/ios-sim/config"
        config.parent.mkdir(parents=True)
        for name in ("IOS_SIM_WAIT", "IOS_SIM_SLIM"):
            del self.env[name]
        profile = self.root / "mine.json"
        profile.write_text("{}")
        names = ("POOL_SIZE", "CAP", "NEED_MB", "RESERVE_MB", "WAIT", "BUILD_WAIT", "IDLE_MINUTES", "LEASE_MINUTES", "SLIM")
        config.write_text("".join(f"IOS_SIM_{name}=7{n}\n" for n, name in enumerate(names)) + "IOS_SIM_PROFILE=~/mine.json\n")
        show = 'source "$1"; for n in "${@:2}"; do n=IOS_SIM_$n; echo "${!n}"; done'
        result = subprocess.run(["/bin/bash", "-c", show, "-", str(SCRIPTS / "common.sh"), *names, "PROFILE"],
                                env=self.env, capture_output=True, text=True)
        self.assertEqual(result.stdout.split(), [f"7{n}" for n in range(len(names))] + [str(profile)], result.stderr)
        for name in names[:-1]:
            self.assertRegex((SCRIPTS.parent / "references/setup.md").read_text(), rf"`IOS_SIM_{name}`")

    def test_an_unused_simulator_can_be_taken_over_by_udid(self):
        self.devices(("A", "A", "Shutdown"))
        self.pool("A")
        self.reserve("one")
        self.assertEqual(self.reserve("two", udid("A")).returncode, 75)
        self.unused_for("A", 31)
        self.assertEqual(self.reserve("two", udid("A")).stdout.strip(), udid("A"))
        self.unused_for("A", 31)
        using = subprocess.Popen(["/bin/bash", "-c", "sleep 30; :", udid("A")])
        self.addCleanup(using.wait)
        self.addCleanup(using.kill)
        self.assertEqual(self.reserve("three", udid("A")).returncode, 75)

    # Old simulators

    def old_simulators(self):
        """A is in the pool, B booted, C reserved, D old, E old without its runtime, F recent, 0 never used."""
        ages = {"A": 400, "B": 400, "C": 400, "D": 100, "E": 200, "F": 1, "0": None}
        rows = []
        for n, (letter, age) in enumerate(ages.items()):
            data = self.root / "data" / letter
            data.mkdir(parents=True, exist_ok=True)
            row = {"udid": udid(letter), "name": f"Phone {letter}", "state": "Booted" if letter == "B" else "Shutdown",
                   "isAvailable": letter != "E", "dataPathSize": (n + 1) * 1048576, "dataPath": str(data)}
            if age is not None:
                row["lastUsedAt"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - age * 86400))
            rows.append(row)
        (self.root / "devices.json").write_text(json.dumps(rows))
        self.pool("A")
        (self.home / "reservations").mkdir(exist_ok=True)
        (self.home / "reservations" / udid("C")).write_text("someone\n")

    def cleaned(self, *args: str, **env: str):
        result = self.run_script("sim-clean.sh", *args, **env)
        return result, [line.split()[0][0] for line in result.stdout.splitlines() if "MB" in line]

    def test_clean_lists_simulators_outside_the_pool_and_deletes_nothing(self):
        self.old_simulators()
        result, listed = self.cleaned()
        self.assertEqual((result.returncode, listed), (0, list("0FEDCB")), result.stderr)
        for text in ("[kept: booted]", "[kept: reserved by someone]", "(not installed)", "never"):
            self.assertIn(text, result.stdout)
        self.assertIn("4 can be deleted, 22 MB in all", result.stderr)
        self.assertEqual(self.cleaned("--unused-days", "90")[1], list("EDCB"))
        self.assertEqual(self.cleaned("--unavailable")[1], ["E"])
        self.assertEqual(self.cleaned("--unavailable", "--unused-days", "300")[1], [])
        (self.root / "data/0").rmdir()  # Its age is unknown, so no filter by age matches it.
        self.assertEqual(self.cleaned("--unused-days", "90")[1], list("EDCB"))
        (self.root / "data/0").mkdir()
        old = time.time() - 500 * 86400
        os.utime(self.root / "data/0", (old, old))
        self.assertEqual(self.cleaned("--unused-days", "90")[1], list("0EDCB"))
        self.assertEqual(self.calls(), [])

    def test_clean_deletes_only_what_was_picked_and_nothing_in_use(self):
        self.old_simulators()
        result, _ = self.cleaned("--delete", *(udid(letter) for letter in "ABCD9"))
        self.assertEqual((result.returncode, result.stdout), (1, f"Deleted Phone D ({udid('D')}).\n"))
        self.assertEqual(self.calls(), [f"delete {udid('D')}"])
        for text in ("it is in the pool", "booted", "reserved by someone", "no such simulator"):
            self.assertIn(text, result.stderr)
        using = subprocess.Popen(["/bin/bash", "-c", "sleep 30; :", udid("E")])
        self.addCleanup(using.wait)
        self.addCleanup(using.kill)
        self.assertIn("in use", self.cleaned("--delete", udid("E"))[0].stderr)
        self.assertEqual(len(self.calls()), 1)

    def test_clean_deletes_what_a_filter_matches(self):
        self.old_simulators()
        self.assertEqual(self.cleaned("--delete")[0].returncode, 2)
        self.assertEqual(self.cleaned("--unused-days", "0", "--delete")[0].returncode, 2)
        self.assertEqual(self.cleaned("--unavailable", "--delete", udid("D"))[0].returncode, 2)
        self.assertEqual(self.calls(), [])
        result, _ = self.cleaned("--unused-days", "90", "--delete")
        self.assertEqual((result.returncode, self.calls()), (0, [f"delete {udid('E')}", f"delete {udid('D')}"]), result.stderr)
        self.assertIn(f"Deleted Phone E ({udid('E')})", result.stdout)
        self.assertEqual(self.cleaned("--unused-days", "90", "--delete")[0].returncode, 0)
        self.assertEqual(len(self.calls()), 2)

    def test_clean_refuses_when_the_list_cannot_be_read(self):
        (self.root / "devices.json").unlink()
        for args in ((), ("--delete", udid("A"))):
            self.assertEqual(self.cleaned(*args)[0].returncode, 75)

    def test_limits_decide_what_happens(self):
        self.devices(("A", "A", "Booted"), ("B", "B", "Shutdown"))
        one = self.run_script("sim-boot.sh", "B", IOS_SIM_CAP="1")
        self.assertIn("1 of 1 simulators are booted", one.stderr)
        for setting in ("IOS_SIM_NEED_MB", "IOS_SIM_RESERVE_MB"):
            self.assertIn("MB of memory is free", self.run_script("sim-boot.sh", "B", **{setting: "50000"}).stderr)
        self.assertEqual(self.calls(), [])
        self.pool("A")
        self.devices(("A", "A", "Shutdown"))
        self.reserve("one")
        self.unused_for("A", 5)
        self.assertEqual(self.reserve("two").returncode, 75)
        self.assertEqual(self.reserve("two", IOS_SIM_LEASE_MINUTES="4").returncode, 0)
        self.devices(("A", "A", "Booted"))
        self.unused_for("A", 5)
        self.run_script("sim-sweep.sh")
        self.assertEqual(self.calls(), [])
        self.run_script("sim-sweep.sh", IOS_SIM_IDLE_MINUTES="4")
        self.assertEqual(self.calls(), [f"shutdown {udid('A')}"])

    def test_a_bad_setting_stops_every_helper(self):
        self.devices(("A", "A", "Shutdown"))
        for args in (("sim-boot.sh", "A"), ("sim-pool.sh", "reserve"), ("sim-sweep.sh",), ("sim-clean.sh",), ("sim-ui.sh", "shot"), ("xcb.sh", "build")):
            for bad in ({"IOS_SIM_CAP": "four"}, {"IOS_SIM_PROFILE": "/nowhere.json"}):
                result = self.run_script(*args, **bad)
                self.assertEqual((result.returncode, result.stdout), (64, ""), (args, bad))
                self.assertIn(next(iter(bad)), result.stderr)
        self.assertEqual(self.calls(), [])

    def test_the_config_file_sets_what_the_environment_does_not(self):
        config = self.root / ".config/ios-sim/config"
        config.parent.mkdir(parents=True)
        config.write_text("# this Mac\nIOS_SIM_IPHONE=iPhone 99\nIOS_SIM_HOME=/nowhere\nPATH=/nowhere\n")
        self.assertEqual(self.reserve().returncode, 0)
        self.assertEqual(self.calls(), ["create Pool iphone 1 iPhone 99"])
        self.assertTrue((self.home / "pool").exists())

    # Sweep

    def test_sweep_stops_only_idle_reserved_simulators_and_keeps_the_reservation(self):
        self.devices(*((letter, letter, "Shutdown") for letter in "ABCD"))
        self.pool(*"ABCD")
        for owner in ("one", "two", "three"):
            self.reserve(owner)
        self.devices(*((letter, letter, "Booted") for letter in "ABCD"))
        self.unused_for("A", 11)
        self.unused_for("C", 11)  # B was just used; a process names C; D is not reserved.
        user = subprocess.Popen(["bash", "-c", "read -r", udid("C")], stdin=subprocess.PIPE)
        self.addCleanup(user.communicate)
        result = self.run_script("sim-sweep.sh")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual((self.calls(), self.holder("A")), ([f"shutdown {udid('A')}"], "one"))

    def test_sweep_leaves_a_simulator_that_just_booted(self):
        self.devices(("A", "A", "Shutdown"))
        self.pool("A")
        self.reserve()
        self.unused_for("A", 11)
        self.devices(("A", "A", "Booted"), booted_minutes_ago=2)
        self.run_script("sim-sweep.sh")
        self.assertEqual(self.calls(), [])

    # Tools

    def test_a_missing_tool_stops_with_its_install_command(self):
        self.devices(("A", "One", "Booted"), ("B", "B", "Shutdown"))
        self.pool("B")
        self.reserve()
        for tool, command, args in [
            ("axe", "brew install cameroncooke/axe/axe", ["sim-ui.sh", "tap_id", "send"]),
            ("simslim", "brew install mobai-app/tap/simslim", ["sim-boot.sh", "B"]),
            ("xcbeautify", "brew install xcbeautify", ["xcb.sh", "build"]),
        ]:
            (self.root / "stubs" / tool).unlink()
            result = self.run_script(*args, SIM_DEVICE="One", IOS_SIM_SLIM="1", IOS_SIM_OWNER="me")
            self.assertEqual(result.returncode, 1, tool)
            self.assertIn(f"{tool} is not installed. Install it with: {command}\n", result.stderr)
        self.assertEqual(self.calls(), [])

    # Build

    def test_build_output_must_stay_in_the_checkout(self):
        for outside in ["/tmp/dd", "../elsewhere", "build/../../x"]:
            result = self.run_script("xcb.sh", "-derivedDataPath", outside, "build")
            self.assertEqual(result.returncode, 64, outside)
        self.assertFalse((self.home / "locks/xcodebuild.lock").exists())
        self.assertEqual(self.run_script("xcb.sh", "-derivedDataPath", "build/iOS", "build").returncode, 0)
        allowed = self.root / "builds"
        self.assertEqual(self.run_script("xcb.sh", "-derivedDataPath", str(allowed / "a"), "build",
                                         IOS_SIM_BUILD_ROOT=str(allowed)).returncode, 0)

    def test_build_passes_on_the_exit_status(self):
        self.assertEqual(self.run_script("xcb.sh", "build", XCODEBUILD_EXIT="65").returncode, 65)

    def test_tests_boot_their_simulator_first_and_not_past_the_cap(self):
        self.devices(("A", "One", "Shutdown"))
        destination = ["-destination", "platform=iOS Simulator,name=One", "test"]
        self.assertEqual(self.run_script("xcb.sh", *destination).returncode, 0)
        self.assertEqual(self.calls()[0], f"boot {udid('A')}")
        self.assertIn(f"platform=iOS Simulator,id={udid('A')}", self.calls()[-1])
        self.devices(("A", "One", "Shutdown"), ("B", "Two", "Booted"), ("C", "Three", "Booted"))
        (self.root / "calls").unlink()
        self.assertEqual(self.run_script("xcb.sh", *destination).returncode, 75)
        self.assertEqual(self.calls(), [])

    # Drive

    def test_steps_run_as_commands_and_report_failure(self):
        self.devices(("A", "One", "Booted"))
        self.assertEqual(self.run_script("sim-ui.sh", "tap_id", "send", SIM_DEVICE="One").returncode, 0)
        self.assertIn(f"tap --id send --udid {udid('A')}", (self.root / "axe").read_text())
        missing = self.run_script("sim-ui.sh", "tap_id", "missing", SIM_DEVICE="One")
        self.assertEqual((missing.returncode, missing.stderr.strip()), (1, "MISSING id missing"))
        self.assertEqual(self.run_script("sim-ui.sh", "launch_app", SIM_DEVICE="One").returncode, 2)
        self.assertEqual(self.run_script("sim-ui.sh", "rm", SIM_DEVICE="One").returncode, 2)

    def test_on_screen_typing_reports_text_that_did_not_arrive(self):
        self.devices(("A", "One", "Booted"))
        keys = [{"AXLabel": k, "frame": {"x": 0, "y": 700, "width": 9, "height": 9}} for k in "hi"]
        tip = {"AXLabel": "Speed up your typing by sliding your finger"}
        (self.root / "screen").write_text(json.dumps([*keys, tip, {"AXValue": ""}]))
        covered = self.run_script("sim-ui.sh", "soft_type", "hi", SIM_DEVICE="One")
        self.assertEqual(covered.returncode, 1)
        self.assertIn("MISTYPED", covered.stderr)
        self.assertIn("tap --label Continue", (self.root / "axe").read_text())
        (self.root / "screen").write_text(json.dumps([*keys, {"AXValue": "Hi"}]))
        (self.root / "axe").unlink()
        self.assertEqual(self.run_script("sim-ui.sh", "soft_type", "hi", SIM_DEVICE="One").returncode, 0)
        self.assertNotIn("Continue", (self.root / "axe").read_text())
        self.assertEqual(self.run_script("sim-ui.sh", "type_text", "hi", SIM_DEVICE="One").returncode, 1)

    def test_help_and_invalid_steps_leave_the_pool_alone(self):
        self.devices(("A", "One", "Shutdown"))
        self.pool("A")
        for args in [("--help",), ("-h",), (), ("not-a-step",)]:
            with self.subTest(args=args):
                result = self.run_script("sim-ui.sh", *args)
                self.assertEqual(self.calls(), [])
                self.assertIsNone(self.holder("A"))
                if args in [("--help",), ("-h",)]:
                    self.assertEqual(result.returncode, 0)
                    self.assertIn("usage: sim-ui.sh", result.stdout)
                else:
                    self.assertEqual(result.returncode, 2)
                    self.assertIn("usage: sim-ui.sh", result.stderr)

    def test_a_first_step_reserves_and_boots_and_sim_done_frees(self):
        self.devices(("A", "A", "Shutdown"))
        self.pool("A")
        self.assertEqual(self.run_script("sim-ui.sh", "tap_id", "send").returncode, 0)
        self.assertEqual((self.calls()[0], self.holder("A")), (f"boot {udid('A')}", f"{self.repo}/.git"))
        self.assertEqual(self.run_script("sim-ui.sh", "sim_done").returncode, 0)
        self.assertEqual((self.calls()[-1], self.holder("A")), (f"shutdown {udid('A')}", None))

    def test_a_hidden_keyboard_is_not_typed_on(self):
        self.devices(("A", "One", "Booted"))
        key = {"AXLabel": "h", "frame": {"x": 0, "y": 900, "width": 9, "height": 9}}
        (self.root / "screen").write_text(json.dumps([{"frame": {"height": 874}, "children": [key]}]))
        result = self.run_script("sim-ui.sh", "soft_type", "h", SIM_DEVICE="One")
        self.assertEqual(result.returncode, 1)
        self.assertIn("run soft_keyboard on", result.stderr)

    def test_finishing_does_not_boot(self):
        self.devices(("A", "One", "Shutdown"))
        self.assertEqual(self.run_script("sim-ui.sh", "sim_done", SIM_DEVICE=udid("A")).returncode, 0)
        self.assertEqual(self.calls(), [f"shutdown {udid('A')}"])


if __name__ == "__main__":
    unittest.main()
