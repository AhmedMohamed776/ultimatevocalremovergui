"""All secondary windows, dialogs, tabs, and popups for UVR wxPython.

Preserves all original UVR texts/constants verbatim and provides full keyboard/NVDA accessibility.
"""

import json
import math
import os
import re
import urllib.request
import webbrowser

from kthread import KThread
import wx

try:
    from wx.lib.scrolledpanel import ScrolledPanel
except Exception:
    ScrolledPanel = None

from gui_data.constants import *
from gui_data.error_handling import error_text
from wx_gui.accessibility import (
    announce,
    copy_to_clipboard,
    escape_amp,
    make_hyperlink,
    set_accessible_name,
    set_window_icon,
)
from wx_gui.config import (
    BASE_PATH,
    DEMUCS_MODELS_DIR,
    DEMUCS_NEWER_REPO_DIR,
    DENOISER_MODEL_PATH,
    DEVERBER_MODEL_PATH,
    DOWNLOAD_MODEL_CACHE,
    ENSEMBLE_CACHE_DIR,
    ICON_IMG_PATH,
    MAIN_ICON_IMG_PATH,
    MDX_C_CONFIG_PATH,
    MDX_HASH_DIR,
    MDX_MODELS_DIR,
    SETTINGS_CACHE_DIR,
    VERSION,
    VR_HASH_DIR,
    VR_MODELS_DIR,
    VR_PARAM_DIR,
    OPEN_FILE_func,
    current_patch,
    is_windows,
)
from wx_gui.state import BooleanVar, StringVar
from wx_gui.widgets import (
    ComboBoxEditableMenu,
    ComboBoxMenu,
    FileDropHandler,
    ListboxBatchFrame,
)


def _bind_escape_close(window, close_fn):
    def _on_char_hook(event):
        if event.GetKeyCode() == wx.WXK_ESCAPE:
            close_fn()
        elif event.GetKeyCode() == wx.WXK_F1:
            app = getattr(window, 'app', None)
            if app is not None and hasattr(app, 'show_focused_help_hint'):
                app.show_focused_help_hint(window)
        else:
            event.Skip()

    window.Bind(wx.EVT_CHAR_HOOK, _on_char_hook)


def _make_scrolled(parent):
    if ScrolledPanel is not None:
        panel = ScrolledPanel(parent)
        return panel
    panel = wx.ScrolledWindow(parent)
    panel.SetScrollRate(0, 15)
    return panel


def _finish_scrolled(panel):
    if ScrolledPanel is not None and isinstance(panel, ScrolledPanel):
        panel.SetupScrolling(scroll_x=False, scroll_y=True)
    else:
        panel.FitInside()


def _make_title(parent, text):
    lbl = wx.StaticText(parent, label=escape_amp(text))
    font = lbl.GetFont()
    font.SetPointSize(font.GetPointSize() + 2)
    font.MakeBold()
    lbl.SetFont(font)
    return lbl


def _add_labeled_combo(app, parent, sizer, label_text, ctrl, help_text=None):
    lbl = wx.StaticText(parent, label=escape_amp(label_text))
    set_accessible_name(ctrl, label_text)
    sizer.Add(lbl, 0, wx.TOP | wx.LEFT | wx.RIGHT, 8)
    sizer.Add(ctrl, 0, wx.EXPAND | wx.TOP | wx.LEFT | wx.RIGHT, 4)
    if help_text:
        app.help_hints.register(ctrl, help_text, also_label=lbl)
    return lbl, ctrl


def _bind_checkbox_var(app, parent, text, var, command=None, help_text=None):
    cb = wx.CheckBox(parent, label=escape_amp(text))
    set_accessible_name(cb, text)
    cb.SetValue(bool(var.get()))
    syncing = {'busy': False}

    def _on_var(val):
        if syncing['busy'] or not cb:
            return
        syncing['busy'] = True
        try:
            cb.SetValue(bool(val))
        finally:
            syncing['busy'] = False

    def _on_check(_evt):
        syncing['busy'] = True
        try:
            var.set(cb.GetValue())
        finally:
            syncing['busy'] = False
        if command is not None:
            command()

    trace_cb = var.trace_add('write', _on_var)
    cb.Bind(wx.EVT_CHECKBOX, _on_check)
    cb.Bind(wx.EVT_WINDOW_DESTROY, lambda e: var.trace_remove('write', trace_cb) if e.GetEventObject() is cb else None)
    if help_text:
        app.help_hints.register(cb, help_text)
    return cb


def _bind_label_var(parent, var, name=None):
    lbl = wx.StaticText(parent, label=escape_amp(str(var.get())))
    if name:
        set_accessible_name(lbl, name)

    def _on_var(val):
        if lbl:
            lbl.SetLabel(escape_amp(str(val)))

    trace_cb = var.trace_add('write', _on_var)
    lbl.Bind(wx.EVT_WINDOW_DESTROY, lambda e: var.trace_remove('write', trace_cb) if e.GetEventObject() is lbl else None)
    return lbl


def _bind_textctrl_var(parent, var, name=None, style=0):
    tc = wx.TextCtrl(parent, value=str(var.get()), style=style)
    if name:
        set_accessible_name(tc, name)
    syncing = {'busy': False}

    def _on_var(val):
        if syncing['busy'] or not tc:
            return
        syncing['busy'] = True
        try:
            tc.SetValue("" if val is None else str(val))
        finally:
            syncing['busy'] = False

    def _on_text(evt):
        syncing['busy'] = True
        try:
            var.set(tc.GetValue())
        finally:
            syncing['busy'] = False
        evt.Skip()

    trace_cb = var.trace_add('write', _on_var)
    tc.Bind(wx.EVT_TEXT, _on_text)
    tc.Bind(wx.EVT_WINDOW_DESTROY, lambda e: var.trace_remove('write', trace_cb) if e.GetEventObject() is tc else None)
    return tc


def _setup_dialog(app, window, title, size=None, min_size=(380, 220)):
    window.app = app
    window.SetTitle(title)
    set_window_icon(window, ICON_IMG_PATH, MAIN_ICON_IMG_PATH, is_windows)
    if min_size:
        window.SetMinSize(min_size)
    if size:
        window.SetSize(size)
    window.CentreOnParent()


def _create_secondary_model_tab(app, notebook, ai_network_vars):
    panel = _make_scrolled(notebook)
    outer = wx.BoxSizer(wx.VERTICAL)
    outer.Add(_make_title(panel, SECONDARY_MODEL_TEXT), 0, wx.ALL | wx.ALIGN_CENTER_HORIZONTAL, 10)

    voc_inst_list = [NO_MODEL] + app.model_list(VOCAL_STEM, INST_STEM, is_dry_check=True)
    other_list = [NO_MODEL] + app.model_list(OTHER_STEM, NO_OTHER_STEM, is_dry_check=True)
    bass_list = [NO_MODEL] + app.model_list(BASS_STEM, NO_BASS_STEM, is_dry_check=True)
    drum_list = [NO_MODEL] + app.model_list(DRUM_STEM, NO_DRUM_STEM, is_dry_check=True)

    is_active_var = ai_network_vars["is_secondary_model_activate"]
    managed_widgets = []

    def _build_pair(stem_pair, model_list, option_var, scale_var):
        box = wx.StaticBoxSizer(wx.VERTICAL, panel, label=escape_amp(stem_pair))
        sp = box.GetStaticBox()

        combo = ComboBoxMenu(sp, textvariable=option_var, values=model_list, name=f"{stem_pair} Secondary Model")
        app.help_hints.register(combo, SECONDARY_MODEL_HELP)
        box.Add(combo, 0, wx.EXPAND | wx.ALL, 5)

        try:
            init_pct = max(1, min(99, int(round(float(scale_var.get()) * 100))))
        except Exception:
            init_pct = 50

        pct_lbl = wx.StaticText(sp, label=f"{init_pct}%")
        set_accessible_name(pct_lbl, f"{stem_pair} Scale")
        app.help_hints.register(pct_lbl, SECONDARY_MODEL_SCALE_HELP)

        slider = wx.Slider(sp, value=init_pct, minValue=1, maxValue=99, style=wx.SL_HORIZONTAL)
        set_accessible_name(slider, f"{stem_pair} Secondary Model Scale Percentage")
        app.help_hints.register(slider, SECONDARY_MODEL_SCALE_HELP)

        def _on_slide(_evt):
            pct = slider.GetValue()
            scale_var.set(f"{pct / 100.0:.2f}")
            pct_lbl.SetLabel(f"{pct}%")

        def _on_scale_var(val):
            try:
                pct = max(1, min(99, int(round(float(val) * 100))))
                if slider and slider.GetValue() != pct:
                    slider.SetValue(pct)
                if pct_lbl:
                    pct_lbl.SetLabel(f"{pct}%")
            except Exception:
                pass

        slider.Bind(wx.EVT_SLIDER, _on_slide)
        trace_cb = scale_var.trace_add('write', _on_scale_var)
        slider.Bind(wx.EVT_WINDOW_DESTROY, lambda e: scale_var.trace_remove('write', trace_cb) if e.GetEventObject() is slider else None)

        row = wx.BoxSizer(wx.HORIZONTAL)
        row.Add(slider, 1, wx.EXPAND | wx.RIGHT, 8)
        row.Add(pct_lbl, 0, wx.ALIGN_CENTER_VERTICAL)
        box.Add(row, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM, 5)

        managed_widgets.extend([combo, slider])
        outer.Add(box, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM, 8)

    _build_pair(VOCAL_PAIR, voc_inst_list, ai_network_vars["voc_inst_secondary_model"], ai_network_vars["voc_inst_secondary_model_scale"])
    _build_pair(OTHER_PAIR, other_list, ai_network_vars["other_secondary_model"], ai_network_vars["other_secondary_model_scale"])
    _build_pair(BASS_PAIR, bass_list, ai_network_vars["bass_secondary_model"], ai_network_vars["bass_secondary_model_scale"])
    _build_pair(DRUM_PAIR, drum_list, ai_network_vars["drums_secondary_model"], ai_network_vars["drums_secondary_model_scale"])

    def _apply_state():
        enabled = bool(is_active_var.get())
        for w in managed_widgets:
            w.Enable(enabled)

    cb_activate = _bind_checkbox_var(
        app,
        panel,
        ACTIVATE_SECONDARY_MODEL_TEXT,
        is_active_var,
        command=_apply_state,
        help_text=SECONDARY_MODEL_ACTIVATE_HELP,
    )
    outer.Add(cb_activate, 0, wx.ALL | wx.ALIGN_CENTER_HORIZONTAL, 10)

    _apply_state()
    app.change_state_lambda = _apply_state

    panel.SetSizer(outer)
    _finish_scrolled(panel)
    return panel


def _create_preproc_model_tab(app, notebook):
    panel = _make_scrolled(notebook)
    outer = wx.BoxSizer(wx.VERTICAL)
    outer.Add(_make_title(panel, PREPROCESS_MODEL_CHOOSE_TEXT), 0, wx.ALL | wx.ALIGN_CENTER_HORIZONTAL, 10)

    pre_proc_list = [NO_MODEL] + app.model_list(VOCAL_STEM, INST_STEM, is_dry_check=True, is_no_demucs=True)
    combo = ComboBoxMenu(panel, textvariable=app.demucs_pre_proc_model_var, values=pre_proc_list, name=SELECT_MODEL_TEXT)
    _add_labeled_combo(app, panel, outer, SELECT_MODEL_TEXT, combo)

    cb_inst_mix = _bind_checkbox_var(
        app,
        panel,
        'Save Instrumental Mixture',
        app.is_demucs_pre_proc_model_inst_mix_var,
        help_text=PRE_PROC_MODEL_INST_MIX_HELP,
    )

    def _toggle():
        enabled = bool(app.is_demucs_pre_proc_model_activate_var.get())
        cb_inst_mix.Enable(enabled)
        combo.Enable(enabled)
        if not enabled:
            app.is_demucs_pre_proc_model_inst_mix_var.set(False)

    cb_activate = _bind_checkbox_var(
        app,
        panel,
        ACTIVATE_PRE_PROCESS_MODEL_TEXT,
        app.is_demucs_pre_proc_model_activate_var,
        command=_toggle,
        help_text=PRE_PROC_MODEL_ACTIVATE_HELP,
    )

    outer.Add(cb_inst_mix, 0, wx.ALL, 8)
    outer.Add(cb_activate, 0, wx.LEFT | wx.RIGHT | wx.BOTTOM, 8)

    _toggle()
    app.pre_proc_model_toggle = _toggle

    panel.SetSizer(outer)
    _finish_scrolled(panel)
    return panel


