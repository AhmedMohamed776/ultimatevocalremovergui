"""Entry point for the accessible wxPython interface of Ultimate Vocal Remover (UVR)."""

import sys

import wx

from wx_gui.config import initialize_environment, is_windows
from wx_gui.main_window import MainWindow


def main():
    if is_windows:
        try:
            from ctypes import windll, wintypes
            windll.user32.SetThreadDpiAwarenessContext(wintypes.HANDLE(-1))
        except Exception as exc:
            print(exc)

    initialize_environment()
    app = wx.App(False)
    frame = MainWindow()
    frame.update_checkbox_text()
    frame.is_root_defined_var.set(True)
    frame.is_check_splash = True
    frame.Show()
    app.SetTopWindow(frame)
    app.MainLoop()


if __name__ == "__main__":
    main()
