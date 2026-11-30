"""Exercise the exact x86 input entries in native and local campaign modes."""
import json
import os
from pathlib import Path
import subprocess
import tempfile
from zipfile import ZipFile

from build_solo_input import APIS, HERE, KS_ARCH_X86, KS_MODE_32, Ks, ROOT, native, reconstruct, sections
from build_options import pefile
from test_options import STOCK_GAME,RUNTIME_BIN


def fixture(image):
    c,d,off=sections(image)
    data=bytearray(image)
    ks=Ks(KS_ARCH_X86,KS_MODE_32)
    mode=d+4
    packet=d+0x1c00
    boot=c+0x2d00

    def code(address,source):
        raw=bytes(ks.asm(source,address)[0])
        start=off(address)
        data[start:start+len(raw)]=raw

    for i,(_,_,iat,pop) in enumerate(APIS):
        entry=c+0x2c00+i*0x30
        code(entry,f'cmp dword ptr [esp+4],1;jne bad;mov eax,{1167+i};ret {pop};bad:mov eax,777;ret {pop}')
        for op in (b'\xff\x15',b'\xff\x25'):
            data=data.replace(op+iat.to_bytes(4,'little'),op+(d+0x1e00+4*i).to_bytes(4,'little'))
        start=off(d+0x1e00+4*i)
        data[start:start+4]=entry.to_bytes(4,'little')
    # Inactive modes must defer to all four original APIs, including absent
    # XInput devices. Run again after enabling synthetic input in the same process.
    def native_calls(generation):
        return '\n'.join(
            f'mov ebx,{generation+i};mov esi,esp;'
            +('push 0;' if pop==12 else '')+
            f'push {packet};push 1;call {site};cmp eax,{1167+i};jne fail;cmp esp,esi;jne fail'
            for i,(site,_,_,pop) in enumerate(APIS))
    code(boot,f'''
        mov dword ptr [{d+0x84}],0
        mov dword ptr [{mode}],0
        {native_calls(11)}
        mov dword ptr [{mode}],1
        mov ebx,20
        push {packet};push 1;call {APIS[0][0]};test eax,eax;jnz fail
        mov dword ptr [{mode}],0
        {native_calls(21)}
        mov dword ptr [{d+0x84}],2
        {native_calls(31)}
        xor ebx,ebx
        fail:push ebx;call dword ptr [0x72e094]
    ''')
    pe=pefile.PE(data=image,fast_load=True)
    entry=pe.OPTIONAL_HEADER.get_field_absolute_offset('AddressOfEntryPoint')
    data[entry:entry+4]=(boot-0x400000).to_bytes(4,'little')
    return bytes(data)


if __name__=='__main__':
    stock=(STOCK_GAME/'bin/shank2.exe').read_bytes()
    env=dict(os.environ)
    env['PATH']=str(RUNTIME_BIN)+os.pathsep+env.get('PATH','')
    with tempfile.TemporaryDirectory(prefix='solo-input-',dir=HERE) as folder:
        exe=Path(folder)/'input-fixture.exe'
        for suffix in ('','-CHS'):
            with ZipFile(ROOT/'outputs'/f'Shank2-v0.10.8-MOD{suffix}.zip') as archive:
                image=reconstruct(stock,json.loads(archive.read('patch/exe-recipe.json')))
            for patched,expected in ((fixture(image),11),(fixture(native(image)),0)):
                exe.write_bytes(patched)
                run=subprocess.run([str(exe)],cwd=folder,env=env,timeout=10,
                                   creationflags=subprocess.CREATE_NO_WINDOW)
                assert run.returncode==expected,(suffix,run.returncode,expected)
            print(f'{suffix or "EN"}: reproduced ghost pad; fixed all four native paths and co-op-to-solo switch.')
