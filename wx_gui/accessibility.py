"""Accessibility, screen reader, clipboard, image, and threading helpers for wxPython."""

import os
import threading
import webbrowser

import wx

try:
    from accessible_output2.outputs import auto as _ao2_auto
    _SPEAKER = _ao2_auto.Auto()
except Exception:
    _SPEAKER = None


def escape_amp(text: str) -> str:
    """Escape literal ampersands so wxWidgets doesn't interpret them as mnemonics."""
    if not isinstance(text, str):
        text = str(text)
    return text.replace('&', '&&')


def set_accessible_name(ctrl, name: str):
    """Assign a clear accessible name to a wxPython control for NVDA/screen readers."""
    if ctrl is not None and name is not None:
        try:
            ctrl.SetName(str(name))
        except Exception:
            pass
    return ctrl


def announce(text: str, status_bar=None, interrupt: bool = False):
    """Announce an important status update via status bar and accessible_output2 if installed."""
    clean = " ".join(str(text).strip().split())
    if not clean:
        return

    def _do():
        if status_bar is not None:
            try:
                status_bar.SetStatusText(clean)
            except Exception:
                pass
        if _SPEAKER is not None:
            try:
                _SPEAKER.speak(clean, interrupt=interrupt)
            except Exception:
                pass

    if wx.IsMainThread():
        _do()
    else:
        wx.CallAfter(_do)


def run_on_main_sync(func, *args, **kwargs):
    """Execute func on the wx main thread and wait for its return value."""
    if wx.IsMainThread():
        return func(*args, **kwargs)

    done = threading.Event()
    result = {}

    def _runner():
        try:
            result['value'] = func(*args, **kwargs)
        except Exception as exc:
            result['error'] = exc
        finally:
            done.set()

    wx.CallAfter(_runner)
    done.wait()
    if 'error' in result:
        raise result['error']
    return result.get('value')


def copy_to_clipboard(text: str) -> bool:
    """Copy text to the system clipboard natively via wx.TheClipboard (with pyperclip fallback)."""
    text = "" if text is None else str(text)
    try:
        if wx.TheClipboard.Open():
            try:
                wx.TheClipboard.SetData(wx.TextDataObject(text))
                wx.TheClipboard.Flush()
                return True
            finally:
                wx.TheClipboard.Close()
    except Exception:
        pass
    try:
        import pyperclip
        pyperclip.copy(text)
        return True
    except Exception:
        return False


def get_from_clipboard() -> str:
    """Read text from the system clipboard natively via wx.TheClipboard (with pyperclip fallback)."""
    try:
        if wx.TheClipboard.Open():
            try:
                if wx.TheClipboard.IsSupported(wx.DataFormat(wx.DF_TEXT)):
                    data = wx.TextDataObject()
                    wx.TheClipboard.GetData(data)
                    return data.GetText()
            finally:
                wx.TheClipboard.Close()
    except Exception:
        pass
    try:
        import pyperclip
        return pyperclip.paste() or ""
    except Exception:
        return ""


def set_window_icon(window, ico_path: str, png_path: str, is_windows: bool):
    """Apply the original UVR window icon safely on any OS."""
    try:
        if is_windows and os.path.isfile(ico_path):
            window.SetIcon(wx.Icon(ico_path, wx.BITMAP_TYPE_ICO))
        elif os.path.isfile(png_path):
            window.SetIcon(wx.Icon(png_path, wx.BITMAP_TYPE_PNG))
    except Exception as exc:
        print(f"Icon load skipped: {exc}")


def load_bitmap(path: str, size=None, keep_aspect: bool = True):
    """Load a PNG image natively into a wx.Bitmap without Pillow ImageTk."""
    if not path or not os.path.isfile(path):
        return wx.NullBitmap
    try:
        img = wx.Image(path, wx.BITMAP_TYPE_ANY)
        if not img.IsOk():
            return wx.NullBitmap
        if size is not None:
            tw, th = int(size[0]), int(size[1])
            iw, ih = img.GetWidth(), img.GetHeight()
            if iw > 0 and ih > 0:
                if keep_aspect:
                    ratio = ih / iw
                    nw = tw
                    nh = max(1, int(tw * ratio))
                    img = img.Scale(nw, nh, wx.IMAGE_QUALITY_HIGH)
                else:
                    img = img.Scale(tw, th, wx.IMAGE_QUALITY_HIGH)
        return wx.Bitmap(img)
    except Exception as exc:
        print(f"Bitmap load skipped ({path}): {exc}")
        return wx.NullBitmap


