"""Installed as CampaignCoop/Steam.pyw. Game files, settings and saves stay in their native locations."""
from contextlib import redirect_stdout, redirect_stderr
import ctypes
import hashlib
import json
import os
from pathlib import Path
import sys
import traceback

APP = Path(__file__).resolve().parent
GAME = APP.parent
PATCH = APP / "patch"
os.environ["TCL_LIBRARY"] = str(APP / "runtime/tcl/tcl8.6")
os.environ["TK_LIBRARY"] = str(APP / "runtime/tcl/tk8.6")
sys.path.append(str(PATCH))


def check_install():
    for row in (APP / "integrity.sha256").read_text("ascii").splitlines():
        digest, name = row.split("  ", 1)
        path = GAME / name
        if not path.resolve().is_relative_to(GAME) or ".." in path.parts:
            raise ValueError("Invalid installed path")
        with path.open("rb") as f:
            if hashlib.file_digest(f, "sha256").hexdigest() != digest:
                raise ValueError("Verify or reinstall Campaign Co-op. File mismatch: " + name)
    info = json.loads((PATCH / "campaign.json").read_bytes())
    if info["mode"] != "Preview" or info["language"] not in ("en", "chs"):
        raise ValueError("Unexpected campaign version")
    return info


def run(verify, args):
    info = check_install()
    import lan_steam, lan_progress383, lan_checkpoint382, lan_focus382, lan_commands
    import intro_trace, checkpoint_trace, native_history_trace, retry_inventory_trace, lab_round
    import lan_room_picker
    if info["output_sha256"] not in retry_inventory_trace.EXPECTED_IMAGES:
        raise ValueError("Campaign image and LAN components must match.")
    if verify:
        import tkinter as tk
        tk.Tcl().eval("info patchlevel")
        print("Verified v0.10.10 Steam", info["language"], info["session_build"])
        return 0
    return lan_steam.run(GAME, info, args, logs_dir())


def logs_dir():
    return Path(os.environ.get("LOCALAPPDATA") or str(APP)) / "Shank2-Campaign-Coop" / "logs"


def main():
    if sys.argv[1:] == ["--verify"]:
        return run(True, [])
    if sys.argv[1:2] != ["--steam"]:
        raise SystemExit("Start Shank 2 from Steam.")
    try:
        logs = logs_dir()
        logs.mkdir(parents=True, exist_ok=True)
        with (logs / "last-start.txt").open("w", encoding="utf8", buffering=1) as file:
            with redirect_stdout(file), redirect_stderr(file):
                try:
                    return run(False, sys.argv[2:])
                except Exception:
                    traceback.print_exc()
                    raise
    except Exception as exc:
        ctypes.windll.user32.MessageBoxW(None, str(exc), "Shank 2 Campaign Co-op", 0x10010)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
