"""LAN checkpoint retries after either pause control, a skin swap or a wipe.

Never use another player's predicted input as an ownership signal. Tie the
existing checkpoint vote to both selected loadouts and the current chapter.
"""
import hashlib
import struct
import time
from checkpoint_retry import CheckpointRetry
from reload_trial_layout import MENU_REQUEST
from lan_commands import GEN

REASON=0x8424
STAMP=0x8440
SEATS=8

def scene(box):
    start=box._load(STAMP)
    if not start or start&1:return None
    values=[box._load(STAMP+4+4*i) for i in range(SEATS)]
    if start!=box._load(STAMP):return None
    chapter=box._load(64 if box._load(8)==1 else 92)
    generation=box._load(GEN)
    if chapter>7 or not generation or not values[0] or not values[4]:return None
    return struct.pack('<10I',chapter,generation,*values)

class CampaignRetry(CheckpointRetry):
    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs)
        self.reschedule=None
        self.repeats=0
        self.press_pending=False
        self.wipe_ack=None

    def _settled(self,box):
        selected=scene(box)
        if not selected:return None
        data=super()._settled(box)
        if data is None or selected!=scene(box):return None
        digest,rows,where=data
        return hashlib.sha256(digest+selected).digest(),rows,where

    def _cancel(self,box,reason):
        gen=box._load(GEN)
        super()._cancel(box,reason)
        # Give the native hold time to exit. A mismatch cannot authorize
        # reload. Always go through a brand new proposal and full vote.
        if self.host and self.repeats<2 and gen and reason in (
                'guest_not_ready','checkpoint_or_input_mismatch','target_unavailable'):
            self.repeats+=1
            self.reschedule=(gen,time.monotonic()+.20)
            self._record('retry_rescheduled',generation=gen,count=self.repeats)

    def _handle(self,box,kind,number,frame,digest):
        from checkpoint_retry import REQUEST
        if self.host and kind==REQUEST and box._load(REASON) in (2,3):
            return
        super()._handle(box,kind,number,frame,digest)

    def update(self,box):
        # A menu callback can overlap a clock snapshot. Hold the edge until
        # the first coherent game tick instead of dropping the only request.
        presses=box._load(MENU_REQUEST)
        reason=box._load(REASON)
        if reason!=3:
            self.wipe_ack=None
        if reason==2 or (reason==3 and not self.host):
            self.menu_seen=presses
            self.reschedule=None
            self.press_pending=False
        if reason==3 and self.host:
            # Native stores reason before incrementing the press counter.
            # Do not revoke an edge we have not actually observed yet.
            stamp=(box._load(GEN),presses)
            if presses!=self.menu_seen:
                self.wipe_ack=stamp
            elif self.wipe_ack==stamp and not self.press_pending and not self.reschedule and self._available(box):
                box._store(REASON,2)
                self.wipe_ack=None
        if self.menu and presses!=self.menu_seen:
            self.menu_seen=presses
            if not self.target and not self.requested:
                self.repeats=0
                self.reschedule=None
                self.press_pending=(box._load(GEN),time.monotonic()+4)
        if self.press_pending:
            generation,until=self.press_pending
            if generation!=box._load(GEN) or time.monotonic()>until or self.target:
                self.press_pending=False
            elif self._available(box):
                self.request(box)
                if self.target or self.requested:self.press_pending=False
        if self.reschedule:
            generation,when=self.reschedule
            if generation!=box._load(GEN) or self.target or time.monotonic()>when+5:
                self.reschedule=None
            elif time.monotonic()>=when and self._available(box):
                self.request(box)
                if self.target:self.reschedule=None
        # Use only our latched button edge. All negotiation and scoring
        # remain on the tested CheckpointRetry path.
        menu=self.menu
        try:
            self.menu=False
            super().update(box)
        finally:self.menu=menu
        if self.resumed:
            self.repeats=0
            self.reschedule=None
