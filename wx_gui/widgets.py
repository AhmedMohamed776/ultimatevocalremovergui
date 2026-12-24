"""Accessible native wxPython widgets and drag-and-drop targets for UVR."""

from collections import Counter
import os
import queue
import re

import wx

from gui_data.constants import (
    INVALID_INPUT_E,
    LB_CLEAR,
    LB_DOWN,
    LB_UP,
    MULTIPLE_FILE,
    OPT_SEPARATOR,
    SELECT_INPUTS,
    USER_INPUT,
)
from wx_gui.accessibility import copy_to_clipboard, escape_amp, set_accessible_name


class FileDropHandler(wx.FileDropTarget):
    """Native OS file drop target delegating dropped paths to a callback."""

    def __init__(self, callback):
        super().__init__()
        self._callback = callback

    def OnDropFiles(self, _x, _y, filenames):
        if filenames and self._callback:
            wx.CallAfter(self._callback, list(filenames))
        return True


class ComboBoxMenu(wx.ComboBox):
    """Accessible read-only dropdown bound to a StringVar with safe item updates."""

    def __init__(self, parent, textvariable=None, values=(), command=None, name=None, **kwargs):
        choices = [str(v) for v in (values or ())]
        initial = textvariable.get() if textvariable is not None else (choices[0] if choices else "")
        style = kwargs.pop('style', wx.CB_READONLY)
        super().__init__(parent, value=str(initial), choices=choices, style=style, **kwargs)
        self.textvariable = textvariable
        self._command = command
        self._syncing = False
        self._last_valid = str(initial)

        if name:
            set_accessible_name(self, name)

        if self.textvariable is not None:
            self._set_widget_value(self.textvariable.get())
            self._trace_cb = self.textvariable.trace_add('write', self._on_var_changed)
            self.Bind(wx.EVT_WINDOW_DESTROY, self._on_destroy)

        self.Bind(wx.EVT_COMBOBOX, self._on_selected)

    def _on_destroy(self, event):
        if event.GetEventObject() is self and self.textvariable is not None and hasattr(self, '_trace_cb'):
            self.textvariable.trace_remove('write', self._trace_cb)
        event.Skip()

    def _set_widget_value(self, value: str):
        value = "" if value is None else str(value)
        if self._syncing:
            return
        self._syncing = True
        try:
            idx = self.FindString(value)
            if idx != wx.NOT_FOUND:
                self.SetSelection(idx)
                self._last_valid = value
            elif value:
                # wxMSW ignores SetValue on CB_READONLY unless the string is in the items list.
                items = [self.GetString(i) for i in range(self.GetCount())] if hasattr(self, 'GetCount') and hasattr(self, 'GetString') else None
                if items is not None:
                    self.Set([value] + items)
                    self.SetSelection(0)
                else:
                    self.SetValue(value)
                self._last_valid = value
            else:
                self.SetSelection(wx.NOT_FOUND)
        finally:
            self._syncing = False

    def _on_var_changed(self, value):
        self._set_widget_value(value)

    def _on_selected(self, event):
        if self._syncing:
            return
        selected = self.GetStringSelection()
        if not selected:
            selected = self.GetValue()
        if selected == OPT_SEPARATOR:
            self._set_widget_value(self._last_valid)
            return
        self._last_valid = selected
        if self.textvariable is not None:
            self._syncing = True
            try:
                self.textvariable.set(selected)
            finally:
                self._syncing = False
        if self._command is not None:
            self._command(selected)
        event.Skip()

    def set_items(self, values):
        choices = [str(v) for v in (values or ())]
        current = self.textvariable.get() if self.textvariable is not None else self.GetValue()
        if current and current not in choices:
            display_choices = [current] + choices
        else:
            display_choices = choices
        self._syncing = True
        try:
            self.Set(display_choices)
            idx = self.FindString(current)
            if idx != wx.NOT_FOUND:
                self.SetSelection(idx)
                self._last_valid = current
            else:
                self.SetSelection(wx.NOT_FOUND)
        finally:
            self._syncing = False

    def set_command(self, command):
        self._command = command

    def set_enabled(self, enabled: bool):
        self.Enable(bool(enabled))


