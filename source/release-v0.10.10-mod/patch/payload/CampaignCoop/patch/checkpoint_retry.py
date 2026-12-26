"""Coordinate user-requested LAN retries before opening the native cutover."""
import hashlib
import re
import struct
import time

from checkpoint_input_trace import FRAME_COUNT, INPUT_ENTRY_SIZE, INPUT_SEQ
from checkpoint_trace import HOLD_STATE, snapshot
from reload_trial import ReloadTrial, settled_input
from reload_trial_layout import ACTIVE_TARGET, MENU_REQUEST, PHASE, TARGET, TOKEN
from reload_trial_layout import SCORE_APPLIED, SCORE_EPOCH, SCORE_FIRST, SCORE_SECOND
from transport import CHECKPOINT_CHANNEL as CHANNEL, CHECKPOINT_PACKET as PACKET

REQUEST, PROPOSE, OFFER, REJECT, CANCEL, SCORES = range(1,7)
EMPTY = bytes(32)
SCORE_PACKET = struct.Struct('!ii24x')
LEAD = 90

# Names come from the local simulation, never from the other PC. Keep the
# exact spelling including the trailing space in the resort balcony name.
# Only the 40 original exceptions may contain punctuation such as ":".
STOCK_CHECKPOINTS = frozenset((
    b'Checkpoint 0 : large warehouse',
    b'Checkpoint 0.5 : Sledgehammer',
    b'Checkpoint 1 : containers',
    b'Checkpoint 2 : boat crane',
    b'Checkpoint 2.5 : docks',
    b'Checkpoint 3 : large goon boat',
    b'Checkpoint 3.5 : Swing jump',
    b'Checkpoint 4 : first PT boat',
    b'Checkpoint 5 : rotten docks',
    b'Checkpoint 6 : shark boat',
    b'Checkpoint 6.5 : turret2',
    b'Checkpoint 7 : chopper run',
    b'Start : 0',
    b'Boarding : 1',
    b'Front : 2',
    b'Hold : 3',
    b'Engine : 4',
    b'scraper : 4.5',
    b'Freezer : 5',
    b'Workers : 6',
    b'Bridge : 7',
    b'Crates : 8',
    b'BossFight : 9',
    b"0.5 : you're luggage!",
    b'1 : Fountain Fight',
    b'1.5 : hallway',
    b'2 : Balcony Jumping',
    b'3 : Balcony Jumping Part 2',
    b'4 : Hotel',
    b'4.5: 2 fat dudes',
    b'5 : Hotel Balcony ',
    b'6 : Pool Fight',
    b'7 : Sauna',
    b'8 : Legit Hospital',
    b'9 : Limo Fight',
    b'10 : Evil Hospital Entrance',
    b'10.5 : Incinerator',
    b'11 : Elevator',
    b'12 : Crematorium',
    b'13 : Boss Fight',
))

def valid_checkpoint(name):
    return isinstance(name,bytes) and (
        name in STOCK_CHECKPOINTS or re.fullmatch(rb'[A-Za-z0-9_. -]{1,128}',name) is not None)


