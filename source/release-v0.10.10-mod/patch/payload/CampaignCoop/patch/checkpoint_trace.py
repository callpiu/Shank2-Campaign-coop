"""Record coherent snapshots of the LAN game's native frame counters."""
import json
from pathlib import Path
import time

TARGET_FRAME = 900
SEQ = 216
HOLD_SAMPLE, HOLD_TICK, HOLD_STATE = 244, 248, 252
FIELDS = ('world_frame', 'base_frame', 'input_frontier', 'replay_base',
          'input_cursor', 'replay_active')


def snapshot(mailbox, *, hold=False):
    fields = FIELDS + (('hold_state',) if hold else ())
    first = mailbox._load(SEQ)
    if not first or first & 1:
        return None
    values = tuple(mailbox._load(SEQ+4*i) for i in range(1, len(fields)+1))
    if mailbox._load(SEQ) != first:
        return None
    return first, dict(zip(fields, values))


class CheckpointTrace:
    def __init__(self, directory, pid, host, *, hold=False, trace_input=False, revision=None):
        self.hold = hold
        self.trace_input = trace_input
        self.role = 'host' if host else 'guest'
        revision = revision or ('R17' if trace_input else 'R16' if hold else 'R15')
        self.path = Path(directory)/f'{revision}-Checkpoint-{self.role}-{pid}-{time.time_ns()}.jsonl'
        self.last = 0
        self.due = 0

    def poll(self, mailbox, now):
        if now < self.due:
            return
        row = snapshot(mailbox, hold=self.hold)
        if row is None or row[0] == self.last:
            return
        sequence, values = row
        record = dict(role=self.role, observed_utc_ms=time.time_ns()//1_000_000,
                      sequence=sequence, **values)

        if values['input_frontier'] and values['world_frame'] >= values['input_frontier']:
            from lan_mailbox import HEADER_SIZE, RING_SIZE
            for label, ring in [('incoming', 1), ('outgoing', 3)]:
                off = HEADER_SIZE + ring * RING_SIZE
                record[label] = [mailbox._load(off), mailbox._load(off+4)]
        if self.trace_input and values['hold_state'] == 2:
            from checkpoint_input_trace import input_snapshot
            record['held_inputs'] = input_snapshot(mailbox)
        with self.path.open('a', encoding='utf-8') as output:
            output.write(json.dumps(record, separators=(',', ':'))+'\n')
        self.last, self.due = sequence, now+0.2
