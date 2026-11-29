"""Build the local terrain and Dirty Docks crane fixes from the Steam assets."""
import argparse
import json
from pathlib import Path
import sys
import zipfile

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent/name) for name in ('story-coop-v40-local-options','story-coop-v04')]
from build_options import KS_ARCH_X86, KS_MODE_32, Ks, reconstruct, sections, sha
from loadout_code import hash_name
from read_graph import LuaRuntime, convert, lua_type


STOCK_HASH = '3cd7aeb0d9f135dc82c4bba491463ecb85fec9aa33b9189ab2cee5160dd045d3'
BOAT = Path('data/stategraphs/squashing_crate.lua')
BOAT_STOCK_HASH = 'b62be68eded6136306984a1c1dd92eed4935c8cf0020398c9cc6b3c76192f1c3'
WATER_ENTRY, WATER_HELPER = 0x801115, 0x801200
WATER_PENDING = 0x802060


def water_code(asm):
    # ESI and EDI are the dying actor and their partner. Keep wet-death
    # provenance until the partner lands, even after the graph enters dead.
    return asm(f'''
        cmp eax,{hash_name('dead_water')};je water
        cmp eax,{hash_name('dead')};jne ordinary
        cmp [ebx*8+{WATER_PENDING}],esi;jne ordinary
        mov edx,[0x7ff020];cmp [ebx*8+{WATER_PENDING+4}],edx;jne ordinary
        jmp land
        water:mov [ebx*8+{WATER_PENDING}],esi
        mov edx,[0x7ff020];mov [ebx*8+{WATER_PENDING+4}],edx
        land:
        cmp dword ptr [ebx*4+0x802020],0;jne done
        mov ecx,edi;call 0x40bb40;test eax,eax;jz done
        cmp dword ptr [eax+0x38],0;jne done
        jmp 0x801145
        ordinary:
        mov dword ptr [ebx*8+{WATER_PENDING}],0
        cmp eax,{hash_name('dead_fall')};je terrain
        jmp {WATER_ENTRY+7}
        terrain:jmp 0x801145
        done:jmp 0x8011c4
    ''',WATER_HELPER)


def rescue(image):
    _,_,off = sections(image)
    out = bytearray(image)
    ks = Ks(KS_ARCH_X86,KS_MODE_32)
    asm = lambda text,address: bytes(ks.asm(text,address)[0])

    def write(address, old, new):
        pos = off(address)
        assert len(old)==len(new) and image[pos:pos+len(old)]==old, hex(address)
        out[pos:pos+len(new)] = new

    assert image[off(WATER_PENDING):off(WATER_PENDING)+16] == bytes(16)
    body = water_code(asm)
    assert len(body) <= 0x100
    write(WATER_HELPER,b'\xcc'*len(body),body)
    write(WATER_ENTRY,asm(f'cmp eax,{hash_name("dead_fall")};je 0x801145',WATER_ENTRY),
          asm(f'jmp {WATER_HELPER};nop;nop',WATER_ENTRY))
    return bytes(out)


def boat_conditions(graph):
    states = {state[b'name']:state for state in graph[b'States'].values()}
    first,second = (states[name][b'transitions'][2] for name in (b'moveleft',b'moveright'))
    assert first[b'dest']==b'moveright' and second[b'dest']==b'moveleft'
    right,left = first[b'condition'],second[b'condition']
    assert right[b'type']==left[b'type']==b'probe'
    assert right[b'offset'][1]==1000 and left[b'offset'][1]==-1000
    # Each state retains its direction when both side probes are true.
    # The existing center/stop transition still has first priority.
    return ((first,right,left),(second,left,right))


def lua_literal(value):
    if lua_type(value)=='table':
        fields = sorted(value.items(),key=lambda row: (isinstance(row[0],bytes),row[0]))
        if all(key==index for index,(key,_) in enumerate(fields,1)):
            return '{'+','.join(lua_literal(item) for _,item in fields)+'}'
        entries = (f'[{lua_literal(key)}]={lua_literal(item)}' for key,item in fields)
        return '{'+','.join(entries)+'}'
    if isinstance(value,bytes):
        return '"'+''.join(f'\\{byte:03d}' for byte in value)+'"'
    if isinstance(value,bool):
        return 'true' if value else 'false'
    if isinstance(value,(int,float)):
        return repr(value)
    raise TypeError(f'Unexpected graph value {type(value).__name__}')


def fix_boat(raw):
    assert sha(raw)==BOAT_STOCK_HASH
    lua = LuaRuntime(encoding=None)
    lua.execute(convert(raw))
    graph = lua.globals()[b'StateGraph']
    assert graph[b'name']==b'squashing_crate'
    for transition,opposite,forward in boat_conditions(graph):
        still_targeting = lua.table_from({b'type':b'not', b'node':forward})
        transition[b'condition'] = lua.table_from({b'type':b'and',
                                                 b'children':lua.table_from((opposite,still_targeting))})
    source = ('StateGraph='+lua_literal(graph)).encode('ascii')
    chunk = lua.eval(b'function(src,name) return string.dump(assert(loadstring(src,name))) end')(
        source,b'@data/stategraphs/squashing_crate.lua')
    return convert(chunk,size_t=4)


def build(game, dest, *, chinese=False, stock_exe=None):
    stock = (stock_exe or game/'bin/shank2.exe').read_bytes()
    assert sha(stock)==STOCK_HASH
    suffix = '-CHS' if chinese else ''
    package = HERE.parents[1]/'outputs'/f'Shank2-v0.10.7-MOD{suffix}.zip'
    with zipfile.ZipFile(package) as archive:
        recipe = json.loads(archive.read('patch/exe-recipe.json'))
    base = reconstruct(stock,recipe)
    image = rescue(base)
    assert image[:len(stock)]==base[:len(stock)]
    boat = (game/BOAT).read_bytes()
    fixed = fix_boat(boat)
    dest.mkdir(parents=True,exist_ok=True)
    (dest/'bin').mkdir(exist_ok=True)
    (dest/BOAT).parent.mkdir(parents=True,exist_ok=True)
    (dest/'bin/shank2-local-hazards-test.exe').write_bytes(image)
    (dest/BOAT).write_bytes(fixed)
    report = {'base_exe':sha(base),'exe':sha(image),'boat_source':sha(boat),'boat':sha(fixed)}
    print(json.dumps(report,indent=2))


if __name__=='__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('game',type=Path)
    p.add_argument('dest',type=Path)
    p.add_argument('--chinese',action='store_true')
    p.add_argument('--stock-exe',type=Path)
    a = p.parse_args()
    if a.game.resolve()==a.dest.resolve():
        p.error('Choose a separate test destination')
    build(a.game,a.dest,chinese=a.chinese,stock_exe=a.stock_exe)