class CheckpointRetry(ReloadTrial):
    def __init__(self, directory, pid, mailbox, link, host, *, checkpoint, menu=False,
                 revision=None, score_reader=None):
        super().__init__(directory,pid,mailbox,link,host,revision=revision or (25 if menu else 24))
        self.checkpoint = checkpoint
        self.agree_scores = self.revision >= 27
        self.score_reader = score_reader
        if self.agree_scores and host and score_reader is None:
            raise ValueError('A score reader is required on the host')
        self.scores = None
        self.menu = menu
        self.menu_seen = 0
        self.number = self.target = 0
        self.deadline = 0
        self.requested = False

    def _send(self, kind, number, frame, digest=EMPTY):
        self.link.enqueue(CHANNEL,PACKET.pack(kind,number,frame,digest))

    def _frame(self, box):
        clock = snapshot(box,hold=True)
        if not clock or not clock[1]['replay_active']:
            return None
        frame = clock[1]['world_frame']
        return frame if 20 <= frame <= 0xffffffff-LEAD else None

    def _available(self, box):
        return self.target==0 and box._load(ACTIVE_TARGET)==0 and box._load(PHASE)==0

    def _arm(self, box, number, target):
        self.number,self.target = number,target
        self.deadline = time.monotonic()+9
        self.own = self.peer = None
        self.issued = self.reported = self.resumed = False
        box._store(TOKEN,0)
        if self.agree_scores:
            self.scores = None
            box._store(SCORE_EPOCH,0)
            box._store(SCORE_APPLIED,0)
        for offset in range(INPUT_SEQ, INPUT_SEQ+4+FRAME_COUNT*2*INPUT_ENTRY_SIZE,4):
            box._store(offset,0)
        box._store(TARGET,target)
        self._record('retry_armed',attempt=number,target=target)

    def _finish(self, box):
        box._store(TARGET,0)
        self.target = 0
        self.requested = False

    def _begin(self, box, frame):
        number = self.number+1
        target = frame+LEAD
        self._arm(box,number,target)
        self._send(PROPOSE,number,target)

    def request(self, box):
        frame = self._frame(box)
        if frame is None or not self._available(box) or self.requested:
            return
        if self.host:
            self._begin(box,frame)
        else:
            self.requested = True
            self.deadline = time.monotonic()+9
            self._send(REQUEST,self.cutover.epoch.current,frame)
        self._record('retry_pressed',frame=frame)

    def _handle(self, box, kind, number, frame, digest):
        if kind == SCORES:
            if self.host or not self.agree_scores or digest[8:] != bytes(24):
                raise ConnectionError('Invalid checkpoint scores')
            if self.target == frame and self.number == number and self.scores is None:
                self.scores = digest
            return
        if kind not in (REQUEST,PROPOSE,OFFER,REJECT,CANCEL) or (kind!=OFFER and digest!=EMPTY):
            raise ConnectionError('Invalid checkpoint retry message')
        if self.host and kind==REQUEST:
            local = self._frame(box)
            if number==self.cutover.epoch.current and local is not None and self._available(box):
                # Permit bounded simulation skew; a late proposal is rejected by the guest.
                if 20 <= frame <= local+LEAD and frame <= 0xffffffff-LEAD:
                    self._begin(box,max(frame,local))
            return
        if not self.host and kind==PROPOSE and number==self.number+1:
            local = self._frame(box)
            if self._available(box) and local is not None and 24 <= frame-local <= 2*LEAD:
                self._arm(box,number,frame)
            else:
                self.number = number
                self.requested = False
                self._send(REJECT,number,frame)
            return
        if not self.target or number!=self.number or frame!=self.target:
            return  # Messages for a cancelled attempt may be in flight.
        if kind==OFFER and self.peer is None:
            self.peer = digest
        elif kind==REJECT and self.host and self.cutover.epoch.pending is None:
            self._cancel(box,'guest_not_ready')
        elif kind==CANCEL and not self.host and self.cutover.epoch.pending is None:
            self._record('retry_cancelled',attempt=number,target=frame)
            self._finish(box)
        else:
            raise ConnectionError('Unexpected checkpoint retry message')

    def _cancel(self, box, reason):
        self._send(CANCEL,self.number,self.target)
        self._record('retry_cancelled',attempt=self.number,target=self.target,reason=reason)
        self._finish(box)

    def _settled(self, box):
        if box._load(ACTIVE_TARGET)!=self.target or box._load(HOLD_STATE)!=1:
            return None
        name = self.checkpoint()
        if not valid_checkpoint(name):
            return None
        sample = settled_input(box,self.target,name)
        if sample is None:
            return None
        digest, inputs = sample
        if self.agree_scores:
            if self.scores is None:
                if not self.host:
                    return None
                scores = self.score_reader(name)
                if scores is None:
                    return None
                self.scores = SCORE_PACKET.pack(*scores)
                self._send(SCORES,self.number,self.target,self.scores)
            digest = hashlib.sha256(digest+self.scores).digest()
        return digest,inputs,name.decode('ascii')

    def update(self, box):
        if self.menu:
            presses = box._load(MENU_REQUEST)
            if presses!=self.menu_seen:
                self.menu_seen = presses
                self.request(box)
        while (packet := self.link.read(CHANNEL,PACKET.size)) is not None:
            self._handle(box,*PACKET.unpack(packet))
        if not self.target:
            if self.requested and time.monotonic()>=self.deadline:
                self.requested = False
                self._record('retry_cancelled',reason='no_proposal')
            return
        if self.cutover.epoch.pending is None and not self.issued:
            if self.host and (time.monotonic()>=self.deadline or
                              (box._load(ACTIVE_TARGET)==self.target and box._load(HOLD_STATE)>=2)):
                self._cancel(box,'target_unavailable')
                return
            settled = self._settled(box)
            if settled and self.own is None:
                self.own,inputs,name = settled
                details = {}
                if self.agree_scores:
                    first,second = SCORE_PACKET.unpack(self.scores)
                    box._store(SCORE_FIRST,first)
                    box._store(SCORE_SECOND,second)
                    box._store(SCORE_EPOCH,self.cutover.epoch.current+1)
                    details['scores'] = [first,second]
                self._send(OFFER,self.number,self.target,self.own)
                self._record('local_settled',attempt=self.number,target=self.target,
                             checkpoint=name,digest=self.own.hex(),inputs=inputs,**details)
            if self.host and self.own is not None and self.peer is not None:
                if settled is None or self.own!=self.peer or self.own!=settled[0]:
                    self._cancel(box,'checkpoint_or_input_mismatch')
                    return
                self.cutover.start()
        self.advance(box,lambda: self._settled(box))
        if self.resumed:
            self._finish(box)
