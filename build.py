"""Reproduce the original-game Campaign Co-op release with Python's standard library."""
import argparse
import base64
import hashlib
import json
from pathlib import Path, PurePosixPath
import re
import tempfile
import zipfile
import zlib


ROOT = Path(__file__).resolve().parent
VERSION = "0.10.10"
SOURCE = ROOT / f"source/release-v{VERSION}-mod"
META = ("Install.cmd", "Uninstall.cmd", "README.md", "source/SteamEntry385.cs",
        "patch/Game-Paths.ps1", "patch/Install-Patch.ps1", "patch/PatchManager.ps1",
        "patch/exe-recipe.json", "patch/manifest.json")
ENTRY = "bin/shank2.exe"
GAME = "bin/shank2-story-coop.exe"
KEYS = "patch/Coop-Key-Settings.ps1"
INTEGRITY = "CampaignCoop/integrity.sha256"
STOCK_HASH = "3cd7aeb0d9f135dc82c4bba491463ecb85fec9aa33b9189ab2cee5160dd045d3"


def sha(data):
    return hashlib.sha256(data).hexdigest()


def require(condition, message):
    if not condition:
        raise ValueError(message)


def safe_name(name):
    path = PurePosixPath(name)
    require(path.parts and path.as_posix() == name and
            all(re.fullmatch(r"[a-zA-Z0-9_.-]+", p) and not p.endswith(".") and
                not re.fullmatch(r"(?i:con|prn|aux|nul|com\d|lpt\d)(\..*)?", p)
                for p in path.parts), f"Unsafe relative path: {name}")
    return name


def read(root, name):
    path = root / safe_name(name)
    require(path.resolve(strict=True) == path and path.is_file(),
            f"Expected a regular file under {root}: {name}")
    return path.read_bytes()


def release_target(name):
    """Only the manifest's installable resources may enter the release."""
    if name in (ENTRY, KEYS, "Coop-Key-Settings.cmd", "CampaignCoop/Steam.pyw", INTEGRITY,
                "CampaignCoop/patch/campaign.json", "data/lancampaign.lua",
                "data/stategraphs/primo_darkroad.lua", "data/stategraphs/squashing_crate.lua"):
        return True
    return bool(re.fullmatch(
        r"data-pc/ui/[\w-]+\.chui|CampaignCoop/patch/\w+\.py|"
        r"CampaignCoop/runtime/(?:pythonw?\.exe|python312\.(?:_pth|dll)|vcruntime140\.dll|"
        r"LICENSE\.txt|DLLs/[\w.-]+\.(?:dll|pyd)|Lib/.+\.py|"
        r"tcl/.+/(?:tclIndex|[\w.-]+\.(?:tcl|enc|msg|terms|tm)))", name))


def checksums(files):
    return "".join(f"{sha(data)}  {name}\n" for name, data in sorted(files.items())).encode("ascii")


def verify_game(game, manifest, recipe):
    game = game.resolve(strict=True)
    for name, expected in manifest["guards"].items():
        require(sha(read(game, name)) == expected, f"Unsupported Steam file: {name}")
    for row in manifest["files"]:
        if row.get("original_sha256") and row["path"] != ENTRY:
            require(sha(read(game, row["path"])) == row["original_sha256"],
                    f"Expected original game file: {row['path']}")
    stock = read(game, ENTRY)
    require(len(stock) == recipe["source_size"] and sha(stock) == recipe["input_sha256"],
            "Unsupported bin/shank2.exe; provide an unmodified supported Steam copy.")
    rebuilt = bytearray(stock)
    end = 0
    for edit in recipe["patches"]:
        offset = edit["offset"]
        before, after = bytes.fromhex(edit["before"]), bytes.fromhex(edit["after"])
        require(before and end <= offset and offset + len(before) <= len(stock) and
                len(before) == len(after) and stock[offset:offset + len(before)] == before,
                f"Executable patch precondition failed at {offset:#x}")
        end = offset + len(before)
        rebuilt[offset:end] = after
    rebuilt.extend(base64.b64decode(recipe["append"], validate=True))
    require(len(rebuilt) == recipe["target_size"] and sha(rebuilt) == recipe["output_sha256"],
            "Reconstructed executable does not match the release manifest.")
    print(f"Verified reconstructed EXE: {recipe['output_sha256']}")


