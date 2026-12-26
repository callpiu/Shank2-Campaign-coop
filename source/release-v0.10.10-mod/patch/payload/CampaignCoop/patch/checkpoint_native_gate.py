"""Queue ownership barrier for the prospective native checkpoint reset.

The companion stops delivering as soon as it requests the gate. The
native main thread acknowledges only after discarding its inbound queues.
Only the companion advances the consumer cursors of the outbound rings.
This draft does not enable the game loader or alter R17/R18.
"""
from lan_mailbox import HEADER_SIZE, MAPPING_SIZE, RING_SIZE

REQUEST, ACK = MAPPING_SIZE-16, MAPPING_SIZE-12


class NativeQueueGate:
    def __init__(self, mailbox):
        self.box = mailbox
        self.generation = None
        self.drained = False

    def request(self, generation):
        if (self.generation is not None or not 0 < generation <= 0xffffffff
                or generation <= self.box._load(ACK)):
            raise ValueError('Expected a fresh native queue gate generation')
        self.generation, self.drained = generation, False
        self.box._store(REQUEST,generation)

    def drain(self):
        if self.generation is None:
            raise RuntimeError('Native queue gate is not requested')
        if self.box._load(ACK) != self.generation:
            return False
        if not self.drained:
            for channel in (0,1):
                ring = self.box._ring(1,channel)
                produced, _, _ = self.box._cursors(ring)
                self.box._store(ring+4,produced)
            self.drained = True
        return True

    def release(self, generation):
        if self.generation != generation or not self.drained:
            raise RuntimeError('Cannot release an undrained native gate')
        # A delayed publisher may have acquired its slot before ACK.
        # Discard it before unlocking. New gameplay cannot be sent yet.
        for channel in (0,1):
            ring=self.box._ring(1,channel)
            produced,_,pending=self.box._cursors(ring)
            if pending:
                self.box._store(ring+4,produced)
                print('Dropped old packets at epoch cutover',generation,channel,pending,flush=True)
        self.box._store(REQUEST,0)
        self.generation, self.drained = None, False


def native_source():
    """ECX is shared map; EAX returns whether the gate is closed.

    Invoke on the same native thread as gameplay ring access. This
    does not itself prevent calls to packet methods on another thread.
    """
    ring0,ring1 = HEADER_SIZE,HEADER_SIZE+RING_SIZE
    return f'''
        mov eax,[ecx+{REQUEST}];test eax,eax;jz done
        cmp eax,[ecx+{ACK}];je closed
        mov edx,[ecx+{ring0}];mov [ecx+{ring0+4}],edx
        mov edx,[ecx+{ring1}];mov [ecx+{ring1+4}],edx
        mov [ecx+{ACK}],eax
        closed:mov eax,1
        done:ret
    '''