class ComboBoxEditableMenu(wx.ComboBox):
    """Accessible editable dropdown with regex validation replacing tk ComboBoxEditableMenu.

    Uses wx.CB_DROPDOWN persistently because Windows does not allow toggling wx.CB_READONLY
    after control creation. Supports selecting preset values, selecting 'User Input' to clear
    and type a custom value, and validating via regex on Enter / KillFocus.
    """

    def __init__(
        self,
        parent,
        textvariable=None,
        values=(),
        pattern=None,
        default=None,
        is_stay_disabled=False,
        command=None,
        name=None,
        on_invalid=None,
        **kwargs,
    ):
        base_values = [str(v) for v in (values or ())]
        choices = base_values + [OPT_SEPARATOR, USER_INPUT] if base_values else [USER_INPUT]
        initial = textvariable.get() if textvariable is not None else ""
        style = wx.CB_DROPDOWN | wx.TE_PROCESS_ENTER
        super().__init__(parent, value=str(initial), choices=choices, style=style, **kwargs)

        self.textvariable = textvariable
        self.pattern = pattern
        self._command = command
        self._on_invalid = on_invalid
        self._syncing = False
        self.is_stay_disabled = is_stay_disabled

        if isinstance(default, (str, int, float)):
            self.default = str(default)
        elif default:
            self.default = str(default[0])
        else:
            self.default = ""

        if name:
            set_accessible_name(self, name)

        if self.textvariable is not None:
            self._trace_cb = self.textvariable.trace_add('write', self._on_var_changed)
            self.Bind(wx.EVT_WINDOW_DESTROY, self._on_destroy)

        self.Bind(wx.EVT_COMBOBOX, self._on_selected)
        self.Bind(wx.EVT_KILL_FOCUS, self._on_kill_focus)
        self.Bind(wx.EVT_TEXT_ENTER, self._on_enter)

        self.validate_now(is_start_up=True)
        if self.is_stay_disabled:
            self.Enable(False)

    def _on_destroy(self, event):
        if event.GetEventObject() is self and self.textvariable is not None and hasattr(self, '_trace_cb'):
            self.textvariable.trace_remove('write', self._trace_cb)
        event.Skip()

    def _on_var_changed(self, value):
        if self._syncing:
            return
        self._syncing = True
        try:
            self.SetValue("" if value is None else str(value))
        finally:
            self._syncing = False

    def _on_selected(self, event):
        selected = self.GetStringSelection()
        if selected == USER_INPUT:
            self._syncing = True
            try:
                self.SetValue("")
                if self.textvariable is not None:
                    self.textvariable.set("")
            finally:
                self._syncing = False
            self.SetFocus()
            self.SetInsertionPoint(0)
            return
        if selected == OPT_SEPARATOR:
            self._restore_default(show_error=False)
            return
        if self.textvariable is not None:
            self._syncing = True
            try:
                self.textvariable.set(selected)
            finally:
                self._syncing = False
        self.validate_now()
        if self._command:
            self._command(selected)
        event.Skip()

    def _on_enter(self, _event):
        self.validate_now()
        if self._command and self.textvariable is not None:
            self._command(self.textvariable.get())

    def _on_kill_focus(self, event):
        self.validate_now()
        event.Skip()

    def _restore_default(self, show_error=True):
        self._syncing = True
        try:
            self.SetValue(self.default)
            if self.textvariable is not None:
                self.textvariable.set(self.default)
        finally:
            self._syncing = False
        if show_error and self._on_invalid:
            self._on_invalid(INVALID_INPUT_E.strip())

    def validate_now(self, is_start_up=False):
        val = self.GetValue().strip()
        if self.pattern is None:
            if self.textvariable is not None and not self._syncing:
                self._syncing = True
                try:
                    self.textvariable.set(val)
                finally:
                    self._syncing = False
            return True

        if re.fullmatch(self.pattern, val) is None:
            if not is_start_up and val not in (OPT_SEPARATOR, USER_INPUT):
                self._restore_default(show_error=True)
            else:
                self._restore_default(show_error=False)
            return False

        if self.textvariable is not None:
            self._syncing = True
            try:
                self.textvariable.set(val)
            finally:
                self._syncing = False
        return True

    def set_enabled(self, enabled: bool):
        self.Enable(bool(enabled))


