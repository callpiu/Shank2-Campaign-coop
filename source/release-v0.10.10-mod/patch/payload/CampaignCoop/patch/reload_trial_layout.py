"""Shared offsets for the terminal checkpoint reload diagnostic."""
from lan_mailbox import HEADER_SIZE, MAPPING_SIZE, RING_SIZE, SLOTS, SLOT_SIZE
from checkpoint_input_trace import FRAME_COUNT, INPUT_ENTRY_SIZE, INPUT_SEQ

# R24 uses unused, aligned words in the mailbox header. The companion owns
# TARGET; the native game thread publishes ACTIVE_TARGET after resetting the hold.
TARGET, ACTIVE_TARGET = 52, 100
MENU_REQUEST = 72

TOKEN = MAPPING_SIZE-136
PHASE = TOKEN+4
NET_BEFORE = TOKEN+8
NET_AFTER = NET_BEFORE+20
SCENE_PAIR = NET_AFTER+20
assert INPUT_SEQ+4+FRAME_COUNT*2*INPUT_ENTRY_SIZE <= TOKEN
assert SCENE_PAIR+60 <= MAPPING_SIZE-20
NETWORK_FIELDS = ('holder','timeline','cursor','frontier','state')

SCENE_FIELDS = ('game','game_vtable','sim','scene_holder','base_frame','world','world_frame')

REBUILD_STATUS, REBUILT_ADAPTER = SCENE_PAIR+60, SCENE_PAIR+64
assert REBUILT_ADAPTER+4 <= MAPPING_SIZE-20

# The first ring's padding begins after its last packet slot.
SCORE_STATE = HEADER_SIZE + 0x10 + SLOTS * SLOT_SIZE
SCORE_EPOCH, SCORE_FIRST, SCORE_SECOND, SCORE_APPLIED = range(SCORE_STATE, SCORE_STATE+16, 4)
assert SCORE_APPLIED+4 <= HEADER_SIZE+RING_SIZE