class HelpHintDialog(wx.Dialog):
    """Accessible dialog showing the original help hint text for the focused control."""

    def __init__(self, parent, app, text: str):
        super().__init__(parent, style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
        _setup_dialog(app, self, "Help Hint", size=(520, 320), min_size=(360, 200))
        sizer = wx.BoxSizer(wx.VERTICAL)
        tc = wx.TextCtrl(self, value=text, style=wx.TE_MULTILINE | wx.TE_READONLY | wx.TE_RICH2)
        set_accessible_name(tc, "Help Hint Text")
        sizer.Add(tc, 1, wx.EXPAND | wx.ALL, 10)

        btn_row = wx.BoxSizer(wx.HORIZONTAL)
        copy_btn = wx.Button(self, label="Copy Help Hint Text")
        copy_btn.Bind(wx.EVT_BUTTON, lambda e: copy_to_clipboard(text))
        close_btn = wx.Button(self, wx.ID_CLOSE, label=CLOSE_WINDOW)
        close_btn.Bind(wx.EVT_BUTTON, lambda e: self.EndModal(wx.ID_CLOSE))
        btn_row.Add(copy_btn, 0, wx.RIGHT, 8)
        btn_row.Add(close_btn, 0)
        sizer.Add(btn_row, 0, wx.BOTTOM | wx.ALIGN_CENTER_HORIZONTAL, 10)

        self.SetSizer(sizer)
        tc.SetFocus()
        _bind_escape_close(self, lambda: self.EndModal(wx.ID_CLOSE))


class ViewInputsDialog(wx.Dialog):
    """Selected Inputs management and audio verification dialog."""

    def __init__(self, parent, app):
        super().__init__(parent, style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
        self.app = app
        _setup_dialog(app, self, SELECTED_INPUTS, size=(760, 520), min_size=(540, 380))
        self.app.is_open_menu_view_inputs.set(True)
        self.app.menu_view_inputs_close_window = self._close
        self.play_on_activate = False

        panel = wx.Panel(self)
        sizer = wx.BoxSizer(wx.VERTICAL)

        sizer.Add(_make_title(panel, SELECTED_INPUTS), 0, wx.TOP | wx.ALIGN_CENTER_HORIZONTAL, 10)
        self.total_lbl = wx.StaticText(panel, label="")
        sizer.Add(self.total_lbl, 0, wx.ALL | wx.ALIGN_CENTER_HORIZONTAL, 4)

        top_btns = wx.BoxSizer(wx.HORIZONTAL)
        btn_add = wx.Button(panel, label=escape_amp(SELECT_INPUTS))
        btn_add.Bind(wx.EVT_BUTTON, lambda e: self._select_inputs())
        top_btns.Add(btn_add, 0, wx.RIGHT, 6)

        btn_rem = wx.Button(panel, label="Remove Selected Items Only")
        btn_rem.Bind(wx.EVT_BUTTON, lambda e: self._modify_selected(is_remove=True))
        top_btns.Add(btn_rem, 0, wx.RIGHT, 6)

        btn_keep = wx.Button(panel, label="Keep Selected Items Only")
        btn_keep.Bind(wx.EVT_BUTTON, lambda e: self._modify_selected(is_remove=False))
        top_btns.Add(btn_keep, 0, wx.RIGHT, 6)

        btn_clear = wx.Button(panel, label="Clear All Input(s)")
        btn_clear.Bind(wx.EVT_BUTTON, lambda e: self._clear_all())
        top_btns.Add(btn_clear, 0)
        sizer.Add(top_btns, 0, wx.ALL | wx.ALIGN_CENTER_HORIZONTAL, 6)

        self.listbox = wx.ListBox(panel, style=wx.LB_EXTENDED | wx.LB_HSCROLL)
        set_accessible_name(self.listbox, SELECTED_INPUTS)
        sizer.Add(self.listbox, 1, wx.EXPAND | wx.LEFT | wx.RIGHT, 10)

        self.info_lbl = wx.StaticText(panel, label="")
        set_accessible_name(self.info_lbl, "Verification Status")
        sizer.Add(self.info_lbl, 0, wx.ALL | wx.ALIGN_CENTER_HORIZONTAL, 6)

        self.widen_cb = wx.CheckBox(panel, label=escape_amp(WIDEN_BOX))
        self.widen_cb.Bind(wx.EVT_CHECKBOX, self._toggle_widen)
        sizer.Add(self.widen_cb, 0, wx.BOTTOM | wx.ALIGN_CENTER_HORIZONTAL, 6)

        action_row = wx.BoxSizer(wx.HORIZONTAL)
        self.verify_btn = wx.Button(panel, label=escape_amp(VERIFY_INPUTS_TEXT))
        self.verify_btn.Bind(wx.EVT_BUTTON, lambda e: self._start_verify_thread(is_create_samples=False))
        action_row.Add(self.verify_btn, 0, wx.RIGHT, 6)

        btn_samples = wx.Button(panel, label="Verify and Create Samples of Selected Inputs")
        btn_samples.Bind(wx.EVT_BUTTON, lambda e: self._start_verify_thread(is_create_samples=True))
        action_row.Add(btn_samples, 0, wx.RIGHT, 6)

        self.open_mode_btn = wx.Button(panel, label="Enable: Open Audio File")
        self.open_mode_btn.Bind(wx.EVT_BUTTON, self._toggle_open_mode)
        action_row.Add(self.open_mode_btn, 0, wx.RIGHT, 6)

        btn_open_sel = wx.Button(panel, label="Open Selected")
        btn_open_sel.Bind(wx.EVT_BUTTON, lambda e: self._open_active())
        action_row.Add(btn_open_sel, 0)
        sizer.Add(action_row, 0, wx.BOTTOM | wx.ALIGN_CENTER_HORIZONTAL, 6)

        close_btn = wx.Button(panel, label=escape_amp(CLOSE_WINDOW))
        close_btn.Bind(wx.EVT_BUTTON, lambda e: self._close())
        sizer.Add(close_btn, 0, wx.BOTTOM | wx.ALIGN_CENTER_HORIZONTAL, 10)

        panel.SetSizer(sizer)
        outer = wx.BoxSizer(wx.VERTICAL)
        outer.Add(panel, 1, wx.EXPAND)
        self.SetSizer(outer)

        self.listbox.Bind(wx.EVT_LISTBOX_DCLICK, lambda e: self._open_active())
        self.listbox.Bind(wx.EVT_KEY_DOWN, self._on_key_down)
        self.listbox.Bind(wx.EVT_CONTEXT_MENU, self._on_context_menu)
        self.SetDropTarget(FileDropHandler(self._on_drop))
        self.Bind(wx.EVT_CLOSE, lambda e: self._close())
        _bind_escape_close(self, self._close)

        self._reset_list()

    def _on_key_down(self, event):
        code = event.GetKeyCode()
        if code == wx.WXK_DELETE:
            self._modify_selected(is_remove=True)
        elif code == wx.WXK_BACK:
            self._modify_selected(is_remove=False)
        elif code == wx.WXK_RETURN:
            self._open_active()
        else:
            event.Skip()

    def _on_context_menu(self, _event):
        menu = wx.Menu()
        i1 = menu.Append(wx.ID_ANY, 'Remove Selected Items Only')
        i2 = menu.Append(wx.ID_ANY, 'Keep Selected Items Only')
        i3 = menu.Append(wx.ID_ANY, 'Clear All Input(s)')
        menu.AppendSeparator()
        i4 = menu.Append(wx.ID_ANY, 'Verify and Create Samples of Selected Inputs')
        i5 = menu.Append(
            wx.ID_ANY,
            'Enable: Open Audio File Directory' if self.play_on_activate else 'Enable: Open Audio File',
        )
        self.Bind(wx.EVT_MENU, lambda e: self._modify_selected(True), i1)
        self.Bind(wx.EVT_MENU, lambda e: self._modify_selected(False), i2)
        self.Bind(wx.EVT_MENU, lambda e: self._clear_all(), i3)
        self.Bind(wx.EVT_MENU, lambda e: self._start_verify_thread(True), i4)
        self.Bind(wx.EVT_MENU, lambda e: self._toggle_open_mode(None), i5)
        self.PopupMenu(menu)
        menu.Destroy()

    def _toggle_open_mode(self, _event):
        self.play_on_activate = not self.play_on_activate
        self.open_mode_btn.SetLabel(
            'Enable: Open Audio File Directory' if self.play_on_activate else 'Enable: Open Audio File'
        )

    def _toggle_widen(self, _event):
        if self.widen_cb.GetValue():
            self.SetSize((1080, 640))
        else:
            self.SetSize((760, 520))
        self.CentreOnParent()

    def _reset_list(self):
        self.listbox.Set(list(self.app.inputPaths))
        self.total_lbl.SetLabel(f"{AUDIO_INPUT_TOTAL_TEXT}: {len(self.app.inputPaths)}")

    def _set_info(self, text: str):
        self.info_lbl.SetLabel(text)
        announce(text, self.app.GetStatusBar())

    def _on_drop(self, paths):
        self.info_lbl.SetLabel("")
        self.app.inputPaths = tuple(paths)
        self.app.process_input_selections()
        self.app.update_inputPaths()
        self._reset_list()

    def _select_inputs(self):
        self.info_lbl.SetLabel("")
        self.app.input_select_filedialog()
        self._reset_list()

    def _clear_all(self):
        if self.app.thread_check(self.app.active_processing_thread):
            self._set_info('You cannot remove inputs during an active process.')
            return
        self.app.inputPaths = ()
        self.app.update_inputPaths()
        self._reset_list()
        self._set_info("")

    def _modify_selected(self, is_remove=True):
        if self.app.thread_check(self.app.active_processing_thread):
            self._set_info('You cannot remove inputs during an active process.')
            return
        sel_items = [self.listbox.GetString(i) for i in self.listbox.GetSelections()]
        starting_len = len(self.app.inputPaths)
        if is_remove:
            new_paths = [p for p in self.app.inputPaths if p not in sel_items]
        else:
            new_paths = [p for p in self.app.inputPaths if p in sel_items]
        self.app.inputPaths = tuple(new_paths)
        self.app.update_inputPaths()
        self._reset_list()
        self._set_info(f'{starting_len - len(self.app.inputPaths)} input(s) removed.')

    def _open_active(self):
        sels = self.listbox.GetSelections()
        if not sels or not self.app.inputPaths:
            return
        track = self.listbox.GetString(sels[0])
        if os.path.isfile(track):
            OPEN_FILE_func(track if self.play_on_activate else os.path.dirname(track))

    def _start_verify_thread(self, is_create_samples=False):
        if self.app.thread_check(self.app.active_processing_thread):
            self._set_info('You cannot verify inputs during an active process.')
            return

        if self.app.thread_check(self.app.verification_thread):
            self.app.verification_thread.kill()
            self.listbox.Enable(True)
            self.verify_btn.SetLabel(VERIFY_INPUTS_TEXT)
            self._set_info('Process Stopped')
            return

        iterated = (
            list(self.app.inputPaths)
            if not is_create_samples
            else [self.listbox.GetString(i) for i in self.listbox.GetSelections()]
        )
        if not iterated:
            self._set_info(f'{NO_FILES_TEXT} {SELECTED_VER if is_create_samples else DETECTED_VER}')
            return

        export_dir = None
        if is_create_samples:
            if os.path.isdir(self.app.export_path_var.get()):
                export_dir = self.app.export_path_var.get()
            else:
                export_dir = self.app.export_select_filedialog()
            if not export_dir:
                self._set_info('No export directory selected.')
                return

        self.verify_btn.SetLabel('Stop Progress')
        self.listbox.Enable(False)

        def _worker():
            input_paths = list(self.app.inputPaths)
            removed_errors = []
            removed_files = []
            total = len(iterated)
            for idx, audio_path in enumerate(iterated, start=1):
                msg = f'{SAMPLE_BEGIN if is_create_samples else VERIFY_BEGIN}{idx}/{total}'
                wx.CallAfter(self._set_info, msg)
                is_good, err_data = self.app.verify_audio(audio_path, is_process=False, sample_path=export_dir)
                if not is_good:
                    if audio_path in input_paths:
                        input_paths.remove(audio_path)
                    removed_files.append(audio_path)
                    removed_errors.append(err_data)

            def _finish():
                if not self:
                    return
                self.verify_btn.SetLabel(VERIFY_INPUTS_TEXT)
                self.listbox.Enable(True)
                if removed_files:
                    err_combined = "".join(removed_errors)
                    self.app.error_log_var.set(REMOVED_FILES("\n".join(removed_files), err_combined))
                    self.app.inputPaths = tuple(input_paths)
                    self.app.update_inputPaths()
                    self._reset_list()
                    self._set_info(f'{len(removed_files)} {BROKEN_OR_INCOM_TEXT}')
                else:
                    self._set_info('No errors found!')

            wx.CallAfter(_finish)

        self.app.verification_thread = KThread(target=_worker)
        self.app.verification_thread.start()

    def _close(self):
        if self.app.thread_check(self.app.verification_thread):
            try:
                self.app.verification_thread.kill()
            except Exception:
                pass
        self.app.is_open_menu_view_inputs.set(False)
        if self.IsModal():
            self.EndModal(wx.ID_CLOSE)
        else:
            self.Destroy()


class BatchDualDialog(wx.Dialog):
    """Dual Audio Batch Processing dialog."""

    def __init__(self, parent, app):
        super().__init__(parent, style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
        self.app = app
        _setup_dialog(app, self, DUAL_AUDIO_PROCESSING, size=(860, 540), min_size=(680, 420))

        panel = wx.Panel(self)
        sizer = wx.BoxSizer(wx.VERTICAL)

        lists_sizer = wx.BoxSizer(wx.HORIZONTAL)

        self.left_frame = ListboxBatchFrame(
            panel,
            app=app,
            name=app.file_one_sub_var.get().title(),
            move_command=lambda: self._move_entry(is_primary=True),
            move_label=LB_MOVE_OVER_P,
            move_bmp=app.img_loader.right_bmp,
            img_loader=app.img_loader,
            on_drop_callback=lambda paths: self._on_drop(paths, is_primary=True),
            open_file_func=OPEN_FILE_func,
        )
        self.right_frame = ListboxBatchFrame(
            panel,
            app=app,
            name=app.file_two_sub_var.get().title(),
            move_command=lambda: self._move_entry(is_primary=False),
            move_label=LB_MOVE_OVER_S,
            move_bmp=app.img_loader.left_bmp,
            img_loader=app.img_loader,
            on_drop_callback=lambda paths: self._on_drop(paths, is_primary=False),
            open_file_func=OPEN_FILE_func,
        )

        lists_sizer.Add(self.left_frame, 1, wx.EXPAND | wx.ALL, 6)
        lists_sizer.Add(self.right_frame, 1, wx.EXPAND | wx.ALL, 6)
        sizer.Add(lists_sizer, 1, wx.EXPAND)

        btn_row = wx.BoxSizer(wx.HORIZONTAL)
        confirm_btn = wx.Button(panel, label=escape_amp(CONFIRM_ENTRIES))
        confirm_btn.Bind(wx.EVT_BUTTON, lambda e: self._confirm())
        close_btn = wx.Button(panel, label=escape_amp(CLOSE_WINDOW))
        close_btn.Bind(wx.EVT_BUTTON, lambda e: self.EndModal(wx.ID_CANCEL))
        btn_row.Add(confirm_btn, 0, wx.RIGHT, 10)
        btn_row.Add(close_btn, 0)
        sizer.Add(btn_row, 0, wx.ALL | wx.ALIGN_CENTER_HORIZONTAL, 10)

        panel.SetSizer(sizer)
        outer = wx.BoxSizer(wx.VERTICAL)
        outer.Add(panel, 1, wx.EXPAND)
        self.SetSizer(outer)

        if self.app.check_dual_paths():
            self.left_frame.update_displayed_index([p[0] for p in self.app.DualBatch_inputPaths])
            self.right_frame.update_displayed_index([p[1] for p in self.app.DualBatch_inputPaths])

        _bind_escape_close(self, lambda: self.EndModal(wx.ID_CANCEL))

    def _on_drop(self, paths, is_primary=True):
        frame = self.left_frame if is_primary else self.right_frame
        for p in paths:
            if p not in frame.path_list:
                frame.path_list.append(p)
        frame.update_displayed_index()

    def _move_entry(self, is_primary=True):
        src = self.left_frame if is_primary else self.right_frame
        dst = self.right_frame if is_primary else self.left_frame
        sel = src.listbox.GetSelection()
        if sel == wx.NOT_FOUND:
            return
        text = src.listbox.GetString(sel)
        basename = text.split(': ', 1)[1] if ': ' in text else text
        if basename in dst.basename_to_path:
            return
        path = src.basename_to_path.get(basename)
        if not path:
            return
        if path in src.path_list:
            src.path_list.remove(path)
        src.basename_to_path.pop(basename, None)
        dst.path_list.append(path)
        src.update_displayed_index()
        dst.update_displayed_index()

    def _confirm(self):
        left_paths = list(self.left_frame.basename_to_path.values())
        right_paths = list(self.right_frame.basename_to_path.values())
        self.app.DualBatch_inputPaths = list(zip(left_paths, right_paths))
        self.app.check_dual_paths()
        self.EndModal(wx.ID_OK)


class SettingsDialog(wx.Frame):
    """Settings Guide, Additional Settings, and Download Center window."""

    def __init__(self, parent, app, select_tab_2=False, select_tab_3=False):
        super().__init__(parent, style=wx.DEFAULT_FRAME_STYLE)
        self.app = app
        _setup_dialog(app, self, SETTINGS_GUIDE_TEXT, size=(560, 620), min_size=(460, 480))
        app.is_menu_settings_open = True
        app.settings_window = self
        self._tabs_locked = False

        self.notebook = wx.Notebook(self)
        self.notebook.Bind(wx.EVT_NOTEBOOK_PAGE_CHANGING, self._on_tab_changing)

        self.option_var = StringVar(value=SELECT_SAVED_SETTING)
        self.main_menu_var = StringVar(value=CHOOSE_ADVANCED_MENU_TEXT)

        app.download_progress_bar_var.set(0)
        app.download_progress_info_var.set('')
        app.download_progress_percent_var.set('')

        tab1 = self._build_tab1(self.notebook)
        tab2 = self._build_tab2(self.notebook)
        tab3 = self._build_tab3(self.notebook)

        self.notebook.AddPage(tab1, escape_amp(SETTINGS_GUIDE_TEXT))
        self.notebook.AddPage(tab2, escape_amp(ADDITIONAL_SETTINGS_TEXT))
        self.notebook.AddPage(tab3, escape_amp(DOWNLOAD_CENTER_TEXT))

        outer = wx.BoxSizer(wx.VERTICAL)
        outer.Add(self.notebook, 1, wx.EXPAND)
        self.SetSizer(outer)

        app.disable_tabs = lambda: self._set_tabs_locked(True)
        app.enable_tabs = lambda: self._set_tabs_locked(False)

        if select_tab_2:
            self.notebook.SetSelection(1)
        elif select_tab_3:
            self.notebook.SetSelection(2)

        self.Bind(wx.EVT_CLOSE, lambda e: self.close_window())
        _bind_escape_close(self, self.close_window)

        app.online_data_refresh()

    def _set_tabs_locked(self, locked: bool):
        self._tabs_locked = locked

    def _on_tab_changing(self, event):
        if self._tabs_locked:
            event.Veto()
            announce("Please wait for the active download to finish.", self.app.GetStatusBar())
        else:
            event.Skip()

    def _build_tab1(self, notebook):
        app = self.app
        panel = _make_scrolled(notebook)
        s = wx.BoxSizer(wx.VERTICAL)
        s.Add(_make_title(panel, GENERAL_MENU_TEXT), 0, wx.ALL | wx.ALIGN_CENTER_HORIZONTAL, 10)

        def _open_adv(selection):
            if selection and selection != CHOOSE_ADVANCED_MENU_TEXT:
                app.check_is_menu_open(selection)
                self.close_window()

        adv_combo = ComboBoxMenu(
            panel,
            textvariable=self.main_menu_var,
            values=OPTION_LIST,
            command=_open_adv,
            name=ADDITIONAL_MENUS_INFORMATION_TEXT,
        )
        _add_labeled_combo(app, panel, s, ADDITIONAL_MENUS_INFORMATION_TEXT, adv_combo)

        cb_hints = _bind_checkbox_var(
            app,
            panel,
            ENABLE_HELP_HINTS_TEXT,
            app.help_hints_var,
            command=lambda: app.help_hints.refresh_all(app),
        )
        s.Add(cb_hints, 0, wx.ALL, 8)

        btn_dir = wx.Button(panel, label=escape_amp(OPEN_APPLICATION_DIRECTORY_TEXT))
        btn_dir.Bind(wx.EVT_BUTTON, lambda e: OPEN_FILE_func(BASE_PATH))
        s.Add(btn_dir, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM, 6)

        btn_reset = wx.Button(panel, label=escape_amp(RESET_ALL_SETTINGS_TO_DEFAULT_TEXT))
        btn_reset.Bind(wx.EVT_BUTTON, lambda e: app.load_to_default_confirm())
        s.Add(btn_reset, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM, 6)

        if is_windows:
            btn_restart = wx.Button(panel, label=escape_amp(RESTART_APPLICATION_TEXT))
            btn_restart.Bind(wx.EVT_BUTTON, lambda e: app.restart())
            s.Add(btn_restart, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM, 6)

        s.Add(_make_title(panel, DELETE_USER_SAVED_SETTING_TEXT), 0, wx.TOP | wx.ALIGN_CENTER_HORIZONTAL, 10)
        self.delete_settings_combo = ComboBoxMenu(
            panel,
            textvariable=self.option_var,
            name=DELETE_USER_SAVED_SETTING_TEXT,
        )
        app.help_hints.register(self.delete_settings_combo, DELETE_YOUR_SETTINGS_HELP)
        s.Add(self.delete_settings_combo, 0, wx.EXPAND | wx.ALL, 8)
        app.deletion_list_fill(
            self.delete_settings_combo,
            self.option_var,
            SETTINGS_CACHE_DIR,
            SELECT_SAVED_SETTING,
            menu_name='deletesetting',
        )

        s.Add(_make_title(panel, APPLICATION_UPDATES_TEXT), 0, wx.TOP | wx.ALIGN_CENTER_HORIZONTAL, 10)
        self.update_btn = wx.Button(panel, label=escape_amp(app.app_update_button_Text_var.get()))
        self.update_btn.Bind(wx.EVT_BUTTON, lambda e: app.pop_up_update_confirmation())
        btn_trace = app.app_update_button_Text_var.trace_add(
            'write', lambda v: self.update_btn.SetLabel(escape_amp(str(v))) if self.update_btn else None
        )
        self.update_btn.Bind(
            wx.EVT_WINDOW_DESTROY,
            lambda e: app.app_update_button_Text_var.trace_remove('write', btn_trace) if e.GetEventObject() is self.update_btn else None,
        )
        s.Add(self.update_btn, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.TOP, 6)

        status_lbl = _bind_label_var(panel, app.app_update_status_Text_var, name="Application Update Status")
        s.Add(status_lbl, 0, wx.ALL | wx.ALIGN_CENTER_HORIZONTAL, 8)

        donate_btn = wx.Button(panel, label=escape_amp(UVR_BUY_ME_A_COFFEE_LINK_TEXT))
        if app.img_loader.donate_bmp.IsOk():
            donate_btn.SetBitmap(app.img_loader.donate_bmp)
        donate_btn.Bind(wx.EVT_BUTTON, lambda e: webbrowser.open_new_tab(DONATE_LINK_BMAC))
        app.help_hints.register(donate_btn, DONATE_HELP)
        s.Add(donate_btn, 0, wx.ALL | wx.ALIGN_CENTER_HORIZONTAL, 6)

        close_btn = wx.Button(panel, label=escape_amp(CLOSE_WINDOW))
        close_btn.Bind(wx.EVT_BUTTON, lambda e: self.close_window())
        s.Add(close_btn, 0, wx.ALL | wx.ALIGN_CENTER_HORIZONTAL, 10)

        panel.SetSizer(s)
        _finish_scrolled(panel)
        return panel

    def _build_tab2(self, notebook):
        app = self.app
        panel = _make_scrolled(notebook)
        s = wx.BoxSizer(wx.VERTICAL)

        s.Add(_make_title(panel, AUDIO_FORMAT_SETTINGS_TEXT), 0, wx.ALL | wx.ALIGN_CENTER_HORIZONTAL, 8)
        wav_combo = ComboBoxMenu(panel, textvariable=app.wav_type_set_var, values=WAV_TYPE, name=WAV_TYPE_TEXT)
        _add_labeled_combo(app, panel, s, WAV_TYPE_TEXT, wav_combo)

        mp3_combo = ComboBoxMenu(panel, textvariable=app.mp3_bit_set_var, values=MP3_BIT_RATES, name=MP3_BITRATE_TEXT)
        _add_labeled_combo(app, panel, s, MP3_BITRATE_TEXT, mp3_combo)

        s.Add(_make_title(panel, GENERAL_PROCESS_SETTINGS_TEXT), 0, wx.TOP | wx.ALIGN_CENTER_HORIZONTAL, 12)
        for text, var, hint in (
            (SETTINGS_TEST_MODE_TEXT, app.is_testing_audio_var, IS_TESTING_AUDIO_HELP),
            (MODEL_TEST_MODE_TEXT, app.is_add_model_name_var, IS_MODEL_TESTING_AUDIO_HELP),
            (GENERATE_MODEL_FOLDER_TEXT, app.is_create_model_folder_var, IS_CREATE_MODEL_FOLDER_HELP),
            (ACCEPT_ANY_INPUT_TEXT, app.is_accept_any_input_var, IS_ACCEPT_ANY_INPUT_HELP),
            (NOTIFICATION_CHIMES_TEXT, app.is_task_complete_var, IS_TASK_COMPLETE_HELP),
            (NORMALIZE_OUTPUT_TEXT, app.is_normalization_var, IS_NORMALIZATION_HELP),
        ):
            s.Add(_bind_checkbox_var(app, panel, text, var, help_text=hint), 0, wx.LEFT | wx.RIGHT | wx.TOP, 8)

        btn_defaults = wx.Button(panel, label=escape_amp(CHANGE_MODEL_DEFAULTS_TEXT))
        btn_defaults.Bind(wx.EVT_BUTTON, lambda e: app.pop_up_change_model_defaults(self))
        s.Add(btn_defaults, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.TOP, 8)

        btn_voc = wx.Button(panel, label=escape_amp(VOCAL_SPLITTER_OPTIONS_TEXT))
        btn_voc.Bind(wx.EVT_BUTTON, lambda e: app.pop_up_set_vocal_splitter(self))
        s.Add(btn_voc, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.TOP, 6)

        if not app.is_macos and app.is_gpu_available:
            s.Add(_make_title(panel, CUDA_NUM_TEXT), 0, wx.TOP | wx.ALIGN_CENTER_HORIZONTAL, 12)
            gpu_combo = ComboBoxMenu(panel, textvariable=app.device_set_var, values=app.cuda_device_list, name=CUDA_NUM_TEXT)
            app.help_hints.register(gpu_combo, IS_CUDA_SELECT_HELP)
            s.Add(gpu_combo, 0, wx.EXPAND | wx.ALL, 8)

        s.Add(_make_title(panel, MODEL_SAMPLE_MODE_SETTINGS_TEXT), 0, wx.TOP | wx.ALIGN_CENTER_HORIZONTAL, 12)
        sample_lbl = wx.StaticText(panel, label=escape_amp(SAMPLE_CLIP_DURATION_TEXT))
        s.Add(sample_lbl, 0, wx.TOP | wx.ALIGN_CENTER_HORIZONTAL, 4)
        dur_val_lbl = _bind_label_var(panel, app.model_sample_mode_duration_label_var, name=SAMPLE_CLIP_DURATION_TEXT)
        s.Add(dur_val_lbl, 0, wx.ALL | wx.ALIGN_CENTER_HORIZONTAL, 2)

        try:
            init_dur = int(float(app.model_sample_mode_duration_var.get()))
        except Exception:
            init_dur = 30
        init_dur = max(5, min(120, init_dur))

        slider = wx.Slider(panel, value=init_dur, minValue=5, maxValue=120, style=wx.SL_HORIZONTAL)
        set_accessible_name(slider, SAMPLE_CLIP_DURATION_TEXT)

        def _on_slide(_evt):
            val = max(5, min(120, int(round(slider.GetValue() / 5.0) * 5)))
            app.model_sample_mode_duration_var.set(str(val))
            app.model_sample_mode_duration_checkbox_var.set(SAMPLE_MODE_CHECKBOX(val))
            app.model_sample_mode_duration_label_var.set(f'{val} {SECONDS_TEXT}')

        slider.Bind(wx.EVT_SLIDER, _on_slide)
        s.Add(slider, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM, 12)

        panel.SetSizer(s)
        _finish_scrolled(panel)
        return panel

    def _build_tab3(self, notebook):
        app = self.app
        panel = _make_scrolled(notebook)
        s = wx.BoxSizer(wx.VERTICAL)
        s.Add(_make_title(panel, APPLICATION_DOWNLOAD_CENTER_TEXT), 0, wx.ALL | wx.ALIGN_CENTER_HORIZONTAL, 10)
        s.Add(wx.StaticText(panel, label=escape_amp(SELECT_DOWNLOAD_TEXT)), 0, wx.BOTTOM | wx.ALIGN_CENTER_HORIZONTAL, 6)

        rb_vr = wx.RadioButton(panel, label='VR Arch', style=wx.RB_GROUP)
        rb_mdx = wx.RadioButton(panel, label='MDX-Net')
        rb_demucs = wx.RadioButton(panel, label='Demucs')

        app.model_download_vr_Option = ComboBoxMenu(panel, textvariable=app.model_download_vr_var, name='VR Arch Download List')
        app.model_download_mdx_Option = ComboBoxMenu(panel, textvariable=app.model_download_mdx_var, name='MDX-Net Download List')
        app.model_download_demucs_Option = ComboBoxMenu(panel, textvariable=app.model_download_demucs_var, name='Demucs Download List')

        rb_vr.Bind(wx.EVT_RADIOBUTTON, lambda e: (app.select_download_var.set(VR_ARCH_TYPE), app.download_list_state()))
        rb_mdx.Bind(wx.EVT_RADIOBUTTON, lambda e: (app.select_download_var.set(MDX_ARCH_TYPE), app.download_list_state()))
        rb_demucs.Bind(wx.EVT_RADIOBUTTON, lambda e: (app.select_download_var.set(DEMUCS_ARCH_TYPE), app.download_list_state()))

        app.model_download_vr_Option.set_command(lambda val: app.download_model_select(val, VR_ARCH_TYPE, app.model_download_vr_var))
        app.model_download_mdx_Option.set_command(lambda val: app.download_model_select(val, MDX_ARCH_TYPE, app.model_download_mdx_var))
        app.model_download_demucs_Option.set_command(lambda val: app.download_model_select(val, DEMUCS_ARCH_TYPE, app.model_download_demucs_var))

        for rb, combo in (
            (rb_vr, app.model_download_vr_Option),
            (rb_mdx, app.model_download_mdx_Option),
            (rb_demucs, app.model_download_demucs_Option),
        ):
            s.Add(rb, 0, wx.LEFT | wx.RIGHT | wx.TOP, 8)
            s.Add(combo, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.TOP, 4)

        app.download_Button = wx.Button(panel, label="Download")
        set_accessible_name(app.download_Button, "Download Selected Model")
        if app.img_loader.download_bmp.IsOk():
            app.download_Button.SetBitmap(app.img_loader.download_bmp)
        app.download_Button.Bind(wx.EVT_BUTTON, lambda e: app.download_item())
        s.Add(app.download_Button, 0, wx.ALL | wx.ALIGN_CENTER_HORIZONTAL, 10)

        info_lbl = _bind_label_var(panel, app.download_progress_info_var, name="Download Status")
        pct_lbl = _bind_label_var(panel, app.download_progress_percent_var, name="Download Percentage")
        s.Add(info_lbl, 0, wx.ALIGN_CENTER_HORIZONTAL | wx.BOTTOM, 4)
        s.Add(pct_lbl, 0, wx.ALIGN_CENTER_HORIZONTAL | wx.BOTTOM, 4)

        gauge = wx.Gauge(panel, range=100)
        set_accessible_name(gauge, "Download Progress")
        gauge.SetValue(int(app.download_progress_bar_var.get()))
        g_trace = app.download_progress_bar_var.trace_add(
            'write', lambda v: gauge.SetValue(max(0, min(100, int(v)))) if gauge else None
        )
        gauge.Bind(
            wx.EVT_WINDOW_DESTROY,
            lambda e: app.download_progress_bar_var.trace_remove('write', g_trace) if e.GetEventObject() is gauge else None,
        )
        s.Add(gauge, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM, 8)

        app.stop_download_Button = wx.Button(panel, label=escape_amp(STOP_DOWNLOAD_TEXT))
        app.stop_download_Button.Enable(False)
        app.stop_download_Button.Bind(wx.EVT_BUTTON, lambda e: app.download_post_action(DOWNLOAD_STOPPED))
        app.stop_download_Button_DISABLE = lambda: wx.CallAfter(
            lambda: (app.download_stop_var.set(""), app.stop_download_Button.Enable(False)) if app.stop_download_Button else None
        )
        app.stop_download_Button_ENABLE = lambda: wx.CallAfter(
            lambda: (app.download_stop_var.set(STOP_DOWNLOAD_TEXT), app.stop_download_Button.Enable(True)) if app.stop_download_Button else None
        )
        s.Add(app.stop_download_Button, 0, wx.BOTTOM | wx.ALIGN_CENTER_HORIZONTAL, 6)

        app.refresh_list_Button = wx.Button(panel, label=escape_amp(REFRESH_LIST_TEXT))
        app.refresh_list_Button.Bind(wx.EVT_BUTTON, lambda e: app.online_data_refresh(refresh_list_Button=True))
        s.Add(app.refresh_list_Button, 0, wx.BOTTOM | wx.ALIGN_CENTER_HORIZONTAL, 6)

        app.download_key_Button = wx.Button(panel, label=escape_amp(INPUT_CODE_TEXT))
        if app.img_loader.key_bmp.IsOk():
            app.download_key_Button.SetBitmap(app.img_loader.key_bmp)
        app.download_key_Button.Bind(wx.EVT_BUTTON, lambda e: app.pop_up_user_code_input())
        s.Add(app.download_key_Button, 0, wx.BOTTOM | wx.ALIGN_CENTER_HORIZONTAL, 6)

        app.manual_download_Button = wx.Button(panel, label=escape_amp(TRY_MANUAL_DOWNLOAD_TEXT))
        app.manual_download_Button.Bind(wx.EVT_BUTTON, lambda e: app.menu_manual_downloads())
        s.Add(app.manual_download_Button, 0, wx.BOTTOM | wx.ALIGN_CENTER_HORIZONTAL, 10)

        app.download_center_Buttons = (
            rb_vr,
            rb_mdx,
            rb_demucs,
            app.download_Button,
            app.download_key_Button,
        )
        app.download_lists = (
            app.model_download_vr_Option,
            app.model_download_mdx_Option,
            app.model_download_demucs_Option,
        )
        app.download_list_vars = (
            app.model_download_vr_var,
            app.model_download_mdx_var,
            app.model_download_demucs_var,
        )

        # Ensure initial state is disabled until radio button chosen
        for w in app.download_lists:
            w.Enable(False)

        panel.SetSizer(s)
        _finish_scrolled(panel)
        return panel

    def close_window(self):
        if self.app.thread_check(self.app.active_download_thread):
            try:
                self.app.active_download_thread.terminate()
            except Exception:
                pass
        self.app.is_menu_settings_open = False
        self.app.settings_window = None
        self.app.download_center_Buttons = ()
        self.app.download_lists = ()
        self.app.download_list_vars = ()
        self.app.model_download_vr_Option = None
        self.app.model_download_mdx_Option = None
        self.app.model_download_demucs_Option = None
        self.app.download_Button = None
        self.app.stop_download_Button = None
        self.app.refresh_list_Button = None
        self.app.download_key_Button = None
        self.app.manual_download_Button = None
        self.app.stop_download_Button_DISABLE = lambda: None
        self.app.stop_download_Button_ENABLE = lambda: None
        self.app.disable_tabs = lambda: None
        self.app.enable_tabs = lambda: None
        self.app.select_download_var.set('')
        self.Destroy()


class AdvancedVROptionsDialog(wx.Frame):
    def __init__(self, parent, app):
        super().__init__(parent, style=wx.DEFAULT_FRAME_STYLE)
        self.app = app
        _setup_dialog(app, self, ADVANCED_VR_OPTIONS_TEXT, size=(480, 560), min_size=(400, 440))
        app.is_open_menu_advanced_vr_options.set(True)
        app.menu_advanced_vr_options_close_window = self.close_window

        nb = wx.Notebook(self)
        tab1 = _make_scrolled(nb)
        s = wx.BoxSizer(wx.VERTICAL)
        s.Add(_make_title(tab1, ADVANCED_VR_OPTIONS_TEXT), 0, wx.ALL | wx.ALIGN_CENTER_HORIZONTAL, 10)

        if app.chosen_process_method_var.get() != VR_ARCH_PM:
            win_opt = ComboBoxEditableMenu(
                tab1, values=VR_WINDOW, textvariable=app.window_size_var, pattern=REG_WINDOW, default=VR_WINDOW[1],
                name=WINDOW_SIZE_TEXT, on_invalid=app.notify_invalid_input,
            )
            _add_labeled_combo(app, tab1, s, WINDOW_SIZE_TEXT, win_opt, WINDOW_SIZE_HELP)

            agg_opt = ComboBoxEditableMenu(
                tab1, values=VR_AGGRESSION, textvariable=app.aggression_setting_var, pattern=REG_AGGRESSION, default=VR_AGGRESSION[5],
                name=AGGRESSION_SETTING_TEXT, on_invalid=app.notify_invalid_input,
            )
            _add_labeled_combo(app, tab1, s, AGGRESSION_SETTING_TEXT, agg_opt, AGGRESSION_SETTING_HELP)

        batch_opt = ComboBoxEditableMenu(
            tab1, values=BATCH_SIZE, textvariable=app.batch_size_var, pattern=REG_BATCHES, default=BATCH_SIZE,
            name=BATCH_SIZE_TEXT, on_invalid=app.notify_invalid_input,
        )
        _add_labeled_combo(app, tab1, s, BATCH_SIZE_TEXT, batch_opt, BATCH_SIZE_HELP)

        post_opt = ComboBoxEditableMenu(
            tab1, values=POST_PROCESSES_THREASHOLD_VALUES, textvariable=app.post_process_threshold_var,
            pattern=REG_THES_POSTPORCESS, default=POST_PROCESSES_THREASHOLD_VALUES[1],
            name=POST_PROCESS_THRESHOLD_TEXT, on_invalid=app.notify_invalid_input,
        )
        _add_labeled_combo(app, tab1, s, POST_PROCESS_THRESHOLD_TEXT, post_opt, POST_PROCESS_THREASHOLD_HELP)

        def _toggle_post():
            post_opt.Enable(bool(app.is_post_process_var.get()))

        s.Add(_bind_checkbox_var(app, tab1, ENABLE_TTA_TEXT, app.is_tta_var, help_text=IS_TTA_HELP), 0, wx.LEFT | wx.RIGHT | wx.TOP, 8)
        s.Add(_bind_checkbox_var(app, tab1, POST_PROCESS_TEXT, app.is_post_process_var, command=_toggle_post, help_text=IS_POST_PROCESS_HELP), 0, wx.LEFT | wx.RIGHT | wx.TOP, 6)
        s.Add(_bind_checkbox_var(app, tab1, HIGHEND_PROCESS_TEXT, app.is_high_end_process_var, help_text=IS_HIGH_END_PROCESS_HELP), 0, wx.LEFT | wx.RIGHT | wx.TOP, 6)

        _toggle_post()

        for label, handler, hint in (
            (VOCAL_SPLITTER_OPTIONS_TEXT, lambda: app.pop_up_set_vocal_splitter(self), None),
            (CLEAR_AUTOSET_CACHE_TEXT, lambda: app.clear_cache(VR_ARCH_TYPE), CLEAR_CACHE_HELP),
            (OPEN_MODELS_FOLDER_TEXT, lambda: OPEN_FILE_func(VR_MODELS_DIR), None),
            (BACK_TO_MAIN_MENU, lambda: (self.close_window(), app.check_is_menu_settings_open()), None),
            (CLOSE_WINDOW, self.close_window, None),
        ):
            btn = wx.Button(tab1, label=escape_amp(label))
            btn.Bind(wx.EVT_BUTTON, lambda e, h=handler: h())
            if hint:
                app.help_hints.register(btn, hint)
            s.Add(btn, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.TOP, 6)

        tab1.SetSizer(s)
        _finish_scrolled(tab1)
        nb.AddPage(tab1, escape_amp(SETTINGS_GUIDE_TEXT))

        self._tab2_loaded = False
        tab2_placeholder = wx.Panel(nb)
        nb.AddPage(tab2_placeholder, escape_amp(SECONDARY_MODEL_TEXT))

        def _on_page(evt):
            if evt.GetSelection() == 1 and not self._tab2_loaded:
                self._tab2_loaded = True
                sec = _create_secondary_model_tab(app, nb, app.vr_secondary_model_vars)
                nb.RemovePage(1)
                tab2_placeholder.Destroy()
                nb.InsertPage(1, sec, escape_amp(SECONDARY_MODEL_TEXT), select=True)
            evt.Skip()

        nb.Bind(wx.EVT_NOTEBOOK_PAGE_CHANGED, _on_page)

        outer = wx.BoxSizer(wx.VERTICAL)
        outer.Add(nb, 1, wx.EXPAND)
        self.SetSizer(outer)
        self.Bind(wx.EVT_CLOSE, lambda e: self.close_window())
        _bind_escape_close(self, self.close_window)

    def close_window(self):
        self.app.is_open_menu_advanced_vr_options.set(False)
        self.Destroy()


class AdvancedDemucsOptionsDialog(wx.Frame):
    def __init__(self, parent, app):
        super().__init__(parent, style=wx.DEFAULT_FRAME_STYLE)
        self.app = app
        _setup_dialog(app, self, ADVANCED_DEMUCS_OPTIONS_TEXT, size=(480, 560), min_size=(400, 440))
        app.is_open_menu_advanced_demucs_options.set(True)
        app.menu_advanced_demucs_options_close_window = self.close_window

        nb = wx.Notebook(self)
        tab1 = _make_scrolled(nb)
        s = wx.BoxSizer(wx.VERTICAL)
        s.Add(_make_title(tab1, ADVANCED_DEMUCS_OPTIONS_TEXT), 0, wx.ALL | wx.ALIGN_CENTER_HORIZONTAL, 10)

        if app.chosen_process_method_var.get() != DEMUCS_ARCH_TYPE:
            seg_opt = ComboBoxEditableMenu(
                tab1, values=DEMUCS_SEGMENTS, textvariable=app.segment_var, pattern=REG_SEGMENTS, default=DEMUCS_SEGMENTS,
                name=SEGMENTS_TEXT, on_invalid=app.notify_invalid_input,
            )
            _add_labeled_combo(app, tab1, s, SEGMENTS_TEXT, seg_opt, SEGMENT_HELP)

        shifts_opt = ComboBoxEditableMenu(
            tab1, values=DEMUCS_SHIFTS, textvariable=app.shifts_var, pattern=REG_SHIFTS, default=DEMUCS_SHIFTS[2],
            name=SHIFTS_TEXT, on_invalid=app.notify_invalid_input,
        )
        _add_labeled_combo(app, tab1, s, SHIFTS_TEXT, shifts_opt, SHIFTS_HELP)

        overlap_opt = ComboBoxEditableMenu(
            tab1, values=DEMUCS_OVERLAP, textvariable=app.overlap_var, pattern=REG_OVERLAP, default=DEMUCS_OVERLAP,
            name=OVERLAP_TEXT, on_invalid=app.notify_invalid_input,
        )
        _add_labeled_combo(app, tab1, s, OVERLAP_TEXT, overlap_opt, OVERLAP_HELP)

        pitch_opt = ComboBoxEditableMenu(
            tab1, values=SEMITONE_SEL, textvariable=app.semitone_shift_var, pattern=REG_SEMITONES, default=SEMI_DEF,
            name=SHIFT_CONVERSION_PITCH_TEXT, on_invalid=app.notify_invalid_input,
        )
        _add_labeled_combo(app, tab1, s, SHIFT_CONVERSION_PITCH_TEXT, pitch_opt, PITCH_SHIFT_HELP)

        s.Add(_bind_checkbox_var(app, tab1, SPLIT_MODE_TEXT, app.is_split_mode_var, help_text=IS_SPLIT_MODE_HELP), 0, wx.LEFT | wx.RIGHT | wx.TOP, 8)
        s.Add(_bind_checkbox_var(app, tab1, COMBINE_STEMS_TEXT, app.is_demucs_combine_stems_var, help_text=IS_DEMUCS_COMBINE_STEMS_HELP), 0, wx.LEFT | wx.RIGHT | wx.TOP, 6)
        s.Add(_bind_checkbox_var(app, tab1, SPECTRAL_INVERSION_TEXT, app.is_invert_spec_var, help_text=IS_INVERT_SPEC_HELP), 0, wx.LEFT | wx.RIGHT | wx.TOP, 6)

        for label, handler in (
            (VOCAL_SPLITTER_OPTIONS_TEXT, lambda: app.pop_up_set_vocal_splitter(self)),
            (OPEN_MODELS_FOLDER_TEXT, lambda: OPEN_FILE_func(DEMUCS_MODELS_DIR)),
            (BACK_TO_MAIN_MENU, lambda: (self.close_window(), app.check_is_menu_settings_open())),
            (CLOSE_WINDOW, self.close_window),
        ):
            btn = wx.Button(tab1, label=escape_amp(label))
            btn.Bind(wx.EVT_BUTTON, lambda e, h=handler: h())
            s.Add(btn, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.TOP, 6)

        tab1.SetSizer(s)
        _finish_scrolled(tab1)
        nb.AddPage(tab1, escape_amp(SETTINGS_GUIDE_TEXT))

        self._tab2_loaded = False
        self._tab3_loaded = False
        tab2_ph = wx.Panel(nb)
        tab3_ph = wx.Panel(nb)
        nb.AddPage(tab2_ph, escape_amp(SECONDARY_MODEL_TEXT))
        nb.AddPage(tab3_ph, escape_amp(PREPROCESS_MODEL_CHOOSE_TEXT))

        def _on_page(evt):
            sel = evt.GetSelection()
            if sel == 1 and not self._tab2_loaded:
                self._tab2_loaded = True
                sec = _create_secondary_model_tab(app, nb, app.demucs_secondary_model_vars)
                nb.RemovePage(1)
                tab2_ph.Destroy()
                nb.InsertPage(1, sec, escape_amp(SECONDARY_MODEL_TEXT), select=True)
            elif sel == 2 and not self._tab3_loaded:
                self._tab3_loaded = True
                pre = _create_preproc_model_tab(app, nb)
                nb.RemovePage(2)
                tab3_ph.Destroy()
                nb.InsertPage(2, pre, escape_amp(PREPROCESS_MODEL_CHOOSE_TEXT), select=True)
            evt.Skip()

        nb.Bind(wx.EVT_NOTEBOOK_PAGE_CHANGED, _on_page)

        outer = wx.BoxSizer(wx.VERTICAL)
        outer.Add(nb, 1, wx.EXPAND)
        self.SetSizer(outer)
        self.Bind(wx.EVT_CLOSE, lambda e: self.close_window())
        _bind_escape_close(self, self.close_window)

    def close_window(self):
        self.app.is_open_menu_advanced_demucs_options.set(False)
        self.Destroy()


class AdvancedMDXOptionsDialog(wx.Frame):
    def __init__(self, parent, app):
        super().__init__(parent, style=wx.DEFAULT_FRAME_STYLE)
        self.app = app
        _setup_dialog(app, self, ADVANCED_MDXNET_OPTIONS_TEXT, size=(480, 620), min_size=(400, 480))
        app.is_open_menu_advanced_mdx_options.set(True)
        app.menu_advanced_mdx_options_close_window = self.close_window

        nb = wx.Notebook(self)
        tab1 = _make_scrolled(nb)
        s = wx.BoxSizer(wx.VERTICAL)
        s.Add(_make_title(tab1, ADVANCED_MDXNET_OPTIONS_TEXT), 0, wx.ALL | wx.ALIGN_CENTER_HORIZONTAL, 10)

        comp_opt = ComboBoxEditableMenu(
            tab1, values=VOL_COMPENSATION, textvariable=app.compensate_var, pattern=REG_COMPENSATION, default=VOL_COMPENSATION,
            name=VOLUME_COMPENSATION_TEXT, on_invalid=app.notify_invalid_input,
        )
        _add_labeled_combo(app, tab1, s, VOLUME_COMPENSATION_TEXT, comp_opt, COMPENSATE_HELP)

        seg_opt = ComboBoxEditableMenu(
            tab1, values=MDX_SEGMENTS, textvariable=app.mdx_segment_size_var, pattern=REG_MDX_SEG, default="256",
            name=SEGMENT_SIZE_TEXT, on_invalid=app.notify_invalid_input,
        )
        _add_labeled_combo(app, tab1, s, SEGMENT_SIZE_TEXT, seg_opt, MDX_SEGMENT_SIZE_HELP)

        ov_opt = ComboBoxEditableMenu(
            tab1, values=MDX_OVERLAP, textvariable=app.overlap_mdx_var, pattern=REG_OVERLAP, default=MDX_OVERLAP,
            name=OVERLAP_TEXT, on_invalid=app.notify_invalid_input,
        )
        _add_labeled_combo(app, tab1, s, OVERLAP_TEXT, ov_opt, OVERLAP_HELP)

        pitch_opt = ComboBoxEditableMenu(
            tab1, values=SEMITONE_SEL, textvariable=app.semitone_shift_var, pattern=REG_SEMITONES, default=SEMI_DEF,
            name=SHIFT_CONVERSION_PITCH_TEXT, on_invalid=app.notify_invalid_input,
        )
        _add_labeled_combo(app, tab1, s, SHIFT_CONVERSION_PITCH_TEXT, pitch_opt, PITCH_SHIFT_HELP)

        if not os.path.isfile(DENOISER_MODEL_PATH):
            cur = app.denoise_option_var.get()
            denoise_options = [opt for opt in MDX_DENOISE_OPTION if opt != DENOISE_M]
            if cur == DENOISE_M:
                app.denoise_option_var.set(DENOISE_S)
        else:
            denoise_options = list(MDX_DENOISE_OPTION)

        den_opt = ComboBoxMenu(tab1, textvariable=app.denoise_option_var, values=denoise_options, name=DENOISE_OUTPUT_TEXT)
        _add_labeled_combo(app, tab1, s, DENOISE_OUTPUT_TEXT, den_opt, IS_DENOISE_HELP)

        s.Add(_bind_checkbox_var(app, tab1, MATCH_FREQ_CUTOFF_TEXT, app.is_match_frequency_pitch_var, help_text=IS_FREQUENCY_MATCH_HELP), 0, wx.LEFT | wx.RIGHT | wx.TOP, 8)
        s.Add(_bind_checkbox_var(app, tab1, SPECTRAL_INVERSION_TEXT, app.is_invert_spec_var, help_text=IS_INVERT_SPEC_HELP), 0, wx.LEFT | wx.RIGHT | wx.TOP, 6)

        for label, handler, hint in (
            (VOCAL_SPLITTER_OPTIONS_TEXT, lambda: app.pop_up_set_vocal_splitter(self), None),
            (CLEAR_AUTOSET_CACHE_TEXT, lambda: app.clear_cache(MDX_ARCH_TYPE), CLEAR_CACHE_HELP),
            (OPEN_MODELS_FOLDER_TEXT, lambda: OPEN_FILE_func(MDX_MODELS_DIR), None),
            (BACK_TO_MAIN_MENU, lambda: (self.close_window(), app.check_is_menu_settings_open()), None),
            (CLOSE_WINDOW, self.close_window, None),
        ):
            btn = wx.Button(tab1, label=escape_amp(label))
            btn.Bind(wx.EVT_BUTTON, lambda e, h=handler: h())
            if hint:
                app.help_hints.register(btn, hint)
            s.Add(btn, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.TOP, 6)

        tab1.SetSizer(s)
        _finish_scrolled(tab1)
        nb.AddPage(tab1, escape_amp(SETTINGS_GUIDE_TEXT))

        self._tab2_loaded = False
        tab2_ph = wx.Panel(nb)
        nb.AddPage(tab2_ph, escape_amp(SECONDARY_MODEL_TEXT))

        tab3 = _make_scrolled(nb)
        s3 = wx.BoxSizer(wx.VERTICAL)
        s3.Add(_make_title(tab3, ADVANCED_MDXNET23_OPTIONS_TEXT), 0, wx.ALL | wx.ALIGN_CENTER_HORIZONTAL, 10)

        b23_opt = ComboBoxEditableMenu(
            tab3, values=BATCH_SIZE, textvariable=app.mdx_batch_size_var, pattern=REG_BATCHES, default=BATCH_SIZE,
            name=BATCH_SIZE_TEXT, on_invalid=app.notify_invalid_input,
        )
        _add_labeled_combo(app, tab3, s3, BATCH_SIZE_TEXT, b23_opt, BATCH_SIZE_HELP)

        ov23_opt = ComboBoxEditableMenu(
            tab3, values=MDX23_OVERLAP, textvariable=app.overlap_mdx23_var, pattern=REG_OVERLAP23, default="8",
            name=OVERLAP_TEXT, on_invalid=app.notify_invalid_input,
        )
        _add_labeled_combo(app, tab3, s3, OVERLAP_TEXT, ov23_opt, OVERLAP_23_HELP)

        s3.Add(_bind_checkbox_var(app, tab3, SEGMENT_DEFAULT_TEXT, app.is_mdx_c_seg_def_var, help_text=IS_SEGMENT_DEFAULT_HELP), 0, wx.LEFT | wx.RIGHT | wx.TOP, 8)
        s3.Add(_bind_checkbox_var(app, tab3, COMBINE_STEMS_TEXT, app.is_mdx23_combine_stems_var, help_text=IS_DEMUCS_COMBINE_STEMS_HELP), 0, wx.LEFT | wx.RIGHT | wx.TOP, 6)

        close3 = wx.Button(tab3, label=escape_amp(CLOSE_WINDOW))
        close3.Bind(wx.EVT_BUTTON, lambda e: self.close_window())
        s3.Add(close3, 0, wx.ALL | wx.ALIGN_CENTER_HORIZONTAL, 10)
        tab3.SetSizer(s3)
        _finish_scrolled(tab3)
        nb.AddPage(tab3, escape_amp(MDX23C_ONLY_OPTIONS_TEXT))

        def _on_page(evt):
            if evt.GetSelection() == 1 and not self._tab2_loaded:
                self._tab2_loaded = True
                sec = _create_secondary_model_tab(app, nb, app.mdx_secondary_model_vars)
                nb.RemovePage(1)
                tab2_ph.Destroy()
                nb.InsertPage(1, sec, escape_amp(SECONDARY_MODEL_TEXT), select=True)
            evt.Skip()

        nb.Bind(wx.EVT_NOTEBOOK_PAGE_CHANGED, _on_page)

        outer = wx.BoxSizer(wx.VERTICAL)
        outer.Add(nb, 1, wx.EXPAND)
        self.SetSizer(outer)
        self.Bind(wx.EVT_CLOSE, lambda e: self.close_window())
        _bind_escape_close(self, self.close_window)

    def close_window(self):
        self.app.is_open_menu_advanced_mdx_options.set(False)
        self.Destroy()


class AdvancedEnsembleOptionsDialog(wx.Frame):
    def __init__(self, parent, app):
        super().__init__(parent, style=wx.DEFAULT_FRAME_STYLE)
        self.app = app
        _setup_dialog(app, self, ADVANCED_ENSEMBLE_OPTIONS_TEXT, size=(420, 360), min_size=(360, 300))
        app.is_open_menu_advanced_ensemble_options.set(True)
        app.menu_advanced_ensemble_options_close_window = self.close_window

        option_var = StringVar(value=SELECT_SAVED_ENSEMBLE)
        panel = wx.Panel(self)
        s = wx.BoxSizer(wx.VERTICAL)
        s.Add(_make_title(panel, ADVANCED_OPTION_MENU_TEXT), 0, wx.ALL | wx.ALIGN_CENTER_HORIZONTAL, 10)

        del_combo = ComboBoxMenu(panel, textvariable=option_var, name=REMOVE_SAVED_ENSEMBLE_TEXT)
        _add_labeled_combo(app, panel, s, REMOVE_SAVED_ENSEMBLE_TEXT, del_combo)
        app.deletion_list_fill(del_combo, option_var, ENSEMBLE_CACHE_DIR, SELECT_SAVED_ENSEMBLE, menu_name='deleteensemble')

        s.Add(_bind_checkbox_var(app, panel, SAVE_ALL_OUTPUTS_TEXT, app.is_save_all_outputs_ensemble_var, help_text=IS_SAVE_ALL_OUTPUTS_ENSEMBLE_HELP), 0, wx.LEFT | wx.RIGHT | wx.TOP, 8)
        s.Add(_bind_checkbox_var(app, panel, APPEND_ENSEMBLE_NAME_TEXT, app.is_append_ensemble_name_var, help_text=IS_APPEND_ENSEMBLE_NAME_HELP), 0, wx.LEFT | wx.RIGHT | wx.TOP, 6)
        s.Add(_bind_checkbox_var(app, panel, ENSEMBLE_WAVFORMS_TEXT, app.is_wav_ensemble_var, help_text=IS_WAV_ENSEMBLE_HELP), 0, wx.LEFT | wx.RIGHT | wx.TOP, 6)

        back_btn = wx.Button(panel, label=escape_amp(BACK_TO_MAIN_MENU))
        back_btn.Bind(wx.EVT_BUTTON, lambda e: (self.close_window(), app.check_is_menu_settings_open()))
        s.Add(back_btn, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.TOP, 10)

        close_btn = wx.Button(panel, label=escape_amp(CLOSE_WINDOW))
        close_btn.Bind(wx.EVT_BUTTON, lambda e: self.close_window())
        s.Add(close_btn, 0, wx.EXPAND | wx.ALL, 8)

        panel.SetSizer(s)
        outer = wx.BoxSizer(wx.VERTICAL)
        outer.Add(panel, 1, wx.EXPAND)
        self.SetSizer(outer)
        self.Bind(wx.EVT_CLOSE, lambda e: self.close_window())
        _bind_escape_close(self, self.close_window)

    def close_window(self):
        self.app.is_open_menu_advanced_ensemble_options.set(False)
        self.Destroy()


class AdvancedAlignOptionsDialog(wx.Frame):
    def __init__(self, parent, app):
        super().__init__(parent, style=wx.DEFAULT_FRAME_STYLE)
        self.app = app
        _setup_dialog(app, self, ADVANCED_ALIGN_TOOL_OPTIONS_TEXT, size=(420, 380), min_size=(360, 320))
        app.is_open_menu_advanced_align_options.set(True)
        app.menu_advanced_align_options_close_window = self.close_window

        panel = wx.Panel(self)
        s = wx.BoxSizer(wx.VERTICAL)
        s.Add(_make_title(panel, ADVANCED_ALIGN_TOOL_OPTIONS_TEXT), 0, wx.ALL | wx.ALIGN_CENTER_HORIZONTAL, 10)

        phase_opt = ComboBoxMenu(panel, textvariable=app.phase_option_var, values=ALIGN_PHASE_OPTIONS, name=SECONDARY_PHASE_TEXT)
        _add_labeled_combo(app, panel, s, SECONDARY_PHASE_TEXT, phase_opt, IS_PHASE_HELP)

        shift_opt = ComboBoxMenu(panel, textvariable=app.phase_shifts_var, values=list(PHASE_SHIFTS_OPT.keys()), name=PHASE_SHIFTS_TEXT)
        _add_labeled_combo(app, panel, s, PHASE_SHIFTS_TEXT, shift_opt, PHASE_SHIFTS_ALIGN_HELP)

        s.Add(_bind_checkbox_var(app, panel, SAVE_ALIGNED_TRACK_TEXT, app.is_save_align_var, help_text=IS_ALIGN_TRACK_HELP), 0, wx.LEFT | wx.RIGHT | wx.TOP, 8)
        s.Add(_bind_checkbox_var(app, panel, SILENCE_MATCHING_TEXT, app.is_match_silence_var, help_text=IS_MATCH_SILENCE_HELP), 0, wx.LEFT | wx.RIGHT | wx.TOP, 6)
        s.Add(_bind_checkbox_var(app, panel, SPECTRAL_MATCHING_TEXT, app.is_spec_match_var, help_text=IS_MATCH_SPEC_HELP), 0, wx.LEFT | wx.RIGHT | wx.TOP, 6)

        back_btn = wx.Button(panel, label=escape_amp(BACK_TO_MAIN_MENU))
        back_btn.Bind(wx.EVT_BUTTON, lambda e: (self.close_window(), app.check_is_menu_settings_open()))
        s.Add(back_btn, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.TOP, 10)

        close_btn = wx.Button(panel, label=escape_amp(CLOSE_WINDOW))
        close_btn.Bind(wx.EVT_BUTTON, lambda e: self.close_window())
        s.Add(close_btn, 0, wx.EXPAND | wx.ALL, 8)

        panel.SetSizer(s)
        outer = wx.BoxSizer(wx.VERTICAL)
        outer.Add(panel, 1, wx.EXPAND)
        self.SetSizer(outer)
        self.Bind(wx.EVT_CLOSE, lambda e: self.close_window())
        _bind_escape_close(self, self.close_window)

    def close_window(self):
        self.app.is_open_menu_advanced_align_options.set(False)
        self.Destroy()


class HelpGuideDialog(wx.Frame):
    """Information Guide with Credits, Resources, License, and Additional Information tabs."""

    def __init__(self, parent, app):
        super().__init__(parent, style=wx.DEFAULT_FRAME_STYLE)
        self.app = app
        _setup_dialog(app, self, "Information Guide", size=(640, 560), min_size=(500, 420))
        app.is_open_menu_help.set(True)
        app.menu_help_close_window = self.close_window

        nb = wx.Notebook(self)
        nb.AddPage(self._build_credits_tab(nb), "Credits")
        nb.AddPage(self._build_resources_tab(nb), "Resources")
        nb.AddPage(self._build_license_tab(nb), escape_amp("Application License & Version Information"))
        nb.AddPage(self._build_bulletin_tab(nb), "Additional Information")

        bottom = wx.BoxSizer(wx.HORIZONTAL)
        ret_btn = wx.Button(self, label="Return to Settings Menu")
        ret_btn.Bind(wx.EVT_BUTTON, lambda e: (self.close_window(), app.check_is_menu_settings_open()))
        close_btn = wx.Button(self, label=escape_amp(CLOSE_WINDOW))
        close_btn.Bind(wx.EVT_BUTTON, lambda e: self.close_window())
        bottom.Add(ret_btn, 0, wx.RIGHT, 8)
        bottom.Add(close_btn, 0)

        outer = wx.BoxSizer(wx.VERTICAL)
        outer.Add(nb, 1, wx.EXPAND)
        outer.Add(bottom, 0, wx.ALL | wx.ALIGN_CENTER_HORIZONTAL, 8)
        self.SetSizer(outer)
        self.Bind(wx.EVT_CLOSE, lambda e: self.close_window())
        _bind_escape_close(self, self.close_window)

    def _build_credits_tab(self, nb):
        panel = _make_scrolled(nb)
        s = wx.BoxSizer(wx.VERTICAL)
        s.Add(_make_title(panel, "Core UVR Developers"), 0, wx.TOP | wx.ALIGN_CENTER_HORIZONTAL, 10)
        if self.app.img_loader.credits_bmp.IsOk():
            sb = wx.StaticBitmap(panel, bitmap=self.app.img_loader.credits_bmp)
            set_accessible_name(sb, "UVR Credits Logo")
            s.Add(sb, 0, wx.ALL | wx.ALIGN_CENTER_HORIZONTAL, 6)
        s.Add(wx.StaticText(panel, label="Anjok07\nAufr33"), 0, wx.ALL | wx.ALIGN_CENTER_HORIZONTAL, 4)
        s.Add(_make_title(panel, "Special Thanks"), 0, wx.TOP | wx.ALIGN_CENTER_HORIZONTAL, 10)

        credits_items = [
            ("Tsurumeso", "https://github.com/tsurumeso/vocal-remover", "Developed the original VR Architecture AI code."),
            ("Kuielab & Woosung Choi", "https://github.com/kuielab", "Developed the original MDX-Net AI code."),
            ("Adefossez & Demucs", "https://github.com/facebookresearch/demucs", "Core developer of Facebook's Demucs Music Source Separation."),
            ("Bas Curtiz", None, "Designed the official UVR logo, icon, banner, splash screen."),
            ("DilanBoskan", None, "Your contributions at the start of this project were essential to the success of UVR. Thank you!"),
            ("Audio Separation and CC Karaoke & Friends Discord Communities", None, "Thank you for the support!"),
        ]
        for name, url, desc in credits_items:
            if url:
                s.Add(make_hyperlink(panel, name, url), 0, wx.TOP | wx.ALIGN_CENTER_HORIZONTAL, 8)
            else:
                lbl = wx.StaticText(panel, label=escape_amp(name))
                f = lbl.GetFont()
                f.MakeBold()
                lbl.SetFont(f)
                s.Add(lbl, 0, wx.TOP | wx.ALIGN_CENTER_HORIZONTAL, 8)
            d = wx.StaticText(panel, label=escape_amp(desc), style=wx.ALIGN_CENTER_HORIZONTAL)
            d.Wrap(520)
            s.Add(d, 0, wx.LEFT | wx.RIGHT | wx.BOTTOM | wx.ALIGN_CENTER_HORIZONTAL, 4)

        panel.SetSizer(s)
        _finish_scrolled(panel)
        return panel

    def _build_resources_tab(self, nb):
        panel = _make_scrolled(nb)
        s = wx.BoxSizer(wx.VERTICAL)
        s.Add(_make_title(panel, "Resources"), 0, wx.ALL | wx.ALIGN_CENTER_HORIZONTAL, 10)

        resources = [
            ("Ultimate Vocal Remover (Official GitHub)", "https://github.com/Anjok07/ultimatevocalremovergui", "You can find updates, report issues, and give us a shout via our official GitHub."),
            ("X-Minus AI", "https://x-minus.pro/ai", "Many of the models provided are also on X-Minus.\nX-Minus benefits users without the computing resources to run the GUI or models locally."),
            ("MVSep", "https://mvsep.com/quality_checker/leaderboard.php", "Some of our models are also on MVSep.\nClick the link above for a list of some of the best settings \nand model combinations recorded by fellow UVR users.\nSpecial thanks to ZFTurbo for all his work on MVSep!"),
            ("FFmpeg", "https://www.wikihow.com/Install-FFmpeg-on-Windows", "UVR relies on FFmpeg for processing non-wav audio files.\nIf you are missing FFmpeg, please see the installation guide via the link provided."),
            ("Rubber Band Library", "https://breakfastquay.com/rubberband/", "UVR uses the Rubber Band library for the sound stretch and pitch shift tool.\nYou can get more information on it via the link provided."),
            ("Matchering", "https://github.com/sergree/matchering", 'UVR uses the Matchering library for the "Matchering" Audio Tool.\nYou can get more information on it via the link provided.'),
            ("Official UVR BMAC", DONATE_LINK_BMAC, "If you wish to support and donate to this project, click the link above!"),
        ]
        for text, url, desc in resources:
            s.Add(make_hyperlink(panel, text, url), 0, wx.TOP | wx.ALIGN_CENTER_HORIZONTAL, 8)
            d = wx.StaticText(panel, label=escape_amp(desc), style=wx.ALIGN_CENTER_HORIZONTAL)
            d.Wrap(520)
            s.Add(d, 0, wx.LEFT | wx.RIGHT | wx.BOTTOM | wx.ALIGN_CENTER_HORIZONTAL, 4)

        panel.SetSizer(s)
        _finish_scrolled(panel)
        return panel

    def _build_license_tab(self, nb):
        panel = wx.Panel(nb)
        s = wx.BoxSizer(wx.VERTICAL)
        s.Add(_make_title(panel, UVR_LIS_INFO_TEXT), 0, wx.ALL | wx.ALIGN_CENTER_HORIZONTAL, 10)
        tc = wx.TextCtrl(
            panel,
            value=LICENSE_TEXT(VERSION, current_patch),
            style=wx.TE_MULTILINE | wx.TE_READONLY | wx.TE_RICH2,
        )
        set_accessible_name(tc, UVR_LIS_INFO_TEXT)
        s.Add(tc, 1, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM, 10)
        panel.SetSizer(s)
        return panel

    def _build_bulletin_tab(self, nb):
        panel = wx.Panel(nb)
        s = wx.BoxSizer(wx.VERTICAL)
        s.Add(_make_title(panel, "Additional Information"), 0, wx.ALL | wx.ALIGN_CENTER_HORIZONTAL, 10)
        content = self.app.bulletin_data or INFO_UNAVAILABLE_TEXT
        tc = wx.TextCtrl(
            panel,
            value=content,
            style=wx.TE_MULTILINE | wx.TE_READONLY | wx.TE_RICH2 | wx.TE_AUTO_URL,
        )
        set_accessible_name(tc, "Additional Information")
        tc.Bind(wx.EVT_TEXT_URL, self._on_text_url)
        s.Add(tc, 1, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM, 10)

        urls = re.findall(r'http[s]?://(?:[a-zA-Z]|[0-9]|[$-_@.&+]|[!*\\(\\),]|(?:%[0-9a-fA-F][0-9a-fA-F]))+', content)
        if urls:
            box = wx.StaticBoxSizer(wx.VERTICAL, panel, label="Links")
            sb = box.GetStaticBox()
            for u in list(dict.fromkeys(urls)):
                box.Add(make_hyperlink(sb, u, u), 0, wx.ALL, 2)
            s.Add(box, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM, 10)

        panel.SetSizer(s)
        return panel

    def _on_text_url(self, event):
        me = getattr(event, 'MouseEvent', None)
        if me is not None and me.LeftUp():
            tc = event.GetEventObject()
            url = tc.GetRange(event.GetURLStart(), event.GetURLEnd())
            if url:
                webbrowser.open_new_tab(url)
        event.Skip()

    def close_window(self):
        self.app.is_open_menu_help.set(False)
        self.Destroy()


class ErrorLogDialog(wx.Frame):
    def __init__(self, parent, app):
        super().__init__(parent, style=wx.DEFAULT_FRAME_STYLE)
        self.app = app
        _setup_dialog(app, self, UVR_ERROR_LOG_TEXT, size=(740, 500), min_size=(500, 360))
        app.is_confirm_error_var.set(False)
        app.is_open_menu_error_log.set(True)
        app.menu_error_log_close_window = self.close_window

        panel = wx.Panel(self)
        s = wx.BoxSizer(wx.VERTICAL)
        s.Add(_make_title(panel, ERROR_CONSOLE_TEXT), 0, wx.ALL | wx.ALIGN_CENTER_HORIZONTAL, 10)

        self.tc = wx.TextCtrl(
            panel,
            value=app.error_log_var.get(),
            style=wx.TE_MULTILINE | wx.TE_READONLY | wx.TE_RICH2,
        )
        set_accessible_name(self.tc, ERROR_CONSOLE_TEXT)
        s.Add(self.tc, 1, wx.EXPAND | wx.LEFT | wx.RIGHT, 10)

        self.copied_lbl = wx.StaticText(panel, label="")
        set_accessible_name(self.copied_lbl, "Copy Status")
        s.Add(self.copied_lbl, 0, wx.ALL | wx.ALIGN_CENTER_HORIZONTAL, 4)

        btn_row = wx.BoxSizer(wx.HORIZONTAL)
        copy_btn = wx.Button(panel, label=escape_amp(COPY_ALL_TEXT_TEXT))
        copy_btn.Bind(wx.EVT_BUTTON, self._copy_all)
        report_btn = wx.Button(panel, label=escape_amp(REPORT_ISSUE_TEXT))
        report_btn.Bind(wx.EVT_BUTTON, lambda e: webbrowser.open_new_tab(ISSUE_LINK))
        back_btn = wx.Button(panel, label=escape_amp(BACK_TO_MAIN_MENU))
        back_btn.Bind(wx.EVT_BUTTON, lambda e: (self.close_window(), app.menu_settings()))
        close_btn = wx.Button(panel, label=escape_amp(CLOSE_WINDOW))
        close_btn.Bind(wx.EVT_BUTTON, lambda e: self.close_window())

        for b in (copy_btn, report_btn, back_btn, close_btn):
            btn_row.Add(b, 0, wx.RIGHT, 6)
        s.Add(btn_row, 0, wx.BOTTOM | wx.ALIGN_CENTER_HORIZONTAL, 10)

        panel.SetSizer(s)
        outer = wx.BoxSizer(wx.VERTICAL)
        outer.Add(panel, 1, wx.EXPAND)
        self.SetSizer(outer)
        self.Bind(wx.EVT_CLOSE, lambda e: self.close_window())
        _bind_escape_close(self, self.close_window)

    def _copy_all(self, _evt):
        copy_to_clipboard(self.tc.GetValue())
        self.copied_lbl.SetLabel(COPIED_TEXT)
        announce(COPIED_TEXT, self.app.GetStatusBar())

    def close_window(self):
        self.app.is_open_menu_error_log.set(False)
        self.Destroy()


class ManualDownloadsDialog(wx.Dialog):
    def __init__(self, parent, app):
        super().__init__(parent, style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
        self.app = app
        _setup_dialog(app, self, MANUAL_DOWNLOADS_TEXT, size=(540, 440), min_size=(420, 340))

        model_data = {}
        if app.is_online and app.online_data:
            model_data = app.online_data
            try:
                with open(DOWNLOAD_MODEL_CACHE, 'w', encoding='utf-8') as f:
                    json.dump(model_data, f)
            except Exception:
                pass
        elif os.path.isfile(DOWNLOAD_MODEL_CACHE):
            with open(DOWNLOAD_MODEL_CACHE, 'r', encoding='utf-8') as f:
                model_data = json.load(f)

        self.vr_download_list = dict(model_data.get("vr_download_list", {}))
        self.mdx_download_list = dict(model_data.get("mdx_download_list", {}))
        self.demucs_download_list = dict(model_data.get("demucs_download_list", {}))
        mdx23 = model_data.get("mdx23c_download_list", model_data.get("mdx23_download_list", {}))
        if isinstance(mdx23, dict):
            self.mdx_download_list.update(mdx23)

        panel = wx.Panel(self)
        s = wx.BoxSizer(wx.VERTICAL)
        s.Add(_make_title(panel, MANUAL_DOWNLOADS_TEXT), 0, wx.ALL | wx.ALIGN_CENTER_HORIZONTAL, 10)

        self.cat_var = StringVar(value='VR Models')
        self.cat_combo = ComboBoxMenu(
            panel,
            textvariable=self.cat_var,
            values=['VR Models', 'MDX-Net Models', 'Demucs Models'],
            command=lambda _v: self._populate_models(),
            name="Model Category",
        )
        _add_labeled_combo(app, panel, s, "Model Category", self.cat_combo)

        self.model_var = StringVar(value=SELECT_MODEL_TEXT)
        self.model_combo = ComboBoxMenu(
            panel,
            textvariable=self.model_var,
            values=[],
            command=lambda _v: self._populate_links(),
            name=SELECT_MODEL_TEXT,
        )
        _add_labeled_combo(app, panel, s, SELECT_MODEL_TEXT, self.model_combo)

        self.links_box = wx.StaticBoxSizer(wx.VERTICAL, panel, label=escape_amp(DOWNLOAD_LINKS_TEXT))
        s.Add(self.links_box, 1, wx.EXPAND | wx.ALL, 10)

        close_btn = wx.Button(panel, label=escape_amp(CLOSE_WINDOW))
        close_btn.Bind(wx.EVT_BUTTON, lambda e: self.EndModal(wx.ID_CLOSE))
        s.Add(close_btn, 0, wx.BOTTOM | wx.ALIGN_CENTER_HORIZONTAL, 10)

        panel.SetSizer(s)
        outer = wx.BoxSizer(wx.VERTICAL)
        outer.Add(panel, 1, wx.EXPAND)
        self.SetSizer(outer)
        _bind_escape_close(self, lambda: self.EndModal(wx.ID_CLOSE))

        self._populate_models()

    def _populate_models(self):
        cat = self.cat_var.get()
        items = []
        if cat == 'VR Models':
            for k, v in self.vr_download_list.items():
                if not os.path.isfile(os.path.join(VR_MODELS_DIR, v)):
                    items.append(k)
        elif cat == 'MDX-Net Models':
            for k, v in self.mdx_download_list.items():
                model_name = list(v.keys())[0] if isinstance(v, dict) and v else str(v)
                if not os.path.isfile(os.path.join(MDX_MODELS_DIR, model_name)):
                    items.append(k)
        else:
            items = list(self.demucs_download_list.keys())

        self.model_combo.set_items(items)
        if items:
            self.model_var.set(items[0])
            self._populate_links()
        else:
            self.model_var.set(NO_NEW_MODELS)
            self._clear_links()

    def _clear_links(self):
        sb = self.links_box.GetStaticBox()
        self.links_box.Clear(delete_windows=True)
        sb.Refresh()

    def _populate_links(self):
        self._clear_links()
        sel = self.model_var.get()
        if not sel or sel in (SELECT_MODEL_TEXT, NO_NEW_MODELS):
            return

        sb = self.links_box.GetStaticBox()
        if VR_ARCH_TYPE in sel and sel in self.vr_download_list:
            entry = self.vr_download_list[sel]
            model_dir = VR_MODELS_DIR
        elif (MDX_ARCH_TYPE in sel or MDX_23_NAME in sel or 'MDX23' in sel) and sel in self.mdx_download_list:
            val = self.mdx_download_list[sel]
            entry = list(val.keys())[0] if isinstance(val, dict) else val
            model_dir = MDX_MODELS_DIR
        elif DEMUCS_ARCH_TYPE in sel and sel in self.demucs_download_list:
            model_dir = DEMUCS_NEWER_REPO_DIR if ('v3' in sel or 'v4' in sel) else DEMUCS_MODELS_DIR
            entry = self.demucs_download_list[sel]
        else:
            return

        if isinstance(entry, dict):
            for idx, url in enumerate(entry.values(), start=1):
                suffix = f" - Item {idx}" if len(entry) >= 2 else ''
                btn = wx.Button(sb, label=f"Open Link to Model{suffix}")
                btn.Bind(wx.EVT_BUTTON, lambda e, u=url: webbrowser.open_new_tab(u))
                self.links_box.Add(btn, 0, wx.EXPAND | wx.ALL, 4)
        else:
            url = f"{NORMAL_REPO}{entry}"
            btn = wx.Button(sb, label=escape_amp(OPEN_LINK_TO_MODEL_TEXT))
            btn.Bind(wx.EVT_BUTTON, lambda e, u=url: webbrowser.open_new_tab(u))
            self.links_box.Add(btn, 0, wx.EXPAND | wx.ALL, 4)

        self.links_box.Add(
            wx.StaticText(sb, label=escape_amp(SELECTED_MODEL_PLACE_PATH_TEXT)),
            0, wx.TOP | wx.LEFT | wx.RIGHT, 6,
        )
        dir_btn = wx.Button(sb, label=escape_amp(OPEN_MODEL_DIRECTORY_TEXT))
        dir_btn.Bind(wx.EVT_BUTTON, lambda e, d=model_dir: OPEN_FILE_func(d))
        self.links_box.Add(dir_btn, 0, wx.EXPAND | wx.ALL, 4)

        self.Layout()


class SaveSettingsDialog(wx.Dialog):
    def __init__(self, parent, app):
        super().__init__(parent, style=wx.DEFAULT_DIALOG_STYLE)
        self.app = app
        _setup_dialog(app, self, SAVE_CURRENT_SETTINGS_TEXT, size=(420, 290), min_size=(380, 250))

        panel = wx.Panel(self)
        s = wx.BoxSizer(wx.VERTICAL)
        s.Add(_make_title(panel, SAVE_CURRENT_SETTINGS_TEXT), 0, wx.ALL | wx.ALIGN_CENTER_HORIZONTAL, 8)
        s.Add(wx.StaticText(panel, label=escape_amp(NAME_SETTINGS_TEXT)), 0, wx.LEFT | wx.RIGHT | wx.TOP, 8)

        self.name_tc = wx.TextCtrl(panel, style=wx.TE_PROCESS_ENTER)
        set_accessible_name(self.name_tc, NAME_SETTINGS_TEXT)
        self.name_tc.Bind(wx.EVT_TEXT_ENTER, lambda e: self._save())
        s.Add(self.name_tc, 0, wx.EXPAND | wx.ALL, 8)

        rules = wx.StaticText(panel, label=escape_amp(ENSEMBLE_INPUT_RULE))
        rules.Wrap(380)
        s.Add(rules, 0, wx.LEFT | wx.RIGHT | wx.BOTTOM, 8)

        self.err_lbl = wx.StaticText(panel, label="")
        s.Add(self.err_lbl, 0, wx.LEFT | wx.RIGHT | wx.BOTTOM, 6)

        row = wx.BoxSizer(wx.HORIZONTAL)
        save_btn = wx.Button(panel, wx.ID_OK, label=escape_amp(SAVE_TEXT))
        save_btn.Bind(wx.EVT_BUTTON, lambda e: self._save())
        cancel_btn = wx.Button(panel, wx.ID_CANCEL, label=escape_amp(CANCEL_TEXT))
        cancel_btn.Bind(wx.EVT_BUTTON, lambda e: self.EndModal(wx.ID_CANCEL))
        row.Add(save_btn, 0, wx.RIGHT, 8)
        row.Add(cancel_btn, 0)
        s.Add(row, 0, wx.BOTTOM | wx.ALIGN_CENTER_HORIZONTAL, 10)

        panel.SetSizer(s)
        outer = wx.BoxSizer(wx.VERTICAL)
        outer.Add(panel, 1, wx.EXPAND)
        self.SetSizer(outer)
        self.name_tc.SetFocus()
        _bind_escape_close(self, lambda: self.EndModal(wx.ID_CANCEL))

    def _save(self):
        val = self.name_tc.GetValue()
        if re.fullmatch(REG_SAVE_INPUT, val) is None or not val.strip():
            self.err_lbl.SetLabel(INVALID_INPUT_E.strip())
            announce(INVALID_INPUT_E.strip(), self.app.GetStatusBar())
            return
        self.app.pop_up_save_current_settings_sub_json_dump(val)
        self.EndModal(wx.ID_OK)


class UpdateConfirmationDialog(wx.Dialog):
    def __init__(self, parent, app):
        super().__init__(parent, style=wx.DEFAULT_DIALOG_STYLE)
        self.app = app
        _setup_dialog(app, self, CONFIRM_UPDATE_TEXT, size=(420, 260), min_size=(360, 220))

        panel = wx.Panel(self)
        s = wx.BoxSizer(wx.VERTICAL)
        s.Add(_make_title(panel, UPDATE_FOUND_TEXT), 0, wx.ALL | wx.ALIGN_CENTER_HORIZONTAL, 10)
        msg = wx.StaticText(panel, label=escape_amp(UPDATE_CONFIRMATION_TEXT), style=wx.ALIGN_CENTER_HORIZONTAL)
        msg.Wrap(380)
        s.Add(msg, 0, wx.ALL | wx.ALIGN_CENTER_HORIZONTAL, 8)

        self.in_app_cb = None
        if is_windows:
            self.in_app_cb = wx.CheckBox(panel, label=escape_amp(DOWNLOAD_UPDATE_IN_APP_TEXT))
            s.Add(self.in_app_cb, 0, wx.BOTTOM | wx.ALIGN_CENTER_HORIZONTAL, 8)

        row = wx.BoxSizer(wx.HORIZONTAL)
        yes_btn = wx.Button(panel, wx.ID_YES, label=escape_amp(YES_TEXT))
        yes_btn.Bind(wx.EVT_BUTTON, lambda e: self._confirm())
        no_btn = wx.Button(panel, wx.ID_NO, label=escape_amp(NO_TEXT))
        no_btn.Bind(wx.EVT_BUTTON, lambda e: self.EndModal(wx.ID_NO))
        row.Add(yes_btn, 0, wx.RIGHT, 8)
        row.Add(no_btn, 0)
        s.Add(row, 0, wx.BOTTOM | wx.ALIGN_CENTER_HORIZONTAL, 10)

        panel.SetSizer(s)
        outer = wx.BoxSizer(wx.VERTICAL)
        outer.Add(panel, 1, wx.EXPAND)
        self.SetSizer(outer)
        _bind_escape_close(self, lambda: self.EndModal(wx.ID_NO))

    def _confirm(self):
        if self.in_app_cb is not None and self.in_app_cb.GetValue():
            self.app.download_item(is_update_app=True)
        else:
            url = self.app.download_update_link_var.get()
            if url:
                webbrowser.open_new_tab(url)
        self.EndModal(wx.ID_YES)


class UserCodeDialog(wx.Dialog):
    def __init__(self, parent, app):
        super().__init__(parent, style=wx.DEFAULT_DIALOG_STYLE)
        self.app = app
        _setup_dialog(app, self, INPUT_CODE_TEXT, size=(420, 380), min_size=(380, 320))
        app.user_code_validation_var.set('')

        panel = wx.Panel(self)
        s = wx.BoxSizer(wx.VERTICAL)
        s.Add(_make_title(panel, USER_DOWNLOAD_CODES_TEXT), 0, wx.ALL | wx.ALIGN_CENTER_HORIZONTAL, 8)
        s.Add(wx.StaticText(panel, label=escape_amp(DOWNLOAD_CODE_TEXT)), 0, wx.LEFT | wx.RIGHT | wx.TOP, 8)

        self.code_tc = _bind_textctrl_var(panel, app.user_code_var, name=DOWNLOAD_CODE_TEXT, style=wx.TE_PROCESS_ENTER)
        self.code_tc.Bind(wx.EVT_TEXT_ENTER, lambda e: self._confirm())
        s.Add(self.code_tc, 0, wx.EXPAND | wx.ALL, 8)

        self.feedback_lbl = wx.StaticText(panel, label="")
        set_accessible_name(self.feedback_lbl, "Code Validation Status")
        s.Add(self.feedback_lbl, 0, wx.ALIGN_CENTER_HORIZONTAL | wx.BOTTOM, 6)

        row = wx.BoxSizer(wx.HORIZONTAL)
        ok_btn = wx.Button(panel, label=escape_amp(CONFIRM_TEXT))
        ok_btn.Bind(wx.EVT_BUTTON, lambda e: self._confirm())
        cancel_btn = wx.Button(panel, label=escape_amp(CANCEL_TEXT))
        cancel_btn.Bind(wx.EVT_BUTTON, lambda e: self.EndModal(wx.ID_CANCEL))
        row.Add(ok_btn, 0, wx.RIGHT, 8)
        row.Add(cancel_btn, 0)
        s.Add(row, 0, wx.BOTTOM | wx.ALIGN_CENTER_HORIZONTAL, 10)

        s.Add(_make_title(panel, SUPPORT_UVR_TEXT), 0, wx.TOP | wx.ALIGN_CENTER_HORIZONTAL, 8)
        sub = wx.StaticText(panel, label=escape_amp(GET_DL_VIP_CODE_TEXT), style=wx.ALIGN_CENTER_HORIZONTAL)
        sub.Wrap(380)
        s.Add(sub, 0, wx.ALL | wx.ALIGN_CENTER_HORIZONTAL, 6)

        pat_btn = wx.Button(panel, label=escape_amp(UVR_PATREON_LINK_TEXT))
        pat_btn.Bind(wx.EVT_BUTTON, lambda e: webbrowser.open_new_tab(DONATE_LINK_PATREON))
        bmac_btn = wx.Button(panel, label=escape_amp(BMAC_UVR_TEXT))
        bmac_btn.Bind(wx.EVT_BUTTON, lambda e: webbrowser.open_new_tab(DONATE_LINK_BMAC))
        s.Add(pat_btn, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM, 6)
        s.Add(bmac_btn, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM, 10)

        panel.SetSizer(s)
        outer = wx.BoxSizer(wx.VERTICAL)
        outer.Add(panel, 1, wx.EXPAND)
        self.SetSizer(outer)
        self.code_tc.SetFocus()
        _bind_escape_close(self, lambda: self.EndModal(wx.ID_CANCEL))

    def _confirm(self):
        def _feedback(text, _is_success):
            self.feedback_lbl.SetLabel(text)
            announce(text, self.app.GetStatusBar())

        self.app.download_validate_code(confirm=True, code_message=_feedback)


class ChangeModelDefaultsDialog(wx.Dialog):
    def __init__(self, parent, app):
        super().__init__(parent, style=wx.DEFAULT_DIALOG_STYLE)
        self.app = app
        _setup_dialog(app, self, CHANGE_MODEL_DEFAULT_TEXT, size=(460, 290), min_size=(380, 240))

        self.sel_var = StringVar(value=NO_MODEL)
        items = [NO_MODEL] + list(app.default_change_model_list)

        panel = wx.Panel(self)
        s = wx.BoxSizer(wx.VERTICAL)
        s.Add(_make_title(panel, CHANGE_MODEL_DEFAULT_TEXT), 0, wx.ALL | wx.ALIGN_CENTER_HORIZONTAL, 10)
        combo = ComboBoxMenu(panel, textvariable=self.sel_var, values=items, name=SELECT_MODEL_TEXT)
        _add_labeled_combo(app, panel, s, SELECT_MODEL_TEXT, combo)

        self.feedback_lbl = wx.StaticText(panel, label="")
        s.Add(self.feedback_lbl, 0, wx.ALL | wx.ALIGN_CENTER_HORIZONTAL, 6)

        chg_btn = wx.Button(panel, label=escape_amp(CHANGE_PARAMETERS_TEXT))
        chg_btn.Bind(wx.EVT_BUTTON, lambda e: self._change())
        del_btn = wx.Button(panel, label=escape_amp(DELETE_PARAMETERS_TEXT))
        del_btn.Bind(wx.EVT_BUTTON, lambda e: self._delete())
        cancel_btn = wx.Button(panel, label=escape_amp(CANCEL_TEXT))
        cancel_btn.Bind(wx.EVT_BUTTON, lambda e: self.EndModal(wx.ID_CANCEL))

        for b in (chg_btn, del_btn, cancel_btn):
            s.Add(b, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM, 6)

        panel.SetSizer(s)
        outer = wx.BoxSizer(wx.VERTICAL)
        outer.Add(panel, 1, wx.EXPAND)
        self.SetSizer(outer)
        _bind_escape_close(self, lambda: self.EndModal(wx.ID_CANCEL))

    def _msg(self, text):
        self.feedback_lbl.SetLabel(text)
        announce(text, self.app.GetStatusBar())

    def _delete(self):
        model_data = self.app.assemble_model_data(
            model=self.sel_var.get(),
            arch_type=ENSEMBLE_CHECK,
            is_change_def=True,
            is_get_hash_dir_only=True,
        )[0]
        hash_file = model_data.model_hash_dir
        if hash_file:
            if os.path.isfile(hash_file):
                os.remove(hash_file)
                self._msg(DEFINED_PARAMETERS_DELETED_TEXT)
            else:
                self._msg(NO_DEFINED_PARAMETERS_FOUND_TEXT)
            self.app.update_checkbox_text()

    def _change(self):
        model_data = self.app.assemble_model_data(
            model=self.sel_var.get(),
            arch_type=ENSEMBLE_CHECK,
            is_change_def=True,
        )[0]
        if model_data.model_status:
            self._msg(MODEL_PARAMETERS_CHANGED_TEXT)
            self.app.update_checkbox_text()


class VocalSplitterDialog(wx.Dialog):
    def __init__(self, parent, app):
        super().__init__(parent, style=wx.DEFAULT_DIALOG_STYLE)
        self.app = app
        _setup_dialog(app, self, VOCAL_SPLIT_OPTIONS_TEXT, size=(460, 420), min_size=(380, 340))

        model_list = app.assemble_model_data(arch_type=KARAOKEE_CHECK, is_dry_check=True)
        if not model_list:
            app.set_vocal_splitter_var.set(NO_MODEL)
        model_list = [NO_MODEL] + model_list

        panel = wx.Panel(self)
        s = wx.BoxSizer(wx.VERTICAL)
        s.Add(_make_title(panel, VOCAL_SPLIT_MODE_OPTIONS_TEXT), 0, wx.ALL | wx.ALIGN_CENTER_HORIZONTAL, 10)

        model_combo = ComboBoxMenu(panel, textvariable=app.set_vocal_splitter_var, values=model_list, name=SELECT_MODEL_TEXT)
        _add_labeled_combo(app, panel, s, SELECT_MODEL_TEXT, model_combo, VOC_SPLIT_MODEL_SELECT_HELP)

        save_inst_cb = _bind_checkbox_var(
            app, panel, SAVE_SPLIT_VOCAL_INSTRUMENTALS_TEXT, app.is_save_inst_set_vocal_splitter_var,
            help_text=IS_VOC_SPLIT_INST_SAVE_SELECT_HELP,
        )

        def _voc_toggle():
            en = bool(app.is_set_vocal_splitter_var.get())
            model_combo.Enable(en)
            save_inst_cb.Enable(en)
            if not en:
                app.is_save_inst_set_vocal_splitter_var.set(False)

        en_voc_cb = _bind_checkbox_var(
            app, panel, ENABLE_VOCAL_SPLIT_MODE_TEXT, app.is_set_vocal_splitter_var,
            command=_voc_toggle, help_text=IS_VOC_SPLIT_MODEL_SELECT_HELP,
        )
        s.Add(save_inst_cb, 0, wx.LEFT | wx.RIGHT | wx.TOP, 8)
        s.Add(en_voc_cb, 0, wx.LEFT | wx.RIGHT | wx.TOP, 6)

        s.Add(_make_title(panel, VOCAL_DEVERB_OPTIONS_TEXT), 0, wx.TOP | wx.ALIGN_CENTER_HORIZONTAL, 14)

        deverb_combo = ComboBoxMenu(
            panel, textvariable=app.deverb_vocal_opt_var, values=list(DEVERB_MAPPER.keys()),
            name=SELECT_VOCAL_TYPE_TO_DEVERB_TEXT,
        )
        _add_labeled_combo(app, panel, s, SELECT_VOCAL_TYPE_TO_DEVERB_TEXT, deverb_combo, IS_DEVERB_OPT_HELP)

        def _deverb_toggle():
            deverb_combo.Enable(bool(app.is_deverb_vocals_var.get()))

        deverb_cb = _bind_checkbox_var(
            app, panel, DEVERB_VOCALS_TEXT, app.is_deverb_vocals_var,
            command=_deverb_toggle, help_text=IS_DEVERB_VOC_HELP,
        )
        s.Add(deverb_cb, 0, wx.LEFT | wx.RIGHT | wx.TOP, 8)

        if not os.path.isfile(DEVERBER_MODEL_PATH):
            app.is_deverb_vocals_var.set(False)
            deverb_cb.Enable(False)
            deverb_combo.Enable(False)

        close_btn = wx.Button(panel, label=escape_amp(CLOSE_WINDOW))
        close_btn.Bind(wx.EVT_BUTTON, lambda e: self.EndModal(wx.ID_CLOSE))
        s.Add(close_btn, 0, wx.ALL | wx.ALIGN_CENTER_HORIZONTAL, 12)

        _voc_toggle()
        _deverb_toggle()

        panel.SetSizer(s)
        outer = wx.BoxSizer(wx.VERTICAL)
        outer.Add(panel, 1, wx.EXPAND)
        self.SetSizer(outer)
        _bind_escape_close(self, lambda: self.EndModal(wx.ID_CLOSE))


class InputStemNameDialog(wx.Dialog):
    def __init__(self, parent, app, stem_var):
        super().__init__(parent, style=wx.DEFAULT_DIALOG_STYLE)
        self.app = app
        self.stem_var = stem_var
        _setup_dialog(app, self, INPUT_UNIQUE_STEM_NAME_TEXT, size=(420, 320), min_size=(360, 260))

        panel = wx.Panel(self)
        s = wx.BoxSizer(wx.VERTICAL)
        s.Add(_make_title(panel, INPUT_STEM_NAME_TEXT), 0, wx.ALL | wx.ALIGN_CENTER_HORIZONTAL, 8)
        s.Add(wx.StaticText(panel, label=escape_amp(STEM_NAME_TEXT)), 0, wx.LEFT | wx.RIGHT | wx.TOP, 8)

        self.stem_combo = wx.ComboBox(panel, value="", choices=list(STEM_SET_MENU_2), style=wx.CB_DROPDOWN)
        set_accessible_name(self.stem_combo, STEM_NAME_TEXT)
        s.Add(self.stem_combo, 0, wx.EXPAND | wx.ALL, 8)

        self.inverse_cb = wx.CheckBox(panel, label=escape_amp(IS_INVERSE_STEM_TEXT))
        s.Add(self.inverse_cb, 0, wx.LEFT | wx.RIGHT | wx.BOTTOM, 8)

        rules = wx.StaticText(panel, label=escape_amp(STEM_INPUT_RULE))
        rules.Wrap(380)
        s.Add(rules, 0, wx.LEFT | wx.RIGHT | wx.BOTTOM, 8)

        self.err_lbl = wx.StaticText(panel, label="")
        s.Add(self.err_lbl, 0, wx.LEFT | wx.RIGHT | wx.BOTTOM, 4)

        row = wx.BoxSizer(wx.HORIZONTAL)
        done_btn = wx.Button(panel, wx.ID_OK, label=escape_amp(DONE_MENU_TEXT))
        done_btn.Bind(wx.EVT_BUTTON, lambda e: self._done())
        cancel_btn = wx.Button(panel, wx.ID_CANCEL, label=escape_amp(CANCEL_TEXT))
        cancel_btn.Bind(wx.EVT_BUTTON, lambda e: self._cancel())
        row.Add(done_btn, 0, wx.RIGHT, 8)
        row.Add(cancel_btn, 0)
        s.Add(row, 0, wx.BOTTOM | wx.ALIGN_CENTER_HORIZONTAL, 10)

        panel.SetSizer(s)
        outer = wx.BoxSizer(wx.VERTICAL)
        outer.Add(panel, 1, wx.EXPAND)
        self.SetSizer(outer)
        self.stem_combo.SetFocus()
        self.Bind(wx.EVT_CLOSE, lambda e: self._cancel())
        _bind_escape_close(self, self._cancel)

    def _done(self):
        val = self.stem_combo.GetValue().strip()
        if not val:
            self.stem_var.set(VOCAL_STEM)
            self.EndModal(wx.ID_CANCEL)
            return
        if re.fullmatch(REG_INPUT_STEM_NAME, val) is None:
            self.err_lbl.SetLabel(INVALID_INPUT_E.strip())
            announce(INVALID_INPUT_E.strip(), self.app.GetStatusBar())
            return
        cap = val.capitalize()
        inv = self.inverse_cb.GetValue()
        if cap == VOCAL_STEM:
            stem_text = INST_STEM if inv else cap
        elif cap == INST_STEM:
            stem_text = VOCAL_STEM if inv else cap
        else:
            stem_text = f"{NO_STEM}{cap}" if inv else cap
        self.stem_var.set(stem_text)
        self.EndModal(wx.ID_OK)

    def _cancel(self):
        self.stem_var.set(VOCAL_STEM)
        self.EndModal(wx.ID_CANCEL)


class MDXModelParamsDialog(wx.Dialog):
    def __init__(self, parent, app, mdx_model_hash, dim_f, dim_t, n_fft, primary_stem, is_ckpt=False):
        super().__init__(parent, style=wx.DEFAULT_DIALOG_STYLE)
        self.app = app
        self.mdx_model_hash = mdx_model_hash
        self.result_params = None
        _setup_dialog(app, self, SPECIFY_PARAMETERS_TEXT, size=(460, 620), min_size=(380, 480))

        self.n_fft_var = StringVar(value=str(n_fft))
        self.dim_f_var = StringVar(value=str(dim_f))
        self.dim_t_var = StringVar(value=str(dim_t))
        self.primary_stem_var = StringVar(value=str(primary_stem))
        self.compensate_var = StringVar(value="1.035")
        self.balance_var = StringVar(value="0")
        self.is_kara_var = BooleanVar(value=False)
        self.is_bv_var = BooleanVar(value=False)

        panel = _make_scrolled(self)
        s = wx.BoxSizer(wx.VERTICAL)
        s.Add(_make_title(panel, SPECIFY_MDX_NET_MODEL_PARAMETERS_TEXT), 0, wx.ALL | wx.ALIGN_CENTER_HORIZONTAL, 10)

        stem_choices = list(STEM_SET_MENU) + [INPUT_STEM_NAME]
        stem_combo = ComboBoxMenu(panel, textvariable=self.primary_stem_var, values=stem_choices, name=PRIMARY_STEM_TEXT)
        _add_labeled_combo(app, panel, s, PRIMARY_STEM_TEXT, stem_combo, SET_STEM_NAME_HELP)

        bal_combo = ComboBoxMenu(panel, textvariable=self.balance_var, values=[str(x) for x in BALANCE_VALUES], name=BALANCE_VALUE_TEXT)
        bal_combo.Enable(False)

        def _toggle_kara():
            if self.is_kara_var.get():
                self.is_bv_var.set(False)
                bal_combo.Enable(False)

        def _toggle_bv():
            if self.is_bv_var.get():
                self.is_kara_var.set(False)
                bal_combo.Enable(True)
            else:
                bal_combo.Enable(False)

        kara_cb = _bind_checkbox_var(app, panel, KARAOKE_MODEL_TEXT, self.is_kara_var, command=_toggle_kara)
        bv_cb = _bind_checkbox_var(app, panel, BV_MODEL_TEXT, self.is_bv_var, command=_toggle_bv)
        s.Add(kara_cb, 0, wx.LEFT | wx.RIGHT | wx.TOP, 8)
        s.Add(bv_cb, 0, wx.LEFT | wx.RIGHT | wx.TOP, 6)
        _add_labeled_combo(app, panel, s, BALANCE_VALUE_TEXT, bal_combo)

        def _on_stem(selection):
            if selection == INPUT_STEM_NAME:
                dlg = InputStemNameDialog(self, app, self.primary_stem_var)
                try:
                    dlg.ShowModal()
                finally:
                    dlg.Destroy()
                selection = self.primary_stem_var.get()
            if selection not in (VOCAL_STEM, INST_STEM):
                bal_combo.Enable(False)
                kara_cb.Enable(False)
                bv_cb.Enable(False)
                self.is_kara_var.set(False)
                self.is_bv_var.set(False)
                self.balance_var.set("0")
            else:
                kara_cb.Enable(True)
                bv_cb.Enable(True)

        stem_combo.set_command(_on_stem)

        dim_t_opt = ComboBoxEditableMenu(
            panel, values=('7', '8'), textvariable=self.dim_t_var, pattern=REG_SHIFTS,
            default=self.dim_t_var.get(), is_stay_disabled=is_ckpt, name='Dim_t', on_invalid=app.notify_invalid_input,
        )
        _add_labeled_combo(app, panel, s, f"Dim_t {MDX_MENU_WAR_TEXT}", dim_t_opt, MDX_DIM_T_SET_HELP)

        dim_f_opt = ComboBoxEditableMenu(
            panel, values=MDX_POP_DIMF, textvariable=self.dim_f_var, pattern=REG_SHIFTS,
            default=self.dim_f_var.get(), is_stay_disabled=is_ckpt, name='Dim_f', on_invalid=app.notify_invalid_input,
        )
        _add_labeled_combo(app, panel, s, f"Dim_f {MDX_MENU_WAR_TEXT}", dim_f_opt, MDX_DIM_F_SET_HELP)

        nfft_opt = ComboBoxEditableMenu(
            panel, values=MDX_POP_NFFT, textvariable=self.n_fft_var, pattern=REG_SHIFTS,
            default=self.n_fft_var.get(), is_stay_disabled=is_ckpt, name='N_FFT Scale', on_invalid=app.notify_invalid_input,
        )
        _add_labeled_combo(app, panel, s, 'N_FFT Scale', nfft_opt, MDX_N_FFT_SCALE_SET_HELP)

        comp_opt = ComboBoxEditableMenu(
            panel, values=('1.035', '1.08'), textvariable=self.compensate_var, pattern=REG_VOL_COMP,
            default=self.compensate_var.get(), name=VOLUME_COMPENSATION_TEXT, on_invalid=app.notify_invalid_input,
        )
        _add_labeled_combo(app, panel, s, VOLUME_COMPENSATION_TEXT, comp_opt, POPUP_COMPENSATE_HELP)

        row = wx.BoxSizer(wx.HORIZONTAL)
        ok_btn = wx.Button(panel, wx.ID_OK, label=escape_amp(CONFIRM_TEXT))
        ok_btn.Bind(wx.EVT_BUTTON, lambda e: self._confirm())
        cancel_btn = wx.Button(panel, wx.ID_CANCEL, label=escape_amp(CANCEL_TEXT))
        cancel_btn.Bind(wx.EVT_BUTTON, lambda e: self.EndModal(wx.ID_CANCEL))
        row.Add(ok_btn, 0, wx.RIGHT, 8)
        row.Add(cancel_btn, 0)
        s.Add(row, 0, wx.ALL | wx.ALIGN_CENTER_HORIZONTAL, 10)

        _on_stem(self.primary_stem_var.get())

        panel.SetSizer(s)
        _finish_scrolled(panel)
        outer = wx.BoxSizer(wx.VERTICAL)
        outer.Add(panel, 1, wx.EXPAND)
        self.SetSizer(outer)
        _bind_escape_close(self, lambda: self.EndModal(wx.ID_CANCEL))

    def _confirm(self):
        params = {
            'compensate': float(self.compensate_var.get()),
            'mdx_dim_f_set': int(self.dim_f_var.get()),
            'mdx_dim_t_set': int(self.dim_t_var.get()),
            'mdx_n_fft_scale_set': int(self.n_fft_var.get()),
            'primary_stem': self.primary_stem_var.get(),
            IS_KARAOKEE: bool(self.is_kara_var.get()),
            IS_BV_MODEL: bool(self.is_bv_var.get()),
            IS_BV_MODEL_REBAL: float(self.balance_var.get()),
        }
        self.result_params = params
        self.app.pop_up_mdx_model_sub_json_dump(params, self.mdx_model_hash)
        self.EndModal(wx.ID_OK)


class MDXCParamDialog(wx.Dialog):
    def __init__(self, parent, app, mdx_model_hash):
        super().__init__(parent, style=wx.DEFAULT_DIALOG_STYLE)
        self.app = app
        self.mdx_model_hash = mdx_model_hash
        self.result_params = None
        _setup_dialog(app, self, CHOOSE_MODEL_PARAM_TEXT, size=(420, 240), min_size=(360, 200))

        params_list = (
            [os.path.splitext(x)[0] for x in os.listdir(MDX_C_CONFIG_PATH) if x.endswith(YAML)]
            if os.path.isdir(MDX_C_CONFIG_PATH) else []
        )
        self.param_var = StringVar(value=NONE_SELECTED)

        panel = wx.Panel(self)
        s = wx.BoxSizer(wx.VERTICAL)
        s.Add(_make_title(panel, MDXNET_C_MODEL_PARAMETERS_TEXT), 0, wx.ALL | wx.ALIGN_CENTER_HORIZONTAL, 10)
        combo = ComboBoxMenu(panel, textvariable=self.param_var, values=params_list, name=SELECT_MODEL_PARAM_TEXT)
        _add_labeled_combo(app, panel, s, SELECT_MODEL_PARAM_TEXT, combo, VR_MODEL_PARAM_HELP)

        row = wx.BoxSizer(wx.HORIZONTAL)
        ok_btn = wx.Button(panel, wx.ID_OK, label=escape_amp(CONFIRM_TEXT))
        ok_btn.Bind(wx.EVT_BUTTON, lambda e: self._confirm())
        cancel_btn = wx.Button(panel, wx.ID_CANCEL, label=escape_amp(CANCEL_TEXT))
        cancel_btn.Bind(wx.EVT_BUTTON, lambda e: self.EndModal(wx.ID_CANCEL))
        row.Add(ok_btn, 0, wx.RIGHT, 8)
        row.Add(cancel_btn, 0)
        s.Add(row, 0, wx.ALL | wx.ALIGN_CENTER_HORIZONTAL, 12)

        panel.SetSizer(s)
        outer = wx.BoxSizer(wx.VERTICAL)
        outer.Add(panel, 1, wx.EXPAND)
        self.SetSizer(outer)
        _bind_escape_close(self, lambda: self.EndModal(wx.ID_CANCEL))

    def _confirm(self):
        if self.param_var.get() == NONE_SELECTED:
            self.app.mdx_model_params = None
            return
        params = {'config_yaml': f"{self.param_var.get()}{YAML}"}
        self.result_params = params
        self.app.pop_up_mdx_model_sub_json_dump(params, self.mdx_model_hash)
        self.EndModal(wx.ID_OK)


class VRModelParamsDialog(wx.Dialog):
    def __init__(self, parent, app, vr_model_hash):
        super().__init__(parent, style=wx.DEFAULT_DIALOG_STYLE)
        self.app = app
        self.vr_model_hash = vr_model_hash
        self.result_params = None
        _setup_dialog(app, self, CHOOSE_MODEL_PARAM_TEXT, size=(460, 620), min_size=(380, 480))

        params_list = (
            [os.path.splitext(x)[0] for x in os.listdir(VR_PARAM_DIR) if x.endswith(JSON)]
            if os.path.isdir(VR_PARAM_DIR) else []
        )
        self.param_var = StringVar(value=NONE_SELECTED)
        self.stem_var = StringVar(value=VOCAL_STEM)
        self.nout_var = StringVar(value='32')
        self.nout_lstm_var = StringVar(value='128')
        self.is_new_var = BooleanVar(value=False)
        self.balance_var = StringVar(value='0')
        self.is_kara_var = BooleanVar(value=False)
        self.is_bv_var = BooleanVar(value=False)

        panel = _make_scrolled(self)
        s = wx.BoxSizer(wx.VERTICAL)
        s.Add(_make_title(panel, SPECIFY_VR_MODEL_PARAMETERS_TEXT), 0, wx.ALL | wx.ALIGN_CENTER_HORIZONTAL, 10)

        stem_choices = list(STEM_SET_MENU) + [INPUT_STEM_NAME]
        stem_combo = ComboBoxMenu(panel, textvariable=self.stem_var, values=stem_choices, name=PRIMARY_STEM_TEXT)
        _add_labeled_combo(app, panel, s, PRIMARY_STEM_TEXT, stem_combo, SET_STEM_NAME_HELP)

        bal_combo = ComboBoxMenu(panel, textvariable=self.balance_var, values=[str(x) for x in BALANCE_VALUES], name=BALANCE_VALUE_TEXT)
        bal_combo.Enable(False)

        nout_opt = ComboBoxEditableMenu(panel, values=NOUT_SEL, textvariable=self.nout_var, pattern=REG_SHIFTS, default='32', name='Out Channels', on_invalid=app.notify_invalid_input)
        nout_lstm_opt = ComboBoxEditableMenu(panel, values=NOUT_LSTM_SEL, textvariable=self.nout_lstm_var, pattern=REG_SHIFTS, default='128', name='Out Channels (LSTM layer)', on_invalid=app.notify_invalid_input)

        def _toggle_new():
            en = bool(self.is_new_var.get())
            nout_opt.Enable(en)
            nout_lstm_opt.Enable(en)

        def _toggle_kara():
            if self.is_kara_var.get():
                self.is_bv_var.set(False)
                bal_combo.Enable(False)

        def _toggle_bv():
            if self.is_bv_var.get():
                self.is_kara_var.set(False)
                bal_combo.Enable(True)
            else:
                bal_combo.Enable(False)

        kara_cb = _bind_checkbox_var(app, panel, KARAOKE_MODEL_TEXT, self.is_kara_var, command=_toggle_kara)
        bv_cb = _bind_checkbox_var(app, panel, BV_MODEL_TEXT, self.is_bv_var, command=_toggle_bv)
        s.Add(kara_cb, 0, wx.LEFT | wx.RIGHT | wx.TOP, 8)
        s.Add(bv_cb, 0, wx.LEFT | wx.RIGHT | wx.TOP, 6)
        _add_labeled_combo(app, panel, s, BALANCE_VALUE_TEXT, bal_combo)

        new_cb = _bind_checkbox_var(app, panel, VR_51_MODEL_TEXT, self.is_new_var, command=_toggle_new)
        s.Add(new_cb, 0, wx.LEFT | wx.RIGHT | wx.TOP, 8)

        _add_labeled_combo(app, panel, s, 'Out Channels', nout_opt)
        _add_labeled_combo(app, panel, s, 'Out Channels (LSTM layer)', nout_lstm_opt)

        param_combo = ComboBoxMenu(panel, textvariable=self.param_var, values=params_list, name=SELECT_MODEL_PARAM_TEXT)
        _add_labeled_combo(app, panel, s, SELECT_MODEL_PARAM_TEXT, param_combo, VR_MODEL_PARAM_HELP)

        def _on_stem(selection):
            if selection == INPUT_STEM_NAME:
                dlg = InputStemNameDialog(self, app, self.stem_var)
                try:
                    dlg.ShowModal()
                finally:
                    dlg.Destroy()
                selection = self.stem_var.get()
            if selection not in (VOCAL_STEM, INST_STEM):
                bal_combo.Enable(False)
                kara_cb.Enable(False)
                bv_cb.Enable(False)
                self.is_kara_var.set(False)
                self.is_bv_var.set(False)
                self.balance_var.set('0')
            else:
                kara_cb.Enable(True)
                bv_cb.Enable(True)

        stem_combo.set_command(_on_stem)

        row = wx.BoxSizer(wx.HORIZONTAL)
        ok_btn = wx.Button(panel, wx.ID_OK, label=escape_amp(CONFIRM_TEXT))
        ok_btn.Bind(wx.EVT_BUTTON, lambda e: self._confirm())
        cancel_btn = wx.Button(panel, wx.ID_CANCEL, label=escape_amp(CANCEL_TEXT))
        cancel_btn.Bind(wx.EVT_BUTTON, lambda e: self.EndModal(wx.ID_CANCEL))
        row.Add(ok_btn, 0, wx.RIGHT, 8)
        row.Add(cancel_btn, 0)
        s.Add(row, 0, wx.ALL | wx.ALIGN_CENTER_HORIZONTAL, 10)

        _toggle_new()
        _on_stem(self.stem_var.get())

        panel.SetSizer(s)
        _finish_scrolled(panel)
        outer = wx.BoxSizer(wx.VERTICAL)
        outer.Add(panel, 1, wx.EXPAND)
        self.SetSizer(outer)
        _bind_escape_close(self, lambda: self.EndModal(wx.ID_CANCEL))

    def _confirm(self):
        if self.param_var.get() == NONE_SELECTED:
            self.app.vr_model_params = None
            self.app.error_dialoge(INVALID_PARAM_MODEL_ERROR)
            return
        params = {
            'vr_model_param': self.param_var.get(),
            'primary_stem': self.stem_var.get(),
            IS_KARAOKEE: bool(self.is_kara_var.get()),
            IS_BV_MODEL: bool(self.is_bv_var.get()),
            IS_BV_MODEL_REBAL: float(self.balance_var.get()),
        }
        if self.is_new_var.get():
            params['nout'] = int(self.nout_var.get())
            params['nout_lstm'] = int(self.nout_lstm_var.get())
        self.result_params = params
        self.app.pop_up_vr_param_sub_json_dump(params, self.vr_model_hash)
        self.EndModal(wx.ID_OK)


class SaveEnsembleDialog(wx.Dialog):
    def __init__(self, parent, app):
        super().__init__(parent, style=wx.DEFAULT_DIALOG_STYLE)
        self.app = app
        _setup_dialog(app, self, SAVE_CURRENT_ENSEMBLE_TEXT, size=(420, 290), min_size=(360, 210))

        panel = wx.Panel(self)
        s = wx.BoxSizer(wx.VERTICAL)
        selected = app.ensemble_listbox_get_all_selected_models()

        if len(selected) <= 1:
            s.Add(_make_title(panel, ENSEMBLE_WARNING_NOT_ENOUGH_SHORT_TEXT), 0, wx.ALL | wx.ALIGN_CENTER_HORIZONTAL, 12)
            s.Add(wx.StaticText(panel, label=escape_amp(ENSEMBLE_WARNING_NOT_ENOUGH_TEXT)), 0, wx.ALL | wx.ALIGN_CENTER_HORIZONTAL, 8)
            ok_btn = wx.Button(panel, wx.ID_OK, label=escape_amp(OK_TEXT))
            ok_btn.Bind(wx.EVT_BUTTON, lambda e: self.EndModal(wx.ID_OK))
            s.Add(ok_btn, 0, wx.ALL | wx.ALIGN_CENTER_HORIZONTAL, 12)
        else:
            s.Add(_make_title(panel, SAVE_CURRENT_ENSEMBLE_TEXT), 0, wx.ALL | wx.ALIGN_CENTER_HORIZONTAL, 8)
            s.Add(wx.StaticText(panel, label=escape_amp(ENSEMBLE_NAME_TEXT)), 0, wx.LEFT | wx.RIGHT | wx.TOP, 8)
            self.name_tc = wx.TextCtrl(panel, style=wx.TE_PROCESS_ENTER)
            set_accessible_name(self.name_tc, ENSEMBLE_NAME_TEXT)
            self.name_tc.Bind(wx.EVT_TEXT_ENTER, lambda e: self._save())
            s.Add(self.name_tc, 0, wx.EXPAND | wx.ALL, 8)

            rules = wx.StaticText(panel, label=escape_amp(ENSEMBLE_INPUT_RULE))
            rules.Wrap(380)
            s.Add(rules, 0, wx.LEFT | wx.RIGHT | wx.BOTTOM, 8)

            self.err_lbl = wx.StaticText(panel, label="")
            s.Add(self.err_lbl, 0, wx.LEFT | wx.RIGHT | wx.BOTTOM, 6)

            row = wx.BoxSizer(wx.HORIZONTAL)
            save_btn = wx.Button(panel, wx.ID_OK, label=escape_amp(SAVE_TEXT))
            save_btn.Bind(wx.EVT_BUTTON, lambda e: self._save())
            cancel_btn = wx.Button(panel, wx.ID_CANCEL, label=escape_amp(CANCEL_TEXT))
            cancel_btn.Bind(wx.EVT_BUTTON, lambda e: self.EndModal(wx.ID_CANCEL))
            row.Add(save_btn, 0, wx.RIGHT, 8)
            row.Add(cancel_btn, 0)
            s.Add(row, 0, wx.BOTTOM | wx.ALIGN_CENTER_HORIZONTAL, 10)
            self.name_tc.SetFocus()

        panel.SetSizer(s)
        outer = wx.BoxSizer(wx.VERTICAL)
        outer.Add(panel, 1, wx.EXPAND)
        self.SetSizer(outer)
        _bind_escape_close(self, lambda: self.EndModal(wx.ID_CANCEL))

    def _save(self):
        val = self.name_tc.GetValue()
        if re.fullmatch(REG_SAVE_INPUT, val) is None or not val.strip():
            self.err_lbl.SetLabel(INVALID_INPUT_E.strip())
            announce(INVALID_INPUT_E.strip(), self.app.GetStatusBar())
            return
        self.app.pop_up_save_ensemble_sub_json_dump(self.app.ensemble_listbox_get_all_selected_models(), val)
        self.EndModal(wx.ID_OK)
