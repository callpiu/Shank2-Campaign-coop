"""Combine the tested local fixes into the two v0.10.8 MOD packages."""
import base64
import json
import sys

from build_hazards import BOAT, BOAT_STOCK_HASH, HERE, fix_boat, reconstruct, rescue, sha
from build_options import load_build
from pathlib import Path
from zipfile import ZipFile

ROOT = HERE.parents[1]
sys.path.insert(0,str(HERE.parent/'story-coop-v43-chords'))
from build_chords import native as chords

NOTES = {
    'en': ('In `Coop-Key-Settings.cmd`, hold Ctrl, Shift or Alt while pressing the main key to bind a chord. Save and restart the game.\n\n'
           'Fixed the Dirty Docks crushing boat stalling between players and restored teammate rescue after falling into water.'),
    'chs': ('在 `Coop-Key-Settings.cmd` 中，按住 Ctrl、Shift 或 Alt 再按主键即可绑定组合键。保存后重启游戏。\n\n'
            '修复 Dirty Docks 两人分站两侧时的压船卡住，以及队友落水后无法在岸上救援的问题。'),
}


def build(stock_game, game_assets, out, lang):
    suffix = '-CHS' if lang=='chs' else ''
    source = ROOT/'outputs'/f'Shank2-v0.10.8-Chords-Test-MOD{suffix}.zip'
    with ZipFile(source) as archive:
        files = {name:archive.read(name) for name in archive.namelist() if name!='patch/SHA256SUMS.txt'}
    recipe = json.loads(files['patch/exe-recipe.json'])
    manifest = json.loads(files['patch/manifest.json'])
    stock = (stock_game/'bin/shank2.exe').read_bytes()
    image = reconstruct(stock,recipe)
    with ZipFile(ROOT/'outputs'/f'Shank2-v0.10.7-MOD{suffix}.zip') as archive:
        base = reconstruct(stock,json.loads(archive.read('patch/exe-recipe.json')))
    assert chords(base)==image
    combined = rescue(image)
    assert combined==chords(rescue(base)) and combined[:len(stock)]==image[:len(stock)]
    recipe.update(append=base64.b64encode(combined[len(stock):]).decode('ascii'),output_sha256=sha(combined))
    assert reconstruct(stock,recipe)==combined
    for row in manifest['files']:
        if 'recipe' in row:
            row.update(sha256=sha(combined),size=len(combined))
    fixed_boat = fix_boat((game_assets/BOAT).read_bytes())
    assert fixed_boat==(HERE/'playtest'/BOAT).read_bytes()
    target = BOAT.as_posix()
    payload = 'payload/'+target
    assert target not in {row['path'] for row in manifest['files']}
    manifest['files'].append(dict(path=target,targetRelative=target,relative=payload,
                                  size=len(fixed_boat),sha256=sha(fixed_boat),original_sha256=BOAT_STOCK_HASH))
    files['patch/'+payload] = fixed_boat
    manifest['version'] = '0.10.8'
    validation = dict(version='0.10.8',base_release='0.10.7',online_campaign=False,
                      changes=['modifier chords','Dirty Docks crushing boat','water rescue'])
    for name, doc in [('manifest',manifest),('exe-recipe',recipe),('VALIDATION',validation)]:
        files[f'patch/{name}.json'] = (json.dumps(doc,indent=2,ensure_ascii=False)+'\n').encode()
    readme = 'README.md' if lang=='en' else '说明.md'
    heading = 'What changed in v0.10.8' if lang=='en' else 'v0.10.8 更新'
    files[readme] = (files[readme].decode('utf-8-sig').replace('0.10.7','0.10.8').rstrip()
                    +f'\n\n## {heading}\n\n'+NOTES[lang]+'\n').encode()
    files['patch/SHA256SUMS.txt'] = ''.join(f'{sha(data)}  {name}\n' for name,data in sorted(files.items())).encode()
    if lang=='en':
        assert all(name.isascii() for name in files)
    assert not any(name.lower().endswith(('.exe','.dll','.zip','.rar','.7z')) for name in files)
    builder = load_build()
    builder.verify_game(stock_game,manifest,recipe)
    builder.package(out,f'Shank2-v0.10.8-MOD{suffix}',files)


if __name__=='__main__':
    stock, assets, en, chs = map(Path,sys.argv[1:])
    build(stock,assets,en,'en')
    build(stock,assets,chs,'chs')
