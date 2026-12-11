import ctypes
from ctypes import wintypes
from pathlib import Path
import sys


RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"


class StartupRegistration:
    def __init__(self, executable):
        self.executable = Path(executable).resolve()
        self.name = self.executable.stem
        self.command = f'"{self.executable}" --startup'

    @classmethod
    def from_application(cls):
        if sys.platform != "win32" or not getattr(sys, "frozen", False):
            return None
        return cls(sys.executable)

    def enabled(self):
        import winreg

        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
                value, kind = winreg.QueryValueEx(key, self.name)
                return kind == winreg.REG_SZ and value.casefold() == self.command.casefold()
        except FileNotFoundError:
            return False

    def set_enabled(self, enabled):
        import winreg

        if enabled:
            with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
                winreg.SetValueEx(key, self.name, 0, winreg.REG_SZ, self.command)
        else:
            try:
                with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
                    winreg.DeleteValue(key, self.name)
            except FileNotFoundError:
                pass

    def installation_mutex(self):
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.CreateMutexW.argtypes = [ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR]
        kernel.CreateMutexW.restype = wintypes.HANDLE
        kernel.CloseHandle.argtypes = [wintypes.HANDLE]
        handle = kernel.CreateMutexW(None, False, f"Local\\{self.name}.Running")
        if not handle:
            raise ctypes.WinError(ctypes.get_last_error())
        return lambda: kernel.CloseHandle(handle)
