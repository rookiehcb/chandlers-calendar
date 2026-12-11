import ctypes
import os
from ctypes import wintypes


def system_animations():
    enabled = wintypes.BOOL(True)
    ctypes.windll.user32.SystemParametersInfoW(0x1042, 0, ctypes.byref(enabled), 0)
    return bool(enabled.value)


class GlobalHotkey:
    IDS = (0x4CA1, 0x4CA2)

    def __init__(self, window):
        self.window = window
        self.user = ctypes.WinDLL("user32")
        self.user.RegisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int, wintypes.UINT, wintypes.UINT]
        self.user.UnregisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int]
        self.active = None

    def bind(self, keys):
        if not keys:
            self.clear()
            return True
        target = self.IDS[1] if self.active == self.IDS[0] else self.IDS[0]
        modifiers, key = keys
        if not self.user.RegisterHotKey(self.window, target, modifiers | 0x4000, key):
            return False
        self.clear()
        self.active = target
        return True

    def clear(self):
        if self.active is not None:
            self.user.UnregisterHotKey(self.window, self.active)
            self.active = None


class Margins(ctypes.Structure):
    _fields_ = [(edge, ctypes.c_int) for edge in ("left", "right", "top", "bottom")]


class AccentPolicy(ctypes.Structure):
    _fields_ = [("state", ctypes.c_int), ("flags", wintypes.DWORD),
                ("color", wintypes.DWORD), ("animation", wintypes.DWORD)]


class CompositionData(ctypes.Structure):
    _fields_ = [("attribute", ctypes.c_int), ("value", ctypes.c_void_p), ("size", ctypes.c_size_t)]


def enable_acrylic(window: int, enabled: bool, dark: bool) -> bool:
    dwm = ctypes.WinDLL("dwmapi")
    attribute = dwm.DwmSetWindowAttribute
    attribute.argtypes = [wintypes.HWND, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD]
    attribute.restype = ctypes.c_long
    extend = dwm.DwmExtendFrameIntoClientArea
    extend.argtypes = [wintypes.HWND, ctypes.POINTER(Margins)]
    extend.restype = ctypes.c_long
    appearance = ctypes.c_int(dark)
    backdrop = ctypes.c_int(1)
    corners = ctypes.c_int(2)
    attribute(window, 20, ctypes.byref(appearance), ctypes.sizeof(appearance))
    attribute(window, 33, ctypes.byref(corners), ctypes.sizeof(corners))
    extend(window, ctypes.byref(Margins()))
    attribute(window, 38, ctypes.byref(backdrop), ctypes.sizeof(backdrop))

    # Qt's translucent widget HWND needs the acrylic tint in the compositor.
    compose = getattr(ctypes.WinDLL("user32"), "SetWindowCompositionAttribute", None)
    if compose is not None:
        compose.argtypes = [wintypes.HWND, ctypes.POINTER(CompositionData)]
        compose.restype = wintypes.BOOL
        tint = 0x7235312E if dark else 0x72E9F1F0
        policy = AccentPolicy(4 if enabled else 0, 0, tint if enabled else 0, 0)
        data = CompositionData(19, ctypes.addressof(policy), ctypes.sizeof(policy))
        if compose(window, ctypes.byref(data)):
            return True
    if enabled:
        extend(window, ctypes.byref(Margins(-1, -1, -1, -1)))
        backdrop = ctypes.c_int(3)  # Desktop Acrylic
        return attribute(window, 38, ctypes.byref(backdrop), ctypes.sizeof(backdrop)) == 0
    return False


