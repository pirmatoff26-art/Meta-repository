"""The system hook only routes the configured physical X button."""
import ctypes as c
from ctypes import wintypes as w
from pathlib import Path
import threading

u = c.WinDLL("user32", use_last_error=True)
k = c.WinDLL("kernel32", use_last_error=True)
ptr = c.c_void_p
LRESULT = c.c_ssize_t
HOOK = c.WINFUNCTYPE(LRESULT, c.c_int, w.WPARAM, w.LPARAM)


def api(dll, name, result, *args):
    fn = getattr(dll, name)
    fn.restype, fn.argtypes = result, args
    return fn


class MouseData(c.Structure):
    _fields_ = [('pt', w.POINT), ('mouseData', w.DWORD), ('flags', w.DWORD),
                ('time', w.DWORD), ('extra', c.c_size_t)]


install = api(u, 'SetWindowsHookExW', ptr, c.c_int, HOOK, ptr, w.DWORD)
forward = api(u, 'CallNextHookEx', LRESULT, ptr, c.c_int, w.WPARAM, w.LPARAM)
uninstall = api(u, 'UnhookWindowsHookEx', w.BOOL, ptr)
module = api(k, 'GetModuleHandleW', ptr, w.LPCWSTR)
foreground = api(u, 'GetForegroundWindow', ptr)
title = api(u, 'GetWindowTextW', c.c_int, ptr, w.LPWSTR, c.c_int)
window_pid = api(u, 'GetWindowThreadProcessId', w.DWORD, ptr, c.POINTER(w.DWORD))
open_process = api(k, 'OpenProcess', ptr, w.DWORD, w.BOOL, w.DWORD)
full_path = api(k, 'QueryFullProcessImageNameW', w.BOOL, ptr, w.DWORD, w.LPWSTR, c.POINTER(w.DWORD))
close = api(k, 'CloseHandle', w.BOOL, ptr)


def context():
    window = foreground()
    pid, buf = w.DWORD(), c.create_unicode_buffer(256)
    title(window, buf, len(buf))
    window_pid(window, c.byref(pid))
    exe = ''
    handle = open_process(0x1000, False, pid.value)
    if handle:
        try:
            path, size = c.create_unicode_buffer(2048), w.DWORD(2048)
            if full_path(handle, 0, path, c.byref(size)):
                exe = Path(path.value).stem
        finally:
            close(handle)
    return {'app': exe, 'title': ' '.join(buf.value.split())[:130]}


class Selector:
    def __init__(self, button, notify):
        self.button, self.notify, self.held = button, notify, 0

    def event(self, msg, number, flags):
        if flags & 1 or number not in (1, 2):
            return False
        if msg == 0x020B and number == self.button:
            if not self.held:
                self.held = number
                self.notify(True)
            return True
        if msg == 0x020C and number == self.held:
            self.held = 0
            self.notify(False)
            return True
        return False


class MouseHook(threading.Thread):
    def __init__(self, selector, status):
        super().__init__(daemon=True)
        self.selector, self.status = selector, status
        self.tid = None

    def run(self):
        @HOOK
        def handler(code, msg, lp):
            if code == 0 and msg in (0x020B, 0x020C):
                event = c.cast(lp, c.POINTER(MouseData)).contents
                if self.selector.event(msg, event.mouseData >> 16, event.flags):
                    return 1
            return forward(None, code, msg, lp)

        self.tid = k.GetCurrentThreadId()
        msg = w.MSG()
        u.PeekMessageW(c.byref(msg), None, 0, 0, 0)
        hook = install(14, handler, module(None), 0)
        if not hook:
            self.status(False)
            return
        self.status(True)
        try:
            while u.GetMessageW(c.byref(msg), None, 0, 0) > 0:
                u.TranslateMessage(c.byref(msg))
                u.DispatchMessageW(c.byref(msg))
        finally:
            uninstall(hook)

    def shutdown(self):
        if self.tid and self.is_alive():
            u.PostThreadMessageW(self.tid, 0x12, 0, 0)
            self.join(timeout=1)


class CtrlSpace(threading.Thread):
    """Reserve Ctrl+Space only. Release either key to finish the turn."""
    def __init__(self, notify, status):
        super().__init__(daemon=True)
        self.notify = notify
        self.status = status
        self.done = threading.Event()
        self.enabled = True
        self.held = False

    def transition(self, down):
        if self.held != down:
            self.held = down
            self.notify(down)

    def run(self):
        msg = w.MSG()
        active = None
        registered = False
        try:
            while not self.done.is_set():
                if self.enabled != active:
                    active = self.enabled
                    if registered:
                        u.UnregisterHotKey(None, 431)
                    registered = active and bool(u.RegisterHotKey(None,431,0x4002,0x20))
                    self.status(registered)
                hit = False
                while u.PeekMessageW(c.byref(msg),None,0x0312,0x0312,1):
                    hit |= msg.wParam == 431
                down = active and bool(u.GetAsyncKeyState(0x11) & u.GetAsyncKeyState(0x20) & 0x8000)
                self.transition(bool(active and (hit or down)))
                self.done.wait(.018 if active else .15)
        finally:
            if registered:
                u.UnregisterHotKey(None,431)

    def shutdown(self):
        self.done.set()
        self.join(timeout=1)
