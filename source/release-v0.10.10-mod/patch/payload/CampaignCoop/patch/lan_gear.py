"""Compact, bounded wire format for the two campaign loadouts."""
SKINS=(0x9a257669,0x98dd82f4,0x097d18d2,0x035a9bc3,0x7a3a105f,0x1dcf9f14,0xab0873d4,
       0xe3fa6a59,0x50104581,0x661fab4a,0xd89b2802,0x95b49b14,0xf2d23936,0x2463aa67,
       0xa5037bab,0xaf4afa2b,0x47b9953f)
HEAVY=((0xf4762b9d,0x39020f49,0x78412bbc),(0x5af48b9d,0x71983768))
RANGED=((0x5191197a,0x9a56533c,0xf311c7a6),(0xa42393c3,0x3a173464))
ITEM=(0xe82f946b,0x98b0b8d6,0xbe0f9ad3)
SEQUENCE=0x8410
def valid(cmd):
    if not 0<cmd<1<<19 or cmd&255 not in (7,8):return False
    packed=cmd>>8
    index=packed&31
    if index>=len(SKINS):return False
    family=index>=12
    return (packed>>5)&3<len(HEAVY[family]) and (packed>>7)&3<len(RANGED[family]) and packed>>9<len(ITEM)
def encode(seat,skin,heavy,ranged,item):
    if seat not in (1,2) or skin not in SKINS:return None
    index=SKINS.index(skin)
    family=index>=12
    def pick(items,chosen):
        return items.index(chosen) if chosen in items else 0
    # A cross-family switch changes the available gear. Keep any compatible
    # item, otherwise use the same campaign default as local co-op.
    packed=index|(pick(HEAVY[family],heavy)<<5)|(pick(RANGED[family],ranged)<<7)|(pick(ITEM,item)<<9)
    return (packed<<8)|(6+seat)
def read(box,host,seen):
    start=box._load(SEQUENCE)
    if not start or start==seen or start&1:return seen,None
    fields=tuple(box._load(SEQUENCE+4*i) for i in range(1,5))
    if start!=box._load(SEQUENCE):return seen,None
    cmd=encode(1 if host else 2,*fields)
    print('Loadout selection',start,[hex(v) for v in fields],cmd,flush=True)
    return start,cmd

