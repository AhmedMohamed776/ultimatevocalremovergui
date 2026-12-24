"""Thread-safe observable variables replacing tkinter StringVar/BooleanVar/IntVar/DoubleVar."""

import threading

try:
    import wx
except ImportError:  # pragma: no cover
    wx = None


def _dispatch_to_ui(callback):
    """Run callback immediately on the UI thread, or schedule via wx.CallAfter."""
    if wx is not None:
        try:
            app = wx.GetApp()
            if app is not None and not wx.IsMainThread():
                wx.CallAfter(callback)
                return
        except Exception:
            pass
    callback()


class Var:
    """Minimal tkinter-compatible variable with thread-safe trace listeners."""

    def __init__(self, value=None):
        self._lock = threading.RLock()
        self._value = self._coerce(value)
        self._callbacks = []

    def _coerce(self, value):
        return value

    def get(self):
        with self._lock:
            return self._value

    def set(self, value):
        coerced = self._coerce(value)
        with self._lock:
            self._value = coerced
            callbacks = list(self._callbacks)
        if callbacks:
            def _notify():
                for cb in callbacks:
                    try:
                        cb(coerced)
                    except Exception as exc:
                        print(f"Var callback error: {exc}")
            _dispatch_to_ui(_notify)

    def trace_add(self, _mode, callback):
        """Register a listener compatible with tkinter's trace_add('write', fn)."""
        with self._lock:
            if callback not in self._callbacks:
                self._callbacks.append(callback)
        return callback

    def trace_remove(self, _mode, callback):
        with self._lock:
            if callback in self._callbacks:
                self._callbacks.remove(callback)

    def bind(self, callback, call_now=False):
        """Register a callback receiving the new value."""
        def _wrapper(*_args):
            callback(self.get())
        self.trace_add('write', _wrapper)
        if call_now:
            callback(self.get())
        return _wrapper

    def __repr__(self):
        return f"{self.__class__.__name__}({self.get()!r})"


class StringVar(Var):
    def __init__(self, value=""):
        super().__init__(value)

    def _coerce(self, value):
        return "" if value is None else str(value)


class BooleanVar(Var):
    def __init__(self, value=False):
        super().__init__(value)

    def _coerce(self, value):
        if isinstance(value, str):
            return value.strip().lower() in ("1", "true", "yes", "on")
        return bool(value)


class IntVar(Var):
    def __init__(self, value=0):
        super().__init__(value)

    def _coerce(self, value):
        if value in ("", None):
            return 0
        try:
            return int(float(value))
        except (TypeError, ValueError):
            return 0


class DoubleVar(Var):
    def __init__(self, value=0.0):
        super().__init__(value)

    def _coerce(self, value):
        if value in ("", None):
            return 0.0
        try:
            return float(value)
        except (TypeError, ValueError):
            return 0.0
