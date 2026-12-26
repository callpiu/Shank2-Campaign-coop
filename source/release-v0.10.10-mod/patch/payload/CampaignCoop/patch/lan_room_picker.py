"""Windowed LAN browser owned by the verified game window. No terminal prompts."""
import ctypes as c
from ctypes import wintypes as w
import tkinter as tk
from tkinter import ttk

def game_window(pid):
    user=c.WinDLL('user32')
    found=[]
    @c.WINFUNCTYPE(w.BOOL,w.HWND,w.LPARAM)
    def visit(hwnd,_):
        val=w.DWORD()
        user.GetWindowThreadProcessId(hwnd,c.byref(val))
        rect=w.RECT()
        if val.value==pid and user.IsWindowVisible(hwnd) and user.GetWindowRect(hwnd,c.byref(rect)):
            found.append(((rect.right-rect.left)*(rect.bottom-rect.top),hwnd,rect))
        return True
    user.EnumWindows(visit,0)
    return max(found,key=lambda item:item[0]) if found else None

class Picker:
    def __init__(self,pid,chs):
        self.chs=chs
        def t(zh,en):return zh if chs else en
        self.result=None
        self.rooms=None
        self.search=t('正在搜索相同版本的局域网房间…','Looking for rooms running the same build…')
        self.available=t('选择房间后加入，或双击列表中的地址。','Select a room or double-click its address.')
        try:root=self.root=tk.Tk()
        except tk.TclError as exc:raise RuntimeError('Windows Tk is unavailable') from exc
        root.withdraw()
        root.title(t('闪克 2  ·  加入房间','Shank 2  ·  Join Room'))
        root.resizable(False,False)
        root.protocol('WM_DELETE_WINDOW',self.cancel)
        body=ttk.Frame(root,padding=(20,16))
        body.pack(fill='both',expand=True)
        self.status=ttk.Label(body,text=self.search,width=55)
        self.status.pack(anchor='w')
        self.list=tk.Listbox(body,height=5,font=('Consolas',12),exportselection=False,
                             activestyle='none',selectmode='browse')
        self.list.pack(fill='x',pady=(10,12))
        self.list.bind('<<ListboxSelect>>',self.choose)
        self.list.bind('<Double-Button-1>',self.submit)
        ttk.Label(body,text=t('找不到房间？可以粘贴主机的局域网 IPv4 地址。',
            'Room missing? Paste the host’s LAN IPv4 address.')).pack(anchor='w')
        self.ip=tk.StringVar()
        self.entry=ttk.Entry(body,textvariable=self.ip,font=('Consolas',12))
        self.entry.pack(fill='x',pady=(5,15))
        ttk.Button(body,text=t('加入房间','Join Room'),command=self.submit).pack(side='right')
        ttk.Button(body,text=t('取消','Cancel'),command=self.cancel).pack(side='right',padx=8)
        root.bind('<Escape>',self.cancel)
        root.bind('<Return>',self.submit)
        root.update_idletasks()
        owner=game_window(pid)
        if owner:
            _,hwnd,rect=owner
            u=c.WinDLL('user32')
            wrapper=u.GetParent(root.winfo_id())
            if wrapper:
                setter=u.SetWindowLongPtrW if c.sizeof(c.c_void_p)==8 else u.SetWindowLongW
                setter(w.HWND(wrapper),-8,w.HWND(hwnd))
            x=(rect.right+rect.left-root.winfo_reqwidth())//2
            y=(rect.top+rect.bottom-root.winfo_reqheight())//2
            # Tk uses negative offsets for right/bottom anchoring. Use an
            # absolute Windows position if the monitor sits left of primary.
            if x>=0 and y>=0:root.geometry(f'+{x}+{y}')
            elif wrapper:u.SetWindowPos(w.HWND(wrapper),None,x,y,0,0,0x15)
        root.deiconify()
        root.lift()
        self.entry.focus_force()
    def cancel(self,event=None):self.result=False
    def choose(self,event=None):
        idx=self.list.curselection()
        if idx:self.ip.set(self.list.get(idx[0]))
    def submit(self,event=None):
        if event and event.widget is self.list:self.choose()
        if self.ip.get().strip():self.result=self.ip.get().strip()
    def poll(self,rooms):
        if rooms!=self.rooms:
            self.rooms=rooms
            self.list.delete(0,'end')
            for room in rooms:self.list.insert('end',room)
            if len(rooms)==1 and not self.ip.get():
                self.list.selection_set(0)
                self.ip.set(rooms[0])
            self.status.configure(text=self.available if rooms else self.search)
        self.root.update()
        return self.result
    def failed(self):
        self.result=None
        self.status.configure(text='无法连接，请检查局域网地址或重试。' if self.chs else 'Check the LAN address and try again.')
    def close(self):self.root.destroy()