class DesktopLayer:
    """Keep the widget around the shell surface without activating it."""

    def __init__(self, window: int):
        self.window = window
        self.user = ctypes.WinDLL("user32", use_last_error=True)
        self.user.GetForegroundWindow.restype = wintypes.HWND
        self.user.SetForegroundWindow.argtypes = [wintypes.HWND]
        self.user.GetDesktopWindow.restype = wintypes.HWND
        self.user.GetShellWindow.restype = wintypes.HWND
        self.user.GetWindow.argtypes = [wintypes.HWND, wintypes.UINT]
        self.user.GetWindow.restype = wintypes.HWND
        self.user.FindWindowExW.argtypes = [wintypes.HWND, wintypes.HWND, wintypes.LPCWSTR, wintypes.LPCWSTR]
        self.user.FindWindowExW.restype = wintypes.HWND
        self.user.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
        self.user.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
        self.user.IsWindowVisible.argtypes = [wintypes.HWND]
        self.user.IsIconic.argtypes = [wintypes.HWND]
        self.user.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
        self.user.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
        self.user.GetWindowLongW.restype = ctypes.c_long
        self.user.SetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_long]
        self.user.SetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_ssize_t]
        self.user.SetWindowLongPtrW.restype = ctypes.c_ssize_t
        self.user.SetWindowPos.argtypes = [
            wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int,
            ctypes.c_int, ctypes.c_int, wintypes.UINT,
        ]
        self.callback_type = ctypes.WINFUNCTYPE(
            None, wintypes.HANDLE, wintypes.DWORD, wintypes.HWND,
            ctypes.c_long, ctypes.c_long, wintypes.DWORD, wintypes.DWORD,
        )
        self.user.SetWinEventHook.argtypes = [
            wintypes.DWORD, wintypes.DWORD, wintypes.HMODULE, self.callback_type,
            wintypes.DWORD, wintypes.DWORD, wintypes.DWORD,
        ]
        self.user.SetWinEventHook.restype = wintypes.HANDLE
        self.user.UnhookWinEvent.argtypes = [wintypes.HANDLE]
        self.callback = self.callback_type(self.shell_changed)
        self.hooks = []
        self.mode = None
        self.shell = None
        self.shell_owner = None
        self.keep_front = False
        self.syncing = False
        self.surface_classes = {"Progman", "WorkerW"}
        self.shell_classes = self.surface_classes | {
            "Shell_TrayWnd", "Shell_SecondaryTrayWnd", "ApplicationManager_DesktopShellWindow",
            "TopLevelWindowForOverflowXamlIsland", "XamlExplorerHostIslandWindow",
        }

    def start(self):
        extended = self.user.GetWindowLongW(self.window, -20)
        # Exclude the desktop widget from the normal taskbar window set.
        self.user.SetWindowLongW(self.window, -20, (extended | 0x80) & ~0x40000)
        style = self.user.GetWindowLongW(self.window, -16)
        self.user.SetWindowLongW(self.window, -16, style & ~0x20000)
        self.user.SetWindowPos(self.window, None, 0, 0, 0, 0, 0x0237)
        if not self.hooks:
            for event in (3, 0x8004):  # Foreground change and shell window reorder
                handle = self.user.SetWinEventHook(event, event, None, self.callback, 0, 0, 0)
                if handle:
                    self.hooks.append(handle)
        self.sync()

    def stop(self):
        for handle in self.hooks:
            self.user.UnhookWinEvent(handle)
        self.hooks.clear()
        self.mode = None
        self.shell = None
        self.detach_shell_owner()

    def attach_shell_owner(self, shell):
        # On the raised desktop, the shell moves Progman and its owned windows together.
        # Keep the calendar a top-level window so Qt's layered rendering remains usable.
        if shell and self.user.GetWindowLongW(shell, -20) & 0x00200000:
            if self.user.FindWindowExW(shell, None, "SHELLDLL_DefView", None):
                self.user.SetWindowLongPtrW(self.window, -8, shell)
                if self.user.GetWindow(self.window, 4) == shell:
                    self.shell_owner = shell
                    self.user.SetWindowPos(self.window, None, 0, 0, 0, 0, 0x0237)

    def detach_shell_owner(self):
        if self.shell_owner and self.user.GetWindow(self.window, 4) == self.shell_owner:
            self.user.SetWindowLongPtrW(self.window, -8, 0)
        self.shell_owner = None

    def shell_changed(self, _hook, event, window, object_id, _child, _thread, _time):
        if not self.hooks:
            return
        if event == 3 or (object_id == 0 and window in (self.user.GetShellWindow(), self.user.GetDesktopWindow())):
            self.sync()

    def class_name(self, window):
        name = ctypes.create_unicode_buffer(128)
        self.user.GetClassNameW(window, name, len(name))
        return name.value

    def process_id(self, window):
        process = wintypes.DWORD()
        if window:
            self.user.GetWindowThreadProcessId(window, ctypes.byref(process))
        return process.value

    def covering_desktop(self):
        # GW_HWNDPREV walks towards the top of the Z order.
        window = self.user.GetWindow(self.window, 3)
        while window:
            if self.user.IsWindowVisible(window) and self.class_name(window) in self.surface_classes:
                return window
            window = self.user.GetWindow(window, 3)
        return None

    def place(self, insert_after):
        # Preserve the current position, size and keyboard focus.
        self.user.SetWindowPos(self.window, insert_after, 0, 0, 0, 0, 0x0213)

    def summon(self, target=None):
        self.place(-1)
        self.user.SetForegroundWindow(target or self.window)

    def set_keep_front(self, enabled):
        self.keep_front = enabled
        if enabled:
            self.place(-1)
        elif self.user.IsWindowVisible(self.window):
            self.lower_to_desktop(self.user.GetShellWindow())
        self.mode = None

    def sync(self):
        if self.syncing or not self.user.IsWindowVisible(self.window):
            return
        self.syncing = True
        try:
            self.sync_order()
        finally:
            self.syncing = False

    def sync_order(self):
        if self.keep_front:
            if not self.user.GetWindowLongW(self.window, -20) & 0x8:
                self.place(-1)
            return
        foreground = self.user.GetForegroundWindow()
        shell = self.user.GetShellWindow()
        if shell != self.shell:
            self.mode = None
            self.detach_shell_owner()
            self.shell = shell
        if shell and self.user.GetWindow(self.window, 4) != shell:
            self.shell_owner = None
            self.attach_shell_owner(shell)
        app_active = self.process_id(foreground) == os.getpid()
        foreground_class = self.class_name(foreground) if foreground else ""
        shell_process = self.process_id(shell)
        shell_active = (
            not foreground or foreground == shell or foreground_class in self.shell_classes
            or (foreground_class in {"#32768", "Windows.UI.Core.CoreWindow"}
                and shell_process and self.process_id(foreground) == shell_process)
        )
        if shell_active or app_active:
            if self.user.IsIconic(self.window):
                self.user.ShowWindow(self.window, 4)  # SW_SHOWNOACTIVATE
            if not self.shell_owner and self.covering_desktop():
                # Explorer can raise Progman without setting WS_EX_TOPMOST.
                # HWND_TOP cannot move a normal window over that desktop band.
                self.place(-1)
                self.mode = "desktop"
        elif self.mode != "apps" or self.user.GetWindowLongW(self.window, -20) & 0x8:
            self.lower_to_desktop(shell)
            self.mode = "apps"

    def lower_to_desktop(self, shell):
        if shell:
            above = self.user.GetWindow(shell, 3)
            if above == self.window:
                above = self.user.GetWindow(self.window, 3)
            if above and not self.user.GetWindowLongW(above, -20) & 0x8:
                self.place(above)
                if not self.covering_desktop():
                    return
        self.place(1)  # HWND_BOTTOM also clears WS_EX_TOPMOST.
        cover = self.covering_desktop()
        if cover:
            above = self.user.GetWindow(cover, 3)
            self.place(above or 0)
