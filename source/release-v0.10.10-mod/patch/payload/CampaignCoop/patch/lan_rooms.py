"""Room selection after game startup. All sockets belong to this game instance."""
import ctypes,select,socket,time,secrets
from contextlib import closing,ExitStack,contextmanager
from lan_mailbox import Mailbox,PUMP_TICK,SETUP_HEADER,SETUP_TAG
from session import MatchSetup,agree
from transport import LanTransport

from lan_room_shared import (REQUEST,READY,ERROR,ENTERED,RETURNED,DISPLAY,VERSION,
                             LABEL,SIZE,CHOOSE,MORE,LIMIT,DIFFICULTY)
from radmin_lan import allowed, interfaces


def peer_allowed(rows, ip, local=None):
    if rows is None:
        return allowed(ip,lab=True) and local in (None,'127.0.0.1')
    return rows.allows(ip,local)


def respond(udp, rows, src, answer):
    if rows is None or allowed(src[0]):
        udp.sendto(answer,src)
        return
    # A wildcard discovery listener must reply to VPN peers via the VPN.
    local=rows.source(src[0])
    if not local:return
    current=interfaces()
    if not current.is_radmin(local) or not current.allows(src[0],local):return
    current.pin(udp,local)
    try:udp.sendto(answer,src)
    finally:udp.setsockopt(socket.IPPROTO_IP,getattr(socket,'IP_UNICAST_IF',31),0)

def discover(build,nonce,reply=False):
    return (b'S2ROOM38' if reply else b'S2FIND38')+bytes.fromhex(build)+nonce

class Cancelled(Exception):pass

@contextmanager
def idle_mailbox(tag):
    """A second launch must never zero a running game's shared session."""
    k=ctypes.WinDLL('kernel32',use_last_error=True)
    ptr=ctypes.c_void_p
    k.CreateMutexW.argtypes=[ptr,ctypes.c_int,ctypes.c_wchar_p]
    k.CreateMutexW.restype=ptr
    k.OpenFileMappingW.argtypes=[ctypes.c_uint32,ctypes.c_int,ctypes.c_wchar_p]
    k.OpenFileMappingW.restype=ptr
    k.CloseHandle.argtypes=[ptr]
    ctypes.set_last_error(0)
    lock=k.CreateMutexW(None,0,tag+'-room-owner')
    status=ctypes.get_last_error()
    if not lock:raise ctypes.WinError(status)
    try:
        existing=k.OpenFileMappingW(4,0,tag)
        if existing:k.CloseHandle(existing)
        if status==183 or existing:
            raise RuntimeError('This LAN game is already running. Use the existing game window.')
        with closing(Mailbox(tag,MatchSetup(False,0,0,0,0))) as box:
            box._store(8,0)
            yield box
    finally:k.CloseHandle(lock)

