"""Run the real settings and x86 input paths with legacy and chord files."""
import json
import os
from pathlib import Path
import struct
import subprocess
import tempfile

from build_chords import HERE, KS_ARCH_X86, KS_MODE_32, Ks, reconstruct, sections
from test_options import RUNTIME_BIN, STOCK_GAME, fixture


def run(lang, exe, folder):
    package = HERE/f'candidate-{lang}-r2'/f'Shank2-Chords-Test-{lang}'
    settings = package/'patch/payload/patch/Coop-Key-Settings.ps1'
    subprocess.run(['powershell.exe','-NoProfile','-STA','-File',str(settings),
                    '-GamePath',str(folder),'-SmokeTest'], check=True, timeout=30)
    raw = (STOCK_GAME/'bin/shank2.exe').read_bytes()
    recipe = json.loads((package/'patch/exe-recipe.json').read_bytes())
    image = bytes(reconstruct(raw, recipe))
    c, d, offset = sections(image)
    test = bytearray(fixture(image, lang))
    key_file = exe.with_name('Shank2-Coop-Keys.dat')
    dodge_file = exe.with_name('Shank2-Coop-Dodge.dat')
    key_values = [0x41,0x44,0x57,0x53,0x20,1,0x4b,2,0x55,0x49,0x0d,0x51,0x4f,
                  0x25,0x27,0x26,0x28,0x60,0x61,0x62,0x63,0x64,0x65,0x67,0x66,0x75,0x76]
    env = dict(os.environ)
    env['PATH'] = str(RUNTIME_BIN)+os.pathsep+env.get('PATH','')
    assembler = Ks(KS_ARCH_X86, KS_MODE_32)

    def code(addr, source):
        program = bytes(assembler.asm(source, addr)[0])
        pos = offset(addr)
        test[pos:pos+len(program)] = program

    def launch(expected):
        exe.write_bytes(test)
        result = subprocess.run([str(exe)],cwd=folder,env=env,
                                creationflags=subprocess.CREATE_NO_WINDOW,timeout=10)
        assert result.returncode == expected, (lang, expected, result.returncode)

    def config(key, dodge):
        values = key_values.copy()
        values[5] = key
        key_file.write_bytes(b'S2K1'+struct.pack('<28I', 2, *values))
        dodge_file.write_bytes(b'S2D1'+struct.pack('<4I', dodge,0x43,0x68,0x69))

    config(1,0x5a)
    launch(2)
    config(0x301,0x35a)
    launch(13)  # Missing Ctrl + Shift: primary key alone has no effect.
    code(c+0x2c40, '''mov eax,[esp+4];cmp eax,1;je down;cmp eax,0x5a;je down
        cmp eax,0x11;je down;cmp eax,0x10;je down;xor eax,eax;ret 4
        down:mov eax,0x8001;ret 4''')
    launch(2)   # With both modifiers: the live attack and dodge mappings fire.
    config(0x701,0x35a)
    launch(13)  # Alt also required by attack.
    config(0x801,0x35a)
    launch(0)   # Invalid high bits reject the file and leave default mode.
    config(0x301,0x800)
    launch(2)   # Invalid dodge encoding falls back to Z, which is down.
    print(f'{lang}: settings smoke test and six real x86 boot/input cases passed')


if __name__ == '__main__':
    with tempfile.TemporaryDirectory(prefix='chord-verify-', dir=HERE) as tmp:
        folder = Path(tmp)
        bin_dir = folder/'bin'
        bin_dir.mkdir()
        (bin_dir/'shank2.exe').touch()  # Editor checks the location, never launches it.
        for lang in ('en','chs'):
            run(lang, bin_dir/'native-test.exe', folder)
