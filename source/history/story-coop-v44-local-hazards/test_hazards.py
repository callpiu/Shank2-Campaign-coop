"""Check both authored transitions and run the patched terrain path as x86."""
import json
import os
from pathlib import Path
import subprocess
import tempfile
import zipfile

from build_hazards import BOAT, HERE, Ks, KS_ARCH_X86, KS_MODE_32, WATER_PENDING
from build_hazards import LuaRuntime, convert, fix_boat, hash_name, reconstruct, rescue, sections
from build_options import pefile
from read_graph import plain


STOCK = HERE.parent/'story-coop-v09-fixes/upgrade-fixture'
GAME_COPY = HERE.parent/'story-coop-v43-chords/playtest'


def graph_test():
    source = (GAME_COPY/BOAT).read_bytes()
    assert convert(convert(source),size_t=4)==source

    def read(raw):
        vm = LuaRuntime()
        vm.execute(convert(raw))
        return plain(vm.globals().StateGraph)

    original, patched = read(source), read(fix_boat(source))
    original_states = {s['name']:s for s in original['States'].values()}
    patched_states = {s['name']:s for s in patched['States'].values()}
    for direction,opposite in (('moveleft','moveright'),('moveright','moveleft')):
        value = patched_states[direction]['transitions']['2']['condition']
        existing = original_states[direction]['transitions']['2']['condition']
        forward = original_states[opposite]['transitions']['2']['condition']
        assert value=={'type':'and','children':{'1':existing,'2':{'type':'not','node':forward}}}
        assert existing['offset']['1'] == -forward['offset']['1']
        patched_states[direction]['transitions']['2']['condition'] = existing
    assert original==patched


def water_test(raw):
    image = bytearray(rescue(raw))
    _,_,off = sections(image)
    pe = pefile.PE(data=bytes(image),fast_load=True)
    asm = Ks(KS_ARCH_X86,KS_MODE_32)
    boot = 0x6451e0
    a1,a2,graph1,graph2,body1,body2,health1,health2,moves = range(0x802700,0x802b80,0x80)

    def code(address,text):
        data = bytes(asm.asm(text,address)[0])
        pos = off(address)
        image[pos:pos+len(data)] = data

    def step(case, seat, graph, *, grounded=0, health='0x42c80000', generation=12, count=0):
        actor,partner = (a1,a2) if seat==0 else (a2,a1)
        sg,pbody,php = (graph1,body2,health2) if seat==0 else (graph2,body1,health1)
        return f'''
            mov ecx,{case};mov [ebp-4],ecx
            mov dword ptr [0x7ff020],{generation}
            mov dword ptr [{sg+0x34}],{hash_name(graph)}
            mov dword ptr [{pbody+0x38}],{grounded}
            mov dword ptr [{php+0xa0}],{health}
            mov esi,{actor};mov edi,{partner};mov ebx,{seat}
            call 0x801100
            cmp dword ptr [{moves}],{count};jne fail
        '''

    code(0x40e290,'mov eax,[ecx];ret')
    code(0x40bb40,'mov eax,[ecx+4];ret')
    code(0x40e270,'mov eax,[ecx+8];ret')
    code(0x4e77c0,'mov eax,[esp+4];mov ecx,[esp+8];mov eax,[eax];mov [ecx],eax;ret 8')
    code(0x4e9b60,f'mov eax,[ecx];mov [edx],eax;inc dword ptr [{moves}];ret 8')
    code(0x4d1520,f'mov eax,[esp+4];mov [{moves+4}],eax;ret 4')
    code(boot,f'''
        push ebp;mov ebp,esp;sub esp,4
        mov dword ptr [{a1}],{graph1};mov dword ptr [{a1+4}],{body1};mov dword ptr [{a1+8}],{health1}
        mov dword ptr [{a2}],{graph2};mov dword ptr [{a2+4}],{body2};mov dword ptr [{a2+8}],{health2}
        mov dword ptr [{body2}],1234
        {step(1,0,'dead_water',grounded=2)}
        cmp dword ptr [{WATER_PENDING}],{a1};jne fail
        {step(2,0,'dead',grounded=2)}
        {step(3,0,'dead',health=0)}
        {step(4,0,'dead',count=1)}
        cmp dword ptr [{body1}],1234;jne fail
        cmp dword ptr [{moves+4}],{hash_name('dead')};jne fail
        {step(5,0,'dead',count=1)}
        {step(6,0,'idle',count=1)}
        cmp dword ptr [{WATER_PENDING}],0;jne fail
        {step(7,1,'dead_water',grounded=2,count=1)}
        cmp dword ptr [{WATER_PENDING+8}],{a2};jne fail
        {step(8,1,'dead',generation=13,count=1)}
        cmp dword ptr [{WATER_PENDING+8}],0;jne fail
        {step(9,1,'dead_water',generation=13,count=2)}
        {step(10,0,'dead_fall',grounded=2,generation=13,count=3)}
        xor eax,eax;jmp exit
        fail:mov eax,[ebp-4]
        exit:push eax;call dword ptr [0x72e094]
    ''')
    ep = pe.OPTIONAL_HEADER.get_field_absolute_offset('AddressOfEntryPoint')
    image[ep:ep+4]=(boot-0x400000).to_bytes(4,'little')
    with tempfile.TemporaryDirectory(prefix='water-x86-',dir=HERE) as folder:
        executable = Path(folder)/'water.exe'
        executable.write_bytes(image)
        env = dict(os.environ)
        env['PATH'] = str(GAME_COPY/'bin')+os.pathsep+env.get('PATH','')
        run = subprocess.run([str(executable)],cwd=folder,env=env,timeout=12,
                             creationflags=subprocess.CREATE_NO_WINDOW)
        assert run.returncode==0,run.returncode


if __name__=='__main__':
    graph_test()
    stock = (STOCK/'bin/shank2.exe').read_bytes()
    for suffix in ('','-CHS'):
        with zipfile.ZipFile(HERE.parents[1]/'outputs'/f'Shank2-v0.10.7-MOD{suffix}.zip') as z:
            raw = reconstruct(stock,json.loads(z.read('patch/exe-recipe.json')))
        water_test(raw)
    print('Boat graph round-trip and both x86 water-rescue builds passed.')
