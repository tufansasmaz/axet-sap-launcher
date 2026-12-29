"""Who is on the other end of a loopback connection, as Windows says it: the process and its parents."""
import ctypes
import socket
import struct
from ctypes import wintypes as w

HOSTS = {"windowsterminal.exe", "code.exe"}      # a terminal window: Windows Terminal, VS Code
AXET = "axet-code.exe"
_k = ctypes.WinDLL("kernel32", use_last_error=True)
_ip = ctypes.WinDLL("iphlpapi")
_k.OpenProcess.restype = w.HANDLE
_k.OpenProcess.argtypes = [w.DWORD, w.BOOL, w.DWORD]
_k.CloseHandle.argtypes = [w.HANDLE]
_k.GetProcessTimes.argtypes = [w.HANDLE] + [ctypes.POINTER(w.FILETIME)] * 4
_k.CreateToolhelp32Snapshot.restype = w.HANDLE


class _Entry(ctypes.Structure):
    _fields_ = [("dwSize", w.DWORD), ("u", w.DWORD), ("pid", w.DWORD), ("heap", ctypes.c_size_t), ("m", w.DWORD),
                ("t", w.DWORD), ("ppid", w.DWORD), ("p", w.LONG), ("f", w.DWORD), ("exe", w.WCHAR * 260)]


_k.Process32FirstW.argtypes = _k.Process32NextW.argtypes = [w.HANDLE, ctypes.POINTER(_Entry)]


def _rows(cls):
    n = w.DWORD(0)
    _ip.GetExtendedTcpTable(None, ctypes.byref(n), False, 2, cls, 0)
    for _ in range(4):                            # the table may grow between the two calls
        b = ctypes.create_string_buffer(n.value + 8192)
        n = w.DWORD(len(b))
        if _ip.GetExtendedTcpTable(b, ctypes.byref(n), False, 2, cls, 0) == 0:
            for i in range(struct.unpack_from("I", b)[0]):
                _s, _la, lp, _ra, rp, pid = struct.unpack_from("6I", b, 4 + i * 24)
                yield socket.ntohs(lp & 0xFFFF), socket.ntohs(rp & 0xFFFF), pid
            return


def client_pid(client_port, server_port):
    return next((p for lp, rp, p in _rows(4) if lp == client_port and rp == server_port), 0)


def listener_pid(port):
    return next((p for lp, _rp, p in _rows(3) if lp == port), 0)


def _table():
    h = _k.CreateToolhelp32Snapshot(2, 0)
    e = _Entry()
    e.dwSize = ctypes.sizeof(_Entry)
    out = {}
    ok = _k.Process32FirstW(h, ctypes.byref(e))
    while ok:
        out[e.pid] = (e.ppid, e.exe.lower())
        ok = _k.Process32NextW(h, ctypes.byref(e))
    _k.CloseHandle(h)
    return out


def _born(pid):
    h = _k.OpenProcess(0x1000, False, pid)
    if not h:
        return None
    t = [w.FILETIME() for _ in range(4)]
    ok = _k.GetProcessTimes(h, *[ctypes.byref(x) for x in t])
    _k.CloseHandle(h)
    return (t[0].dwHighDateTime << 32 | t[0].dwLowDateTime) if ok else None


def chain(pid):
    """[(pid, exe)...] from the process up. It ends where a parent is gone or its number belongs to a younger process."""
    t, out, seen = _table(), [], set()
    while pid in t and pid not in seen:
        seen.add(pid)
        ppid, exe = t[pid]
        out.append((pid, exe))
        a, b = _born(pid), _born(ppid)
        if ppid not in t or a is None or b is None or b > a:
            break
        pid = ppid
    return out


def verdict(c, studio_pid):
    """studio | terminal | unclear for a chain, caller first. Only a proven terminal is "terminal"; unclear asks."""
    names = [e for _, e in c]
    at = next((i for i, (p, _) in enumerate(c) if p == studio_pid), None)
    host = next((i for i, e in enumerate(names) if e in HOSTS), None)
    if host is None:
        return "studio" if at is not None else "unclear"
    if at is not None and at < host:
        return "studio"
    if AXET in names[host:]:                      # a run opened that window
        return "studio" if at is not None else "unclear"
    return "terminal" if AXET in names[:host] else "unclear"