class ImageLoader:
    """Loads UVR icon assets as native wx.Bitmap objects."""

    def __init__(self, base_path: str):
        img_dir = os.path.join(base_path, 'gui_data', 'img')
        self.banner_path = os.path.join(img_dir, 'UVR-banner.png')
        self.credits_path = os.path.join(img_dir, 'credits.png')
        self.efile_bmp = load_bitmap(os.path.join(img_dir, 'File.png'), (18, 18))
        self.stop_bmp = load_bitmap(os.path.join(img_dir, 'stop.png'), (18, 18))
        self.help_bmp = load_bitmap(os.path.join(img_dir, 'help.png'), (18, 18))
        self.download_bmp = load_bitmap(os.path.join(img_dir, 'download.png'), (24, 24))
        self.donate_bmp = load_bitmap(os.path.join(img_dir, 'donate.png'), (24, 24))
        self.key_bmp = load_bitmap(os.path.join(img_dir, 'key.png'), (24, 24))
        self.up_bmp = load_bitmap(os.path.join(img_dir, 'up.png'), (20, 20))
        self.down_bmp = load_bitmap(os.path.join(img_dir, 'down.png'), (20, 20))
        self.left_bmp = load_bitmap(os.path.join(img_dir, 'left.png'), (20, 20))
        self.right_bmp = load_bitmap(os.path.join(img_dir, 'right.png'), (20, 20))
        self.copy_bmp = load_bitmap(os.path.join(img_dir, 'copy.png'), (20, 20))
        self.clear_bmp = load_bitmap(os.path.join(img_dir, 'clear.png'), (20, 20))
        self.credits_bmp = load_bitmap(self.credits_path, (90, 90))
        self.banner_bmp = load_bitmap(self.banner_path, (640, 120))


class HelpHintRegistry:
    """Stores original help hints per control for both tooltips and keyboard F1 inspection."""

    def __init__(self, enabled_var):
        self.enabled_var = enabled_var
        self._hints = {}

    def register(self, widget, text: str, also_label=None):
        if widget is None or not text:
            return
        self._hints[widget.GetId()] = text
        self._apply_tooltip(widget, text)
        if also_label is not None:
            self._hints[also_label.GetId()] = text
            self._apply_tooltip(also_label, text)

    def _apply_tooltip(self, widget, text: str):
        try:
            if self.enabled_var.get():
                widget.SetToolTip(text)
            else:
                widget.UnsetToolTip()
        except Exception:
            pass

    def refresh_all(self, root_window):
        """Apply or clear tooltips recursively based on help_hints_var."""
        enabled = self.enabled_var.get()
        def _walk(win):
            wid = win.GetId()
            if wid in self._hints:
                try:
                    if enabled:
                        win.SetToolTip(self._hints[wid])
                    else:
                        win.UnsetToolTip()
                except Exception:
                    pass
            for child in win.GetChildren():
                _walk(child)
        if root_window is not None:
            _walk(root_window)

    def get_hint_for(self, widget):
        cur = widget
        while cur is not None:
            if cur.GetId() in self._hints:
                return self._hints[cur.GetId()]
            cur = cur.GetParent()
        return None


def make_hyperlink(parent, label: str, url: str):
    """Create an accessible hyperlink control (wx.adv.HyperlinkCtrl with button fallback)."""
    try:
        import wx.adv
        link = wx.adv.HyperlinkCtrl(parent, label=escape_amp(label), url=url)
        set_accessible_name(link, label)
        return link
    except Exception:
        btn = wx.Button(parent, label=escape_amp(label))
        set_accessible_name(btn, label)
        btn.Bind(wx.EVT_BUTTON, lambda e: webbrowser.open_new_tab(url))
        return btn
