"""Build isolated chord candidates from the frozen v0.10.7 packages."""
import argparse
import base64
import json
from pathlib import Path
import re
import sys
import zipfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / 'story-coop-v40-local-options'))
from build_options import ROOT, KS_ARCH_X86, KS_MODE_32, Ks, load_build, reconstruct, sections, sha

from chord_settings import extend

VERSION = '0.10.8-chords-test'


def native(raw):
    c, _, off = sections(raw)
    out = bytearray(raw)
    ks = Ks(KS_ARCH_X86, KS_MODE_32)
    asm = lambda source, addr: bytes(ks.asm(source, addr)[0])
    poll, validate = c+0x1400, c+0x1500

    def replace(addr, old, new):
        pos = off(addr)
        assert len(old) == len(new) and raw[pos:pos+len(old)] == old, hex(addr)
        out[pos:pos+len(old)] = new

    def put(addr, source):
        blob = asm(source, addr)
        assert len(blob) <= 0x100
        replace(addr, b'\xcc' * len(blob), blob)

    # A legacy single key uses the original stdcall API directly.
    # A chord is down only while its primary and exact modifiers are down.
    put(poll, '''
        cmp dword ptr [esp+4],255;ja chord
        jmp dword ptr [0x72e224]
        chord:push ebx;mov ebx,[esp+8]
        movzx eax,bl;push eax;call dword ptr [0x72e224]
        test ax,0x8000;jz inactive
        shr ebx,8
        push 0x11;call dword ptr [0x72e224]
        shr ax,15;xor bl,al;test bl,1;jnz inactive
        push 0x10;call dword ptr [0x72e224]
        shr ax,14;xor bl,al;test bl,2;jnz inactive
        push 0x12;call dword ptr [0x72e224]
        shr ax,13;xor bl,al;test bl,4;jnz inactive
        mov eax,0x8000;pop ebx;ret 4
        inactive:xor eax,eax;pop ebx;ret 4
    ''')
    # Keep both file lengths and layouts. CF/ZF encode the old JA rejection.
    put(validate, 'cmp eax,0x7fe;ja done;movzx eax,al;dec eax;cmp eax,253;done:ret')
    old_check = asm('dec eax;cmp eax,253', 0)
    for start, size in ((c+0x2100, 0x100), (c+0x2800, 0x100)):
        region = raw[off(start):off(start)+size]
        assert region.count(old_check) == 1
        addr = start+region.index(old_check)
        replace(addr, old_check, asm(f'call {validate};nop', addr))

    call_key = bytes.fromhex('ff1524e27200')
    for start, size, count in ((c+0x400,0x300,24), (c+0x8c0,0x40,2),
                               (c+0x2200,0x100,2), (0x801c05,6,1)):
        sites = list(re.finditer(re.escape(call_key),raw[off(start):off(start)+size]))
        assert len(sites) == count, (hex(start), len(sites))
        for site in sites:
            addr = start+site.start()
            replace(addr, call_key, asm(f'call {poll};nop', addr))
    return bytes(out)


def build(game, lang, dest):
    suffix = '-CHS' if lang == 'chs' else ''
    with zipfile.ZipFile(ROOT/'outputs'/f'Shank2-v0.10.7-MOD{suffix}.zip') as src:
        files = {p:src.read(p) for p in src.namelist() if p != 'patch/SHA256SUMS.txt'}
    recipe = json.loads(files['patch/exe-recipe.json'])
    manifest = json.loads(files['patch/manifest.json'])
    stock = (game/'bin/shank2.exe').read_bytes()
    baseline = reconstruct(stock, recipe)
    image = native(bytes(baseline))
    # Original-file edits remain identical: all chord changes are either in
    # appended MOD sections or the existing pause API call in .coop/.camx.
    assert image[:len(stock)] == baseline[:len(stock)]
    recipe.update(append=base64.b64encode(image[len(stock):]).decode(), output_sha256=sha(image))
    assert reconstruct(stock, recipe) == image
    payload = 'patch/Coop-Key-Settings.ps1'
    for path in (payload, 'patch/payload/'+payload):
        files[path] = extend(files[path], lang)
    for row in manifest['files']:
        if 'recipe' in row:
            row['sha256'] = sha(image)
        if row['path'] == payload:
            raw = files['patch/'+row['relative']]
            row.update(size=len(raw), sha256=sha(raw))
    manifest['version'] = VERSION
    for path, data in (('manifest', manifest), ('exe-recipe', recipe), ('VALIDATION', {
        'version': VERSION, 'base_release': '0.10.7', 'scope': 'Local chord test', 'lan': False,
    })):
        files[f'patch/{path}.json'] = (json.dumps(data, indent=2, ensure_ascii=False)+'\n').encode()
    files['patch/SHA256SUMS.txt'] = ''.join(
        f'{sha(raw)}  {path}\n' for path, raw in sorted(files.items())).encode()
    builder = load_build()
    builder.verify_game(game, manifest, recipe)
    builder.package(dest, f'Shank2-Chords-Test-{lang}', files)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--game-dir', type=Path, required=True)
    parser.add_argument('--lang', choices=('en','chs'), required=True)
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args()
    build(args.game_dir, args.lang, args.out)