class ThreadSafeConsole(wx.TextCtrl):
    """Accessible, thread-safe read-only multiline console using wx.CallAfter."""

    def __init__(self, parent, name="Output Console", **kwargs):
        style = (
            wx.TE_MULTILINE
            | wx.TE_READONLY
            | wx.TE_RICH2
            | wx.HSCROLL
        )
        super().__init__(parent, style=style, **kwargs)
        set_accessible_name(self, name)
        self._queue = queue.Queue()
        self._drain_scheduled = False
        self.Bind(wx.EVT_CONTEXT_MENU, self._on_context_menu)

    def write(self, line):
        self._queue.put(str(line))
        self._schedule_drain()

    def clear(self):
        self._queue.put(None)
        self._schedule_drain()

    def _schedule_drain(self):
        if not self._drain_scheduled:
            self._drain_scheduled = True
            try:
                wx.CallAfter(self._drain)
            except Exception:
                self._drain_scheduled = False

    def _drain(self):
        self._drain_scheduled = False
        if not self:
            return
        try:
            chunks = []
            do_clear = False
            while True:
                item = self._queue.get_nowait()
                if item is None:
                    chunks.clear()
                    do_clear = True
                else:
                    chunks.append(item)
        except queue.Empty:
            pass

        if do_clear:
            self.Clear()
        if chunks:
            self.AppendText("".join(chunks))
            self.ShowPosition(self.GetLastPosition())

    def copy_text(self):
        text = self.GetStringSelection()
        if not text:
            text = self.GetValue()
        copy_to_clipboard(text)

    def select_all_text(self):
        self.SetFocus()
        self.SelectAll()

    def _on_context_menu(self, _event):
        menu = wx.Menu()
        copy_item = menu.Append(wx.ID_COPY, "Copy")
        select_all_item = menu.Append(wx.ID_SELECTALL, "Select All")
        clear_item = menu.Append(wx.ID_CLEAR, "Clear")
        self.Bind(wx.EVT_MENU, lambda e: self.copy_text(), copy_item)
        self.Bind(wx.EVT_MENU, lambda e: self.select_all_text(), select_all_item)
        self.Bind(wx.EVT_MENU, lambda e: self.clear(), clear_item)
        self.PopupMenu(menu)
        menu.Destroy()


