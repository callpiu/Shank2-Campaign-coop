"""LAN retry when one camera reached the next checkpoint before the other.

Only consider a current checkpoint seen by *both* game instances. Share
identifiers, not strings. A player cannot supply a level name or coordinates.
The old map, generation, gear, score, input and native queue votes still run.
"""
import hashlib
from checkpoint_retry import valid_checkpoint as valid
import time
from lan_retry import CampaignRetry, GEN, scene
from lan_mailbox import HEADER_SIZE, RING_SIZE, SLOTS, SLOT_SIZE
from reload_trial import settled_input
from reload_trial_layout import PHASE

# Unused space at the end of the third ring. No changes to slot ownership.
BASE=HEADER_SIZE+2*RING_SIZE+16+SLOTS*SLOT_SIZE
ARMED,SPAWN,SIZE,NAME=range(BASE,BASE+16,4)
MAX_NAME=128
assert BASE==0xc610 and NAME+MAX_NAME+1<=HEADER_SIZE+3*RING_SIZE
FIRST=7
DEPTH=3
EMPTY=bytes(32)


def common_slot(here,there):
    """Agree on a live checkpoint, never an unrelated historical fallback."""
    if not here[0] or here[0]==EMPTY or not there[0] or there[0]==EMPTY:return None
    if here[0]==there[0]:return 0
    # A stable earlier visit on exactly one side establishes travel order.
    # Do not guess when the two trails form a loop.
    mine=here[0] in there[1:]
    theirs=there[0] in here[1:]
    if mine==theirs:return None
    return 0 if mine else here.index(there[0])


def stage(box,name,generation,epoch):
    if not valid(name) or not generation or not epoch:
        raise ValueError('Invalid local checkpoint')
    box._store(ARMED,0)
    box.data[NAME:NAME+MAX_NAME+1]=name.ljust(MAX_NAME+1,b'\0')
    box._store(SIZE,len(name))
    box._store(SPAWN,generation)
    box._store(ARMED,epoch)


class SharedRetry(CampaignRetry):
    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs)
        self.scope=None
        self.visits=[]
        self.sample=None
        self.due=0
        self._forget()

    def _forget(self):
        self.mine=None
        self.names=None
        self.remote=[None]*DEPTH
        self.choice=None
        self.frozen=None

    def _observe(self,box,now):
        if now<self.due or self.target or box._load(PHASE):return
        self.due=now+.10
        context=scene(box)
        scope=context[:8] if context else None
        if scope is None:
            self.sample=None
            return
        if scope!=self.scope:
            self.scope=scope
            self.visits=[]
            self.sample=None
        name=self.checkpoint()
        if not valid(name) or scene(box)!=context:
            self.sample=None
            return
        if name==self.sample and (not self.visits or self.visits[0]!=name):
            self.visits=([name]+[s for s in self.visits if s!=name])[:DEPTH]
        self.sample=name

    def _arm(self,box,number,target):
        self._forget()
        box._store(ARMED,0)
        super()._arm(box,number,target)

    def _finish(self,box):
        box._store(ARMED,0)
        self._forget()
        super()._finish(box)

    def _handle(self,box,kind,number,frame,digest):
        if FIRST<=kind<FIRST+DEPTH:
            if self.target and (number,frame)==(self.number,self.target):
                index=kind-FIRST
                if self.remote[index] is None:self.remote[index]=digest
            return
        super()._handle(box,kind,number,frame,digest)

    def _settled(self,box):
        context=scene(box)
        if not context:return
        normal=super()._settled(box)
        if not normal or scene(box)!=context:return
        digest,rows,point=normal
        if self.mine is None:
            name=point.encode('ascii')
            older=self.visits if context[:8]==self.scope else ()
            self.names=([name]+[s for s in older if s!=name])[:DEPTH]
            self.frozen=(context,digest)
            self.mine=[hashlib.sha256(b'S2LAN checkpoint\0'+context+s).digest() for s in self.names]
            self.mine+=[EMPTY]*(DEPTH-len(self.mine))
            for i,key in enumerate(self.mine):
                self._send(FIRST+i,self.number,self.target,key)
        if self.frozen!=(context,digest) or None in self.remote:return
        index=common_slot(self.mine,self.remote)
        if index is None:
            # The ordinary unequal checkpoint votes cancel this attempt.
            return normal
        if index==0:return normal
        chosen=self.names[index]
        agreed=settled_input(box,self.target,chosen)
        if not agreed or agreed[1]!=rows or self.scores is None or scene(box)!=context:return
        combined=hashlib.sha256(agreed[0]+self.scores).digest()
        final=hashlib.sha256(combined+context).digest()
        if self.choice is None:
            self.choice=chosen
            stage(box,chosen,box._load(GEN),self.cutover.epoch.current+1)
            self._record('return_to_shared_checkpoint',source=point,checkpoint=chosen.decode('ascii'))
        return final,rows,chosen.decode('ascii')

    def update(self,box):
        self._observe(box,time.monotonic())
        super().update(box)

