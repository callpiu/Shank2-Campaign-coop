"""Run the Steam Shank 2 campaign over a TCP game-packet link."""
import hashlib
import json
import subprocess
import time
import winreg

from lan_mailbox import HEADER_SIZE, RING_SIZE

TAG = 'Local\\Shank2LanMatch-v2'


def active_player():
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER,r'Software\Valve\Steam\ActiveProcess') as key:
        value = winreg.QueryValueEx(key,'ActiveUser')[0]
    if not isinstance(value,int) or not 0 < value <= 0xffffffff:
        raise RuntimeError('Sign in to Steam before playing.')
    return (1 << 56) | (1 << 52) | (1 << 32) | value


from lan_rooms import idle_mailbox
from lan_progress383 import Rooms

def run(game, recipe, game_args, logs):
    print('Steam campaign co-op v0.10.10', recipe['language'], flush=True)
    executable = game/'bin/shank2-story-coop.exe'
    digest = hashlib.sha256(executable.read_bytes()).hexdigest()
    if digest != recipe['output_sha256']:
        raise RuntimeError('Reinstall the matching campaign MOD.')
    player = active_player()
    reload_probe = bool(recipe.get('reload_probe'))
    reload_revision = int(recipe.get('reload_probe_version',19))
    trace_history = bool(recipe.get('checkpoint_native_history'))
    requested_retry = reload_revision in (24,25,26,27,28,38)
    handshake=recipe['session_build']

    with idle_mailbox(TAG) as mailbox:
        child = subprocess.Popen([str(executable), *game_args], cwd=executable.parent)

        try:
            rooms=Rooms(mailbox,child,handshake,player,42142,lab=False,chs=recipe['language']=='chs')
            deadline=time.monotonic()+15
            while mailbox._load(36)!=1:
                if not rooms.alive() or time.monotonic()>deadline:raise RuntimeError('Game did not attach to the room menu.')
                time.sleep(.01)
            print(f'Attached game PID: {child.pid}',flush=True)
            print('Campaign Mode > LAN Co-op > Create Room / Join Room',flush=True)
            def play(link,setup):
                host=setup.host
                history=inventory=None
                try:
                    hold_checkpoint = bool(recipe.get('checkpoint_hold'))
                    trace_input = bool(recipe.get('checkpoint_input'))
                    intro = None
                    if recipe.get('intro_trace'):
                        from intro_trace import IntroTrace
                        intro = IntroTrace(logs,child.pid,host,sync=bool(recipe.get('intro_sync')),
                                           revision=(f'R{reload_revision}' if reload_probe else 'R17' if trace_input else 'R16' if hold_checkpoint else 'R15') if recipe.get('checkpoint_trace') else None)
                    checkpoint = None
                    if recipe.get('checkpoint_trace'):
                        from checkpoint_trace import CheckpointTrace
                        checkpoint = CheckpointTrace(logs,child.pid,host,hold=hold_checkpoint,trace_input=trace_input,
                                                     revision=f'R{reload_revision}' if reload_probe else None)
                        print(f'Checkpoint trace: {checkpoint.path}',flush=True)
                    trial = None
                    hotkey = None
                    if requested_retry:
                        from lan_checkpoint382 import SharedRetry as CheckpointRetry
                        from native_history_trace import NativeHistoryTrace
                        history = NativeHistoryTrace(logs,child.pid,setup)
                        if host and reload_revision >= 27:
                            from retry_inventory_trace import InventoryTrace
                            inventory = InventoryTrace(child.pid,executable)
                        trial = CheckpointRetry(logs,child.pid,mailbox,link,host,checkpoint=history.checkpoint,
                                                menu=reload_revision>=25,revision=reload_revision,
                                                score_reader=inventory.checkpoint_scores if inventory else None)
                        if trial.menu:
                            print('Either player can choose Restart Checkpoint in the pause menu.',flush=True)
                        else:
                            from retry_hotkey import RetryHotkey
                            hotkey = RetryHotkey(child.pid)
                            print('When both players are in gameplay, press F8 in either game to request checkpoint retry.',flush=True)
                    elif reload_probe:
                        from reload_trial import ReloadTrial
                        trial = ReloadTrial(logs,child.pid,mailbox,link,host,revision=reload_revision)
                    if trace_history and history is None:
                        from native_history_trace import NativeHistoryTrace
                        history = NativeHistoryTrace(logs,child.pid,setup)
                        print(f'Native input history: {history.path}',flush=True)
                    from lab_round import Round
                    rounds = Round()
                    from lan_focus382 import Commands
                    commands=Commands(host)
                    from lan_focus382 import Catchup
                    commands.catchup=Catchup(host)

                    last = None
                    next_report = time.monotonic()
                    while True:
                        exit_code = child.poll()
                        if exit_code is not None:
                            print(f'Game exited: PID {child.pid}, code 0x{exit_code & 0xffffffff:08X}',flush=True)
                            break
                        if rooms.ended():break
                        if not mailbox.pump(link,trial):
                            print(f'LAN connection closed while game PID {child.pid} was running.',flush=True)
                            break
                        if rounds.poll(mailbox,link,history):
                            trial=CheckpointRetry(logs,child.pid,mailbox,link,host,checkpoint=history.checkpoint,
                                menu=True,revision=38,score_reader=inventory.checkpoint_scores if inventory else None)
                            intro=IntroTrace(logs,child.pid,host,sync=True,revision=f'R38-round{rounds.number}')
                            checkpoint=CheckpointTrace(logs,child.pid,host,hold=hold_checkpoint,trace_input=trace_input,revision=f'R38-round{rounds.number}')
                            print(f'Checkpoint trace: {checkpoint.path}',flush=True)
                        commands.poll(mailbox,link,rounds.number,history=history,busy=bool(rounds.sent or trial.target or trial.requested))
                        if intro:
                            intro.poll(mailbox)
                        now = time.monotonic()
                        if trace_history and history:
                            history.poll(mailbox,now)
                        if hotkey and hotkey.pressed():
                            trial.request(mailbox)
                        if checkpoint:
                            try:
                                checkpoint.poll(mailbox,now)
                            except OSError as error:
                                print(f'Checkpoint trace disabled: {error}',flush=True)
                                checkpoint = None
                        if now >= next_report:
                            counts = tuple(mailbox._load(HEADER_SIZE+i*RING_SIZE) for i in range(4))
                            if counts != last:
                                print(f'LAN packets received: {counts[:2]}, sent: {counts[2:]}',flush=True)
                                last = counts
                            next_report = now+2
                        time.sleep(0.002)
                finally:
                    if inventory:
                        inventory.close()
                    if history:
                        history.close()

            rooms.serve(play)

        finally:
            # Keep Steam tracking the actual game even if a room fails.
            if child.poll() is None:
                child.wait()
        return child.returncode