class ListboxBatchFrame(wx.Panel):
    """Accessible panel for Dual Audio Batch Processing primary/secondary track lists."""

    def __init__(
        self,
        parent,
        app,
        name="Listbox",
        move_command=None,
        move_label="Move Selection",
        move_bmp=None,
        img_loader=None,
        on_drop_callback=None,
        open_file_func=None,
    ):
        super().__init__(parent)
        self.app = app
        self.open_file_func = open_file_func
        self.path_list = []
        self.basename_to_path = {}

        sizer = wx.BoxSizer(wx.VERTICAL)

        self.label = wx.StaticText(self, label=escape_amp(name))
        font = self.label.GetFont()
        font.MakeBold()
        self.label.SetFont(font)
        sizer.Add(self.label, 0, wx.ALL | wx.ALIGN_CENTER_HORIZONTAL, 5)

        self.input_button = wx.Button(self, label=escape_amp(SELECT_INPUTS))
        set_accessible_name(self.input_button, f"{SELECT_INPUTS} - {name}")
        self.input_button.Bind(wx.EVT_BUTTON, lambda e: self.select_input())
        sizer.Add(self.input_button, 0, wx.BOTTOM | wx.ALIGN_CENTER_HORIZONTAL, 6)

        self.listbox = wx.ListBox(self, style=wx.LB_SINGLE | wx.LB_HSCROLL, size=(340, 260))
        set_accessible_name(self.listbox, name)
        sizer.Add(self.listbox, 1, wx.EXPAND | wx.LEFT | wx.RIGHT, 4)

        btn_sizer = wx.BoxSizer(wx.HORIZONTAL)

        self.up_button = wx.Button(self, label="Up")
        set_accessible_name(self.up_button, f"{LB_UP} - {name}")
        self.up_button.SetToolTip(LB_UP)
        if img_loader and img_loader.up_bmp.IsOk():
            self.up_button.SetBitmap(img_loader.up_bmp)
        self.up_button.Bind(wx.EVT_BUTTON, lambda e: self.move_up())
        btn_sizer.Add(self.up_button, 0, wx.RIGHT, 3)

        self.down_button = wx.Button(self, label="Down")
        set_accessible_name(self.down_button, f"{LB_DOWN} - {name}")
        self.down_button.SetToolTip(LB_DOWN)
        if img_loader and img_loader.down_bmp.IsOk():
            self.down_button.SetBitmap(img_loader.down_bmp)
        self.down_button.Bind(wx.EVT_BUTTON, lambda e: self.move_down())
        btn_sizer.Add(self.down_button, 0, wx.RIGHT, 3)

        self.move_button = None
        if move_command is not None:
            self.move_button = wx.Button(self, label="Move")
            set_accessible_name(self.move_button, f"{move_label} - {name}")
            self.move_button.SetToolTip(move_label)
            if move_bmp is not None and move_bmp.IsOk():
                self.move_button.SetBitmap(move_bmp)
            self.move_button.Bind(wx.EVT_BUTTON, lambda e: move_command())
            btn_sizer.Add(self.move_button, 0, wx.RIGHT, 3)

        self.duplicate_button = wx.Button(self, label="Duplicate")
        set_accessible_name(self.duplicate_button, f"Duplicate Selected - {name}")
        if img_loader and img_loader.copy_bmp.IsOk():
            self.duplicate_button.SetBitmap(img_loader.copy_bmp)
        self.duplicate_button.Bind(wx.EVT_BUTTON, lambda e: self.duplicate_selected())
        btn_sizer.Add(self.duplicate_button, 0, wx.RIGHT, 3)

        self.delete_button = wx.Button(self, label="Delete")
        set_accessible_name(self.delete_button, f"Delete Selected - {name}")
        if img_loader and img_loader.clear_bmp.IsOk():
            self.delete_button.SetBitmap(img_loader.clear_bmp)
        self.delete_button.Bind(wx.EVT_BUTTON, lambda e: self.delete_selected())
        btn_sizer.Add(self.delete_button, 0)

        sizer.Add(btn_sizer, 0, wx.ALL | wx.ALIGN_CENTER_HORIZONTAL, 5)

        extra_sizer = wx.BoxSizer(wx.HORIZONTAL)
        self.clear_all_button = wx.Button(self, label="Clear All")
        set_accessible_name(self.clear_all_button, f"{LB_CLEAR} - {name}")
        self.clear_all_button.Bind(wx.EVT_BUTTON, lambda e: self.clear_all())
        extra_sizer.Add(self.clear_all_button, 0, wx.RIGHT, 4)

        self.open_loc_button = wx.Button(self, label="Open Location")
        set_accessible_name(self.open_loc_button, f"Open Location - {name}")
        self.open_loc_button.Bind(wx.EVT_BUTTON, lambda e: self.open_selected(is_play_file=False))
        extra_sizer.Add(self.open_loc_button, 0, wx.RIGHT, 4)

        self.open_file_button = wx.Button(self, label="Open File")
        set_accessible_name(self.open_file_button, f"Open File - {name}")
        self.open_file_button.Bind(wx.EVT_BUTTON, lambda e: self.open_selected(is_play_file=True))
        extra_sizer.Add(self.open_file_button, 0)
        sizer.Add(extra_sizer, 0, wx.BOTTOM | wx.ALIGN_CENTER_HORIZONTAL, 5)

        self.SetSizer(sizer)

        self.listbox.Bind(wx.EVT_CONTEXT_MENU, self._on_context_menu)
        self.listbox.Bind(wx.EVT_KEY_DOWN, self._on_key_down)

        if on_drop_callback is not None:
            self.listbox.SetDropTarget(FileDropHandler(on_drop_callback))

    def _on_key_down(self, event):
        if event.GetKeyCode() == wx.WXK_DELETE:
            self.delete_selected()
        else:
            event.Skip()

    def _on_context_menu(self, _event):
        menu = wx.Menu()
        sel = self.listbox.GetSelection()
        if sel != wx.NOT_FOUND:
            loc_item = menu.Append(wx.ID_ANY, "Open Location")
            file_item = menu.Append(wx.ID_ANY, "Open File")
            self.Bind(wx.EVT_MENU, lambda e: self.open_selected(False), loc_item)
            self.Bind(wx.EVT_MENU, lambda e: self.open_selected(True), file_item)
        clear_item = menu.Append(wx.ID_ANY, "Clear All")
        self.Bind(wx.EVT_MENU, lambda e: self.clear_all(), clear_item)
        self.PopupMenu(menu)
        menu.Destroy()

    def open_selected(self, is_play_file=False):
        path = self.get_selected_path()
        if path and os.path.isfile(path) and self.open_file_func:
            self.open_file_func(path if is_play_file else os.path.dirname(path))

    def clear_all(self):
        self.listbox.Clear()
        self.path_list.clear()
        self.basename_to_path.clear()

    def delete_selected(self):
        sel = self.listbox.GetSelection()
        if sel != wx.NOT_FOUND:
            text = self.listbox.GetString(sel)
            basename = text.split(": ", 1)[1] if ": " in text else text
            path_to_delete = self.basename_to_path.get(basename)
            if path_to_delete is not None:
                self.basename_to_path.pop(basename, None)
                if path_to_delete in self.path_list:
                    self.path_list.remove(path_to_delete)
            self.update_displayed_index()
            if self.listbox.GetCount() > 0:
                self.listbox.SetSelection(min(sel, self.listbox.GetCount() - 1))

    def select_input(self, inputs=None):
        files = inputs if inputs is not None else self.app.show_file_dialog(dialoge_type=MULTIPLE_FILE)
        if not files:
            return
        for file_path in files:
            if file_path not in self.path_list:
                self.path_list.append(file_path)
        self.update_displayed_index(is_acc_dupe=False)

    def duplicate_selected(self):
        sel = self.listbox.GetSelection()
        if sel != wx.NOT_FOUND:
            text = self.listbox.GetString(sel)
            basename = text.split(": ", 1)[1] if ": " in text else text
            path_to_duplicate = self.basename_to_path.get(basename)
            if path_to_duplicate is not None:
                self.path_list.append(path_to_duplicate)
                self.update_displayed_index()
                self.listbox.SetSelection(self.listbox.GetCount() - 1)

    def update_displayed_index(self, inputs=None, is_acc_dupe=True):
        self.basename_to_path = {}
        if inputs is not None:
            self.path_list = list(inputs)

        basename_count = Counter(self.path_list)
        display_items = []
        for i, path in enumerate(self.path_list):
            basename = os.path.basename(path)
            if basename_count[path] > 1 and is_acc_dupe:
                j = 1
                new_basename = f"{basename} ({j})"
                while new_basename in self.basename_to_path:
                    j += 1
                    new_basename = f"{basename} ({j})"
                basename = new_basename
            self.basename_to_path[basename] = path
            display_items.append(f"{i + 1}: {basename}")
        self.listbox.Set(display_items)

    def move_up(self):
        sel = self.listbox.GetSelection()
        if sel != wx.NOT_FOUND and sel > 0:
            self.path_list[sel - 1], self.path_list[sel] = self.path_list[sel], self.path_list[sel - 1]
            self.update_displayed_index()
            self.listbox.SetSelection(sel - 1)

    def move_down(self):
        sel = self.listbox.GetSelection()
        if sel != wx.NOT_FOUND and sel < self.listbox.GetCount() - 1:
            self.path_list[sel + 1], self.path_list[sel] = self.path_list[sel], self.path_list[sel + 1]
            self.update_displayed_index()
            self.listbox.SetSelection(sel + 1)

    def get_selected_path(self):
        sel = self.listbox.GetSelection()
        if sel != wx.NOT_FOUND:
            text = self.listbox.GetString(sel)
            basename = text.split(": ", 1)[1] if ": " in text else text
            return self.basename_to_path.get(basename)
        return None
