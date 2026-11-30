"""Keep synthetic XInput and co-op bindings inside Local Co-op."""
import argparse
import base64
import json
from pathlib import Path
import sys
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/'story-coop-v40-local-options'))
from build_options import APIS, KS_ARCH_X86, KS_MODE_32, Ks, ROOT, load_build, reconstruct, sections, sha

VERSION = '0.10.9'
BASE_HASHES = {'en':'f1b0e3adb42725f3f7d540eca7643f734e989cd94dcfe511fb2efc43dd704ec7',
               'chs':'3f64424b83afb262a06248d29fdaab9da23612c756ffe7ce8f33c694f963ae1e'}


def native(image):
    if sha(image) not in BASE_HASHES.values():
        raise ValueError('Expected the verified v0.10.8 executable')
    c,d,off = sections(image)
    ks = Ks(KS_ARCH_X86,KS_MODE_32)
    asm = lambda source,address: bytes(ks.asm(source,address)[0])
    out = bytearray(image)

    def write(va,before,after):
        address = off(va)
        assert len(before)==len(after) and image[address:address+len(before)]==before,hex(va)
        out[address:address+len(after)] = after

    for i,(site,_,iat,_) in enumerate(APIS):
        adapter = c+0x29b0+i*0x60
        gate = c+0x1600+i*0x20
        compare = f'cmp dword ptr [{d+0x84}],2'
        original = asm(compare,adapter)
        address = off(site)
        assert image[address:address+6]==asm(f'jmp {adapter};nop',site)
        # Preserve the comparison flags for the original adapter branch.
        code = asm(f'''cmp dword ptr [{d+4}],1;jne normal
                       {compare};jmp {adapter+len(original)}
                       normal:jmp dword ptr [{iat}]''',gate)
        assert len(code)<=0x20
        write(gate,b'\xcc'*len(code),code)
        write(adapter,original,asm(f'jmp {gate}',adapter).ljust(len(original),b'\x90'))
    return bytes(out)


def build(game, output, lang):
    suffix = '-CHS' if lang=='chs' else ''
    with ZipFile(ROOT/'outputs'/f'Shank2-v0.10.8-MOD{suffix}.zip') as archive:
        files = {name:archive.read(name) for name in archive.namelist() if name!='patch/SHA256SUMS.txt'}
    manifest = json.loads(files['patch/manifest.json'])
    recipe = json.loads(files['patch/exe-recipe.json'])
    stock = (game/'bin/shank2.exe').read_bytes()
    base = reconstruct(stock,recipe)
    assert sha(base)==BASE_HASHES[lang]
    result = native(base)
    assert result[:len(stock)]==base[:len(stock)]
    recipe.update(append=base64.b64encode(result[len(stock):]).decode('ascii'),output_sha256=sha(result))
    assert reconstruct(stock,recipe)==result
    manifest['version'] = VERSION
    for row in manifest['files']:
        if 'recipe' in row:
            row['sha256'] = sha(result)
    validation = json.loads(files['patch/VALIDATION.json'])
    validation.update(version=VERSION,base_release='0.10.8',scope='Single-player native input isolation')
    for name,doc in [('manifest',manifest),('exe-recipe',recipe),('VALIDATION',validation)]:
        files[f'patch/{name}.json'] = (json.dumps(doc,indent=2,ensure_ascii=False)+'\n').encode()
    readme = 'README.md' if lang=='en' else '说明.md'
    note = ('Single Player uses the original keyboard and controller bindings. The co-op settings, including separate dodge keys, apply in Local Co-op.'
            if lang=='en' else '单人战役沿用游戏原有键位和手柄检测。双人闪避键及其他双人键位在本地双人模式生效。')
    content = files[readme].decode('utf-8-sig').replace('0.10.8',VERSION,1)
    files[readme] = (content.rstrip()+'\n\n'+note+'\n').encode()
    files['patch/SHA256SUMS.txt'] = ''.join(f'{sha(data)}  {name}\n' for name,data in sorted(files.items())).encode()
    builder = load_build()
    builder.verify_game(game,manifest,recipe)
    builder.package(output,f'Shank2-v{VERSION}-MOD{suffix}',files)


if __name__=='__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('stock_game',type=Path)
    parser.add_argument('output',type=Path)
    parser.add_argument('--lang',choices=('en','chs'),required=True)
    args = parser.parse_args()
    build(args.stock_game,args.output,args.lang)
