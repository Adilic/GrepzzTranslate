"""Read a foreground selection without showing UI or reusing stale clipboard text."""
import ctypes
from ctypes import wintypes
import time

from PySide6.QtCore import QMimeData, QObject, QTimer, Signal
from PySide6.QtWidgets import QApplication


class _Keyboard(ctypes.Structure):
    _fields_ = [("vk", wintypes.WORD), ("scan", wintypes.WORD),
                ("flags", wintypes.DWORD), ("time", wintypes.DWORD),
                ("extra", ctypes.c_size_t)]


class _Mouse(ctypes.Structure):
    _fields_ = [("x", wintypes.LONG), ("y", wintypes.LONG),
                ("data", wintypes.DWORD), ("flags", wintypes.DWORD),
                ("time", wintypes.DWORD), ("extra", ctypes.c_size_t)]


class _Payload(ctypes.Union):
    _fields_ = [("keyboard", _Keyboard), ("mouse", _Mouse)]


class _Input(ctypes.Structure):
    _fields_ = [("type", wintypes.DWORD), ("payload", _Payload)]


class WindowsSelectionBackend:
    def __init__(self):
        self.api = ctypes.WinDLL("user32", use_last_error=True)
        self.api.GetForegroundWindow.restype = wintypes.HWND
        self.api.GetClipboardOwner.restype = wintypes.HWND
        self.api.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
        self.api.GetWindowThreadProcessId.restype = wintypes.DWORD
        self.api.GetClipboardSequenceNumber.restype = wintypes.DWORD
        self.api.GetAsyncKeyState.argtypes = [ctypes.c_int]
        self.api.GetAsyncKeyState.restype = ctypes.c_short
        self.api.SendInput.argtypes = [wintypes.UINT, ctypes.POINTER(_Input), ctypes.c_int]
        self.api.SendInput.restype = wintypes.UINT
        self.api.MapVirtualKeyW.argtypes = [wintypes.UINT, wintypes.UINT]
        self.api.MapVirtualKeyW.restype = wintypes.UINT

    def _send(self, keys):
        events = (_Input * len(keys))()
        for event, (vk, flags) in zip(events, keys):
            event.type = 1
            event.payload.keyboard = _Keyboard(vk, self.api.MapVirtualKeyW(vk, 0), flags, 0, 0)
        return events, self.api.SendInput(len(keys), events, ctypes.sizeof(_Input))

    def foreground(self):
        return self.api.GetForegroundWindow()

    def sequence(self):
        return self.api.GetClipboardSequenceNumber()

    def owns_copy(self, target):
        owner = self.api.GetClipboardOwner()
        if not owner:
            return True  # Apps may write via OpenClipboard(NULL); the new sequence is still ours.
        owner_pid, target_pid = wintypes.DWORD(), wintypes.DWORD()
        self.api.GetWindowThreadProcessId(owner, ctypes.byref(owner_pid))
        self.api.GetWindowThreadProcessId(target, ctypes.byref(target_pid))
        return owner_pid.value != 0 and owner_pid.value == target_pid.value

    def keys_down(self):
        # Never synthesize Ctrl+C while the user's Alt/Shift/etc. is still held.
        return any(self.api.GetAsyncKeyState(key) & 0x8000
                   for key in (0x10, 0x11, 0x12, 0x5B, 0x5C, 0x31))

    def mask_alt(self):
        # The hotkey swallows "1", so the reader sees a lone Alt press. Releasing it would
        # focus the browser menu button / menu bar and our Ctrl+C would never reach the page.
        # An unassigned key (0xE8, as AutoHotkey does) in between makes it a normal chord.
        if self.api.GetAsyncKeyState(0x12) & 0x8000:
            self._send([(0xE8, 0), (0xE8, 2)])

    def copy(self):
        events, sent = self._send([(0x11, 0), (0x43, 0), (0x43, 2), (0x11, 2)])
        if sent != 4:
            # Release only keys that our partial sequence may have pressed.
            if sent:
                releases = (_Input * 2)(events[2], events[3])
                self.api.SendInput(2, releases, ctypes.sizeof(_Input))
            raise RuntimeError("无法读取选中文字。请确认阅读器与本工具以相同权限运行。")


class SelectionReader(QObject):
    selected = Signal(str)
    failed = Signal(str)

    def __init__(self, parent=None, *, backend=None, clipboard=None, clock=time.monotonic):
        super().__init__(parent)
        self.backend = backend or WindowsSelectionBackend()
        self.clipboard = clipboard if clipboard is not None else QApplication.clipboard()
        self.clock = clock
        self.active = False
        self.saved = None
        self.timer = QTimer(self)
        self.timer.setInterval(25)
        self.timer.timeout.connect(self.poll)

    def start(self):
        if self.active:
            return
        self.target = self.backend.foreground()
        if not self.target:
            self.failed.emit("请先在阅读器中选中文字，再按 Alt+1。")
            return
        self.backend.mask_alt()
        self.active = True
        self.phase = "release"
        self.deadline = self.clock() + 3
        self.timer.start()

    def cancel(self):
        self.timer.stop()
        self.active = False
        self.saved = None

    def fail(self, message):
        self.cancel()
        self.failed.emit(message)

    def poll(self):
        if not self.active:
            return
        try:
            if self.backend.foreground() != self.target:
                self.fail("窗口已切换，请在阅读器中重新选择文字并按 Alt+1。")
                return
            if self.clock() >= self.deadline:
                self.fail("没有读到选中文字。请选中可复制的文字后按 Alt+1；扫描图片可用截图翻译。")
                return
            if self.phase == "release":
                if self.backend.keys_down():
                    return
                # Clone, since Qt's original QMimeData becomes invalid after copying.
                self.saved = QMimeData()
                original = self.clipboard.mimeData()
                if original is not None:
                    for fmt in original.formats():
                        self.saved.setData(fmt, original.data(fmt))
                self.sequence = self.backend.sequence()
                self.backend.copy()
                self.phase = "copy"
                self.retry_at = self.clock() + 0.5
                self.deadline = self.clock() + 1.5
                return
            sequence = self.backend.sequence()
            if sequence == self.sequence:
                # Readers drop Ctrl+C while another app holds the clipboard open; copy once more.
                if self.retry_at is not None and self.clock() >= self.retry_at and not self.backend.keys_down():
                    self.retry_at = None
                    self.backend.copy()
                return  # No new copy: never translate the pre-existing clipboard.
            if not self.backend.owns_copy(self.target):
                self.fail("剪贴板被其他程序更新，请重新选择文字并按 Alt+1。")
                return
            text = self.clipboard.text().strip()
            # Delayed rendering can update the sequence during text retrieval.
            if sequence != self.backend.sequence():
                return
            saved = self.saved
            self.cancel()
            if saved is not None and self.backend.sequence() == sequence:
                self.clipboard.setMimeData(saved)
            if text:
                self.selected.emit(text)
            else:
                self.failed.emit("选区没有可复制的文字，请改用截图翻译。")
        except Exception as exc:
            self.fail(str(exc))
