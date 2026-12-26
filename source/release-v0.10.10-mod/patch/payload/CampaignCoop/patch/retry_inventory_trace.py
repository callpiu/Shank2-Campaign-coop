"""Observe equipment and score in a hash-checked isolated LAN gameplay process."""

import argparse
from ctypes import wintypes as W
import ctypes as C
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import struct
import time
from types import SimpleNamespace

from native_history_trace import NativeHistoryTrace


EXPECTED_IMAGES = {'35a546c4186a8b440440e5ac5cba28fed0140cdfd4dcc5729361bd607ce9daeb','f798084e2e6b926a95ec080772438fdbf114392d50c1cd452ba5f51461d03402'}
GAME_VTABLE = 0x755314
ACTORS = 0x7ff00c
ACTIVE = 0x80dc38


class InventoryTrace(NativeHistoryTrace):
    def __init__(self, pid, expected_path):
        super().__init__('.', pid, SimpleNamespace(host=True, player1=0, player2=0))
        try:
            image = self.image_path(pid)
            if image != expected_path.resolve() or image.name != 'shank2-story-coop.exe':
                raise ValueError(f'Unexpected test process image: {image}')
            if hashlib.sha256(image.read_bytes()).hexdigest() not in EXPECTED_IMAGES:
                raise ValueError(f'Unexpected test executable hash: {image}')
        except BaseException:
            self.close()
            raise

    def image_path(self, pid):
        query = self.kernel.QueryFullProcessImageNameW
        query.argtypes = [W.HANDLE, W.DWORD, W.LPWSTR, C.POINTER(W.DWORD)]
        query.restype = W.BOOL
        handle = self.kernel.OpenProcess(0x1000, False, pid)
        if not handle:
            raise C.WinError(C.get_last_error())
        try:
            image = C.create_unicode_buffer(32768)
            length = W.DWORD(len(image))
            if not query(handle, 0, image, C.byref(length)):
                raise C.WinError(C.get_last_error())
            return Path(image.value).resolve()
        finally:
            self.kernel.CloseHandle(handle)

    def word(self, address):
        return struct.unpack('<I', self.read(address, 4))[0]

    def inventory(self, actor):
        head = self.word(actor + 0x160)
        key = self.word(0x7db2d4)
        if not head or not key:
            return None
        node = self.word(head + 4)
        for _ in range(64):
            if not node or node == head:
                return None
            entry = self.word(node + 12)
            if key == entry:
                handle = self.word(node + 16)
                if not handle:
                    return None
                flag, value = struct.unpack('<II', self.read(handle, 8))
                if value and flag and self.read(flag, 1) != b'\0':
                    return self.word(value + 12)
                return value
            node = self.word(node + (0 if key < entry else 8))
        return None

    def snapshot(self):
        app = self.word(0x7dcccc)
        game = self.word(app + 0xb0) if app else 0
        if self.word(ACTIVE) != 1 or not game or self.word(game) != GAME_VTABLE:
            return None
        simulation = self.word(game + 0x68)
        seats = self.read(ACTORS, 0x1c)
        first, second, _, _, _, _, registered_sim = struct.unpack('<7I', seats)
        if not simulation or simulation != registered_sim or not first or not second or first == second:
            return None
        checkpoint = self.checkpoint()
        if not checkpoint:
            return None
        players = []
        for seat, actor in enumerate((first, second), 1):
            if self.word(actor + 0x20) != simulation:
                return None
            inventory = self.inventory(actor)
            if not inventory or self.word(inventory + 8) != actor:
                return None
            equipment = self.read(inventory + 0x2c, 0x28)
            melee, ranged = struct.unpack_from('<II', equipment)
            throwable, count, score = struct.unpack_from('<IIi', equipment, 0x1c)
            players.append(dict(seat=seat, actor=hex(actor), inventory=hex(inventory),
                                melee=hex(melee), ranged=hex(ranged), throwable=hex(throwable),
                                throwable_count=count, score=score))
        if self.read(ACTORS, len(seats)) != seats or self.checkpoint() != checkpoint:
            return None
        return dict(checkpoint=checkpoint.decode('ascii'), players=players)

    def checkpoint_scores(self, name):
        try:
            snapshot = self.snapshot()
            if snapshot and snapshot['checkpoint'].encode('ascii') == name and snapshot == self.snapshot():
                return tuple(player['score'] for player in snapshot['players'])
        except OSError:
            pass  # A teardown may have invalidated the snapshot.
        return None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('pid', type=int)
    parser.add_argument('image', type=Path)
    parser.add_argument('--watch', type=Path)
    parser.add_argument('--seconds', type=int, default=300)
    args = parser.parse_args()
    trace = InventoryTrace(args.pid, args.image)
    try:
        if not args.watch:
            print(json.dumps(trace.snapshot(), indent=2))
            return
        deadline = time.monotonic() + args.seconds
        previous = None
        with args.watch.open('x', encoding='utf-8') as log:
            while time.monotonic() < deadline:
                try:
                    trace.read(0x400000, 2)
                except OSError:
                    break
                try:
                    current = trace.snapshot()
                except OSError:
                    current = None  # The scene may have changed during the read.
                if current is not None and current != previous:
                    observed = datetime.now(timezone.utc).isoformat(timespec='milliseconds')
                    log.write(json.dumps(dict(observed=observed, **current)) + '\n')
                    log.flush()
                    previous = current
                time.sleep(0.15)
    finally:
        trace.close()


if __name__ == '__main__':
    main()
