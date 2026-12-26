"""Read a coherent window of inputs submitted before the diagnostic hold."""
from lan_mailbox import HEADER_SIZE, MAPPING_SIZE, RING_SIZE, SLOTS, SLOT_SIZE

FRAME_COUNT = 4
INPUT_SEQ = MAPPING_SIZE-0xf0
INPUT_ENTRY_SIZE = 12  # write count, 8 packed bytes from the native submission
assert INPUT_SEQ == HEADER_SIZE+3*RING_SIZE+0x10+SLOTS*SLOT_SIZE
assert INPUT_SEQ+4+FRAME_COUNT*2*INPUT_ENTRY_SIZE <= MAPPING_SIZE


def input_snapshot(mailbox):
    first = mailbox._load(INPUT_SEQ)
    if not first or first & 1:
        return None
    frames = []
    for i in range(FRAME_COUNT):
        seats = []
        for seat in range(2):
            start = INPUT_SEQ+4+(2*i+seat)*INPUT_ENTRY_SIZE
            count, lo, hi = (mailbox._load(start+j) for j in (0,4,8))
            seats.append({'writes': count, 'input': f'{lo:08x}{hi:08x}'} if count else None)
        frames.append(seats)
    return frames if mailbox._load(INPUT_SEQ) == first else None