def collect(game):
    files = {name: read(SOURCE, name) for name in META}
    manifest = json.loads(files["patch/manifest.json"])
    recipe = json.loads(files["patch/exe-recipe.json"])
    require(manifest["format"] == 1 and manifest["profile"] == "MOD-EN" and
            manifest["version"] == VERSION and
            manifest["includes_mod"] and not manifest["includes_localization"],
            f"Expected the original-game MOD v{VERSION}.")
    require(manifest["original_exe_sha256"] == recipe["input_sha256"] == STOCK_HASH,
            "Unsupported original executable hash.")
    for name in manifest["guards"]:
        require(safe_name(name).startswith(("bin/", "data/", "data-pc/")),
                f"Invalid guard: {name}")
    targets = set()
    payload = {}
    for row in manifest["files"]:
        target = safe_name(row["path"])
        require(target.casefold() not in targets and target == row["targetRelative"],
                f"Invalid or duplicate install target: {target}")
        targets.add(target.casefold())
        if target == GAME:
            require(row["recipe"] == "exe-recipe.json" and "relative" not in row
                    and row["sha256"] == recipe["output_sha256"]
                    and row["size"] == recipe["target_size"],
                    f"Executable recipe does not match manifest: {target}")
            continue
        name = KEYS if target == KEYS else f"patch/payload/{target}"
        require(release_target(target) and "recipe" not in row and
                name == f"patch/{row['relative']}", f"Unexpected release member: {target}")
        data = read(SOURCE, name)
        require(len(data) == row["size"] and sha(data) == row["sha256"],
                f"Payload does not match manifest: {name}")
        files[name] = payload[target] = data
    require(GAME in targets and {ENTRY, KEYS, INTEGRITY, "CampaignCoop/Steam.pyw",
            "CampaignCoop/patch/radmin_lan.py", "CampaignCoop/patch/lan_steam.py",
            "CampaignCoop/runtime/pythonw.exe", "CampaignCoop/runtime/python312.dll"} <= payload.keys(),
            "Missing runtime, launcher or game entries.")
    config = json.loads(payload["CampaignCoop/patch/campaign.json"])
    require(config["language"] == "en" and
            all(config[k] == recipe[k] for k in ("input_sha256", "output_sha256",
                                                   "source_size", "target_size")),
            "Runtime settings disagree with the executable recipe.")
    verified = {n:b for n,b in payload.items() if n.startswith("CampaignCoop/patch/") or
                n in (ENTRY, "CampaignCoop/Steam.pyw", "CampaignCoop/runtime/pythonw.exe",
                      "CampaignCoop/runtime/python312.dll")}
    require(checksums(verified) == payload[INTEGRITY], "Launcher integrity list mismatch.")
    if game:
        verify_game(game, manifest, recipe)
    files["patch/SHA256SUMS.txt"] = checksums(files)
    return f"Shank2-v{manifest['version']}-MOD", files


def package(out, name, files):
    out = out.resolve()
    require(not out.exists(), f"Output already exists; choose a new directory: {out}")
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".shank2-build-", dir=out.parent) as work:
        stage = Path(work) / "result"
        folder = stage / name
        folder.mkdir(parents=True)
        archive = stage / f"{name}.zip"
        with zipfile.ZipFile(archive, "w") as z:
            for member, data in sorted(files.items()):
                path = folder / member
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(data)
                info = zipfile.ZipInfo(member, date_time=(2026, 12, 26, 0, 0, 0))
                info.create_system = 0
                z.writestr(info, data, compress_type=zipfile.ZIP_DEFLATED, compresslevel=6)
        with zipfile.ZipFile(archive) as z:
            require(z.namelist() == sorted(files) and
                    all(z.read(member) == (folder / member).read_bytes() for member in files),
                    "ZIP does not match the release directory.")
        digest = sha(archive.read_bytes())
        stage.rename(out)
    print(f"{digest}  {out / archive.name} (zlib {zlib.ZLIB_RUNTIME_VERSION})")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--game-dir", type=Path, help="Verify an unmodified Steam game, read-only")
    mode.add_argument("--package-only", action="store_true", help="Package without game-side verification")
    parser.add_argument("--out", type=Path, default=ROOT / "dist", help="New output directory")
    args = parser.parse_args()
    try:
        out = args.out.resolve()
        require(not out.is_relative_to(SOURCE), "Choose an output outside the release inputs.")
        if args.game_dir:
            require(not out.is_relative_to(args.game_dir.resolve()), "Choose an output outside the game.")
        package(out, *collect(args.game_dir))
    except (OSError, ValueError, KeyError, TypeError) as error:
        parser.exit(1, f"Build failed: {error}\n")


if __name__ == "__main__":
    main()
