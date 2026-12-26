"""Report the first campaign video's local timing relative to LAN Begin."""
import json
from pathlib import Path
import time

import match_start
from intro_sync import READY_TICK, RELEASE_TICK

LOAD_TICK, REQUEST_TICK, OPEN_TICK, FRAME_TICK = 184, 188, 192, 196
STAGES = ((LOAD_TICK, 'load_selected'), (REQUEST_TICK, 'movie_requested'),
          (OPEN_TICK, 'bink_opened'), (FRAME_TICK, 'first_decoded_frame'))


def elapsed_ms(tick, anchor):
    return ((tick - anchor + 0x80000000) & 0xffffffff) - 0x80000000


class IntroTrace:
    def __init__(self, directory, pid, host, *, sync=False, revision=None):
        self.role = 'host' if host else 'guest'
        self.start = match_start.SENT if host else match_start.RECEIVED
        revision = revision or ('R14' if sync else 'R13')
        self.path = Path(directory)/f'{revision}-Intro-{self.role}-{pid}.jsonl'
        self.anchor = None
        self.pending = list(STAGES)
        if sync:
            self.pending[3:3] = [(READY_TICK, 'movie_waiting'), (RELEASE_TICK, 'movie_released')]

    def poll(self, mailbox):
        if self.anchor is None:
            if not mailbox._load(self.start):
                return
            self.anchor = mailbox._tick()
            self.record('lan_begin', 0)
        for offset, name in tuple(self.pending):
            tick = mailbox._load(offset)
            if tick:
                self.record(name, elapsed_ms(tick, self.anchor))
                self.pending.remove((offset, name))

    def record(self, event, ms):
        row = dict(role=self.role, event=event, since_begin_ms=ms,
                   observed_utc_ms=time.time_ns()//1_000_000)
        with self.path.open('a', encoding='utf-8') as output:
            output.write(json.dumps(row, separators=(',', ':'))+'\n')
        print(f'Intro timing: {event} {ms:+d} ms', flush=True)
