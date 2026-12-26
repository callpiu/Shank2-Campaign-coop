"""Read the exact stored frame range on each seat of the private LAN build."""
import ctypes as C
from ctypes import wintypes as W
import json
from pathlib import Path
import struct

from checkpoint_input_trace import FRAME_COUNT, input_snapshot
from checkpoint_trace import TARGET_FRAME, snapshot

FIRST = TARGET_FRAME - FRAME_COUNT
LAST = TARGET_FRAME + 2
BACKEND = 0x7dccd4
LAN_BACKEND_VTABLE = 0x75f3d4
TIMELINE_GETTER = 0x5db7a0  # Returns the address of the holder at backend + 0x68.


def history(read, seats):
    def words(address, count):
        return struct.unpack('<'+'I'*count, read(address,4*count))

    (owner,) = words(BACKEND,1)
    if not owner:
        return None
    (manager,) = words(owner+4,1)
    (backend,) = words(manager,1) if manager else (0,)
    if not backend or words(backend,1)!=(LAN_BACKEND_VTABLE,):
        return None
    if words(LAN_BACKEND_VTABLE+0x10,1)!=(TIMELINE_GETTER,):
        return None
    (timeline,) = words(backend+0x68,1)
    if not timeline:
        return None
    cursor,frontier = words(timeline+0xa0,2)
    head,count = words(timeline+0x2dc,2)
    if not head or count!=2:
        return None
    (_,root,_) = words(head,3)
    if not root or root==head:
        return None
    root_data = words(root,8)
    children = [node for node in (root_data[0],root_data[2]) if node not in (0,head)]
    if len(children)!=1:
        return None
    ranges = {}
    for (_,_,_,seat,start,_,begin,end) in (root_data,words(children[0],8)):
        if seat not in seats or seat in ranges or end<begin or (end-begin)%8:
            return None
        limit = start+(end-begin)//8
        lower,upper = max(start,FIRST),min(limit,LAST+1)
        samples = {}
        if lower<upper:
            raw = read(begin+8*(lower-start),8*(upper-lower))
            samples = {step:f'{lo:08x}{hi:08x}' for step,(lo,hi) in
                       enumerate(struct.iter_unpack('<II',raw),lower)}
        ranges[seat] = dict(first=start,end_exclusive=limit,stored=samples)
    return dict(timeline=timeline,cursor=cursor,frontier=frontier,
                seats=[ranges[seat] for seat in seats])


class NativeHistoryTrace:
    def __init__(self, directory, pid, setup):
        role = 'host' if setup.host else 'guest'
        self.path = Path(directory)/f'R23-History-{role}-{pid}.jsonl'
        self.seats = (setup.player1 & 0xffffffff, setup.player2 & 0xffffffff)
        self.kernel = C.WinDLL('kernel32',use_last_error=True)
        self.kernel.OpenProcess.argtypes = [W.DWORD,W.BOOL,W.DWORD]
        self.kernel.OpenProcess.restype = W.HANDLE
        self.kernel.ReadProcessMemory.argtypes = [W.HANDLE,C.c_void_p,C.c_void_p,C.c_size_t,C.POINTER(C.c_size_t)]
        self.kernel.CloseHandle.argtypes = [W.HANDLE]
        # PID is the exact process created by the private launcher's checked launch.
        self.handle = self.kernel.OpenProcess(0x10,False,pid)
        if not self.handle:
            raise C.WinError(C.get_last_error())
        self.last = None
        self.due = 0

    def checkpoint(self):
        def word(address):
            return int.from_bytes(self.read(address,4),'little')

        try:
            app = word(0x7dcccc)
            game = word(app+0xb0) if app else 0
            if not game or word(game)!=0x755314:
                return None
            sim = word(game+0x68)
            holder = word(sim+0x0c) if sim else 0
            if not holder:
                return None
            kind = word(holder)
            record = word(holder+4+0xd4) if kind and self.read(kind,1)!=b'\0' else holder+4
            if not record:
                return None
            name = self.read(record+0x40,0x1c)
            size,capacity = struct.unpack_from('<II',name,0x14)
            if not 0<size<=min(capacity,128):
                return None
            return self.read(int.from_bytes(name[4:8],'little'),size) if capacity>=16 else name[4:4+size]
        except OSError:
            return None

    def close(self):
        self.kernel.CloseHandle(self.handle)

    def read(self, address, size):
        data = C.create_string_buffer(size)
        count = C.c_size_t()
        if not self.kernel.ReadProcessMemory(self.handle,address,data,size,C.byref(count)) or count.value!=size:
            raise C.WinError(C.get_last_error())
        return data.raw

    def poll(self, mailbox, now):
        if now<self.due:
            return
        self.due = now+0.015
        clocks = snapshot(mailbox,hold=True)
        if clocks is None or not FIRST-8<=clocks[1]['world_frame']<=TARGET_FRAME+6:
            return
        try:
            current = history(self.read,self.seats)
            if current!=history(self.read,self.seats):
                return
        except OSError:
            # A timeline may be changing on the game thread. Retry next poll.
            return
        applied = input_snapshot(mailbox)
        if snapshot(mailbox,hold=True)!=clocks:
            return
        row = dict(**clocks[1],native_history=current,applied_inputs=applied)
        if row!=self.last:
            with self.path.open('a',encoding='utf-8') as out:
                out.write(json.dumps(row,separators=(',',':'))+'\n')
            self.last = row
