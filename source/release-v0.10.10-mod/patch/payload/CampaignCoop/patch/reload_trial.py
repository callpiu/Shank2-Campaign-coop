"""Automatic checkpoint reload for the private checkpoint diagnostic."""
import hashlib
import json
from pathlib import Path
import struct

from checkpoint_cutover import CheckpointCutover
from checkpoint_input_trace import input_snapshot
from checkpoint_native_gate import NativeQueueGate
from checkpoint_trace import TARGET_FRAME, snapshot
from reload_trial_layout import NET_AFTER, NET_BEFORE, NETWORK_FIELDS, PHASE, SCENE_FIELDS, SCENE_PAIR, TOKEN
from reload_trial_layout import REBUILD_STATUS, REBUILT_ADAPTER
from reload_trial_layout import SCORE_APPLIED
from transport import CHECKPOINT_CHANNEL, CHECKPOINT_PACKET

OFFER = struct.Struct('!BBI3x32s')
assert OFFER.size == CHECKPOINT_PACKET.size


def settled_input(mailbox, target=TARGET_FRAME, checkpoint=b''):
    sample = snapshot(mailbox,hold=True)
    if sample is None:
        return None
    _,v=sample
    if not (v['hold_state']==1 and v['replay_active'] and
            v['world_frame']==v['base_frame']==v['replay_base']==target
            and v['input_frontier']>=target):
        return None
    rows=input_snapshot(mailbox)
    if rows is None or any(seat is None for seats in rows for seat in seats):
        return None
    packed = b''.join(bytes.fromhex(seat['input']) for seats in rows for seat in seats)
    return hashlib.sha256(packed+checkpoint).digest(), rows


class ReloadTrial:
    def __init__(self, directory, pid, mailbox, link, host, *, revision=20):
        self.revision=revision
        self.path=Path(directory)/f'R{revision}-Reload-{"host" if host else "guest"}-{pid}.jsonl'
        self.link=link
        self.host=host
        self.cutover=CheckpointCutover(link,host=host,timeout=16,native_gate=NativeQueueGate(mailbox))
        self.own=None
        self.peer=None
        self.issued=False
        self.reported=False
        self.resumed=False
        self.mismatch=False
        self.target=TARGET_FRAME

    def _record(self, event, **details):
        with self.path.open('a',encoding='utf-8') as output:
            output.write(json.dumps(dict(event=event,**details),separators=(',', ':'))+'\n')
        print(f'Reload trial: {event}',flush=True)

    def pump_link(self):
        # While waiting for the result, an unresponsive peer must still time
        # out. Once this diagnostic has its terminal sample, continue TCP
        # and mailbox heartbeats without opening either gameplay queue.
        self.cutover.pump(check_deadline=self.revision>=22 or not self.reported)

    def update(self, box):
        while (packet := self.link.read(CHECKPOINT_CHANNEL,OFFER.size)) is not None:
            version,revision,frame,digest=OFFER.unpack(packet)
            if (version,revision,frame)!=(1,self.revision,TARGET_FRAME) or self.peer is not None:
                raise ConnectionError('Invalid reload probe offer')
            self.peer=digest
        settled=settled_input(box) if self.cutover.epoch.pending is None else None
        digest=settled[0] if settled is not None else None
        if self.own is None and settled is not None:
            self.link.enqueue(CHECKPOINT_CHANNEL,OFFER.pack(1,self.revision,TARGET_FRAME,digest))
            self.own=digest
            self._record('local_settled',target=TARGET_FRAME,digest=digest.hex(),inputs=settled[1])
        if self.peer is not None and self.own is not None and self.own!=self.peer and not self.mismatch:
            self._record('input_mismatch',target=TARGET_FRAME,peer_digest=self.peer.hex())
            self.mismatch=True
        if (self.host and not self.issued and self.own is not None and self.own==self.peer==digest
                and self.cutover.epoch.pending is None):
            self.cutover.start()
        self.advance(box, lambda: settled_input(box))

    def advance(self, box, read_settled):
        if self.cutover.may_reset and not self.issued:
            checked=read_settled()
            if self.own is None or self.own!=self.peer or checked is None or checked[0]!=self.own:
                raise ConnectionError('Inputs changed or were not settled before native reload')
            self.issued=True
            box._store(TOKEN,self.cutover.epoch.pending)
            self._record('reload_requested',target=self.target)
        phase=box._load(PHASE)
        if phase in (2,3,4,5) and not self.reported:
            self.reported=True
            if phase==3:
                self._record('native_reload_refused')
                return
            def fields(offset,names):
                return {k:box._load(offset+4*i) for i,k in enumerate(names)}
            rebuilt = (dict(rebuild_stage=box._load(REBUILD_STATUS),
                            rebuilt_adapter_present=bool(box._load(REBUILT_ADAPTER)))
                       if self.revision>=21 else {})
            self._record('native_reload_returned',
                         before=fields(SCENE_PAIR+4,SCENE_FIELDS),
                         after=fields(SCENE_PAIR+4+len(SCENE_FIELDS)*4,SCENE_FIELDS),
                         scene_sample_sequence=box._load(SCENE_PAIR),
                         network_before=fields(NET_BEFORE,NETWORK_FIELDS),
                         network_after=fields(NET_AFTER,NETWORK_FIELDS),**rebuilt)
        if self.revision>=22 and phase==4 and self.cutover.may_reset:
            if self.revision>=27 and box._load(SCORE_APPLIED)!=self.cutover.epoch.pending:
                self._record('score_restore_failed',target=self.target)
                raise ConnectionError('Checkpoint score restore did not complete')
            self.cutover.local_reset_complete()
            self._record('new_epoch_ready')
        if self.revision>=22 and phase==5 and not self.resumed:
            self.resumed=True
            self._record('simulation_resumed',epoch=self.cutover.epoch.current)