class Rooms:
    def __init__(self,box,child,build,player,port,*,lab=False,chs=False,browse=False):
        self.box,self.child,self.build,self.player=box,child,build,player
        self.port,self.lab,self.chs=port,lab,chs
        self.automatic=lab and not browse
        self.box.room_span=(REQUEST,LIMIT)
        self.last=0
    def caption(self,text):
        data=text.encode('utf-8')
        if len(data)>=SIZE or b'\0' in data:raise ValueError('Invalid room caption')
        b=self.box
        version=(b._load(VERSION)+2)&0xfffffffe or 2
        b._store(VERSION,version-1)
        b.data[LABEL:LABEL+SIZE]=data.ljust(SIZE,b'\0')
        b._store(DISPLAY,self.last)
        b._store(VERSION,version)
        return version
    def alive(self):
        self.box._store(PUMP_TICK,self.box._tick())
        return self.child.poll() is None
    def wanted(self):
        return self.alive() and self.box._load(REQUEST)==self.last
    def wait(self):
        while self.alive():
            number=self.box._load(REQUEST)
            if number and number!=self.last and (number&3) in (1,2):
                self.last=number
                return number&3
            time.sleep(.012)
        return 0
    def host(self):
        local='127.0.0.1' if self.lab else '0.0.0.0'
        rows=None if self.lab else interfaces()
        choices=['127.0.0.1'] if self.lab else sorted(rows,key=lambda ip:(not rows.is_radmin(ip),ip))
        if not choices:raise OSError('No private LAN IPv4 address')
        with ExitStack() as stack:
            listener=stack.enter_context(socket.socket())
            listener.bind((local,self.port))
            listener.listen(1)
            udp=stack.enter_context(socket.socket(socket.AF_INET,socket.SOCK_DGRAM))
            try:udp.bind((local,self.port))
            except OSError:
                # TCP can still accept a guest joining by address.
                udp=None
                print('Discovery unavailable. Join using the address shown in the game.',flush=True)
            print('Room waiting',self.port,flush=True)
            index=None
            while self.wanted():
                selected=self.box._load(MORE)%len(choices)
                if selected!=index:
                    index=selected
                    self.caption(choices[index]+(' >' if len(choices)>1 else ''))
                can_read=select.select([listener,udp] if udp else [listener],[],[],.03)[0]
                if udp in can_read:
                    try:
                        msg,src=udp.recvfrom(128)
                        if len(msg)==48 and msg==discover(self.build,msg[-8:]) and peer_allowed(rows,src[0]):
                            respond(udp,rows,src,discover(self.build,msg[-8:],True))
                    except OSError:pass
                if listener in can_read:
                    conn,src=listener.accept()
                    dest=conn.getsockname()[0]
                    if peer_allowed(rows,src[0],dest):
                        if self.lab or not rows.is_radmin(dest) or interfaces().allows(src[0],dest):
                            return conn
                    conn.close()
        raise Cancelled

    def join(self):
        with ExitStack() as stack:
            picker=None
            rows=None if self.lab else interfaces()
            adapters={'127.0.0.1':'127.0.0.1'} if self.lab else rows
            probes={}
            for ip,broadcast in adapters.items():
                if not broadcast:continue
                udp=stack.enter_context(socket.socket(socket.AF_INET,socket.SOCK_DGRAM))
                try:
                    udp.setsockopt(socket.SOL_SOCKET,socket.SO_BROADCAST,1)
                    udp.bind((ip,0));udp.setblocking(False)
                    probes[udp]=(ip,broadcast)
                except OSError:continue
            nonce=secrets.token_bytes(8)
            ask,answer=discover(self.build,nonce),discover(self.build,nonce,True)
            due=0
            found={}
            deadline=time.monotonic()+3
            shown=stamp=None
            while self.wanted():
                now=time.monotonic()
                if now>=due:
                    due=now+.8
                    for udp,(_,ip) in probes.items():
                        try:udp.sendto(ask,(ip,self.port))
                        except OSError:pass
                if probes:
                    for udp in select.select(list(probes),[],[],.02)[0]:
                        try:msg,(ip,port)=udp.recvfrom(128)
                        except OSError:continue
                        if port==self.port and msg==answer and peer_allowed(rows,ip,probes[udp][0]):
                            found[ip]=now
                else:time.sleep(.02)
                found={ip:t for ip,t in found.items() if now-t<3}
                if self.automatic:
                    choice=next(iter(found),None)
                else:
                    # A single discovered room stays in the native game UI.
                    # A click is accepted only for the exact displayed room.
                    current=next(iter(found)) if len(found)==1 else ''
                    if current!=shown:
                        shown=current
                        label=('加入 ' if self.chs else 'Join ')+current if current else ('搜索中' if self.chs else 'Finding Room')
                        stamp=self.caption(label)
                    if not picker and (self.box._load(MORE) or len(found)>1 or (not found and now>=deadline)):
                        try:
                            from lan_room_picker import Picker
                            picker=Picker(self.child.pid,self.chs)
                        except (ImportError,RuntimeError,OSError) as exc:
                            raise OSError('Install Python with Tk to enter an IP address') from exc
                        stack.callback(picker.close)
                    if picker:
                        choice=picker.poll(sorted(found))
                        if choice is False:raise Cancelled
                    else:
                        choice=current if current and self.box._load(CHOOSE)==stamp else None
                if not choice:continue
                if not peer_allowed(rows,choice):
                    if picker:picker.failed()
                    continue
                try:
                    if self.lab:return socket.create_connection((choice,self.port),timeout=2)
                    return rows.connect(choice,self.port,timeout=2)
                except OSError:
                    if picker:picker.failed()
                    else:
                        found.pop(choice,None)
                        self.box._store(CHOOSE,0)
                        deadline=time.monotonic()
                        time.sleep(.1)
        raise Cancelled

    def connect(self,host):
        print('Room choice',self.last,'CREATE' if host else 'JOIN',flush=True)
        difficulty=self.box._load(DIFFICULTY) if host else 0
        sock=self.host() if host else self.join()
        try:
            sock.ioctl(socket.SIO_KEEPALIVE_VALS,(1,3000,1000))
            sock.setsockopt(socket.IPPROTO_TCP,socket.TCP_NODELAY,1)
            link=LanTransport(sock,host=host,build=self.build,chapter=0,
                allow_lobby=True,allow_invite=True,allow_player_state=True,allow_start=True,
                allow_intro_sync=True,allow_epoch=True,allow_checkpoint_vote=True)
            setup=agree(link,host=host,chapter=0,player=self.player,difficulty=difficulty)
            if not self.wanted():raise Cancelled
            return link,setup
        except BaseException:
            sock.close()
            raise

    def publish(self,setup):
        b=self.box
        if not self.wanted():raise Cancelled
        # Preserve live UI control words while clearing the old session.
        b.data[44:REQUEST]=bytes(REQUEST-44)
        b.data[LIMIT:]=bytes(len(b.data)-LIMIT)
        role=1 if setup.host else 2
        SETUP_HEADER.pack_into(b.data,4,SETUP_TAG,role,setup.chapter,setup.seed,setup.player1,setup.player2)
        # Both parties made an explicit menu choice before the setup
        # handshake. No second invite or Steam overlay is necessary.
        for k,v in ((104,role),(108,role),(112,3-role),(0,1)):
            b._store(k,v)
        b._store(DIFFICULTY,setup.difficulty)
        b._store(READY,self.last)
        print('LAN campaign difficulty',('Normal','Hard')[setup.difficulty],flush=True)
        print('Room ready',self.last,'HOST 1P' if setup.host else 'GUEST 2P',flush=True)
    def ended(self):
        b=self.box
        return b._load(RETURNED)==self.last or (b._load(REQUEST)!=self.last and b._load(ENTERED)!=self.last)
    def serve(self,play):
        while (role:=self.wait()):
            try:
                link,setup=self.connect(role==1)
                with closing(link):
                    self.publish(setup)
                    play(link,setup)
            except (OSError,ValueError,Cancelled) as exc:
                print('Room closed',self.last,repr(exc),flush=True)
                self.box._store(ERROR,self.last)
                if self.box._load(ENTERED)==self.last:self.box._store(0,3)
                elif not self.lab and not isinstance(exc,Cancelled) and self.child.poll() is None:
                    self.report_error(exc)
            print('Room idle. Choose Create Room or Join Room.',flush=True)

    def report_error(self,exc):
        if getattr(exc,'winerror',0)==10048:
            zh,en='房间端口已被占用，请关闭重复开的房间。','The room port is busy. Close the other room and try again.'
        elif 'private LAN IPv4' in str(exc):
            zh,en='未找到局域网地址。请先连接路由器或虚拟局域网。','No private IPv4 adapter found. Connect to a LAN first.'
        elif 'Python with Tk' in str(exc):
            zh,en='手动输入地址需要 Python 的 Tk 组件。','Install the Python Tk component to use manual address entry.'
        else:
            zh='连接失败。请检查双方是否使用同一版本和同一测试类型，并使用不同的 Steam 账号。'
            en='Could not connect. Use separate Steam accounts and the same LAN build and edition on both PCs.'
        ctypes.windll.user32.MessageBoxW(None,zh if self.chs else en,'Shank 2 LAN',0x00010030)

