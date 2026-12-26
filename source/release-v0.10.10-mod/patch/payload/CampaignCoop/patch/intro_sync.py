"""Campaign cutscenes. One ordered host intent, scoped by match and clip occurrence."""
import struct
CHANNEL=6
READY_TICK,PEER_READY,SENT,RELEASE_TICK=200,204,208,212
READY=b'\x01'
WAIT_MS=60_000
SKIP=struct.Struct('!BII')
# Padding after the last payload in the second shared input ring (0x8410...0x84ff).
ACTIVE,OWNER,SERIAL,REQUEST,PENDING,APPLIED,ENDED,ORIGIN=range(0x8480,0x84a0,4)
LAST_SENT,LAST_SEEN,LAST_OPEN,LAST_APPLIED,LAST_ENDED=range(0x84a0,0x84b4,4)
CLIPS=42

def report(box,source,last,event):
    token=box._load(source)
    if token and token!=box._load(last):
        box._store(last,token)
        print('LAN movie',event,'sequence',token>>8,'clip',token&255,flush=True)

def pump(mailbox,link):
    if not link.allow_intro_sync:return
    read,store=mailbox._load,mailbox._store
    if read(READY_TICK) and not read(SENT):
        link.enqueue(CHANNEL,READY)
        store(SENT,1)
    role,seed=read(8),read(16)
    report(mailbox,SERIAL,LAST_OPEN,'opened')
    report(mailbox,APPLIED,LAST_APPLIED,'followed host')
    report(mailbox,ENDED,LAST_ENDED,'ended')
    token=read(REQUEST)
    if role==1 and token and token!=read(LAST_SENT):
        link.enqueue(CHANNEL,SKIP.pack(2,seed,token))
        store(LAST_SENT,token)
        print('LAN movie skip sent',token>>8,token&255,flush=True)
    while (packet:=link.read(CHANNEL,SKIP.size)) is not None:
        if packet==READY:
            if read(PEER_READY):raise ConnectionError('Duplicate LAN intro readiness')
            store(PEER_READY,1)
            continue
        if len(packet)!=SKIP.size or role!=2:raise ConnectionError('Invalid LAN movie control')
        op,room,ticket=SKIP.unpack(packet)
        if op!=2 or not 1<=ticket&255<=CLIPS or not ticket>>8:
            raise ConnectionError('Invalid LAN movie ticket')
        order=ticket>>8
        current=read(SERIAL)
        if room!=seed or order<=read(LAST_SEEN) or order<current>>8:continue
        # The peer may still be opening this clip. A delayed or repeated
        # notice must never terminate a different video or the next attempt.
        if order>(current>>8)+1:continue
        if order==current>>8 and (ticket!=current or ticket==read(ENDED)):continue
        store(LAST_SEEN,order)
        store(PENDING,ticket)
        print('LAN movie skip queued',order,ticket&255,flush=True)

