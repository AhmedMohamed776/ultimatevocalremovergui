"""Main wxPython window for Ultimate Vocal Remover (UVR).

Full native-control accessible port of UVR.py keeping all backend logic and original texts intact.
"""

from datetime import datetime
import json
import math
import os
from pathlib import Path
import queue
import re
import shutil
import subprocess
import sys
import time
import traceback
import urllib.request
import webbrowser

import audioread
from kthread import KThread
import librosa
import natsort
import soundfile as sf
import wget
import wx

try:
    import onnx
except Exception:
    onnx = None

try:
    import torch
except Exception:
    torch = None

from gui_data.constants import *
from gui_data.error_handling import error_dialouge, error_text
from gui_data.old_data_check import remove_temps
from wx_gui.accessibility import (
    HelpHintRegistry,
    ImageLoader,
    announce,
    escape_amp,
    run_on_main_sync,
    set_accessible_name,
    set_window_icon,
)
from wx_gui.config import (
    BASE_PATH,
    COMPLETE_CHIME,
    CR_TEXT,
    DEMUCS_MODEL_NAME_SELECT,
    DEMUCS_MODELS_DIR,
    DEMUCS_NEWER_REPO_DIR,
    ENSEMBLE_CACHE_DIR,
    FAIL_CHIME,
    ICON_IMG_PATH,
    MAIN_ICON_IMG_PATH,
    MDX_C_CONFIG_PATH,
    MDX_HASH_DIR,
    MDX_HASH_JSON,
    MDX_MODEL_NAME_SELECT,
    MDX_MODELS_DIR,
    OPEN_FILE_func,
    PREVIOUS_PATCH_WIN,
    SAMPLE_CLIP_PATH,
    SETTINGS_CACHE_DIR,
    SPLASH_DOC,
    VERSION,
    VR_HASH_DIR,
    VR_HASH_JSON,
    VR_MODELS_DIR,
    application_extension,
    clear_gpu_cache,
    close_process,
    cuda_available,
    current_patch,
    extract_stems,
    is_gpu_available,
    is_macos,
    is_windows,
    load_data,
    load_model_hash_data,
    merge_missing_defaults,
    play_chime,
    read_bulliten_text_mac,
    save_data,
    vip_downloads,
    ENSEMBLE_TEMP_PATH,
    SeperateDemucs,
    SeperateMDX,
    SeperateMDXC,
    SeperateVR,
    get_separate_import_error,
)
from wx_gui.dialogs import (
    AdvancedAlignOptionsDialog,
    AdvancedDemucsOptionsDialog,
    AdvancedEnsembleOptionsDialog,
    AdvancedMDXOptionsDialog,
    AdvancedVROptionsDialog,
    BatchDualDialog,
    ChangeModelDefaultsDialog,
    ErrorLogDialog,
    HelpGuideDialog,
    HelpHintDialog,
    ManualDownloadsDialog,
    MDXCParamDialog,
    MDXModelParamsDialog,
    SaveEnsembleDialog,
    SaveSettingsDialog,
    SettingsDialog,
    UpdateConfirmationDialog,
    UserCodeDialog,
    ViewInputsDialog,
    VocalSplitterDialog,
    VRModelParamsDialog,
)
from wx_gui.models import AudioTools, Ensembler, ModelData
from wx_gui.state import BooleanVar, DoubleVar, IntVar, StringVar
from wx_gui.widgets import (
    ComboBoxEditableMenu,
    ComboBoxMenu,
    FileDropHandler,
    ThreadSafeConsole,
)


def _safe_enable(widget, enabled: bool):
    if widget is None:
        return
    try:
        if not widget.IsBeingDeleted():
            widget.Enable(bool(enabled))
    except Exception:
        pass


class MainWindow(wx.Frame):
    """Accessible native wxPython main window preserving all UVR functionality and texts."""

    def __init__(self, initial_data=None):
        super().__init__(
            None,
            title='Ultimate Vocal Remover',
            style=wx.DEFAULT_FRAME_STYLE,
        )
        set_window_icon(self, ICON_IMG_PATH, MAIN_ICON_IMG_PATH, is_windows)

        self.is_windows = is_windows
        self.is_macos = is_macos
        self.is_gpu_available = is_gpu_available
        self.msg_queue = queue.Queue()
        self.img_loader = ImageLoader(BASE_PATH)

        # Placeholders & caches
        self.error_log_var = StringVar(value='')
        self.vr_secondary_model_names = []
        self.mdx_secondary_model_names = []
        self.demucs_secondary_model_names = []
        self.vr_primary_model_names = []
        self.mdx_primary_model_names = []
        self.demucs_primary_model_names = []
        self.vr_cache_source_mapper = {}
        self.mdx_cache_source_mapper = {}
        self.demucs_cache_source_mapper = {}
        self.all_models = []
        self.model_stems_list = ()
        self.saved_model_list = []

        raw_data = initial_data if initial_data is not None else load_data()
        try:
            self.load_saved_vars(raw_data)
        except Exception as e:
            self.error_log_var.set(error_text('Loading Saved Variables', e))
            self.load_saved_vars(DEFAULT_DATA)

        self.help_hints = HelpHintRegistry(self.help_hints_var)
        self.cached_sources_clear()

        self.method_mapper = {
            VR_ARCH_PM: self.vr_model_var,
            MDX_ARCH_TYPE: self.mdx_net_model_var,
            DEMUCS_ARCH_TYPE: self.demucs_model_var,
        }

        self.vr_secondary_model_vars = {
            'voc_inst_secondary_model': self.vr_voc_inst_secondary_model_var,
            'other_secondary_model': self.vr_other_secondary_model_var,
            'bass_secondary_model': self.vr_bass_secondary_model_var,
            'drums_secondary_model': self.vr_drums_secondary_model_var,
            'is_secondary_model_activate': self.vr_is_secondary_model_activate_var,
            'voc_inst_secondary_model_scale': self.vr_voc_inst_secondary_model_scale_var,
            'other_secondary_model_scale': self.vr_other_secondary_model_scale_var,
            'bass_secondary_model_scale': self.vr_bass_secondary_model_scale_var,
            'drums_secondary_model_scale': self.vr_drums_secondary_model_scale_var,
        }
        self.demucs_secondary_model_vars = {
            'voc_inst_secondary_model': self.demucs_voc_inst_secondary_model_var,
            'other_secondary_model': self.demucs_other_secondary_model_var,
            'bass_secondary_model': self.demucs_bass_secondary_model_var,
            'drums_secondary_model': self.demucs_drums_secondary_model_var,
            'is_secondary_model_activate': self.demucs_is_secondary_model_activate_var,
            'voc_inst_secondary_model_scale': self.demucs_voc_inst_secondary_model_scale_var,
            'other_secondary_model_scale': self.demucs_other_secondary_model_scale_var,
            'bass_secondary_model_scale': self.demucs_bass_secondary_model_scale_var,
            'drums_secondary_model_scale': self.demucs_drums_secondary_model_scale_var,
        }
        self.mdx_secondary_model_vars = {
            'voc_inst_secondary_model': self.mdx_voc_inst_secondary_model_var,
            'other_secondary_model': self.mdx_other_secondary_model_var,
            'bass_secondary_model': self.mdx_bass_secondary_model_var,
            'drums_secondary_model': self.mdx_drums_secondary_model_var,
            'is_secondary_model_activate': self.mdx_is_secondary_model_activate_var,
            'voc_inst_secondary_model_scale': self.mdx_voc_inst_secondary_model_scale_var,
            'other_secondary_model_scale': self.mdx_other_secondary_model_scale_var,
            'bass_secondary_model_scale': self.mdx_bass_secondary_model_scale_var,
            'drums_secondary_model_scale': self.mdx_drums_secondary_model_scale_var,
        }

        # Main application vars
        self.progress_bar_main_var = IntVar(value=0)
        self.inputPathsEntry_var = StringVar(value='')
        self.conversion_Button_Text_var = StringVar(value=START_PROCESSING)
        self.chosen_ensemble_var = StringVar(value=CHOOSE_ENSEMBLE_OPTION)
        self.ensemble_main_stem_var = StringVar(value=CHOOSE_STEM_PAIR)
        self.ensemble_type_var = StringVar(value=MAX_MIN)
        self.save_current_settings_var = StringVar(value=SELECT_SAVED_SET)
        self.demucs_stems_var = StringVar(value=ALL_STEMS)
        self.mdxnet_stems_var = StringVar(value=ALL_STEMS)
        self.is_primary_stem_only_Text_var = StringVar(value=f'{PRIMARY_STEM} Only')
        self.is_secondary_stem_only_Text_var = StringVar(value=f'{SECONDARY_STEM} Only')
        self.is_primary_stem_only_Demucs_Text_var = StringVar(value=f'{PRIMARY_STEM} Only')
        self.is_secondary_stem_only_Demucs_Text_var = StringVar(value=f'{SECONDARY_STEM} Only')
        self.scaling_var = DoubleVar(value=1.0)
        self.active_processing_thread = None
        self.verification_thread = None
        self.active_download_thread = None
        self.current_thread = None
        self.is_menu_settings_open = False
        self.settings_window = None
        self.is_root_defined_var = BooleanVar(value=False)
        self.is_check_splash = False

        self.is_open_menu_advanced_vr_options = BooleanVar(value=False)
        self.is_open_menu_advanced_demucs_options = BooleanVar(value=False)
        self.is_open_menu_advanced_mdx_options = BooleanVar(value=False)
        self.is_open_menu_advanced_ensemble_options = BooleanVar(value=False)
        self.is_open_menu_view_inputs = BooleanVar(value=False)
        self.is_open_menu_help = BooleanVar(value=False)
        self.is_open_menu_error_log = BooleanVar(value=False)
        self.is_open_menu_advanced_align_options = BooleanVar(value=False)

        self.menu_advanced_vr_options_close_window = None
        self.menu_advanced_demucs_options_close_window = None
        self.menu_advanced_mdx_options_close_window = None
        self.menu_advanced_ensemble_options_close_window = None
        self.menu_help_close_window = None
        self.menu_error_log_close_window = None
        self.menu_view_inputs_close_window = None
        self.menu_advanced_align_options_close_window = None

        self.mdx_model_params = None
        self.vr_model_params = None
        self.wav_type_set = None
        self.is_online_model_menu = None
        self.is_confirm_error_var = BooleanVar(value=False)
        self.clear_cache_torch = False
        self.vr_hash_MAPPER = load_model_hash_data(VR_HASH_JSON)
        self.mdx_hash_MAPPER = load_model_hash_data(MDX_HASH_JSON)
        self.mdx_name_select_MAPPER = load_model_hash_data(MDX_MODEL_NAME_SELECT)
        self.demucs_name_select_MAPPER = load_model_hash_data(DEMUCS_MODEL_NAME_SELECT)
        self.is_process_stopped = False
        self.iteration = 0
        self.true_model_count = 0
        self.decoded_vip_link = NO_CODE

        # Download Center Vars
        self.online_data = {}
        self.bulletin_data = INFO_UNAVAILABLE_TEXT
        self.is_online = False
        self.lastest_version = ''
        self.vr_download_list = {}
        self.mdx_download_list = {}
        self.demucs_download_list = {}
        self.model_download_demucs_var = StringVar(value='')
        self.model_download_mdx_var = StringVar(value='')
        self.model_download_vr_var = StringVar(value='')
        self.selected_download_var = StringVar(value=NO_MODEL)
        self.select_download_var = StringVar(value='')
        self.download_progress_info_var = StringVar(value='')
        self.download_progress_percent_var = StringVar(value='')
        self.download_progress_bar_var = IntVar(value=0)
        self.download_stop_var = StringVar(value='')
        self.app_update_status_Text_var = StringVar(value=LOADING_VERSION_INFO_TEXT)
        self.app_update_button_Text_var = StringVar(value=CHECK_FOR_UPDATES_TEXT)
        self.user_code_validation_var = StringVar(value='')
        self.download_link_path_var = StringVar(value='')
        self.download_save_path_var = StringVar(value='')
        self.download_update_link_var = StringVar(value='')
        self.download_update_path_var = StringVar(value='')
        self.download_demucs_models_list = []
        self.download_demucs_newer_models = []
        self.download_center_Buttons = ()
        self.download_lists = ()
        self.download_list_vars = ()
        self.refresh_list_Button = None
        self.download_key_Button = None
        self.manual_download_Button = None
        self.download_Button = None
        self.stop_download_Button = None
        self.stop_download_Button_DISABLE = lambda: None
        self.stop_download_Button_ENABLE = lambda: None
        self.disable_tabs = lambda: None
        self.enable_tabs = lambda: None
        self.model_download_vr_Option = None
        self.model_download_mdx_Option = None
        self.model_download_demucs_Option = None
        self.is_download_thread_active = False
        self.is_process_thread_active = False
        self.pre_proc_model_toggle = None
        self.change_state_lambda = None
        self.file_one_sub_var = StringVar(value=FILE_ONE_MAIN_LABEL)
        self.file_two_sub_var = StringVar(value=FILE_TWO_MAIN_LABEL)
        self.cuda_device_list = list(GPU_DEVICE_NUM_OPTS)
        self.opencl_list = list(GPU_DEVICE_NUM_OPTS)

        # Model update caches
        self.last_found_ensembles = None
        self.last_found_settings = None
        self.last_found_models = None
        self.model_data_table = []
        self.ensemble_model_list = ()
        self.default_change_model_list = ()
        self._is_mdx_c_active = False

        # Build UI
        self.CreateStatusBar(1)
        self.SetStatusText(f"Ultimate Vocal Remover {VERSION}")
        self._build_menubar()
        self._build_ui()
        self._bind_traces()
        self._bind_shortcuts()

        # Startup state
        self.SetMinSize((720, 660))
        self.SetSize((780, 740))
        self.Centre()

        self.update_available_models()
        self.update_main_widget_states()
        self.update_button_states()
        self.download_validate_code()
        self.delete_temps(is_start_up=True)
        self.ensemble_listbox_Option.Enable(False)
        self.command_Text.write(f'Ultimate Vocal Remover {VERSION} [{datetime.now().strftime("%Y-%m-%d %H:%M:%S")}]\n')
        sep_err = get_separate_import_error()
        if sep_err is not None:
            self.command_Text.write(f'\nNote: Processing backend failed to load: {sep_err}\n')
        self.update_checkbox_text = lambda: self.selection_action_process_method(self.chosen_process_method_var.get())
        self.check_dual_paths()
        self.fill_gpu_list()

        # Periodic refresh timer replacing tk.after(600, self.update_loop)
        self._timer = wx.Timer(self)
        self.Bind(wx.EVT_TIMER, self._on_timer, self._timer)
        self._timer.Start(600)

        self.Bind(wx.EVT_CLOSE, self._on_close)

        # Defer online check slightly so UI shows instantly
        wx.CallAfter(lambda: self.online_data_refresh(user_refresh=False, is_start_up=True))

    # -- Menu Bar (Keyboard & Screen-Reader First!) --

    def _build_menubar(self):
        mb = wx.MenuBar()

        # File Menu
        file_menu = wx.Menu()
        self._add_menu_item(file_menu, f"{SELECT_INPUT_TEXT}...\tCtrl+O", self.input_select_filedialog)
        self._add_menu_item(file_menu, f"{SELECT_OUTPUT_TEXT}...\tCtrl+Shift+O", self.export_select_filedialog)
        file_menu.AppendSeparator()
        self._add_menu_item(file_menu, f"{SELECTED_INPUTS}\tCtrl+I", lambda: self.check_is_menu_open(INPUTS_MENU))
        self._add_menu_item(file_menu, f"{DUAL_AUDIO_PROCESSING}\tCtrl+B", self.menu_batch_dual)
        file_menu.AppendSeparator()
        self._add_menu_item(file_menu, OPEN_INPUT_DIR_TEXT, self._open_input_dir)
        self._add_menu_item(file_menu, "Open Output Directory", self._open_output_dir)
        self._add_menu_item(file_menu, OPEN_APPLICATION_DIRECTORY_TEXT, lambda: OPEN_FILE_func(BASE_PATH))
        if is_windows:
            self._add_menu_item(file_menu, RESTART_APPLICATION_TEXT, self.restart)
        file_menu.AppendSeparator()
        exit_item = file_menu.Append(wx.ID_EXIT, "Exit\tCtrl+Q")
        self.Bind(wx.EVT_MENU, lambda e: self.Close(), exit_item)
        mb.Append(file_menu, "File")

        # Settings / Options Menu
        opts_menu = wx.Menu()
        self._add_menu_item(opts_menu, f"{SETTINGS_GUIDE_TEXT}\tCtrl+,", self.check_is_menu_settings_open)
        self._add_menu_item(opts_menu, ADDITIONAL_SETTINGS_TEXT, lambda: self.menu_settings(select_tab_2=True))
        self._add_menu_item(opts_menu, f"{DOWNLOAD_CENTER_TEXT}\tCtrl+D", lambda: self.menu_settings(select_tab_3=True))
        opts_menu.AppendSeparator()
        self._add_menu_item(opts_menu, CHANGE_MODEL_DEFAULTS_TEXT, lambda: self.pop_up_change_model_defaults(self))
        self._add_menu_item(opts_menu, VOCAL_SPLITTER_OPTIONS_TEXT, lambda: self.pop_up_set_vocal_splitter(self))
        opts_menu.AppendSeparator()
        self._add_menu_item(opts_menu, f"{SAVE_CURRENT_SETTINGS_TEXT}\tCtrl+S", self.pop_up_save_current_settings)
        self._add_menu_item(opts_menu, RESET_TO_DEFAULT, lambda: self.selection_action_saved_settings(RESET_TO_DEFAULT))
        self._add_menu_item(opts_menu, RESET_ALL_SETTINGS_TO_DEFAULT_TEXT, self.load_to_default_confirm)
        opts_menu.AppendSeparator()
        self._help_hints_menu_item = opts_menu.AppendCheckItem(wx.ID_ANY, escape_amp(ENABLE_HELP_HINTS_TEXT))
        self._help_hints_menu_item.Check(bool(self.help_hints_var.get()))
        self.Bind(wx.EVT_MENU, self._toggle_help_hints_menu, self._help_hints_menu_item)
        self.help_hints_var.trace_add('write', lambda v: self._help_hints_menu_item.Check(bool(v)))
        mb.Append(opts_menu, "Options")

        # Advanced Menu
        adv_menu = wx.Menu()
        self._add_menu_item(adv_menu, ADVANCED_VR_OPTIONS_TEXT, lambda: self.check_is_menu_open(VR_OPTION))
        self._add_menu_item(adv_menu, ADVANCED_MDXNET_OPTIONS_TEXT, lambda: self.check_is_menu_open(MDX_OPTION))
        self._add_menu_item(adv_menu, ADVANCED_DEMUCS_OPTIONS_TEXT, lambda: self.check_is_menu_open(DEMUCS_OPTION))
        self._add_menu_item(adv_menu, ADVANCED_ENSEMBLE_OPTIONS_TEXT, lambda: self.check_is_menu_open(ENSEMBLE_OPTION))
        self._add_menu_item(adv_menu, ADVANCED_ALIGN_TOOL_OPTIONS_TEXT, lambda: self.check_is_menu_open(ALIGNMENT_TOOL))
        adv_menu.AppendSeparator()
        self._add_menu_item(adv_menu, f"VR Arch - {CLEAR_AUTOSET_CACHE_TEXT}", lambda: self.clear_cache(VR_ARCH_TYPE))
        self._add_menu_item(adv_menu, f"MDX-Net - {CLEAR_AUTOSET_CACHE_TEXT}", lambda: self.clear_cache(MDX_ARCH_TYPE))
        adv_menu.AppendSeparator()
        self._add_menu_item(adv_menu, f"VR Arch - {OPEN_MODELS_FOLDER_TEXT}", lambda: OPEN_FILE_func(VR_MODELS_DIR))
        self._add_menu_item(adv_menu, f"MDX-Net - {OPEN_MODELS_FOLDER_TEXT}", lambda: OPEN_FILE_func(MDX_MODELS_DIR))
        self._add_menu_item(adv_menu, f"Demucs - {OPEN_MODELS_FOLDER_TEXT}", lambda: OPEN_FILE_func(DEMUCS_MODELS_DIR))
        mb.Append(adv_menu, "Advanced")

        # Actions Menu
        act_menu = wx.Menu()
        self._add_menu_item(act_menu, f"{START_PROCESSING}\tF5", self.process_initialize)
        self._add_menu_item(act_menu, "Stop Processing / Clear GPU Cache\tCtrl+Shift+S", self.confirm_stop_process)
        act_menu.AppendSeparator()
        self._add_menu_item(act_menu, "Copy Console Output", lambda: self.command_Text.copy_text())
        self._add_menu_item(act_menu, "Select All Console Output", lambda: self.command_Text.select_all_text())
        self._add_menu_item(act_menu, "Clear Console", lambda: self.command_Text.clear())
        mb.Append(act_menu, "Actions")

        # Help Menu
        help_menu = wx.Menu()
        self._add_menu_item(help_menu, "Show Help Hint for Focused Control\tF1", lambda: self.show_focused_help_hint(self))
        self._add_menu_item(help_menu, HELP_OPTION, lambda: self.check_is_menu_open(HELP_OPTION))
        self._add_menu_item(help_menu, f"{ERROR_OPTION}\tCtrl+E", lambda: self.check_is_menu_open(ERROR_OPTION))
        self._add_menu_item(help_menu, MANUAL_DOWNLOADS_TEXT, self.menu_manual_downloads)
        help_menu.AppendSeparator()
        self._add_menu_item(help_menu, UVR_BUY_ME_A_COFFEE_LINK_TEXT, lambda: webbrowser.open_new_tab(DONATE_LINK_BMAC))
        self._add_menu_item(help_menu, UVR_PATREON_LINK_TEXT, lambda: webbrowser.open_new_tab(DONATE_LINK_PATREON))
        self._add_menu_item(help_menu, REPORT_ISSUE_TEXT, lambda: webbrowser.open_new_tab(ISSUE_LINK))
        mb.Append(help_menu, "Help")

        self.SetMenuBar(mb)

    def _add_menu_item(self, menu, label, callback):
        item = menu.Append(wx.ID_ANY, escape_amp(label))
        self.Bind(wx.EVT_MENU, lambda e: callback(), item)
        return item

    def _toggle_help_hints_menu(self, _evt):
        new_val = self._help_hints_menu_item.IsChecked()
        self.help_hints_var.set(new_val)
        self.help_hints.refresh_all(self)

    def _bind_shortcuts(self):
        def _on_char_hook(event):
            if event.GetKeyCode() == wx.WXK_F1:
                self.show_focused_help_hint(self)
            else:
                event.Skip()

        self.Bind(wx.EVT_CHAR_HOOK, _on_char_hook)

    def show_focused_help_hint(self, window):
        focused = wx.Window.FindFocus()
        hint = self.help_hints.get_hint_for(focused)
        if not hint:
            hint = "No help hint is available for the currently focused control."
        dlg = HelpHintDialog(window, self, hint)
        try:
            dlg.ShowModal()
        finally:
            dlg.Destroy()

    # -- Main UI Construction --

    def _build_ui(self):
        self.panel = wx.Panel(self)
        root_sizer = wx.BoxSizer(wx.VERTICAL)

        # Header banner / title
        if self.img_loader.banner_bmp.IsOk():
            banner = wx.StaticBitmap(self.panel, bitmap=self.img_loader.banner_bmp)
            set_accessible_name(banner, "Ultimate Vocal Remover Banner")
            root_sizer.Add(banner, 0, wx.ALL | wx.ALIGN_CENTER_HORIZONTAL, 4)
        else:
            title_lbl = wx.StaticText(self.panel, label="Ultimate Vocal Remover")
            f = title_lbl.GetFont()
            f.SetPointSize(f.GetPointSize() + 4)
            f.MakeBold()
            title_lbl.SetFont(f)
            root_sizer.Add(title_lbl, 0, wx.ALL | wx.ALIGN_CENTER_HORIZONTAL, 6)

        # Input / Output file paths
        paths_box = wx.StaticBoxSizer(wx.VERTICAL, self.panel, label="Paths")
        psb = paths_box.GetStaticBox()
        paths_grid = wx.FlexGridSizer(rows=2, cols=4, vgap=6, hgap=6)
        paths_grid.AddGrowableCol(1, 1)

        # Input Row
        self.filePaths_musicFile_Button = wx.Button(psb, label=escape_amp(SELECT_INPUT_TEXT))
        set_accessible_name(self.filePaths_musicFile_Button, SELECT_INPUT_TEXT)
        self.filePaths_musicFile_Button.Bind(wx.EVT_BUTTON, lambda e: self.input_select_filedialog())
        self.help_hints.register(self.filePaths_musicFile_Button, INPUT_FOLDER_ENTRY_HELP)

        self.filePaths_musicFile_Entry = wx.TextCtrl(psb, value=self.inputPathsEntry_var.get(), style=wx.TE_READONLY)
        set_accessible_name(self.filePaths_musicFile_Entry, "Selected Input Path")
        self.help_hints.register(self.filePaths_musicFile_Entry, INPUT_FOLDER_ENTRY_HELP_2)
        self.filePaths_musicFile_Entry.Bind(wx.EVT_CONTEXT_MENU, self._on_input_context_menu)

        self.view_inputs_Button = wx.Button(psb, label=escape_amp(SELECTED_INPUTS))
        set_accessible_name(self.view_inputs_Button, SELECTED_INPUTS)
        self.view_inputs_Button.Bind(wx.EVT_BUTTON, lambda e: self.check_is_menu_open(INPUTS_MENU))

        self.filePaths_musicFile_Open = wx.Button(psb, label="Open")
        set_accessible_name(self.filePaths_musicFile_Open, OPEN_INPUT_DIR_TEXT)
        if self.img_loader.efile_bmp.IsOk():
            self.filePaths_musicFile_Open.SetBitmap(self.img_loader.efile_bmp)
        self.filePaths_musicFile_Open.Bind(wx.EVT_BUTTON, lambda e: self._open_input_dir())
        self.help_hints.register(self.filePaths_musicFile_Open, INPUT_FOLDER_BUTTON_HELP)

        paths_grid.Add(self.filePaths_musicFile_Button, 0, wx.EXPAND)
        paths_grid.Add(self.filePaths_musicFile_Entry, 1, wx.EXPAND)
        paths_grid.Add(self.view_inputs_Button, 0, wx.EXPAND)
        paths_grid.Add(self.filePaths_musicFile_Open, 0, wx.EXPAND)

        # Output Row
        self.filePaths_saveTo_Button = wx.Button(psb, label=escape_amp(SELECT_OUTPUT_TEXT))
        set_accessible_name(self.filePaths_saveTo_Button, SELECT_OUTPUT_TEXT)
        self.filePaths_saveTo_Button.Bind(wx.EVT_BUTTON, lambda e: self.export_select_filedialog())
        self.help_hints.register(self.filePaths_saveTo_Button, OUTPUT_FOLDER_ENTRY_HELP)

        self.filePaths_saveTo_Entry = wx.TextCtrl(psb, value=self.export_path_var.get(), style=wx.TE_READONLY)
        set_accessible_name(self.filePaths_saveTo_Entry, "Selected Output Directory")

        spacer_btn = wx.StaticText(psb, label="")
        self.filePaths_saveTo_Open = wx.Button(psb, label="Open")
        set_accessible_name(self.filePaths_saveTo_Open, "Open Output Directory")
        if self.img_loader.efile_bmp.IsOk():
            self.filePaths_saveTo_Open.SetBitmap(self.img_loader.efile_bmp)
        self.filePaths_saveTo_Open.Bind(wx.EVT_BUTTON, lambda e: self._open_output_dir())
        self.help_hints.register(self.filePaths_saveTo_Open, OUTPUT_FOLDER_BUTTON_HELP)

        paths_grid.Add(self.filePaths_saveTo_Button, 0, wx.EXPAND)
        paths_grid.Add(self.filePaths_saveTo_Entry, 1, wx.EXPAND)
        paths_grid.Add(spacer_btn, 0)
        paths_grid.Add(self.filePaths_saveTo_Open, 0, wx.EXPAND)

        paths_box.Add(paths_grid, 1, wx.EXPAND | wx.ALL, 6)
        root_sizer.Add(paths_box, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.TOP, 8)

        # Save Format Radio Buttons
        fmt_box = wx.StaticBoxSizer(wx.HORIZONTAL, self.panel, label="Output Format")
        fsb = fmt_box.GetStaticBox()
        self.wav_button = wx.RadioButton(fsb, label=WAV, style=wx.RB_GROUP)
        self.flac_button = wx.RadioButton(fsb, label=FLAC)
        self.mp3_button = wx.RadioButton(fsb, label=MP3)
        self.help_hints.register(self.wav_button, f'{FORMAT_SETTING_HELP}{WAV}')
        self.help_hints.register(self.flac_button, f'{FORMAT_SETTING_HELP}{FLAC}')
        self.help_hints.register(self.mp3_button, f'{FORMAT_SETTING_HELP}{MP3}')
        self.wav_button.Bind(wx.EVT_RADIOBUTTON, lambda e: self.save_format_var.set(WAV))
        self.flac_button.Bind(wx.EVT_RADIOBUTTON, lambda e: self.save_format_var.set(FLAC))
        self.mp3_button.Bind(wx.EVT_RADIOBUTTON, lambda e: self.save_format_var.set(MP3))
        self._sync_format_radios(self.save_format_var.get())
        self.save_format_var.trace_add('write', self._sync_format_radios)

        fmt_box.Add(self.wav_button, 1, wx.ALL, 4)
        fmt_box.Add(self.flac_button, 1, wx.ALL, 4)
        fmt_box.Add(self.mp3_button, 1, wx.ALL, 4)
        root_sizer.Add(fmt_box, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.TOP, 8)

        # Process Method + Dynamic Mode Panels
        self.options_panel = wx.Panel(self.panel)
        opts_sizer = wx.BoxSizer(wx.VERTICAL)

        method_row = wx.BoxSizer(wx.HORIZONTAL)
        pm_lbl = wx.StaticText(self.options_panel, label=escape_amp(CHOOSE_PROC_METHOD_MAIN_LABEL))
        self.chosen_process_method_Option = ComboBoxMenu(
            self.options_panel,
            textvariable=self.chosen_process_method_var,
            values=PROCESS_METHODS,
            command=lambda val: self.selection_action_process_method(val, from_widget=True, is_from_conv_menu=True),
            name=CHOOSE_PROC_METHOD_MAIN_LABEL,
        )
        self.help_hints.register(self.chosen_process_method_Option, CHOSEN_PROCESS_METHOD_HELP, also_label=pm_lbl)
        method_row.Add(pm_lbl, 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, 8)
        method_row.Add(self.chosen_process_method_Option, 1, wx.EXPAND)
        opts_sizer.Add(method_row, 0, wx.EXPAND | wx.ALL, 6)

        # Build the 3-column structured grid for options (only active controls shown)
        cols_sizer = wx.BoxSizer(wx.HORIZONTAL)
        self.col1_sizer = wx.BoxSizer(wx.VERTICAL)
        self.col2_sizer = wx.BoxSizer(wx.VERTICAL)
        self.col3_sizer = wx.BoxSizer(wx.VERTICAL)
        cols_sizer.Add(self.col1_sizer, 1, wx.EXPAND | wx.RIGHT, 8)
        cols_sizer.Add(self.col2_sizer, 1, wx.EXPAND | wx.RIGHT, 8)
        cols_sizer.Add(self.col3_sizer, 1, wx.EXPAND)
        opts_sizer.Add(cols_sizer, 1, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM, 6)

        self._build_option_widgets(self.options_panel)

        self.options_panel.SetSizer(opts_sizer)
        self.options_panel.Bind(wx.EVT_CONTEXT_MENU, self._on_options_context_menu)
        root_sizer.Add(self.options_panel, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.TOP, 4)

        # Action Buttons row
        btn_row = wx.BoxSizer(wx.HORIZONTAL)
        self.conversion_Button = wx.Button(self.panel, label=escape_amp(self.conversion_Button_Text_var.get()))
        set_accessible_name(self.conversion_Button, START_PROCESSING)
        self.conversion_Button.Bind(wx.EVT_BUTTON, lambda e: self.process_initialize())

        self.stop_Button = wx.Button(self.panel, label="Stop")
        set_accessible_name(self.stop_Button, "Stop Processing")
        if self.img_loader.stop_bmp.IsOk():
            self.stop_Button.SetBitmap(self.img_loader.stop_bmp)
        self.stop_Button.Bind(wx.EVT_BUTTON, lambda e: self.confirm_stop_process())
        self.help_hints.register(self.stop_Button, STOP_HELP)

        self.settings_Button = wx.Button(self.panel, label="Settings")
        set_accessible_name(self.settings_Button, SETTINGS_GUIDE_TEXT)
        if self.img_loader.help_bmp.IsOk():
            self.settings_Button.SetBitmap(self.img_loader.help_bmp)
        self.settings_Button.Bind(wx.EVT_BUTTON, lambda e: self.check_is_menu_settings_open())
        self.help_hints.register(self.settings_Button, SETTINGS_HELP)

        btn_row.Add(self.conversion_Button, 1, wx.EXPAND | wx.RIGHT, 6)
        btn_row.Add(self.stop_Button, 0, wx.RIGHT, 6)
        btn_row.Add(self.settings_Button, 0)
        root_sizer.Add(btn_row, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.TOP, 8)

        # Accessible progress bar + readable percentage
        prog_row = wx.BoxSizer(wx.HORIZONTAL)
        self.progressbar = wx.Gauge(self.panel, range=100)
        set_accessible_name(self.progressbar, "Processing Progress")
        self.progress_pct_Label = wx.StaticText(self.panel, label="0%")
        set_accessible_name(self.progress_pct_Label, "Progress Percentage")
        prog_row.Add(self.progressbar, 1, wx.EXPAND | wx.RIGHT, 8)
        prog_row.Add(self.progress_pct_Label, 0, wx.ALIGN_CENTER_VERTICAL)
        root_sizer.Add(prog_row, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.TOP, 8)

        # Output Console
        console_lbl = wx.StaticText(self.panel, label="Output Console")
        root_sizer.Add(console_lbl, 0, wx.LEFT | wx.RIGHT | wx.TOP, 8)
        self.command_Text = ThreadSafeConsole(self.panel, name="Output Console")
        self.help_hints.register(self.command_Text, COMMAND_TEXT_HELP)
        root_sizer.Add(self.command_Text, 1, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM, 8)

        self.panel.SetSizer(root_sizer)

        # Drag & Drop
        self.SetDropTarget(FileDropHandler(lambda paths: self._handle_drop(paths, 'files')))
        self.filePaths_musicFile_Entry.SetDropTarget(FileDropHandler(lambda paths: self._handle_drop(paths, 'files')))
        self.filePaths_saveTo_Button.SetDropTarget(FileDropHandler(lambda paths: self._handle_drop(paths, 'folder')))
        self.filePaths_saveTo_Entry.SetDropTarget(FileDropHandler(lambda paths: self._handle_drop(paths, 'folder')))
        self.fileOne_Entry.SetDropTarget(FileDropHandler(lambda paths: self._handle_drop(paths, FILE_1)))
        self.fileTwo_Entry.SetDropTarget(FileDropHandler(lambda paths: self._handle_drop(paths, FILE_2)))

        # Sync convenience lambdas matching UVR.py
        self.conversion_Button_enable = lambda: wx.CallAfter(
            lambda: (self.conversion_Button_Text_var.set(START_PROCESSING), _safe_enable(self.conversion_Button, True))
        )
        self.conversion_Button_disable = lambda message: wx.CallAfter(
            lambda: (self.conversion_Button_Text_var.set(message), _safe_enable(self.conversion_Button, False))
        )
        self.is_gpu_conversion_Disable = lambda: wx.CallAfter(
            lambda: (_safe_enable(self.is_gpu_conversion_Option, False), self.is_gpu_conversion_var.set(False))
        )
        self.is_gpu_conversion_Enable = lambda: wx.CallAfter(
            lambda: _safe_enable(self.is_gpu_conversion_Option, True)
        )
        self.is_stem_only_Options_Enable = lambda: wx.CallAfter(
            lambda: (_safe_enable(self.is_primary_stem_only_Option, True), _safe_enable(self.is_secondary_stem_only_Option, True))
        )
        self.is_stem_only_Demucs_Options_Enable = lambda: wx.CallAfter(
            lambda: (_safe_enable(self.is_primary_stem_only_Demucs_Option, True), _safe_enable(self.is_secondary_stem_only_Demucs_Option, True))
        )

    def _build_option_widgets(self, p):
        # Helper for checkbox bound to BooleanVar
        def _cb(var, text=None, text_var=None, cmd=None, hint=None):
            init_text = text_var.get() if text_var is not None else (text or "")
            cb = wx.CheckBox(p, label=escape_amp(init_text))
            set_accessible_name(cb, init_text)
            cb.SetValue(bool(var.get()))
            syncing = {'busy': False}

            def _on_v(val):
                if syncing['busy']:
                    return
                syncing['busy'] = True
                try:
                    cb.SetValue(bool(val))
                finally:
                    syncing['busy'] = False

            def _on_chk(_e):
                syncing['busy'] = True
                try:
                    var.set(cb.GetValue())
                finally:
                    syncing['busy'] = False
                if cmd:
                    cmd()

            var.trace_add('write', _on_v)
            cb.Bind(wx.EVT_CHECKBOX, _on_chk)
            if text_var is not None:
                def _on_tv(val):
                    cb.SetLabel(escape_amp(str(val)))
                    set_accessible_name(cb, str(val))
                text_var.trace_add('write', _on_tv)
            if hint:
                self.help_hints.register(cb, hint)
            return cb

        def _lbl(text="", text_var=None):
            init_text = text_var.get() if text_var is not None else text
            l = wx.StaticText(p, label=escape_amp(init_text))
            if text_var is not None:
                text_var.trace_add('write', lambda val: l.SetLabel(escape_amp(str(val))))
            return l

        # Saved Settings (shared non-ensemble)
        self.save_current_settings_Label = _lbl(SELECT_SAVED_SETTINGS_MAIN_LABEL)
        self.save_current_settings_Option = ComboBoxMenu(
            p, textvariable=self.save_current_settings_var,
            command=lambda val: self.selection_action_saved_settings(val),
            name=SELECT_SAVED_SETTINGS_MAIN_LABEL,
        )
        self.help_hints.register(self.save_current_settings_Option, SAVE_CURRENT_SETTINGS_HELP, also_label=self.save_current_settings_Label)

        # MDX-Net
        self.mdx_net_model_Label = _lbl(CHOOSE_MDX_MODEL_MAIN_LABEL)
        self.mdx_net_model_Option = ComboBoxMenu(
            p, textvariable=self.mdx_net_model_var,
            command=lambda val: self.selection_action(val, self.mdx_net_model_var, is_mdx_net=True),
            name=CHOOSE_MDX_MODEL_MAIN_LABEL,
        )
        self.help_hints.register(self.mdx_net_model_Option, CHOOSE_MODEL_HELP, also_label=self.mdx_net_model_Label)

        self.overlap_mdx_Label = _lbl('OVERLAP')
        self.overlap_mdx_Option = ComboBoxEditableMenu(
            p, values=MDX_OVERLAP, textvariable=self.overlap_mdx_var,
            pattern=REG_OVERLAP, default=MDX_OVERLAP, name='OVERLAP', on_invalid=self.notify_invalid_input,
        )
        self.overlap_mdx23_Option = ComboBoxEditableMenu(
            p, values=MDX23_OVERLAP, textvariable=self.overlap_mdx23_var,
            pattern=REG_OVERLAP23, default="8", name='OVERLAP MDX23', on_invalid=self.notify_invalid_input,
        )
        self.help_hints.register(self.overlap_mdx_Option, MDX_OVERLAP_HELP, also_label=self.overlap_mdx_Label)
        self.help_hints.register(self.overlap_mdx23_Option, OVERLAP_23_HELP)

        self.mdxnet_stems_Label = _lbl(CHOOSE_STEMS_MAIN_LABEL)
        self.mdxnet_stems_Option = ComboBoxMenu(
            p, textvariable=self.mdxnet_stems_var, values=(ALL_STEMS,),
            command=lambda val: self.update_stem_checkbox_labels(val),
            name=CHOOSE_STEMS_MAIN_LABEL,
        )
        self.help_hints.register(self.mdxnet_stems_Option, DEMUCS_STEMS_HELP, also_label=self.mdxnet_stems_Label)

        self.mdx_segment_size_Label = _lbl(SEGMENT_MDX_MAIN_LABEL)
        self.mdx_segment_size_Option = ComboBoxEditableMenu(
            p, values=MDX_SEGMENTS, textvariable=self.mdx_segment_size_var,
            pattern=REG_MDX_SEG, default="256", name=SEGMENT_MDX_MAIN_LABEL, on_invalid=self.notify_invalid_input,
        )
        self.help_hints.register(self.mdx_segment_size_Option, MDX_SEGMENT_SIZE_HELP, also_label=self.mdx_segment_size_Label)

        # VR Arch
        self.vr_model_Label = _lbl(SELECT_VR_MODEL_MAIN_LABEL)
        self.vr_model_Option = ComboBoxMenu(
            p, textvariable=self.vr_model_var,
            command=lambda val: self.selection_action(val, self.vr_model_var),
            name=SELECT_VR_MODEL_MAIN_LABEL,
        )
        self.help_hints.register(self.vr_model_Option, CHOOSE_MODEL_HELP, also_label=self.vr_model_Label)

        self.window_size_Label = _lbl(WINDOW_SIZE_MAIN_LABEL)
        self.window_size_Option = ComboBoxEditableMenu(
            p, values=VR_WINDOW, textvariable=self.window_size_var,
            pattern=REG_WINDOW, default=VR_WINDOW[1], name=WINDOW_SIZE_MAIN_LABEL, on_invalid=self.notify_invalid_input,
        )
        self.help_hints.register(self.window_size_Option, WINDOW_SIZE_HELP, also_label=self.window_size_Label)

        self.aggression_setting_Label = _lbl(AGGRESSION_SETTING_MAIN_LABEL)
        self.aggression_setting_Option = ComboBoxEditableMenu(
            p, values=VR_AGGRESSION, textvariable=self.aggression_setting_var,
            pattern=REG_AGGRESSION, default=VR_AGGRESSION[5], name=AGGRESSION_SETTING_MAIN_LABEL, on_invalid=self.notify_invalid_input,
        )
        self.help_hints.register(self.aggression_setting_Option, AGGRESSION_SETTING_HELP, also_label=self.aggression_setting_Label)

        # Demucs
        self.demucs_model_Label = _lbl(CHOOSE_DEMUCS_MODEL_MAIN_LABEL)
        self.demucs_model_Option = ComboBoxMenu(
            p, textvariable=self.demucs_model_var,
            command=lambda val: self.selection_action(val, self.demucs_model_var),
            name=CHOOSE_DEMUCS_MODEL_MAIN_LABEL,
        )
        self.help_hints.register(self.demucs_model_Option, CHOOSE_MODEL_HELP, also_label=self.demucs_model_Label)

        self.demucs_stems_Label = _lbl(CHOOSE_STEMS_MAIN_LABEL)
        self.demucs_stems_Option = ComboBoxMenu(
            p, textvariable=self.demucs_stems_var, values=DEMUCS_4_STEM_OPTIONS,
            command=lambda val: self.update_stem_checkbox_labels(val, demucs=True),
            name=CHOOSE_STEMS_MAIN_LABEL,
        )
        self.help_hints.register(self.demucs_stems_Option, DEMUCS_STEMS_HELP, also_label=self.demucs_stems_Label)

        self.segment_Label = _lbl(CHOOSE_SEGMENT_MAIN_LABEL)
        self.segment_Option = ComboBoxEditableMenu(
            p, values=DEMUCS_SEGMENTS, textvariable=self.segment_var,
            pattern=REG_SEGMENTS, default=DEMUCS_SEGMENTS, name=CHOOSE_SEGMENT_MAIN_LABEL, on_invalid=self.notify_invalid_input,
        )
        self.help_hints.register(self.segment_Option, SEGMENT_HELP, also_label=self.segment_Label)

        self.is_primary_stem_only_Demucs_Option = _cb(
            self.is_primary_stem_only_Demucs_var,
            text_var=self.is_primary_stem_only_Demucs_Text_var,
            cmd=self._toggle_primary_demucs,
            hint=SAVE_STEM_ONLY_HELP,
        )
        self.is_secondary_stem_only_Demucs_Option = _cb(
            self.is_secondary_stem_only_Demucs_var,
            text_var=self.is_secondary_stem_only_Demucs_Text_var,
            cmd=self._toggle_secondary_demucs,
            hint=SAVE_STEM_ONLY_HELP,
        )

        # Ensemble Mode
        self.chosen_ensemble_Label = _lbl(ENSEMBLE_OPTIONS_MAIN_LABEL)
        self.chosen_ensemble_Option = ComboBoxMenu(
            p, textvariable=self.chosen_ensemble_var,
            command=lambda val: self.selection_action_chosen_ensemble(val),
            name=ENSEMBLE_OPTIONS_MAIN_LABEL,
        )
        self.help_hints.register(self.chosen_ensemble_Option, CHOSEN_ENSEMBLE_HELP, also_label=self.chosen_ensemble_Label)

        self.ensemble_main_stem_Label = _lbl(CHOOSE_MAIN_PAIR_MAIN_LABEL)
        self.ensemble_main_stem_Option = ComboBoxMenu(
            p, textvariable=self.ensemble_main_stem_var, values=ENSEMBLE_MAIN_STEM,
            command=lambda val: self.selection_action_ensemble_stems(val),
            name=CHOOSE_MAIN_PAIR_MAIN_LABEL,
        )
        self.help_hints.register(self.ensemble_main_stem_Option, ENSEMBLE_MAIN_STEM_HELP, also_label=self.ensemble_main_stem_Label)

        self.ensemble_type_Label = _lbl(CHOOSE_ENSEMBLE_ALGORITHM_MAIN_LABEL)
        self.ensemble_type_Option = ComboBoxMenu(
            p, textvariable=self.ensemble_type_var, values=ENSEMBLE_TYPE,
            name=CHOOSE_ENSEMBLE_ALGORITHM_MAIN_LABEL,
        )
        self.help_hints.register(self.ensemble_type_Option, ENSEMBLE_TYPE_HELP, also_label=self.ensemble_type_Label)

        self.ensemble_listbox_Label = _lbl(AVAILABLE_MODELS_MAIN_LABEL)
        self.ensemble_listbox_Option = wx.ListBox(p, style=wx.LB_MULTIPLE | wx.LB_HSCROLL, size=(-1, 130))
        set_accessible_name(self.ensemble_listbox_Option, AVAILABLE_MODELS_MAIN_LABEL)
        self.ensemble_listbox_Option.Bind(
            wx.EVT_LISTBOX,
            lambda e: self.chosen_ensemble_var.set(CHOOSE_ENSEMBLE_OPTION),
        )
        self.help_hints.register(self.ensemble_listbox_Option, ENSEMBLE_LISTBOX_HELP, also_label=self.ensemble_listbox_Label)

        # Audio Tools
        self.chosen_audio_tool_Label = _lbl(CHOOSE_AUDIO_TOOLS_MAIN_LABEL)
        self.chosen_audio_tool_Option = ComboBoxMenu(
            p, textvariable=self.chosen_audio_tool_var, values=AUDIO_TOOL_OPTIONS,
            command=lambda _val: self.update_main_widget_states(),
            name=CHOOSE_AUDIO_TOOLS_MAIN_LABEL,
        )
        self.help_hints.register(self.chosen_audio_tool_Option, AUDIO_TOOLS_HELP, also_label=self.chosen_audio_tool_Label)

        self.choose_algorithm_Label = _lbl(CHOOSE_MANUAL_ALGORITHM_MAIN_LABEL)
        self.choose_algorithm_Option = ComboBoxMenu(
            p, textvariable=self.choose_algorithm_var, values=MANUAL_ENSEMBLE_OPTIONS,
            name=CHOOSE_MANUAL_ALGORITHM_MAIN_LABEL,
        )

        self.time_stretch_rate_Label = _lbl(CHOOSE_RATE_MAIN_LABEL)
        self.time_stretch_rate_Option = ComboBoxEditableMenu(
            p, values=TIME_PITCH, textvariable=self.time_stretch_rate_var,
            pattern=REG_TIME, default=TIME_PITCH, name=CHOOSE_RATE_MAIN_LABEL, on_invalid=self.notify_invalid_input,
        )

        self.pitch_rate_Label = _lbl(CHOOSE_SEMITONES_MAIN_LABEL)
        self.pitch_rate_Option = ComboBoxEditableMenu(
            p, values=TIME_PITCH, textvariable=self.pitch_rate_var,
            pattern=REG_PITCH, default=TIME_PITCH, name=CHOOSE_SEMITONES_MAIN_LABEL, on_invalid=self.notify_invalid_input,
        )

        self.is_time_correction_Option = _cb(self.is_time_correction_var, text=TIME_CORRECTION_TEXT, hint=IS_TIME_CORRECTION_HELP)
        self.is_wav_ensemble_Option = _cb(self.is_wav_ensemble_var, text=ENSEMBLE_WAVFORMS_TEXT, hint=IS_WAV_ENSEMBLE_HELP)

        # Dual inputs (Align / Matchering)
        self.fileOne_Label = _lbl(text_var=self.file_one_sub_var)
        self.fileOne_Entry = wx.TextCtrl(p, value=self.fileOneEntry_var.get(), style=wx.TE_READONLY)
        set_accessible_name(self.fileOne_Entry, self.file_one_sub_var.get())
        self.fileOne_Entry.Bind(wx.EVT_CONTEXT_MENU, lambda e: self._dual_context_menu(True))
        self.help_hints.register(self.fileOne_Entry, INPUT_SEC_FIELDS_HELP)
        self.fileOne_Browse = wx.Button(p, label=escape_amp(CHOOSE_INPUT_TEXT))
        self.fileOne_Browse.Bind(wx.EVT_BUTTON, lambda e: self.select_audiofile(is_primary=True))
        self.fileOne_Open = wx.Button(p, label="Open")
        set_accessible_name(self.fileOne_Open, f"{OPEN_INPUT_DIR_TEXT} 1")
        if self.img_loader.efile_bmp.IsOk():
            self.fileOne_Open.SetBitmap(self.img_loader.efile_bmp)
        self.fileOne_Open.Bind(wx.EVT_BUTTON, lambda e: self._open_dual_dir(True))
        self.help_hints.register(self.fileOne_Open, INPUT_FOLDER_BUTTON_HELP)

        self.fileTwo_Label = _lbl(text_var=self.file_two_sub_var)
        self.fileTwo_Entry = wx.TextCtrl(p, value=self.fileTwoEntry_var.get(), style=wx.TE_READONLY)
        set_accessible_name(self.fileTwo_Entry, self.file_two_sub_var.get())
        self.fileTwo_Entry.Bind(wx.EVT_CONTEXT_MENU, lambda e: self._dual_context_menu(False))
        self.help_hints.register(self.fileTwo_Entry, INPUT_SEC_FIELDS_HELP)
        self.fileTwo_Browse = wx.Button(p, label=escape_amp(CHOOSE_INPUT_TEXT))
        self.fileTwo_Browse.Bind(wx.EVT_BUTTON, lambda e: self.select_audiofile(is_primary=False))
        self.fileTwo_Open = wx.Button(p, label="Open")
        set_accessible_name(self.fileTwo_Open, f"{OPEN_INPUT_DIR_TEXT} 2")
        if self.img_loader.efile_bmp.IsOk():
            self.fileTwo_Open.SetBitmap(self.img_loader.efile_bmp)
        self.fileTwo_Open.Bind(wx.EVT_BUTTON, lambda e: self._open_dual_dir(False))
        self.help_hints.register(self.fileTwo_Open, INPUT_FOLDER_BUTTON_HELP)

        self.dual_batch_Button = wx.Button(p, label=escape_amp(BATCH_PROCESS_MENU_TEXT))
        self.dual_batch_Button.Bind(wx.EVT_BUTTON, lambda e: self.menu_batch_dual())

        self.time_window_Label = _lbl(TIME_WINDOW_MAIN_LABEL)
        self.time_window_Option = ComboBoxMenu(p, textvariable=self.time_window_var, values=tuple(TIME_WINDOW_MAPPER.keys()), name=TIME_WINDOW_MAIN_LABEL)
        self.help_hints.register(self.time_window_Option, TIME_WINDOW_ALIGN_HELP, also_label=self.time_window_Label)

        self.intro_analysis_Label = _lbl(INTRO_ANALYSIS_MAIN_LABEL)
        self.intro_analysis_Option = ComboBoxMenu(p, textvariable=self.intro_analysis_var, values=tuple(INTRO_MAPPER.keys()), name=INTRO_ANALYSIS_MAIN_LABEL)
        self.help_hints.register(self.intro_analysis_Option, INTRO_ANALYSIS_ALIGN_HELP, also_label=self.intro_analysis_Label)

        self.db_analysis_Label = _lbl(VOLUME_ADJUSTMENT_MAIN_LABEL)
        self.db_analysis_Option = ComboBoxMenu(p, textvariable=self.db_analysis_var, values=tuple(VOLUME_MAPPER.keys()), name=VOLUME_ADJUSTMENT_MAIN_LABEL)
        self.help_hints.register(self.db_analysis_Option, VOLUME_ANALYSIS_ALIGN_HELP, also_label=self.db_analysis_Label)

        self.wav_type_set_Label = _lbl(WAVE_TYPE_TEXT)
        self.wav_type_set_Option = ComboBoxMenu(p, textvariable=self.wav_type_set_var, values=WAV_TYPE, name=WAVE_TYPE_TEXT)

        # Shared checkboxes
        self.is_gpu_conversion_Option = _cb(self.is_gpu_conversion_var, text=GPU_CONVERSION_MAIN_LABEL, hint=IS_GPU_CONVERSION_HELP)
        self.is_primary_stem_only_Option = _cb(
            self.is_primary_stem_only_var, text_var=self.is_primary_stem_only_Text_var,
            cmd=self._toggle_primary_stem, hint=SAVE_STEM_ONLY_HELP,
        )
        self.is_secondary_stem_only_Option = _cb(
            self.is_secondary_stem_only_var, text_var=self.is_secondary_stem_only_Text_var,
            cmd=self._toggle_secondary_stem, hint=SAVE_STEM_ONLY_HELP,
        )
        self.model_sample_mode_Option = _cb(
            self.model_sample_mode_var, text_var=self.model_sample_mode_duration_checkbox_var,
            hint=MODEL_SAMPLE_MODE_HELP,
        )

        # Sync dual labels accessible names
        self.file_one_sub_var.trace_add('write', lambda v: set_accessible_name(self.fileOne_Entry, v))
        self.file_two_sub_var.trace_add('write', lambda v: set_accessible_name(self.fileTwo_Entry, v))

        self.GUI_LIST = (
            self.vr_model_Label, self.vr_model_Option,
            self.aggression_setting_Label, self.aggression_setting_Option,
            self.window_size_Label, self.window_size_Option,
            self.demucs_model_Label, self.demucs_model_Option,
            self.demucs_stems_Label, self.demucs_stems_Option,
            self.segment_Label, self.segment_Option,
            self.mdx_net_model_Label, self.mdx_net_model_Option,
            self.overlap_mdx_Label, self.overlap_mdx_Option, self.overlap_mdx23_Option,
            self.mdxnet_stems_Label, self.mdxnet_stems_Option,
            self.mdx_segment_size_Label, self.mdx_segment_size_Option,
            self.chosen_ensemble_Label, self.chosen_ensemble_Option,
            self.save_current_settings_Label, self.save_current_settings_Option,
            self.ensemble_main_stem_Label, self.ensemble_main_stem_Option,
            self.ensemble_type_Label, self.ensemble_type_Option,
            self.ensemble_listbox_Label, self.ensemble_listbox_Option,
            self.chosen_audio_tool_Label, self.chosen_audio_tool_Option,
            self.choose_algorithm_Label, self.choose_algorithm_Option,
            self.time_stretch_rate_Label, self.time_stretch_rate_Option,
            self.wav_type_set_Label, self.wav_type_set_Option,
            self.pitch_rate_Label, self.pitch_rate_Option,
            self.fileOne_Label, self.fileOne_Entry, self.fileOne_Browse, self.fileOne_Open,
            self.fileTwo_Label, self.fileTwo_Entry, self.fileTwo_Browse, self.fileTwo_Open,
            self.dual_batch_Button,
            self.intro_analysis_Label, self.intro_analysis_Option,
            self.time_window_Label, self.time_window_Option,
            self.db_analysis_Label, self.db_analysis_Option,
            self.is_gpu_conversion_Option,
            self.is_primary_stem_only_Option, self.is_secondary_stem_only_Option,
            self.is_primary_stem_only_Demucs_Option, self.is_secondary_stem_only_Demucs_Option,
            self.model_sample_mode_Option,
            self.is_time_correction_Option, self.is_wav_ensemble_Option,
        )

    def _bind_traces(self):
        self.inputPathsEntry_var.trace_add('write', lambda v: self.filePaths_musicFile_Entry.SetValue(str(v)))
        self.export_path_var.trace_add('write', lambda v: self.filePaths_saveTo_Entry.SetValue(str(v)))
        self.fileOneEntry_var.trace_add('write', lambda v: self.fileOne_Entry.SetValue(str(v)))
        self.fileTwoEntry_var.trace_add('write', lambda v: self.fileTwo_Entry.SetValue(str(v)))
        self.conversion_Button_Text_var.trace_add(
            'write', lambda v: (self.conversion_Button.SetLabel(escape_amp(str(v))), set_accessible_name(self.conversion_Button, str(v)))
        )
        self.progress_bar_main_var.trace_add('write', self._on_progress_changed)

        refresh_vars = (
            self.mdx_net_model_var,
            self.vr_model_var,
            self.demucs_model_var,
            self.is_chunk_demucs_var,
            self.is_chunk_mdxnet_var,
            self.model_download_demucs_var,
            self.model_download_mdx_var,
            self.model_download_vr_var,
            self.select_download_var,
            self.chosen_process_method_var,
            self.ensemble_main_stem_var,
        )
        for var in refresh_vars:
            var.trace_add('write', lambda *args: self.update_button_states())

    def _on_progress_changed(self, value):
        try:
            pct = max(0, min(100, int(value)))
        except Exception:
            pct = 0
        self.progressbar.SetValue(pct)
        self.progress_pct_Label.SetLabel(f"{pct}%")

    def _sync_format_radios(self, fmt):
        if fmt == WAV:
            self.wav_button.SetValue(True)
        elif fmt == FLAC:
            self.flac_button.SetValue(True)
        elif fmt == MP3:
            self.mp3_button.SetValue(True)

    def _toggle_primary_stem(self):
        if self.is_primary_stem_only_var.get():
            self.is_secondary_stem_only_var.set(False)
        else:
            _safe_enable(self.is_secondary_stem_only_Option, True)

    def _toggle_secondary_stem(self):
        if self.is_secondary_stem_only_var.get():
            self.is_primary_stem_only_var.set(False)
        else:
            _safe_enable(self.is_primary_stem_only_Option, True)

    def _toggle_primary_demucs(self):
        if self.is_primary_stem_only_Demucs_var.get():
            self.is_secondary_stem_only_Demucs_var.set(False)
        else:
            _safe_enable(self.is_secondary_stem_only_Demucs_Option, True)

    def _toggle_secondary_demucs(self):
        if self.is_secondary_stem_only_Demucs_var.get():
            self.is_primary_stem_only_Demucs_var.set(False)
        else:
            _safe_enable(self.is_primary_stem_only_Demucs_Option, True)

    # -- Dynamic layout update (strict Tab order & zero off-screen hiding!) --

    def update_main_widget_states(self):
        def _clear_sizer(sz):
            sz.Clear(delete_windows=False)

        def _show(sz, widget, proportion=0, flag=wx.EXPAND | wx.TOP, border=4):
            widget.Show()
            sz.Add(widget, proportion, flag, border)

        _clear_sizer(self.col1_sizer)
        _clear_sizer(self.col2_sizer)
        _clear_sizer(self.col3_sizer)

        for widget in self.GUI_LIST:
            widget.Hide()

        pm = self.chosen_process_method_var.get()
        tool = self.chosen_audio_tool_var.get()

        if pm == MDX_ARCH_TYPE:
            _show(self.col1_sizer, self.mdx_net_model_Label)
            _show(self.col1_sizer, self.mdx_net_model_Option, 0, wx.EXPAND | wx.TOP, 2)
            if self._is_mdx_c_active:
                _show(self.col2_sizer, self.mdxnet_stems_Label)
                _show(self.col2_sizer, self.mdxnet_stems_Option, 0, wx.EXPAND | wx.TOP, 2)
                _show(self.col3_sizer, self.overlap_mdx_Label)
                _show(self.col3_sizer, self.overlap_mdx23_Option, 0, wx.EXPAND | wx.TOP, 2)
            else:
                _show(self.col2_sizer, self.mdx_segment_size_Label)
                _show(self.col2_sizer, self.mdx_segment_size_Option, 0, wx.EXPAND | wx.TOP, 2)
                _show(self.col3_sizer, self.overlap_mdx_Label)
                _show(self.col3_sizer, self.overlap_mdx_Option, 0, wx.EXPAND | wx.TOP, 2)

            _show(self.col2_sizer, self.is_gpu_conversion_Option, 0, wx.TOP, 8)
            _show(self.col2_sizer, self.is_primary_stem_only_Option, 0, wx.TOP, 4)
            _show(self.col2_sizer, self.is_secondary_stem_only_Option, 0, wx.TOP, 4)
            _show(self.col2_sizer, self.model_sample_mode_Option, 0, wx.TOP, 4)
            _show(self.col3_sizer, self.save_current_settings_Label, 0, wx.TOP, 10)
            _show(self.col3_sizer, self.save_current_settings_Option, 0, wx.EXPAND | wx.TOP, 2)

        elif pm == VR_ARCH_PM:
            _show(self.col1_sizer, self.vr_model_Label)
            _show(self.col1_sizer, self.vr_model_Option, 0, wx.EXPAND | wx.TOP, 2)
            _show(self.col2_sizer, self.window_size_Label)
            _show(self.col2_sizer, self.window_size_Option, 0, wx.EXPAND | wx.TOP, 2)
            _show(self.col3_sizer, self.aggression_setting_Label)
            _show(self.col3_sizer, self.aggression_setting_Option, 0, wx.EXPAND | wx.TOP, 2)
            _show(self.col2_sizer, self.is_gpu_conversion_Option, 0, wx.TOP, 8)
            _show(self.col2_sizer, self.is_primary_stem_only_Option, 0, wx.TOP, 4)
            _show(self.col2_sizer, self.is_secondary_stem_only_Option, 0, wx.TOP, 4)
            _show(self.col2_sizer, self.model_sample_mode_Option, 0, wx.TOP, 4)
            _show(self.col3_sizer, self.save_current_settings_Label, 0, wx.TOP, 10)
            _show(self.col3_sizer, self.save_current_settings_Option, 0, wx.EXPAND | wx.TOP, 2)

        elif pm == DEMUCS_ARCH_TYPE:
            _show(self.col1_sizer, self.demucs_model_Label)
            _show(self.col1_sizer, self.demucs_model_Option, 0, wx.EXPAND | wx.TOP, 2)
            _show(self.col2_sizer, self.demucs_stems_Label)
            _show(self.col2_sizer, self.demucs_stems_Option, 0, wx.EXPAND | wx.TOP, 2)
            _show(self.col3_sizer, self.segment_Label)
            _show(self.col3_sizer, self.segment_Option, 0, wx.EXPAND | wx.TOP, 2)
            _show(self.col2_sizer, self.is_gpu_conversion_Option, 0, wx.TOP, 8)
            _show(self.col2_sizer, self.is_primary_stem_only_Demucs_Option, 0, wx.TOP, 4)
            _show(self.col2_sizer, self.is_secondary_stem_only_Demucs_Option, 0, wx.TOP, 4)
            _show(self.col2_sizer, self.model_sample_mode_Option, 0, wx.TOP, 4)
            _show(self.col3_sizer, self.save_current_settings_Label, 0, wx.TOP, 10)
            _show(self.col3_sizer, self.save_current_settings_Option, 0, wx.EXPAND | wx.TOP, 2)

        elif pm == ENSEMBLE_MODE:
            _show(self.col1_sizer, self.chosen_ensemble_Label)
            _show(self.col1_sizer, self.chosen_ensemble_Option, 0, wx.EXPAND | wx.TOP, 2)
            _show(self.col2_sizer, self.ensemble_main_stem_Label)
            _show(self.col2_sizer, self.ensemble_main_stem_Option, 0, wx.EXPAND | wx.TOP, 2)
            _show(self.col2_sizer, self.is_gpu_conversion_Option, 0, wx.TOP, 8)
            _show(self.col2_sizer, self.is_primary_stem_only_Option, 0, wx.TOP, 4)
            _show(self.col2_sizer, self.is_secondary_stem_only_Option, 0, wx.TOP, 4)
            _show(self.col2_sizer, self.model_sample_mode_Option, 0, wx.TOP, 4)
            _show(self.col3_sizer, self.ensemble_type_Label)
            _show(self.col3_sizer, self.ensemble_type_Option, 0, wx.EXPAND | wx.TOP, 2)
            _show(self.col3_sizer, self.ensemble_listbox_Label, 0, wx.TOP, 6)
            _show(self.col3_sizer, self.ensemble_listbox_Option, 1, wx.EXPAND | wx.TOP, 2)

        elif pm == AUDIO_TOOLS:
            _show(self.col1_sizer, self.chosen_audio_tool_Label)
            _show(self.col1_sizer, self.chosen_audio_tool_Option, 0, wx.EXPAND | wx.TOP, 2)

            if tool == ALIGN_INPUTS:
                self.file_one_sub_var.set(FILE_ONE_MAIN_LABEL)
                self.file_two_sub_var.set(FILE_TWO_MAIN_LABEL)
            elif tool == MATCH_INPUTS:
                self.file_one_sub_var.set(FILE_ONE_MATCH_MAIN_LABEL)
                self.file_two_sub_var.set(FILE_TWO_MATCH_MAIN_LABEL)

            if tool == MANUAL_ENSEMBLE:
                _show(self.col2_sizer, self.choose_algorithm_Label)
                _show(self.col2_sizer, self.choose_algorithm_Option, 0, wx.EXPAND | wx.TOP, 2)
                _show(self.col2_sizer, self.is_wav_ensemble_Option, 0, wx.TOP, 8)
            elif tool == TIME_STRETCH:
                _show(self.col2_sizer, self.time_stretch_rate_Label)
                _show(self.col2_sizer, self.time_stretch_rate_Option, 0, wx.EXPAND | wx.TOP, 2)
                _show(self.col2_sizer, self.model_sample_mode_Option, 0, wx.TOP, 8)
            elif tool == CHANGE_PITCH:
                _show(self.col2_sizer, self.pitch_rate_Label)
                _show(self.col2_sizer, self.pitch_rate_Option, 0, wx.EXPAND | wx.TOP, 2)
                _show(self.col2_sizer, self.is_time_correction_Option, 0, wx.TOP, 8)
                _show(self.col2_sizer, self.model_sample_mode_Option, 0, wx.TOP, 4)
            elif tool in (ALIGN_INPUTS, MATCH_INPUTS):
                _show(self.col2_sizer, self.fileOne_Label)
                _show(self.col2_sizer, self.fileOne_Entry, 0, wx.EXPAND | wx.TOP, 2)
                _show(self.col2_sizer, self.fileOne_Browse, 0, wx.EXPAND | wx.TOP, 2)
                _show(self.col2_sizer, self.fileOne_Open, 0, wx.EXPAND | wx.TOP, 2)
                _show(self.col3_sizer, self.fileTwo_Label)
                _show(self.col3_sizer, self.fileTwo_Entry, 0, wx.EXPAND | wx.TOP, 2)
                _show(self.col3_sizer, self.fileTwo_Browse, 0, wx.EXPAND | wx.TOP, 2)
                _show(self.col3_sizer, self.fileTwo_Open, 0, wx.EXPAND | wx.TOP, 2)
                _show(self.col1_sizer, self.dual_batch_Button, 0, wx.EXPAND | wx.TOP, 8)

                if tool == ALIGN_INPUTS:
                    _show(self.col2_sizer, self.time_window_Label, 0, wx.TOP, 6)
                    _show(self.col2_sizer, self.time_window_Option, 0, wx.EXPAND | wx.TOP, 2)
                    _show(self.col3_sizer, self.intro_analysis_Label, 0, wx.TOP, 6)
                    _show(self.col3_sizer, self.intro_analysis_Option, 0, wx.EXPAND | wx.TOP, 2)
                    _show(self.col1_sizer, self.db_analysis_Label, 0, wx.TOP, 6)
                    _show(self.col1_sizer, self.db_analysis_Option, 0, wx.EXPAND | wx.TOP, 2)
                else:
                    _show(self.col2_sizer, self.wav_type_set_Label, 0, wx.TOP, 6)
                    _show(self.col2_sizer, self.wav_type_set_Option, 0, wx.EXPAND | wx.TOP, 2)

        if not self.is_gpu_available:
            self.is_gpu_conversion_Disable()

        # Keep native OS Tab order strictly matching column 1 -> column 2 -> column 3
        prev_ctrl = self.chosen_process_method_Option
        for sz in (self.col1_sizer, self.col2_sizer, self.col3_sizer):
            for item in sz.GetChildren() if hasattr(sz, 'GetChildren') else ():
                win = item.GetWindow()
                if win is not None and hasattr(win, 'MoveAfterInTabOrder'):
                    try:
                        win.MoveAfterInTabOrder(prev_ctrl)
                        prev_ctrl = win
                    except Exception:
                        pass

        self.options_panel.Layout()
        self.panel.Layout()
        self.update_inputPaths()

    def update_main_widget_states_mdx(self):
        if self.mdx_net_model_var.get() != DOWNLOAD_MORE:
            self.update_main_widget_states()

    # -- Context Menus --

    def _on_input_context_menu(self, _evt):
        menu = wx.Menu()
        item = menu.Append(wx.ID_ANY, 'See All Inputs')
        self.Bind(wx.EVT_MENU, lambda e: self.check_is_menu_open(INPUTS_MENU), item)
        self.PopupMenu(menu)
        menu.Destroy()

    def _dual_context_menu(self, is_primary: bool):
        input_path = self.fileOneEntry_Full_var.get() if is_primary else self.fileTwoEntry_Full_var.get()
        menu = wx.Menu()
        i1 = menu.Append(wx.ID_ANY, CHOOSE_INPUT_TEXT)
        self.Bind(wx.EVT_MENU, lambda e: self.select_audiofile(is_primary=is_primary), i1)
        if input_path and os.path.isdir(os.path.dirname(input_path)):
            i2 = menu.Append(wx.ID_ANY, OPEN_INPUT_DIR_TEXT)
            self.Bind(wx.EVT_MENU, lambda e: OPEN_FILE_func(os.path.dirname(input_path)), i2)
        i3 = menu.Append(wx.ID_ANY, BATCH_PROCESS_MENU_TEXT)
        self.Bind(wx.EVT_MENU, lambda e: self.menu_batch_dual(), i3)
        self.PopupMenu(menu)
        menu.Destroy()

    def _on_options_context_menu(self, _evt):
        menu = wx.Menu()
        current_method = self.chosen_process_method_var.get()
        if current_method == AUDIO_TOOLS and self.chosen_audio_tool_var.get() == ALIGN_INPUTS:
            item = menu.Append(wx.ID_ANY, 'Advanced Align Tool Settings')
            self.Bind(wx.EVT_MENU, lambda e: self.check_is_menu_open(ALIGNMENT_TOOL), item)
        else:
            settings_map = {
                ENSEMBLE_MODE: ('Advanced Ensemble Mode Settings', ENSEMBLE_OPTION),
                VR_ARCH_PM: (f'Advanced {VR_ARCH_PM} Settings', VR_OPTION),
                MDX_ARCH_TYPE: (f'Advanced {MDX_ARCH_TYPE} Settings', MDX_OPTION),
                DEMUCS_ARCH_TYPE: (f'Advanced {DEMUCS_ARCH_TYPE} Settings', DEMUCS_OPTION),
            }
            if current_method in settings_map:
                lbl, key = settings_map[current_method]
                item = menu.Append(wx.ID_ANY, lbl)
                self.Bind(wx.EVT_MENU, lambda e, k=key: self.check_is_menu_open(k), item)

        if not self.is_menu_settings_open:
            item_add = menu.Append(wx.ID_ANY, 'Additional Settings')
            self.Bind(wx.EVT_MENU, lambda e: self.menu_settings(select_tab_2=True), item_add)

        hints_lbl = 'Disable Help Hints' if self.help_hints_var.get() else 'Enable Help Hints'
        item_hints = menu.Append(wx.ID_ANY, hints_lbl)
        self.Bind(wx.EVT_MENU, lambda e: (self.help_hints_var.set(not self.help_hints_var.get()), self.help_hints.refresh_all(self)), item_hints)

        if self.error_log_var.get():
            item_err = menu.Append(wx.ID_ANY, 'Error Log')
            self.Bind(wx.EVT_MENU, lambda e: self.check_is_menu_open(ERROR_OPTION), item_err)

        self.PopupMenu(menu)
        menu.Destroy()

    # -- Helper Actions --

    def notify_invalid_input(self, msg=None):
        text = msg or INVALID_INPUT_E.strip()
        announce(text, self.GetStatusBar(), interrupt=True)

    def _open_input_dir(self):
        if self.inputPaths and os.path.isdir(os.path.dirname(self.inputPaths[0])):
            OPEN_FILE_func(os.path.dirname(self.inputPaths[0]))
        else:
            self.error_dialoge(INVALID_INPUT)

    def _open_output_dir(self):
        export_dir = self.export_path_var.get()
        if export_dir and os.path.isdir(export_dir):
            OPEN_FILE_func(Path(export_dir))
        else:
            self.error_dialoge(INVALID_EXPORT)

    def _open_dual_dir(self, is_primary: bool):
        p = self.fileOneEntry_Full_var.get() if is_primary else self.fileTwoEntry_Full_var.get()
        if p and os.path.isdir(os.path.dirname(p)):
            OPEN_FILE_func(os.path.dirname(p))
        else:
            self.error_dialoge(INVALID_INPUT)

    def _handle_drop(self, paths, accept_mode='files'):
        if accept_mode == 'folder':
            folder = paths[0]
            if not os.path.isdir(folder):
                self.error_dialoge(INVALID_FOLDER_ERROR_TEXT)
                return
            self.export_path_var.set(folder)
        elif accept_mode == 'files':
            self.inputPaths = tuple(paths)
            self.process_input_selections()
            self.update_inputPaths()
        elif accept_mode in (FILE_1, FILE_2):
            if len(paths) >= 2:
                self.select_audiofile(paths[0], is_primary=True)
                self.select_audiofile(paths[1], is_primary=False)
                self.DualBatch_inputPaths = []
                self.check_dual_paths()
            elif len(paths) == 1:
                self.select_audiofile(paths[0], is_primary=(accept_mode == FILE_1))

    # -- Thread-safe dialog helpers (called from worker threads like ModelData / process_end) --

    def ask_yes_no_threadsafe(self, title: str, message: str) -> bool:
        def _ask():
            dlg = wx.MessageDialog(self, message, title, wx.YES_NO | wx.ICON_QUESTION)
            try:
                return dlg.ShowModal() == wx.ID_YES
            finally:
                dlg.Destroy()

        return bool(run_on_main_sync(_ask))

    def message_box(self, message):
        return self.ask_yes_no_threadsafe(message[0], message[1])

    def error_dialoge(self, message):
        def _show():
            dlg = wx.MessageDialog(self, str(message[1]), str(message[0]), wx.OK | wx.ICON_ERROR)
            try:
                dlg.ShowModal()
            finally:
                dlg.Destroy()

        run_on_main_sync(_show)

    def request_vr_param_popup(self, vr_model_hash):
        def _show():
            self.vr_model_params = None
            dlg = VRModelParamsDialog(self, self, vr_model_hash)
            try:
                dlg.ShowModal()
            finally:
                dlg.Destroy()
            return self.vr_model_params

        return run_on_main_sync(_show)

    def request_mdx_param_popup(self, mdx_model_hash, model_path):
        is_compatible = True
        is_ckpt = False
        primary_stem = VOCAL_STEM
        dim_f = 0
        dim_t = 0
        n_fft = '6144'
        err_obj = None

        try:
            if model_path.endswith(ONNX):
                if onnx is None:
                    raise ImportError("onnx package is not installed.")
                model = onnx.load(model_path)
                model_shapes = [[d.dim_value for d in _input.type.tensor_type.shape.dim] for _input in model.graph.input][0]
                dim_f = model_shapes[2]
                dim_t = int(math.log(model_shapes[3], 2))
                n_fft = '6144'
            elif model_path.endswith(CKPT):
                is_ckpt = True
                if torch is None:
                    raise ImportError("torch package is not installed.")
                model_params = torch.load(model_path, map_location=lambda storage, loc: storage)
                model_params = model_params['hyper_parameters']
                dim_f = model_params['dim_f']
                dim_t = int(math.log(model_params['dim_t'], 2))
                n_fft = model_params['n_fft']
                for stem in STEM_SET_MENU:
                    if model_params['target_name'] == stem.lower():
                        primary_stem = INST_STEM if model_params['target_name'] == OTHER_STEM.lower() else stem
        except Exception as e:
            is_compatible = False
            err_obj = e

        def _show():
            self.mdx_model_params = None
            if not is_compatible:
                if is_ckpt:
                    dlg = MDXCParamDialog(self, self, mdx_model_hash)
                    try:
                        dlg.ShowModal()
                    finally:
                        dlg.Destroy()
                else:
                    self.error_dialoge(INVALID_ONNX_MODEL_ERROR)
                    if err_obj is not None:
                        self.error_log_var.set(error_text('MDX-Net Model Settings', err_obj))
                return self.mdx_model_params

            dlg = MDXModelParamsDialog(self, self, mdx_model_hash, dim_f, dim_t, n_fft, primary_stem, is_ckpt=is_ckpt)
            try:
                dlg.ShowModal()
            finally:
                dlg.Destroy()
            return self.mdx_model_params

        return run_on_main_sync(_show)

    # -- File Dialogs --

    def show_file_dialog(self, text='Select Audio files', dialoge_type=None):
        if dialoge_type == CHOOSE_EXPORT_FIR:
            default_dir = self.export_path_var.get() if os.path.isdir(self.export_path_var.get()) else ""
            dlg = wx.DirDialog(self, message='Select Folder', defaultPath=default_dir, style=wx.DD_DEFAULT_STYLE)
            try:
                if dlg.ShowModal() == wx.ID_OK:
                    return dlg.GetPath()
                return ""
            finally:
                dlg.Destroy()

        style = wx.FD_OPEN | wx.FD_FILE_MUST_EXIST
        default_dir = ""
        if dialoge_type == MAIN_MULTIPLE_FILE:
            style |= wx.FD_MULTIPLE
            if self.lastDir and os.path.isdir(self.lastDir):
                default_dir = self.lastDir
        elif dialoge_type == MULTIPLE_FILE:
            style |= wx.FD_MULTIPLE

        dlg = wx.FileDialog(self, message=text, defaultDir=default_dir, style=style)
        try:
            if dlg.ShowModal() == wx.ID_OK:
                if style & wx.FD_MULTIPLE:
                    paths = dlg.GetPaths()
                    if paths:
                        self.lastDir = os.path.dirname(paths[0])
                    return tuple(paths)
                return dlg.GetPath()
            return () if (style & wx.FD_MULTIPLE) else ""
        finally:
            dlg.Destroy()

    def input_select_filedialog(self):
        if self.lastDir is not None and not os.path.isdir(self.lastDir):
            self.lastDir = None
        paths = self.show_file_dialog(dialoge_type=MAIN_MULTIPLE_FILE)
        if paths:
            self.inputPaths = paths
            self.process_input_selections()
            self.update_inputPaths()

    def export_select_filedialog(self):
        path = self.show_file_dialog(dialoge_type=CHOOSE_EXPORT_FIR)
        if path:
            self.export_path_var.set(path)
            return path
        return None

    def update_inputPaths(self):
        if self.inputPaths:
            if len(self.inputPaths) == 1:
                text = self.inputPaths[0]
            else:
                count = len(self.inputPaths) - 1
                file_text = 'file' if len(self.inputPaths) == 2 else 'files'
                text = f"{self.inputPaths[0]}, +{count} {file_text}"
        else:
            text = ''
        self.inputPathsEntry_var.set(text)

    def select_audiofile(self, path=None, is_primary=True):
        if is_primary:
            fp_var, fb_var, fp2_var, fb2_var = (
                self.fileOneEntry_Full_var, self.fileOneEntry_var,
                self.fileTwoEntry_Full_var, self.fileTwoEntry_var,
            )
        else:
            fp_var, fb_var, fp2_var, fb2_var = (
                self.fileTwoEntry_Full_var, self.fileTwoEntry_var,
                self.fileOneEntry_Full_var, self.fileOneEntry_var,
            )
        if not path:
            path = self.show_file_dialog(text='Select Audio file', dialoge_type=SINGLE_FILE)
        if path:
            fp_var.set(path)
            fb_var.set(os.path.basename(path))
            if BATCH_MODE_DUAL in fp2_var.get():
                fp2_var.set("")
                fb2_var.set("")
            self.DualBatch_inputPaths = []
            self.check_dual_paths()

    # -- Ensemble Listbox Helpers --

    def ensemble_listbox_get_all_selected_models(self):
        return [self.ensemble_listbox_Option.GetString(i) for i in self.ensemble_listbox_Option.GetSelections()]

    def ensemble_listbox_select_from_indexs(self, indexes):
        for i in indexes:
            if 0 <= i < self.ensemble_listbox_Option.GetCount():
                self.ensemble_listbox_Option.SetSelection(i)

    def ensemble_listbox_clear_and_insert_new(self, model_ensemble_updated):
        self.ensemble_listbox_Option.Set(list(model_ensemble_updated))

    def ensemble_listbox_get_indexes_for_files(self, updated, selected):
        return [updated.index(model) for model in selected if model in updated]

    # -- Secondary Window Openers --

    def check_is_menu_settings_open(self):
        if not self.is_menu_settings_open:
            self.menu_settings()
        elif self.settings_window is not None:
            self.settings_window.Raise()

    def check_is_menu_open(self, menu):
        try:
            menu_mapping = {
                VR_OPTION: (self.is_open_menu_advanced_vr_options, self.menu_advanced_vr_options, self.menu_advanced_vr_options_close_window),
                DEMUCS_OPTION: (self.is_open_menu_advanced_demucs_options, self.menu_advanced_demucs_options, self.menu_advanced_demucs_options_close_window),
                MDX_OPTION: (self.is_open_menu_advanced_mdx_options, self.menu_advanced_mdx_options, self.menu_advanced_mdx_options_close_window),
                ENSEMBLE_OPTION: (self.is_open_menu_advanced_ensemble_options, self.menu_advanced_ensemble_options, self.menu_advanced_ensemble_options_close_window),
                HELP_OPTION: (self.is_open_menu_help, self.menu_help, self.menu_help_close_window),
                ERROR_OPTION: (self.is_open_menu_error_log, self.menu_error_log, self.menu_error_log_close_window),
                INPUTS_MENU: (self.is_open_menu_view_inputs, self.menu_view_inputs, self.menu_view_inputs_close_window),
                ALIGNMENT_TOOL: (self.is_open_menu_advanced_align_options, self.menu_advanced_align_options, self.menu_advanced_align_options_close_window),
            }
            entry = menu_mapping.get(menu)
            if not entry:
                return
            is_open, open_method, close_method = entry
            if is_open and is_open.get() and close_method:
                try:
                    close_method()
                except Exception:
                    pass
            open_method()
        except Exception as e:
            self.error_log_var.set(error_text(str(menu), e))

    def menu_view_inputs(self):
        dlg = ViewInputsDialog(self, self)
        try:
            dlg.ShowModal()
        finally:
            if dlg:
                dlg.Destroy()

    def menu_batch_dual(self):
        dlg = BatchDualDialog(self, self)
        try:
            dlg.ShowModal()
        finally:
            dlg.Destroy()

    def menu_settings(self, select_tab_2=False, select_tab_3=False):
        win = SettingsDialog(self, self, select_tab_2=select_tab_2, select_tab_3=select_tab_3)
        win.Show()

    def menu_advanced_vr_options(self):
        AdvancedVROptionsDialog(self, self).Show()

    def menu_advanced_demucs_options(self):
        AdvancedDemucsOptionsDialog(self, self).Show()

    def menu_advanced_mdx_options(self):
        AdvancedMDXOptionsDialog(self, self).Show()

    def menu_advanced_ensemble_options(self):
        AdvancedEnsembleOptionsDialog(self, self).Show()

    def menu_advanced_align_options(self):
        AdvancedAlignOptionsDialog(self, self).Show()

    def menu_help(self):
        HelpGuideDialog(self, self).Show()

    def menu_error_log(self):
        ErrorLogDialog(self, self).Show()

    def menu_manual_downloads(self):
        dlg = ManualDownloadsDialog(self, self)
        try:
            dlg.ShowModal()
        finally:
            dlg.Destroy()

    def pop_up_save_current_settings(self):
        dlg = SaveSettingsDialog(self, self)
        try:
            dlg.ShowModal()
        finally:
            dlg.Destroy()

    def pop_up_save_current_settings_sub_json_dump(self, settings_save_name: str):
        if settings_save_name:
            self.save_current_settings_var.set(settings_save_name)
            fname = settings_save_name.replace(" ", "_")
            current_settings = self.save_values(app_close=False)
            os.makedirs(SETTINGS_CACHE_DIR, exist_ok=True)
            with open(os.path.join(SETTINGS_CACHE_DIR, f'{fname}.json'), "w", encoding='utf-8') as outfile:
                json.dump(current_settings, outfile, indent=4)

    def pop_up_update_confirmation(self):
        is_new_update = self.online_data_refresh(confirmation_box=True)
        if is_new_update:
            dlg = UpdateConfirmationDialog(self, self)
            try:
                dlg.ShowModal()
            finally:
                dlg.Destroy()

    def pop_up_user_code_input(self):
        dlg = UserCodeDialog(self, self)
        try:
            dlg.ShowModal()
        finally:
            dlg.Destroy()

    def pop_up_change_model_defaults(self, top_window):
        dlg = ChangeModelDefaultsDialog(top_window or self, self)
        try:
            dlg.ShowModal()
        finally:
            dlg.Destroy()

    def pop_up_set_vocal_splitter(self, top_window):
        try:
            dlg = VocalSplitterDialog(top_window or self, self)
            try:
                dlg.ShowModal()
            finally:
                dlg.Destroy()
        except Exception as e:
            traceback_text = ''.join(traceback.format_tb(e.__traceback__))
            self.error_log_var.set(f'{type(e).__name__}: "{e}"\n{traceback_text}"')

    def pop_up_mdx_model_sub_json_dump(self, mdx_model_params, mdx_model_hash):
        self.mdx_model_params = mdx_model_params
        os.makedirs(MDX_HASH_DIR, exist_ok=True)
        with open(os.path.join(MDX_HASH_DIR, f'{mdx_model_hash}.json'), "w", encoding='utf-8') as outfile:
            json.dump(mdx_model_params, outfile, indent=4)

    def pop_up_vr_param_sub_json_dump(self, vr_model_params, vr_model_hash):
        self.vr_model_params = vr_model_params
        os.makedirs(VR_HASH_DIR, exist_ok=True)
        with open(os.path.join(VR_HASH_DIR, f'{vr_model_hash}.json'), "w", encoding='utf-8') as outfile:
            json.dump(vr_model_params, outfile, indent=4)

    def pop_up_save_ensemble(self):
        dlg = SaveEnsembleDialog(self, self)
        try:
            dlg.ShowModal()
        finally:
            dlg.Destroy()

    def pop_up_save_ensemble_sub_json_dump(self, selected_ensemble_model, ensemble_save_name: str):
        if ensemble_save_name:
            self.chosen_ensemble_var.set(ensemble_save_name)
            fname = ensemble_save_name.replace(" ", "_")
            saved_data = {
                'ensemble_main_stem': self.ensemble_main_stem_var.get(),
                'ensemble_type': self.ensemble_type_var.get(),
                'selected_models': selected_ensemble_model,
            }
            os.makedirs(ENSEMBLE_CACHE_DIR, exist_ok=True)
            with open(os.path.join(ENSEMBLE_CACHE_DIR, f'{fname}.json'), "w", encoding='utf-8') as outfile:
                json.dump(saved_data, outfile, indent=4)

    # -- Utility & Data Methods --

    def restart(self):
        if self.ask_yes_no_threadsafe(CONFIRM_RESTART_TEXT[0], CONFIRM_RESTART_TEXT[1]):
            self.save_values(app_close=True, is_restart=True)

    def delete_temps(self, is_start_up=False):
        directories = (BASE_PATH, VR_MODELS_DIR, MDX_MODELS_DIR, DEMUCS_MODELS_DIR, DEMUCS_NEWER_REPO_DIR)
        extensions = ('.aes', '.tmp')
        temp_txt_names = {'splash.txt'}
        try:
            patch_file = os.path.join(BASE_PATH, f"{current_patch}{application_extension}")
            if os.path.isfile(patch_file):
                os.remove(patch_file)
            if not is_start_up and os.path.isfile(SPLASH_DOC):
                os.remove(SPLASH_DOC)
            for d in directories:
                if not os.path.isdir(d):
                    continue
                for temp_file in os.listdir(d):
                    if temp_file.endswith(extensions) or temp_file in temp_txt_names:
                        fp = os.path.join(d, temp_file)
                        if os.path.isfile(fp):
                            os.remove(fp)
        except Exception as e:
            self.error_log_var.set(error_text(TEMP_FILE_DELETION_TEXT, e))

    def get_files_from_dir(self, directory, ext, is_mdxnet=False):
        if not os.path.isdir(directory):
            return ()
        return tuple(
            x if is_mdxnet and x.endswith(CKPT) else os.path.splitext(x)[0]
            for x in os.listdir(directory)
            if x.endswith(ext)
        )

    def return_ensemble_stems(self, is_primary=False):
        parts = self.ensemble_main_stem_var.get().partition("/")
        return parts[0] if is_primary else (parts[0], parts[2])

    def assemble_model_data(self, model=None, arch_type=ENSEMBLE_MODE, is_dry_check=False, is_change_def=False, is_get_hash_dir_only=False):
        if arch_type == ENSEMBLE_STEM_CHECK:
            model_data = self.model_data_table
            missing = [m.model_status for m in model_data if not m.model_status]
            if missing or not model_data:
                model_data = [ModelData(self, name, is_dry_check=is_dry_check) for name in self.ensemble_model_list]
                self.model_data_table = model_data
            return model_data

        if arch_type == KARAOKEE_CHECK:
            model_list = []
            model_data = [ModelData(self, name, is_dry_check=is_dry_check) for name in self.default_change_model_list]
            for m in model_data:
                if m.model_status and (m.is_karaoke or m.is_bv_model):
                    model_list.append(m.model_and_process_tag)
            return model_list

        if arch_type == ENSEMBLE_MODE:
            return [ModelData(self, name) for name in self.ensemble_listbox_get_all_selected_models()]
        if arch_type == ENSEMBLE_CHECK:
            return [ModelData(self, model, is_change_def=is_change_def, is_get_hash_dir_only=is_get_hash_dir_only)]
        if arch_type in (VR_ARCH_TYPE, VR_ARCH_PM):
            return [ModelData(self, model, VR_ARCH_TYPE)]
        if arch_type == MDX_ARCH_TYPE:
            return [ModelData(self, model, MDX_ARCH_TYPE)]
        if arch_type == DEMUCS_ARCH_TYPE:
            return [ModelData(self, model, DEMUCS_ARCH_TYPE)]
        return []

    def clear_cache(self, network):
        target_dir = VR_HASH_DIR if network == VR_ARCH_TYPE else MDX_HASH_DIR
        if os.path.isdir(target_dir):
            for filename in os.listdir(target_dir):
                filepath = os.path.join(target_dir, filename)
                if filename not in ['model_data.json', 'model_name_mapper.json', 'mdx_c_configs'] and not os.path.isdir(filepath):
                    os.remove(filepath)
        self.vr_model_var.set(CHOOSE_MODEL)
        self.mdx_net_model_var.set(CHOOSE_MODEL)
        self.model_data_table.clear()
        self.chosen_ensemble_var.set(CHOOSE_ENSEMBLE_OPTION)
        self.ensemble_main_stem_var.set(CHOOSE_STEM_PAIR)
        self.ensemble_listbox_Option.Enable(False)
        self.update_checkbox_text()

    def thread_check(self, thread_to_check):
        return isinstance(thread_to_check, KThread) and thread_to_check.is_alive()

    def model_list(self, primary_stem: str, secondary_stem_name: str, is_4_stem_check=False, is_multi_stem=False, is_dry_check=False, is_no_demucs=False, is_check_vocal_split=False):
        stem_check = self.assemble_model_data(arch_type=ENSEMBLE_STEM_CHECK, is_dry_check=is_dry_check)

        def matches_stem(m: ModelData):
            primary_match = m.primary_stem in {primary_stem, secondary_stem_name}
            mdx_stem_match = primary_stem in m.mdx_model_stems and m.mdx_stem_count <= 2
            return primary_match or mdx_stem_match if is_no_demucs else primary_match or primary_stem in m.mdx_model_stems

        result = []
        for m in stem_check:
            if is_multi_stem:
                result.append(m.model_and_process_tag)
            elif is_4_stem_check and (m.demucs_stem_count == 4 or m.mdx_stem_count == 4):
                result.append(m.model_and_process_tag)
            elif matches_stem(m) or (not is_no_demucs and primary_stem.lower() in m.demucs_source_list):
                if is_check_vocal_split:
                    name = None if m.is_karaoke or not m.vocal_split_model else m.model_basename
                else:
                    name = m.model_and_process_tag
                if name is not None:
                    result.append(name)
        return result

    def check_dual_paths(self, is_fill_menu=False):
        if self.DualBatch_inputPaths:
            first_paths = tuple(self.DualBatch_inputPaths)
            count = len(first_paths)
            pair = first_paths[0]
            if count == 1:
                f1 = os.path.basename(pair[0])
                f2 = os.path.basename(pair[1])
            else:
                extra = count - 1
                f1 = f"{os.path.basename(pair[0])}, +{extra} file(s){BATCH_MODE_DUAL}"
                f2 = f"{os.path.basename(pair[1])}, +{extra} file(s){BATCH_MODE_DUAL}"
            self.fileOneEntry_var.set(f1)
            self.fileOneEntry_Full_var.set(str(pair[0]))
            self.fileTwoEntry_var.set(f2)
            self.fileTwoEntry_Full_var.set(str(pair[1]))
        else:
            if is_fill_menu:
                f1 = self.fileOneEntry_Full_var.get()
                f2 = self.fileTwoEntry_Full_var.get()
                if f1 and f2 and BATCH_MODE_DUAL not in f1 and BATCH_MODE_DUAL not in f2:
                    self.DualBatch_inputPaths = [(f1, f2)]
            else:
                if BATCH_MODE_DUAL in self.fileOneEntry_var.get():
                    self.fileOneEntry_var.set("")
                    self.fileOneEntry_Full_var.set("")
                if BATCH_MODE_DUAL in self.fileTwoEntry_var.get():
                    self.fileTwoEntry_var.set("")
                    self.fileTwoEntry_Full_var.set("")
        return self.DualBatch_inputPaths

    def fill_gpu_list(self):
        try:
            if cuda_available and torch is not None:
                self.cuda_device_list = [f"{torch.cuda.get_device_properties(i).name}:{i}" for i in range(torch.cuda.device_count())]
                self.cuda_device_list.insert(0, DEFAULT)
        except Exception as e:
            print(e)
        if self.device_set_var.get() not in self.cuda_device_list:
            self.device_set_var.set(DEFAULT)

    def cached_sources_clear(self):
        self.vr_cache_source_mapper = {}
        self.mdx_cache_source_mapper = {}
        self.demucs_cache_source_mapper = {}

    def cached_source_callback(self, process_method, model_name=None):
        model, sources = None, None
        mapper = {}
        if process_method == VR_ARCH_TYPE:
            mapper = self.vr_cache_source_mapper
        elif process_method == MDX_ARCH_TYPE:
            mapper = self.mdx_cache_source_mapper
        elif process_method == DEMUCS_ARCH_TYPE:
            mapper = self.demucs_cache_source_mapper
        for key, value in mapper.items():
            if model_name and model_name in key:
                model = key
                sources = value
        return model, sources

    def cached_model_source_holder(self, process_method, sources, model_name=None):
        if process_method == VR_ARCH_TYPE:
            self.vr_cache_source_mapper = {**self.vr_cache_source_mapper, model_name: sources}
        elif process_method == MDX_ARCH_TYPE:
            self.mdx_cache_source_mapper = {**self.mdx_cache_source_mapper, model_name: sources}
        elif process_method == DEMUCS_ARCH_TYPE:
            self.demucs_cache_source_mapper = {**self.demucs_cache_source_mapper, model_name: sources}

    def cached_source_model_list_check(self, model_list):
        primary_names = lambda pm: [m.model_basename if m.process_method == pm else None for m in model_list]
        secondary_names = lambda pm: [m.secondary_model.model_basename if m.is_secondary_model_activated and m.process_method == pm else None for m in model_list]

        self.vr_primary_model_names = primary_names(VR_ARCH_TYPE)
        self.mdx_primary_model_names = primary_names(MDX_ARCH_TYPE)
        self.demucs_primary_model_names = primary_names(DEMUCS_ARCH_TYPE)
        self.vr_secondary_model_names = secondary_names(VR_ARCH_TYPE)
        self.mdx_secondary_model_names = secondary_names(MDX_ARCH_TYPE)
        self.demucs_secondary_model_names = [
            m.secondary_model.model_basename if m.is_secondary_model_activated and m.process_method == DEMUCS_ARCH_TYPE and m.secondary_model is not None else None
            for m in model_list
        ]
        self.demucs_pre_proc_model_name = [m.pre_proc_model.model_basename if m.pre_proc_model else None for m in model_list]

        for m in model_list:
            if m.process_method == DEMUCS_ARCH_TYPE and m.is_demucs_4_stem_secondaries:
                if not m.is_4_stem_ensemble:
                    self.demucs_secondary_model_names = list(m.secondary_model_4_stem_model_names_list)
                    break
                else:
                    self.demucs_secondary_model_names.extend(m.secondary_model_4_stem_model_names_list)

        self.all_models = (
            self.vr_primary_model_names
            + self.mdx_primary_model_names
            + self.demucs_primary_model_names
            + self.vr_secondary_model_names
            + self.mdx_secondary_model_names
            + self.demucs_secondary_model_names
            + self.demucs_pre_proc_model_name
        )

    def verify_audio(self, audio_file, is_process=True, sample_path=None):
        is_good = False
        error_data = ''
        items = audio_file if isinstance(audio_file, (tuple, list)) else [audio_file]
        for i in items:
            if os.path.isfile(i):
                try:
                    if isinstance(sample_path, str):
                        self.create_sample(i, sample_path)
                    else:
                        librosa.load(i, duration=3, mono=False, sr=44100)
                    is_good = True
                except Exception as e:
                    traceback_text = ''.join(traceback.format_tb(e.__traceback__))
                    message = f'{type(e).__name__}: "{e}"\n{traceback_text}"'
                    if is_process:
                        self.error_log_var.set(f'{ERROR_LOADING_FILE_TEXT[0]}:\n\n"{os.path.basename(i)}"\n\n{ERROR_LOADING_FILE_TEXT[1]}:\n\n{message}')
                    else:
                        error_data = AUDIO_VERIFICATION_CHECK(i, message)
        return is_good if is_process else (is_good, error_data)

    def create_sample(self, audio_file, sample_path=SAMPLE_CLIP_PATH):
        try:
            with audioread.audio_open(audio_file) as f:
                track_length = int(f.duration)
        except Exception:
            y, sr = librosa.load(audio_file, mono=False, sr=44100)
            track_length = int(librosa.get_duration(y=y, sr=sr))

        clip_duration = int(float(self.model_sample_mode_duration_var.get()))
        if track_length >= clip_duration:
            offset_cut = track_length // 3
            if (offset_cut + track_length) < clip_duration:
                offset_cut = 0
            name_apped = f'{clip_duration}_second_'
        else:
            offset_cut, clip_duration = 0, track_length
            name_apped = ''

        sample = librosa.load(audio_file, offset=offset_cut, duration=clip_duration, mono=False, sr=44100)[0].T
        os.makedirs(sample_path, exist_ok=True)
        audio_sample = os.path.join(sample_path, f'{os.path.splitext(os.path.basename(audio_file))[0]}_{name_apped}sample.wav')
        sf.write(audio_sample, sample, 44100)
        return audio_sample

    def deletion_list_fill(self, option_menu: ComboBoxMenu, selection_var: StringVar, selection_dir, var_set, menu_name=None):
        def refresh_menu(remove=None):
            selection_list = self.last_found_ensembles if menu_name == 'deleteensemble' else self.last_found_settings
            selection_list = list(selection_list or ())
            main_var = self.chosen_ensemble_var if menu_name == 'deleteensemble' else self.save_current_settings_var
            if remove and remove in selection_list:
                selection_list.remove(remove)
                main_var.set(CHOOSE_ENSEMBLE_OPTION)
            formatted = [item.replace("_", " ") for item in selection_list]
            option_menu.set_items(formatted)
            selection_var.set(var_set)

        def command_callback(val):
            self.deletion_entry(val, selection_dir, refresh_menu)
            selection_var.set(var_set)

        option_menu.set_command(command_callback)
        refresh_menu()

    def deletion_entry(self, selection: str, path, callback):
        if selection not in (SELECT_SAVED_SET, SELECT_SAVED_SETTING, SELECT_SAVED_ENSEMBLE, ""):
            saved_path = os.path.join(path, f'{selection.replace(" ", "_")}.json')
            if self.message_box(DELETE_ENS_ENTRY) and os.path.isfile(saved_path):
                os.remove(saved_path)
                callback(selection)

    # -- Download Center Methods --

    def online_data_refresh(self, user_refresh=True, confirmation_box=False, refresh_list_Button=False, is_start_up=False, is_download_complete=False):
        def online_check():
            if not is_start_up:
                self.app_update_status_Text_var.set(LOADING_VERSION_INFO_TEXT)
                self.app_update_button_Text_var.set(CHECK_FOR_UPDATES_TEXT)

            is_new_update = False
            try:
                self.online_data = json.load(urllib.request.urlopen(DOWNLOAD_CHECKS))
                self.is_online = True
                try:
                    with urllib.request.urlopen(BULLETIN_CHECK) as response:
                        bdata = response.read().decode('utf-8')
                    self.bulletin_data = read_bulliten_text_mac(CR_TEXT, bdata) if not is_windows else bdata.replace("~", "•")
                except Exception:
                    self.bulletin_data = INFO_UNAVAILABLE_TEXT

                if user_refresh:
                    wx.CallAfter(self.download_list_state)
                    wx.CallAfter(lambda: [_safe_enable(w, True) for w in self.download_center_Buttons])
                if refresh_list_Button:
                    self.download_progress_info_var.set('Download List Refreshed!')

                if OPERATING_SYSTEM == "Darwin":
                    self.lastest_version = self.online_data.get("current_version_mac", "")
                elif OPERATING_SYSTEM == "Linux":
                    self.lastest_version = self.online_data.get("current_version_linux", "")
                else:
                    self.lastest_version = self.online_data.get("current_version", "")

                if self.lastest_version == current_patch and not is_start_up:
                    self.app_update_status_Text_var.set('UVR Version Current')
                else:
                    is_new_update = bool(self.lastest_version and self.lastest_version != current_patch)
                    is_beta = (self.lastest_version == PREVIOUS_PATCH_WIN and BETA_VERSION in current_patch)
                    if not is_start_up:
                        if is_beta:
                            self.app_update_status_Text_var.set(f"Roll Back: {self.lastest_version}")
                            self.app_update_button_Text_var.set(ROLL_BACK_TEXT)
                        else:
                            self.app_update_status_Text_var.set(f"Update Found: {self.lastest_version}")
                            self.app_update_button_Text_var.set('Click Here to Update')

                        if OPERATING_SYSTEM == "Windows":
                            self.download_update_link_var.set(f'{UPDATE_REPO}{self.lastest_version}{application_extension}')
                            self.download_update_path_var.set(os.path.join(BASE_PATH, f'{self.lastest_version}{application_extension}'))
                        elif OPERATING_SYSTEM == "Darwin":
                            self.download_update_link_var.set(UPDATE_MAC_ARM_REPO if SYSTEM_PROC == ARM or ARM in SYSTEM_ARCH else UPDATE_MAC_X86_64_REPO)
                        else:
                            self.download_update_link_var.set(UPDATE_LINUX_REPO)

                    if not user_refresh and not is_beta and self.lastest_version and self.lastest_version != current_patch:
                        self.command_Text.write(NEW_UPDATE_FOUND_TEXT(self.lastest_version))

                is_update_params = self.is_auto_update_model_params if is_start_up else self.is_auto_update_model_params_var.get()
                if (is_update_params and is_start_up) or is_download_complete:
                    self.download_model_settings()

            except Exception as e:
                self.offline_state_set(is_start_up)
                is_new_update = False
                if user_refresh:
                    wx.CallAfter(lambda: self.download_list_state(disable_only=True))
                    wx.CallAfter(lambda: [_safe_enable(w, False) for w in self.download_center_Buttons])
                try:
                    self.error_log_var.set(error_text('Online Data Refresh', e))
                except Exception:
                    pass
            return is_new_update

        if confirmation_box:
            return online_check()
        self.current_thread = KThread(target=online_check)
        self.current_thread.daemon = True
        self.current_thread.start()

    def offline_state_set(self, is_start_up=False):
        if not is_start_up and self.is_menu_settings_open:
            self.app_update_status_Text_var.set(f'Version Status: {NO_CONNECTION}')
            self.download_progress_info_var.set(NO_CONNECTION)
            self.app_update_button_Text_var.set('Refresh')
            wx.CallAfter(lambda: _safe_enable(self.refresh_list_Button, True))
            self.stop_download_Button_DISABLE()
            wx.CallAfter(self.enable_tabs)
        self.is_online = False

    def download_validate_code(self, confirm=False, code_message=None):
        self.decoded_vip_link = vip_downloads(self.user_code_var.get())
        if confirm:
            if self.decoded_vip_link != NO_CODE:
                info_text, is_ok = 'VIP Models Added!', True
            else:
                info_text, is_ok = 'Incorrect Code', False
            self.download_progress_info_var.set(info_text)
            self.user_code_validation_var.set(info_text)
            if code_message:
                code_message(info_text, is_ok)
            if self.online_data:
                self.download_list_fill()

    def download_list_fill(self, model_type=ALL_TYPES):
        if not self.online_data:
            return
        self.download_demucs_models_list.clear()

        self.vr_download_list = dict(self.online_data.get("vr_download_list", {}))
        self.mdx_download_list = dict(self.online_data.get("mdx_download_list", {}))
        self.demucs_download_list = dict(self.online_data.get("demucs_download_list", {}))
        mdx23 = self.online_data.get("mdx23c_download_list", self.online_data.get("mdx23_download_list", {}))
        if isinstance(mdx23, dict):
            self.mdx_download_list.update(mdx23)

        if self.decoded_vip_link != NO_CODE:
            for src_key, target in (
                ("vr_download_vip_list", self.vr_download_list),
                ("mdx_download_vip_list", self.mdx_download_list),
                ("mdx23c_download_vip_list", self.mdx_download_list),
            ):
                vip_data = self.online_data.get(src_key, {})
                if isinstance(vip_data, dict):
                    target.update(vip_data)

        def _set_combo(combo, items):
            values = [NO_NEW_MODELS] if not items else items
            if combo is not None:
                wx.CallAfter(lambda: combo.set_items(values) if not combo.IsBeingDeleted() else None)

        if model_type in (VR_ARCH_TYPE, ALL_TYPES):
            vr_items = [s for s, m in self.vr_download_list.items() if not os.path.isfile(os.path.join(VR_MODELS_DIR, m))]
            _set_combo(self.model_download_vr_Option, vr_items)

        if model_type in (MDX_ARCH_TYPE, ALL_TYPES):
            mdx_items = []
            for s, m in self.mdx_download_list.items():
                if isinstance(m, dict):
                    model_name, config = next(iter(m.items()))
                    config_local = os.path.join(MDX_C_CONFIG_PATH, config)
                    if not os.path.isfile(config_local):
                        try:
                            with urllib.request.urlopen(f"{MDX23_CONFIG_CHECKS}{config}") as resp:
                                with open(config_local, 'wb') as out_f:
                                    out_f.write(resp.read())
                        except Exception:
                            pass
                else:
                    model_name = str(m)
                if not os.path.isfile(os.path.join(MDX_MODELS_DIR, model_name)):
                    mdx_items.append(s)
            _set_combo(self.model_download_mdx_Option, mdx_items)

        if model_type in (DEMUCS_ARCH_TYPE, ALL_TYPES):
            for s, m in self.demucs_download_list.items():
                if not isinstance(m, dict):
                    continue
                target_dir = DEMUCS_NEWER_REPO_DIR if any(x in s for x in DEMUCS_NEWER_ARCH_TYPES) else DEMUCS_MODELS_DIR
                for name in m.keys():
                    if not os.path.isfile(os.path.join(target_dir, name)):
                        self.download_demucs_models_list.append(s)
            self.download_demucs_models_list = list(dict.fromkeys(self.download_demucs_models_list))
            _set_combo(self.model_download_demucs_Option, list(self.download_demucs_models_list))

    def download_model_settings(self):
        try:
            self.vr_hash_MAPPER = json.load(urllib.request.urlopen(VR_MODEL_DATA_LINK))
            self.mdx_hash_MAPPER = json.load(urllib.request.urlopen(MDX_MODEL_DATA_LINK))
            self.mdx_name_select_MAPPER = json.load(urllib.request.urlopen(MDX_MODEL_NAME_DATA_LINK))
            self.demucs_name_select_MAPPER = json.load(urllib.request.urlopen(DEMUCS_MODEL_NAME_DATA_LINK))
            for path, payload in (
                (VR_HASH_JSON, self.vr_hash_MAPPER),
                (MDX_HASH_JSON, self.mdx_hash_MAPPER),
                (MDX_MODEL_NAME_SELECT, self.mdx_name_select_MAPPER),
                (DEMUCS_MODEL_NAME_SELECT, self.demucs_name_select_MAPPER),
            ):
                os.makedirs(os.path.dirname(path), exist_ok=True)
                with open(path, "w", encoding='utf-8') as f:
                    json.dump(payload, f, indent=4)
        except Exception as e:
            self.vr_hash_MAPPER = load_model_hash_data(VR_HASH_JSON)
            self.mdx_hash_MAPPER = load_model_hash_data(MDX_HASH_JSON)
            self.mdx_name_select_MAPPER = load_model_hash_data(MDX_MODEL_NAME_SELECT)
            self.demucs_name_select_MAPPER = load_model_hash_data(DEMUCS_MODEL_NAME_SELECT)
            self.error_log_var.set(str(e))

    def download_list_state(self, reset=True, disable_only=False):
        for w in self.download_lists:
            _safe_enable(w, False)
        if reset:
            for v in self.download_list_vars:
                if self.is_online:
                    v.set(NO_MODEL)
                    _safe_enable(self.download_Button, True)
                else:
                    v.set(NO_CONNECTION)
                    _safe_enable(self.download_Button, False)
                    disable_only = True
        if not disable_only:
            _safe_enable(self.download_Button, True)
            sel = self.select_download_var.get()
            if sel == VR_ARCH_TYPE:
                _safe_enable(self.model_download_vr_Option, True)
                self.selected_download_var = self.model_download_vr_var
                self.download_list_fill(model_type=VR_ARCH_TYPE)
            elif sel == MDX_ARCH_TYPE:
                _safe_enable(self.model_download_mdx_Option, True)
                self.selected_download_var = self.model_download_mdx_var
                self.download_list_fill(model_type=MDX_ARCH_TYPE)
            elif sel == DEMUCS_ARCH_TYPE:
                _safe_enable(self.model_download_demucs_Option, True)
                self.selected_download_var = self.model_download_demucs_var
                self.download_list_fill(model_type=DEMUCS_ARCH_TYPE)
            self.stop_download_Button_DISABLE()

    def download_model_select(self, selection, model_type, var: StringVar):
        self.download_demucs_newer_models.clear()
        if selection == NO_NEW_MODELS:
            selection = NO_MODEL
            var.set(NO_MODEL)
            return

        model_repo = self.decoded_vip_link if VIP_SELECTION in selection else NORMAL_REPO
        is_demucs_newer = any(x in selection for x in DEMUCS_NEWER_ARCH_TYPES)

        if model_type == VR_ARCH_TYPE:
            if selection in self.vr_download_list:
                fname = self.vr_download_list[selection]
                self.download_link_path_var.set(f"{model_repo}{fname}")
                self.download_save_path_var.set(os.path.join(VR_MODELS_DIR, fname))
        elif model_type == MDX_ARCH_TYPE:
            if selection in self.mdx_download_list:
                val = self.mdx_download_list[selection]
                fname = next(iter(val.keys())) if isinstance(val, dict) else str(val)
                self.download_link_path_var.set(f"{model_repo}{fname}")
                self.download_save_path_var.set(os.path.join(MDX_MODELS_DIR, fname))
        elif model_type == DEMUCS_ARCH_TYPE:
            if selection in self.demucs_download_list:
                model_data = self.demucs_download_list[selection]
                for key, value in model_data.items():
                    if is_demucs_newer:
                        self.download_demucs_newer_models.append([os.path.join(DEMUCS_NEWER_REPO_DIR, key), value])
                    else:
                        self.download_save_path_var.set(os.path.join(DEMUCS_MODELS_DIR, key))
                        self.download_link_path_var.set(value)

    def download_item(self, is_update_app=False):
        if not is_update_app and self.selected_download_var.get() in (NO_MODEL, ""):
            self.download_progress_info_var.set(NO_MODEL)
            return

        for w in self.download_center_Buttons:
            _safe_enable(w, False)
        _safe_enable(self.refresh_list_Button, False)
        _safe_enable(self.manual_download_Button, False)

        is_demucs_newer = any(x in self.selected_download_var.get() for x in DEMUCS_NEWER_ARCH_TYPES)
        self.download_list_state(reset=False, disable_only=True)
        self.stop_download_Button_ENABLE()
        self.disable_tabs()

        def _bar(current, total, width=80):
            if total and total > 0:
                pct = int(100 * current // total)
                self.download_progress_bar_var.set(pct)
                self.download_progress_percent_var.set(f"{pct} %")

        def _worker():
            self.is_download_thread_active = True
            try:
                if is_update_app:
                    self.download_progress_info_var.set(DOWNLOADING_UPDATE)
                    dest = self.download_update_path_var.get()
                    if os.path.isfile(dest):
                        self.download_progress_info_var.set(FILE_EXISTS)
                    else:
                        wget.download(self.download_update_link_var.get(), dest, bar=_bar)
                    self.download_post_action(DOWNLOAD_UPDATE_COMPLETE)
                else:
                    if self.select_download_var.get() == DEMUCS_ARCH_TYPE and is_demucs_newer:
                        total = len(self.download_demucs_newer_models)
                        for idx, item in enumerate(self.download_demucs_newer_models, start=1):
                            self.download_progress_info_var.set(f'{DOWNLOADING_ITEM} {idx}/{total}...')
                            if not os.path.isfile(item[0]):
                                wget.download(item[1], item[0], bar=_bar)
                    else:
                        self.download_progress_info_var.set(SINGLE_DOWNLOAD)
                        dest = self.download_save_path_var.get()
                        if os.path.isfile(dest):
                            self.download_progress_info_var.set(FILE_EXISTS)
                        else:
                            wget.download(self.download_link_path_var.get(), dest, bar=_bar)
                    self.download_post_action(DOWNLOAD_COMPLETE)
            except Exception as e:
                self.error_log_var.set(error_text(DOWNLOADING_ITEM, e))
                self.download_progress_info_var.set(DOWNLOAD_FAILED)
                if type(e).__name__ == 'URLError':
                    self.offline_state_set()
                else:
                    self.download_progress_percent_var.set(f"{type(e).__name__}")
                    self.download_post_action(DOWNLOAD_FAILED)

        self.active_download_thread = KThread(target=_worker)
        self.active_download_thread.start()

    def download_post_action(self, action):
        def _finish_ui():
            for w in self.download_center_Buttons:
                _safe_enable(w, True)
            _safe_enable(self.refresh_list_Button, True)
            _safe_enable(self.manual_download_Button, True)
            self.enable_tabs()
            self.stop_download_Button_DISABLE()

            if action == DOWNLOAD_FAILED:
                if self.thread_check(self.active_download_thread):
                    try:
                        self.active_download_thread.terminate()
                    except Exception:
                        pass
                self.download_progress_info_var.set(DOWNLOAD_FAILED)
                announce(DOWNLOAD_FAILED, self.GetStatusBar())
                self.download_list_state(reset=False)
            elif action == DOWNLOAD_STOPPED:
                if self.thread_check(self.active_download_thread):
                    try:
                        self.active_download_thread.terminate()
                    except Exception:
                        pass
                self.download_progress_info_var.set(DOWNLOAD_STOPPED)
                announce(DOWNLOAD_STOPPED, self.GetStatusBar())
                self.download_list_state(reset=False)
            elif action == DOWNLOAD_COMPLETE:
                self.online_data_refresh(is_download_complete=True)
                self.download_progress_info_var.set(DOWNLOAD_COMPLETE)
                announce(DOWNLOAD_COMPLETE, self.GetStatusBar())
                self.download_list_state()
            elif action == DOWNLOAD_UPDATE_COMPLETE:
                self.download_progress_info_var.set(DOWNLOAD_UPDATE_COMPLETE)
                announce(DOWNLOAD_UPDATE_COMPLETE, self.GetStatusBar())
                upd_path = self.download_update_path_var.get()
                if os.path.isfile(upd_path):
                    subprocess.Popen(upd_path)
                self.download_list_state()

            self.is_download_thread_active = False
            self.delete_temps()

        wx.CallAfter(_finish_ui)

    # -- Periodic Refresh Timer --

    def _on_timer(self, _event):
        if self.clear_cache_torch:
            clear_gpu_cache()
            self.clear_cache_torch = False

        if self.is_process_stopped:
            if self.thread_check(self.active_processing_thread):
                self.conversion_Button_Text_var.set(STOP_PROCESSING)
                _safe_enable(self.conversion_Button, False)
                _safe_enable(self.stop_Button, False)
            else:
                _safe_enable(self.stop_Button, True)
                self.conversion_Button_Text_var.set(START_PROCESSING)
                _safe_enable(self.conversion_Button, True)
                self.progress_bar_main_var.set(0)
                clear_gpu_cache()
                self.is_process_stopped = False

        if self.is_confirm_error_var.get():
            self.is_confirm_error_var.set(False)
            self.check_is_menu_open(ERROR_OPTION)

        if self.is_check_splash and is_windows:
            while not self.msg_queue.empty():
                print(self.msg_queue.get_nowait())
            close_process(self.msg_queue)
            self.is_check_splash = False

        self.update_available_models()

    def update_available_models(self):
        def fix_name(name, mapper: dict):
            return next((new_name for old_name, new_name in mapper.items() if name in old_name), name)

        new_vr = self.get_files_from_dir(VR_MODELS_DIR, PTH)
        new_mdx = self.get_files_from_dir(MDX_MODELS_DIR, (ONNX, CKPT), is_mdxnet=True)
        new_demucs = self.get_files_from_dir(DEMUCS_MODELS_DIR, (CKPT, '.gz', '.th')) + self.get_files_from_dir(DEMUCS_NEWER_REPO_DIR, YAML)
        new_ensembles = self.get_files_from_dir(ENSEMBLE_CACHE_DIR, JSON)
        new_settings = self.get_files_from_dir(SETTINGS_CACHE_DIR, JSON)
        new_models = new_vr + new_mdx + new_demucs

        def _populate_model_combo(combo: ComboBoxMenu, var: StringVar, model_list, model_type, mapper=None):
            option_list = [fix_name(f, mapper) for f in model_list] if mapper else list(model_list)
            sorted_opts = natsort.natsorted(option_list)
            menu_opts = sorted_opts + ([OPT_SEPARATOR, DOWNLOAD_MORE] if (self.is_online and sorted_opts) else ([DOWNLOAD_MORE] if self.is_online else []))
            combo.set_items(menu_opts)
            if self.is_root_defined_var.get() and model_type == MDX_ARCH_TYPE and self.chosen_process_method_var.get() == MDX_ARCH_TYPE:
                self.selection_action_models_sub(var.get(), model_type, var)
            return tuple(f"{model_type}{ENSEMBLE_PARTITION}{name}" for name in sorted_opts)

        if new_models != self.last_found_models or self.is_online_model_menu != self.is_online:
            self.model_data_table = []
            vr_list = _populate_model_combo(self.vr_model_Option, self.vr_model_var, new_vr, VR_ARCH_TYPE)
            mdx_list = _populate_model_combo(self.mdx_net_model_Option, self.mdx_net_model_var, new_mdx, MDX_ARCH_TYPE, self.mdx_name_select_MAPPER)
            demucs_list = _populate_model_combo(self.demucs_model_Option, self.demucs_model_var, new_demucs, DEMUCS_ARCH_TYPE, self.demucs_name_select_MAPPER)

            self.ensemble_model_list = vr_list + mdx_list + demucs_list
            self.default_change_model_list = vr_list + mdx_list
            self.last_found_models = new_models
            self.is_online_model_menu = self.is_online

            if self.chosen_ensemble_var.get() != CHOOSE_ENSEMBLE_OPTION:
                self.selection_action_chosen_ensemble(self.chosen_ensemble_var.get())
            elif self.ensemble_main_stem_var.get() != CHOOSE_STEM_PAIR:
                self.selection_action_ensemble_stems(self.ensemble_main_stem_var.get(), auto_update=self.ensemble_listbox_get_all_selected_models())
            else:
                self.ensemble_listbox_clear_and_insert_new(self.ensemble_model_list)

        if new_ensembles != self.last_found_ensembles:
            fmt = [i.replace("_", " ") for i in new_ensembles]
            base = list(ENSEMBLE_OPTIONS) if fmt else [o for o in ENSEMBLE_OPTIONS if o != OPT_SEPARATOR_SAVE]
            self.chosen_ensemble_Option.set_items(fmt + base)
            self.last_found_ensembles = new_ensembles

        if new_settings != self.last_found_settings:
            fmt = [i.replace("_", " ") for i in new_settings]
            base = list(SAVE_SET_OPTIONS) if fmt else [o for o in SAVE_SET_OPTIONS if o != OPT_SEPARATOR_SAVE]
            self.save_current_settings_Option.set_items(fmt + base)
            self.last_found_settings = new_settings

    # -- Button / Selection Actions --

    def update_button_states(self):
        if self.chosen_process_method_var.get() == DEMUCS_ARCH_TYPE:
            stems_val = self.demucs_stems_var.get()
            if stems_val == ALL_STEMS:
                self.update_stem_checkbox_labels(PRIMARY_STEM, demucs=True)
            elif stems_val == VOCAL_STEM:
                self.update_stem_checkbox_labels(VOCAL_STEM, demucs=True, is_disable_demucs_boxes=False)
                self.is_stem_only_Demucs_Options_Enable()
            else:
                self.is_stem_only_Demucs_Options_Enable()

            if self.demucs_model_var.get() != CHOOSE_MODEL:
                if DEMUCS_UVR_MODEL in self.demucs_model_var.get():
                    stems = DEMUCS_2_STEM_OPTIONS
                elif DEMUCS_6_STEM_MODEL in self.demucs_model_var.get():
                    stems = DEMUCS_6_STEM_OPTIONS
                else:
                    stems = DEMUCS_4_STEM_OPTIONS
                self.demucs_stems_Option.set_items(stems)

    def update_button_states_mdx(self, model_stems):
        model_stems = list(model_stems)
        if len(model_stems) >= 3:
            model_stems.insert(0, ALL_STEMS)
            self.mdxnet_stems_var.set(ALL_STEMS)
        else:
            self.mdxnet_stems_var.set(model_stems[0])

        if self.mdxnet_stems_var.get() == ALL_STEMS:
            self.update_stem_checkbox_labels(PRIMARY_STEM, disable_boxes=True)
        elif self.mdxnet_stems_var.get() == VOCAL_STEM:
            self.update_stem_checkbox_labels(VOCAL_STEM)
            self.is_stem_only_Options_Enable()
        else:
            self.is_stem_only_Options_Enable()

        if self.mdx_net_model_var.get() != CHOOSE_MODEL:
            self.mdxnet_stems_Option.set_items(model_stems)

    def update_stem_checkbox_labels(self, selection, demucs=False, disable_boxes=False, is_disable_demucs_boxes=True):
        stem_vars = (self.is_primary_stem_only_Text_var, self.is_secondary_stem_only_Text_var)
        if selection == ALL_STEMS:
            selection = PRIMARY_STEM
        else:
            self.is_stem_only_Options_Enable()

        if disable_boxes or selection == PRIMARY_STEM:
            _safe_enable(self.is_primary_stem_only_Option, False)
            _safe_enable(self.is_secondary_stem_only_Option, False)
            self.is_primary_stem_only_var.set(False)
            self.is_secondary_stem_only_var.set(False)
        else:
            _safe_enable(self.is_primary_stem_only_Option, True)
            _safe_enable(self.is_secondary_stem_only_Option, True)

        if demucs:
            stem_vars = (self.is_primary_stem_only_Demucs_Text_var, self.is_secondary_stem_only_Demucs_Text_var)
            if is_disable_demucs_boxes:
                _safe_enable(self.is_primary_stem_only_Demucs_Option, False)
                _safe_enable(self.is_secondary_stem_only_Demucs_Option, False)
                self.is_primary_stem_only_Demucs_var.set(False)
                self.is_secondary_stem_only_Demucs_var.set(False)
            if selection != PRIMARY_STEM:
                _safe_enable(self.is_primary_stem_only_Demucs_Option, True)
                _safe_enable(self.is_secondary_stem_only_Demucs_Option, True)

        stem_vars[0].set(f"{selection} Only")
        stem_vars[1].set(f"{secondary_stem(selection)} Only")

    def update_ensemble_algorithm_menu(self, is_4_stem=False):
        options = ENSEMBLE_TYPE_4_STEM if is_4_stem else ENSEMBLE_TYPE
        if "/" not in self.ensemble_type_var.get() or is_4_stem:
            self.ensemble_type_var.set(options[0])
        self.ensemble_type_Option.set_items(options)

    def selection_action(self, selected_value, option_var: StringVar, is_mdx_net=False):
        selected_value = CHOOSE_MODEL if selected_value == OPT_SEPARATOR else selected_value
        option_var.set(selected_value)
        if is_mdx_net:
            self.update_main_widget_states_mdx()
        self.selection_action_models(selected_value)

    def selection_action_models(self, selection):
        if selection in (CHOOSE_MODEL, ""):
            self.update_stem_checkbox_labels(PRIMARY_STEM, disable_boxes=True)
        else:
            self.is_stem_only_Options_Enable()

        current_method = self.chosen_process_method_var.get()
        model_var = self.method_mapper.get(current_method)
        if model_var:
            self.selection_action_models_sub(selection, current_method, model_var)

        if current_method == ENSEMBLE_MODE:
            model_data = self.assemble_model_data(selection, ENSEMBLE_CHECK)[0]
            if not model_data.model_status and selection in self.model_stems_list:
                return self.model_stems_list.index(selection)
            return False

        if not self.is_menu_settings_open and selection == DOWNLOAD_MORE:
            self.update_checkbox_text()
            self.menu_settings(select_tab_3=True)

    def selection_action_models_sub(self, selection, ai_type, var: StringVar):
        if selection in (DOWNLOAD_MORE, CHOOSE_MODEL, ""):
            is_model_status = False
            model_data = None
        else:
            model_data = self.assemble_model_data(selection, ai_type)[0]
            is_model_status = model_data.model_status

        if not is_model_status:
            var.set(CHOOSE_MODEL)
            if ai_type == MDX_ARCH_TYPE:
                self._is_mdx_c_active = False
                self.update_main_widget_states()
                self.update_stem_checkbox_labels(PRIMARY_STEM, disable_boxes=True)
            return

        if ai_type == DEMUCS_ARCH_TYPE:
            if self.demucs_stems_var.get().lower() not in model_data.demucs_source_list:
                self.demucs_stems_var.set(ALL_STEMS if model_data.demucs_stem_count == 4 else VOCAL_STEM)
            self.update_button_states()
        else:
            if model_data.is_mdx_c and len(model_data.mdx_model_stems) >= 1:
                self._is_mdx_c_active = len(model_data.mdx_model_stems) >= 3
                self.update_main_widget_states()
                self.update_button_states_mdx(model_data.mdx_model_stems)
            else:
                if ai_type == MDX_ARCH_TYPE:
                    self._is_mdx_c_active = False
                    self.update_main_widget_states()
                self.update_stem_checkbox_labels(model_data.primary_stem)

    def selection_action_process_method(self, selection, from_widget=False, is_from_conv_menu=False):
        if is_from_conv_menu:
            self.update_main_widget_states()
        if from_widget:
            self.save_current_settings_var.set(CHOOSE_ENSEMBLE_OPTION)
        if selection == ENSEMBLE_MODE:
            ens_choice = self.ensemble_main_stem_var.get()
            if ens_choice in (CHOOSE_STEM_PAIR, FOUR_STEM_ENSEMBLE, MULTI_STEM_ENSEMBLE):
                self.update_stem_checkbox_labels(PRIMARY_STEM, disable_boxes=True)
            else:
                self.update_stem_checkbox_labels(self.return_ensemble_stems(is_primary=True))
                self.is_stem_only_Options_Enable()
            return
        for method_type, model_var in self.method_mapper.items():
            if method_type in selection:
                self.selection_action_models(model_var.get())
                break

    def selection_action_chosen_ensemble(self, selection):
        if selection not in ENSEMBLE_OPTIONS:
            self.selection_action_chosen_ensemble_load_saved(selection)
        elif selection == SAVE_ENSEMBLE:
            self.chosen_ensemble_var.set(CHOOSE_ENSEMBLE_OPTION)
            self.pop_up_save_ensemble()
        elif selection == OPT_SEPARATOR_SAVE:
            self.chosen_ensemble_var.set(CHOOSE_ENSEMBLE_OPTION)
        elif selection == CLEAR_ENSEMBLE:
            for i in range(self.ensemble_listbox_Option.GetCount()):
                self.ensemble_listbox_Option.Deselect(i)
            self.chosen_ensemble_var.set(CHOOSE_ENSEMBLE_OPTION)

    def selection_action_chosen_ensemble_load_saved(self, saved_ensemble):
        saved_path = os.path.join(ENSEMBLE_CACHE_DIR, f'{saved_ensemble.replace(" ", "_")}.json')
        if os.path.isfile(saved_path):
            with open(saved_path, 'r', encoding='utf-8') as f:
                saved_data = json.load(f)
            if saved_data:
                self.selection_action_ensemble_stems(saved_data['ensemble_main_stem'], from_menu=False)
                self.ensemble_main_stem_var.set(saved_data['ensemble_main_stem'])
                self.ensemble_type_var.set(saved_data['ensemble_type'])
                valid_models = [
                    m for m in saved_data.get('selected_models', [])
                    if self.assemble_model_data(m, ENSEMBLE_CHECK)[0].model_status
                ]
                self.saved_model_list = valid_models
                indexes = self.ensemble_listbox_get_indexes_for_files(self.model_stems_list, valid_models)
                self.ensemble_listbox_select_from_indexs(indexes)
        self.update_checkbox_text()

    def selection_action_ensemble_stems(self, selection: str, from_menu=True, auto_update=None):
        is_multi_stem = False
        if selection != CHOOSE_STEM_PAIR:
            if selection in (FOUR_STEM_ENSEMBLE, MULTI_STEM_ENSEMBLE):
                self.update_stem_checkbox_labels(PRIMARY_STEM, disable_boxes=True)
                self.update_ensemble_algorithm_menu(is_4_stem=True)
                self.ensemble_primary_stem = PRIMARY_STEM
                self.ensemble_secondary_stem = SECONDARY_STEM
                is_4_stem_check = True
                if selection == MULTI_STEM_ENSEMBLE:
                    is_multi_stem = True
            else:
                self.update_ensemble_algorithm_menu()
                self.is_stem_only_Options_Enable()
                stems = selection.partition("/")
                self.update_stem_checkbox_labels(stems[0])
                self.ensemble_primary_stem = stems[0]
                self.ensemble_secondary_stem = stems[2]
                is_4_stem_check = False

            self.model_stems_list = self.model_list(
                self.ensemble_primary_stem, self.ensemble_secondary_stem,
                is_4_stem_check=is_4_stem_check, is_multi_stem=is_multi_stem,
            )
            self.ensemble_listbox_Option.Enable(True)
            self.ensemble_listbox_clear_and_insert_new(self.model_stems_list)
            if auto_update:
                self.ensemble_listbox_select_from_indexs(
                    self.ensemble_listbox_get_indexes_for_files(self.model_stems_list, auto_update)
                )
        else:
            self.ensemble_listbox_Option.Enable(False)
            self.update_stem_checkbox_labels(PRIMARY_STEM, disable_boxes=True)
            self.model_stems_list = ()
        if from_menu:
            self.chosen_ensemble_var.set(CHOOSE_ENSEMBLE_OPTION)

    def selection_action_saved_settings(self, selection, process_method=None):
        if self.thread_check(self.active_processing_thread):
            self.error_dialoge(SET_TO_ANY_PROCESS_ERROR)
            return
        pm = process_method or self.chosen_process_method_var.get()
        if selection in SAVE_SET_OPTIONS:
            if selection == SAVE_SETTINGS:
                self.save_current_settings_var.set(SELECT_SAVED_SET)
                self.pop_up_save_current_settings()
            elif selection == RESET_TO_DEFAULT:
                self.save_current_settings_var.set(SELECT_SAVED_SET)
                self.load_saved_settings(DEFAULT_DATA, pm)
            elif selection == OPT_SEPARATOR_SAVE:
                self.save_current_settings_var.set(SELECT_SAVED_SET)
        else:
            saved_path = os.path.join(SETTINGS_CACHE_DIR, f'{selection.replace(" ", "_")}.json')
            if os.path.isfile(saved_path):
                with open(saved_path, 'r', encoding='utf-8') as f:
                    saved_data = json.load(f)
                if saved_data:
                    self.load_saved_settings(saved_data, pm)
        self.update_checkbox_text()

    # -- Processing Methods --

    def process_input_selections(self):
        input_list = []
        ext = FFMPEG_EXT if not self.is_accept_any_input_var.get() else ANY_EXT
        for item in self.inputPaths:
            if os.path.isfile(item) and item.endswith(ext):
                input_list.append(item)
            elif os.path.isdir(item):
                for dirpath, _dirs, files in os.walk(item):
                    for f in files:
                        if f.endswith(ext):
                            full = os.path.join(dirpath, f)
                            if os.path.isfile(full):
                                input_list.append(full)
        self.inputPaths = tuple(input_list)

    def process_check_wav_type(self):
        val = self.wav_type_set_var.get()
        if val == '32-bit Float':
            self.wav_type_set = 'FLOAT'
        elif val == '64-bit Float':
            self.wav_type_set = 'FLOAT' if self.save_format_var.get() != WAV else 'DOUBLE'
        else:
            self.wav_type_set = val

    def process_preliminary_checks(self):
        self.process_check_wav_type()
        pm = self.chosen_process_method_var.get()
        if pm == ENSEMBLE_MODE:
            return len(self.ensemble_listbox_get_all_selected_models()) > 1
        if pm == VR_ARCH_PM:
            return self.vr_model_var.get() != CHOOSE_MODEL
        if pm == MDX_ARCH_TYPE:
            return self.mdx_net_model_var.get() != CHOOSE_MODEL
        if pm == DEMUCS_ARCH_TYPE:
            return self.demucs_model_var.get() != CHOOSE_MODEL
        return False

    def process_storage_check(self):
        drive = os.path.splitdrive(BASE_PATH)[0] or "/"
        if is_windows and drive and not drive.endswith("\\"):
            drive += "\\"
        total, used, free = shutil.disk_usage(drive)
        space_details = (
            f"Detected Total Space: {int(total / 1.074e+9)} GB's\n"
            f"Detected Used Space: {int(used / 1.074e+9)} GB's\n"
            f"Detected Free Space: {int(free / 1.074e+9)} GB's\n"
        )
        free_gb = int(free / 1.074e+9)
        if free_gb <= 2:
            self.error_dialoge([STORAGE_ERROR[0], f'{STORAGE_ERROR[1]}{space_details}'])
            return False
        if free_gb in (3, 4, 5, 6, 7, 8):
            return self.message_box([STORAGE_WARNING[0], f'{STORAGE_WARNING[1]}{space_details}{CONFIRM_WARNING}'])
        return True

    def _validate_visible_editable_combos(self):
        for w in self.GUI_LIST:
            if isinstance(w, ComboBoxEditableMenu) and w.IsShown():
                w.validate_now()

    def process_initialize(self):
        self._validate_visible_editable_combos()

        if SeperateVR is None and self.chosen_process_method_var.get() != AUDIO_TOOLS:
            err = get_separate_import_error()
            self.error_dialoge(["Backend Unavailable", f"Processing backend dependencies are missing:\n\n{err}"])
            return

        is_dual_tool = (
            self.chosen_process_method_var.get() == AUDIO_TOOLS
            and self.chosen_audio_tool_var.get() in (ALIGN_INPUTS, MATCH_INPUTS)
            and self.fileOneEntry_var.get()
            and self.fileTwoEntry_var.get()
        )
        has_input = bool(self.inputPaths and os.path.isfile(self.inputPaths[0]))

        if not is_dual_tool and not has_input:
            self.error_dialoge(INVALID_INPUT)
            return

        if not os.path.isdir(self.export_path_var.get()):
            self.error_dialoge(INVALID_EXPORT)
            return

        if not self.process_storage_check():
            return

        if self.chosen_process_method_var.get() != AUDIO_TOOLS:
            if not self.process_preliminary_checks():
                error_msg = INVALID_ENSEMBLE if self.chosen_process_method_var.get() == ENSEMBLE_MODE else INVALID_MODEL
                self.error_dialoge(error_msg)
                return
            target_function = self.process_start
        else:
            target_function = self.process_tool_start

        self.active_processing_thread = KThread(target=target_function)
        self.active_processing_thread.start()

    def process_iteration(self):
        self.iteration += 1

    def process_button_init(self):
        self.auto_save()
        self.conversion_Button_Text_var.set(WAIT_PROCESSING)
        wx.CallAfter(lambda: _safe_enable(self.conversion_Button, False))
        self.command_Text.clear()
        announce(WAIT_PROCESSING, self.GetStatusBar())

    def process_get_baseText(self, total_files, file_num, is_dual=False):
        init_text = 'Files' if is_dual else 'File'
        return f'{init_text} {file_num}/{total_files} '

    def process_update_progress(self, total_files, step: float = 1):
        total_count = max(1, self.true_model_count * total_files)
        base = 100 / total_count
        progress = base * self.iteration - base + base * step
        pct = max(0, min(100, int(progress)))
        self.progress_bar_main_var.set(pct)
        self.conversion_Button_Text_var.set(f'Process Progress: {pct}%')

    def confirm_stop_process(self):
        self.auto_save()
        if self.thread_check(self.active_processing_thread):
            if self.ask_yes_no_threadsafe(STOP_PROCESS_CONFIRM[0], STOP_PROCESS_CONFIRM[1]):
                try:
                    self.active_processing_thread.terminate()
                finally:
                    self.is_process_stopped = True
                    self.command_Text.write(PROCESS_STOPPED_BY_USER)
                    announce(PROCESS_STOPPED_BY_USER, self.GetStatusBar(), interrupt=True)
        else:
            self.clear_cache_torch = True

    def process_end(self, error=None):
        self.auto_save()
        self.cached_sources_clear()
        self.clear_cache_torch = True
        self.conversion_Button_Text_var.set(START_PROCESSING)
        wx.CallAfter(lambda: _safe_enable(self.conversion_Button, True))
        self.progress_bar_main_var.set(0)

        if error:
            msg = f'{error_dialouge(error)}{ERROR_OCCURED[1]}'
            announce(PROCESS_FAILED, self.GetStatusBar(), interrupt=True)
            if self.ask_yes_no_threadsafe(ERROR_OCCURED[0], msg):
                self.is_confirm_error_var.set(True)
            if MODEL_MISSING_CHECK in msg:
                wx.CallAfter(self.update_checkbox_text)
        else:
            announce(PROCESS_COMPLETE, self.GetStatusBar())

    def process_tool_start(self):
        def time_elapsed():
            return f'Time Elapsed: {time.strftime("%H:%M:%S", time.gmtime(int(time.perf_counter() - stime)))}'

        def get_audio_file_base(audio_file):
            if audio_tool.audio_tool == MANUAL_ENSEMBLE:
                return os.path.splitext(os.path.basename(input_paths[0]))[0]
            if audio_tool.audio_tool in (ALIGN_INPUTS, MATCH_INPUTS):
                return os.path.splitext(os.path.basename(audio_file[0]))[0]
            return os.path.splitext(os.path.basename(audio_file))[0]

        multiple_files = False
        stime = time.perf_counter()
        self.process_button_init()
        input_paths = self.inputPaths
        is_verified_audio = True
        is_dual = False
        is_model_sample_mode = self.model_sample_mode_var.get()
        self.iteration = 0
        self.true_model_count = 1
        self.process_check_wav_type()
        process_complete_text = PROCESS_COMPLETE
        error_text_console = ""

        if self.chosen_audio_tool_var.get() in (ALIGN_INPUTS, MATCH_INPUTS):
            if self.DualBatch_inputPaths:
                input_paths = tuple(self.DualBatch_inputPaths)
            else:
                if not self.fileOneEntry_Full_var.get() or not self.fileTwoEntry_Full_var.get():
                    self.command_Text.write(NOT_ENOUGH_ERROR_TEXT)
                    self.process_end()
                    return
                input_paths = [(self.fileOneEntry_Full_var.get(), self.fileTwoEntry_Full_var.get())]

        try:
            total_files = len(input_paths)
            tool_name = self.chosen_audio_tool_var.get()
            if tool_name in (TIME_STRETCH, CHANGE_PITCH):
                audio_tool = AudioTools(self, tool_name)
                self.progress_bar_main_var.set(2)
            elif tool_name == MANUAL_ENSEMBLE:
                audio_tool = Ensembler(self, is_manual_ensemble=True)
                multiple_files = True
                if total_files <= 1:
                    self.command_Text.write(NOT_ENOUGH_ERROR_TEXT)
                    self.process_end()
                    return
            elif tool_name in (ALIGN_INPUTS, MATCH_INPUTS):
                audio_tool = AudioTools(self, tool_name)
                self.progress_bar_main_var.set(2)
                is_dual = True
            else:
                self.process_end()
                return

            for file_num, audio_file in enumerate(input_paths, start=1):
                self.iteration += 1
                base = 100 / total_files
                audio_file_base = get_audio_file_base(audio_file)
                self.base_text = self.process_get_baseText(total_files=total_files, file_num=total_files if multiple_files else file_num, is_dual=is_dual)
                command_Text = lambda text, bt=self.base_text: self.command_Text.write(bt + text)
                set_progress_bar = lambda step, inference_iterations=0: self.process_update_progress(total_files=total_files, step=(step + inference_iterations))

                if not self.verify_audio(audio_file):
                    bad_name = os.path.basename(audio_file[0]) if isinstance(audio_file, (tuple, list)) else os.path.basename(audio_file)
                    error_text_console = f'{self.base_text}"{bad_name}" {MISSING_MESS_TEXT}\n'
                    if total_files >= 2:
                        self.command_Text.write(f'\n{error_text_console}')
                    is_verified_audio = False
                    continue

                action = audio_tool.audio_tool
                if action not in (MANUAL_ENSEMBLE, ALIGN_INPUTS, MATCH_INPUTS):
                    audio_file = self.create_sample(audio_file) if is_model_sample_mode else audio_file
                    self.command_Text.write(f'{NEW_LINE if file_num != 1 else NO_LINE}{self.base_text}"{os.path.basename(audio_file)}".{NEW_LINES}')
                elif action in (ALIGN_INPUTS, MATCH_INPUTS):
                    labels = ("File 1", "File 2") if action == ALIGN_INPUTS else ("Target", "Reference")
                    if audio_file[0] != audio_file[1]:
                        self.command_Text.write(f'{self.base_text}{labels[0]}:  "{os.path.basename(audio_file[0])}"{NEW_LINE}')
                        self.command_Text.write(f'{self.base_text}{labels[1]}:  "{os.path.basename(audio_file[1])}"{NEW_LINES}')
                    else:
                        self.command_Text.write(f'{self.base_text}{labels[0]} & {labels[1]} {SIMILAR_TEXT}{NEW_LINES}')
                        continue
                elif action == MANUAL_ENSEMBLE:
                    for n, i in enumerate(input_paths):
                        self.command_Text.write(f'File {n + 1} "{os.path.basename(i)}"{NEW_LINE}')
                    self.command_Text.write(NEW_LINE)

                is_verified_audio = True
                if action not in (ALIGN_INPUTS, MATCH_INPUTS):
                    command_Text(PROCESS_STARTING_TEXT)

                if action == MANUAL_ENSEMBLE:
                    self.progress_bar_main_var.set(50)
                    if self.choose_algorithm_var.get() == COMBINE_INPUTS:
                        audio_tool.combine_audio(input_paths, audio_file_base)
                    else:
                        audio_tool.ensemble_manual(input_paths, audio_file_base)
                    self.progress_bar_main_var.set(100)
                    self.command_Text.write(DONE)
                    break
                if action in (ALIGN_INPUTS, MATCH_INPUTS):
                    process_complete_text = PROCESS_COMPLETE_2
                    audio_file_2_base = os.path.splitext(os.path.basename(audio_file[1]))[0]
                    if action == MATCH_INPUTS:
                        audio_tool.match_inputs(audio_file, audio_file_base, command_Text)
                    else:
                        command_Text(f"{PROCESS_STARTING_TEXT}\n")
                        audio_tool.align_inputs(audio_file, audio_file_base, audio_file_2_base, command_Text, set_progress_bar)
                    self.progress_bar_main_var.set(base * file_num)
                    self.command_Text.write(f"{DONE}\n")
                if action in (TIME_STRETCH, CHANGE_PITCH):
                    audio_tool.pitch_or_time_shift(audio_file, audio_file_base)
                    self.progress_bar_main_var.set(base * file_num)
                    self.command_Text.write(DONE)

            if total_files == 1 and not is_verified_audio:
                self.command_Text.write(f'{error_text_console}\n{PROCESS_FAILED}')
                self.command_Text.write(time_elapsed())
                if self.is_task_complete_var.get():
                    play_chime(FAIL_CHIME)
            else:
                self.command_Text.write(f'{process_complete_text}{time_elapsed()}')
                if self.is_task_complete_var.get():
                    play_chime(COMPLETE_CHIME)

            self.process_end()
        except Exception as e:
            self.error_log_var.set(error_text(self.chosen_audio_tool_var.get(), e))
            self.command_Text.write(f'\n\n{PROCESS_FAILED}')
            self.command_Text.write(time_elapsed())
            if self.is_task_complete_var.get():
                play_chime(FAIL_CHIME)
            self.process_end(error=e)

    def process_determine_secondary_model(self, process_method, main_model_primary_stem, is_primary_stem_only=False, is_secondary_stem_only=False):
        secondary_model_scale = None
        secondary_model_var = StringVar(value=NO_MODEL)

        if process_method == VR_ARCH_TYPE:
            sec_vars = self.vr_secondary_model_vars
        elif process_method == MDX_ARCH_TYPE:
            sec_vars = self.mdx_secondary_model_vars
        else:
            sec_vars = self.demucs_secondary_model_vars

        if main_model_primary_stem in (VOCAL_STEM, INST_STEM):
            secondary_model_var = sec_vars["voc_inst_secondary_model"]
            secondary_model_scale = sec_vars["voc_inst_secondary_model_scale"].get()
        elif main_model_primary_stem in (OTHER_STEM, NO_OTHER_STEM):
            secondary_model_var = sec_vars["other_secondary_model"]
            secondary_model_scale = sec_vars["other_secondary_model_scale"].get()
        elif main_model_primary_stem in (DRUM_STEM, NO_DRUM_STEM):
            secondary_model_var = sec_vars["drums_secondary_model"]
            secondary_model_scale = sec_vars["drums_secondary_model_scale"].get()
        elif main_model_primary_stem in (BASS_STEM, NO_BASS_STEM):
            secondary_model_var = sec_vars["bass_secondary_model"]
            secondary_model_scale = sec_vars["bass_secondary_model_scale"].get()

        if secondary_model_scale:
            secondary_model_scale = float(secondary_model_scale)

        if secondary_model_var.get() != NO_MODEL:
            sec_model = ModelData(
                self,
                secondary_model_var.get(),
                is_secondary_model=True,
                primary_model_primary_stem=main_model_primary_stem,
                is_primary_model_primary_stem_only=is_primary_stem_only,
                is_primary_model_secondary_stem_only=is_secondary_stem_only,
            )
            if not sec_model.model_status:
                sec_model = None
        else:
            sec_model = None
        return sec_model, secondary_model_scale

    def process_determine_demucs_pre_proc_model(self, primary_stem=None):
        if self.demucs_pre_proc_model_var.get() != NO_MODEL and self.is_demucs_pre_proc_model_activate_var.get():
            pre = ModelData(self, self.demucs_pre_proc_model_var.get(), primary_model_primary_stem=primary_stem, is_pre_proc_model=True)
            if pre.model_status:
                return pre
        return None

    def process_determine_vocal_split_model(self):
        if self.set_vocal_splitter_var.get() != NO_MODEL and self.is_set_vocal_splitter_var.get():
            vs = ModelData(self, self.set_vocal_splitter_var.get(), is_vocal_split_model=True)
            if vs.model_status:
                return vs
        return None

    def check_only_selection_stem(self, checktype):
        is_demucs = self.chosen_process_method_var.get() == DEMUCS_ARCH_TYPE
        p_label = self.is_primary_stem_only_Demucs_Text_var.get() if is_demucs else self.is_primary_stem_only_Text_var.get()
        p_bool = self.is_primary_stem_only_Demucs_var.get() if is_demucs else self.is_primary_stem_only_var.get()
        s_label = self.is_secondary_stem_only_Demucs_Text_var.get() if is_demucs else self.is_secondary_stem_only_Text_var.get()
        s_bool = self.is_secondary_stem_only_Demucs_var.get() if is_demucs else self.is_secondary_stem_only_var.get()

        if checktype == VOCAL_STEM_ONLY:
            return not ((VOCAL_STEM_ONLY != p_label and p_bool) or (VOCAL_STEM_ONLY not in s_label and s_bool))
        if checktype == INST_STEM_ONLY:
            return (
                (INST_STEM_ONLY == p_label and p_bool and self.is_save_inst_set_vocal_splitter_var.get() and self.set_vocal_splitter_var.get() != NO_MODEL)
                or (INST_STEM_ONLY == s_label and s_bool and self.is_save_inst_set_vocal_splitter_var.get() and self.set_vocal_splitter_var.get() != NO_MODEL)
            )
        if checktype == IS_SAVE_VOC_ONLY:
            return (VOCAL_STEM_ONLY == p_label and p_bool) or (VOCAL_STEM_ONLY == s_label and s_bool)
        if checktype == IS_SAVE_INST_ONLY:
            return (INST_STEM_ONLY == p_label and p_bool) or (INST_STEM_ONLY == s_label and s_bool)
        return False

    def determine_voc_split(self, models):
        is_vocal_active = self.check_only_selection_stem(VOCAL_STEM_ONLY) or self.check_only_selection_stem(INST_STEM_ONLY)
        if self.set_vocal_splitter_var.get() != NO_MODEL and self.is_set_vocal_splitter_var.get() and is_vocal_active:
            stems_list = self.model_list(VOCAL_STEM, INST_STEM, is_dry_check=True, is_check_vocal_split=True)
            if any(m.model_basename in stems_list for m in models):
                return 1
        return 0

    def process_start(self):
        stime = time.perf_counter()
        time_elapsed = lambda: f'Time Elapsed: {time.strftime("%H:%M:%S", time.gmtime(int(time.perf_counter() - stime)))}'
        export_path = self.export_path_var.get()
        is_ensemble = False
        ensemble = None
        self.true_model_count = 0
        self.iteration = 0
        is_verified_audio = True
        self.process_button_init()
        input_paths = self.inputPaths
        total_len = len(input_paths)
        is_sample = self.model_sample_mode_var.get()
        error_text_console = ""

        try:
            pm = self.chosen_process_method_var.get()
            if pm == ENSEMBLE_MODE:
                models = self.assemble_model_data()
                ensemble = Ensembler(self)
                export_path, is_ensemble = ensemble.ensemble_folder_name, True
            elif pm == VR_ARCH_PM:
                models = self.assemble_model_data(self.vr_model_var.get(), VR_ARCH_TYPE)
            elif pm == MDX_ARCH_TYPE:
                models = self.assemble_model_data(self.mdx_net_model_var.get(), MDX_ARCH_TYPE)
            elif pm == DEMUCS_ARCH_TYPE:
                models = self.assemble_model_data(self.demucs_model_var.get(), DEMUCS_ARCH_TYPE)
            else:
                models = []

            self.cached_source_model_list_check(models)
            t4 = sum(m.demucs_4_stem_added_count if m.process_method == DEMUCS_ARCH_TYPE else 0 for m in models)
            tpre = sum(2 if m.pre_proc_model_activated else 0 for m in models)
            self.true_model_count = sum(2 if m.is_secondary_model_activated else 1 for m in models) + t4 + tpre + self.determine_voc_split(models)

            for file_num, audio_file in enumerate(input_paths, start=1):
                self.cached_sources_clear()
                base_text = self.process_get_baseText(total_files=total_len, file_num=file_num)

                if self.verify_audio(audio_file):
                    audio_file = self.create_sample(audio_file) if is_sample else audio_file
                    self.command_Text.write(f'{NEW_LINE if file_num != 1 else NO_LINE}{base_text}"{os.path.basename(audio_file)}".{NEW_LINES}')
                    is_verified_audio = True
                else:
                    error_text_console = f'{base_text}"{os.path.basename(audio_file)}" {MISSING_MESS_TEXT}\n'
                    if total_len >= 2:
                        self.command_Text.write(f'\n{error_text_console}')
                    self.iteration += self.true_model_count
                    is_verified_audio = False
                    continue

                audio_file_base = ""
                current_model = None
                for current_model_num, current_model in enumerate(models, start=1):
                    self.iteration += 1
                    if is_ensemble:
                        self.command_Text.write(f'Ensemble Mode - {current_model.model_basename} - Model {current_model_num}/{len(models)}{NEW_LINES}')

                    model_name_text = f'({current_model.model_basename})' if not is_ensemble else ''
                    self.command_Text.write(f'{base_text}{LOADING_MODEL_TEXT} {model_name_text}...')

                    set_progress_bar = lambda step, inference_iterations=0: self.process_update_progress(total_files=total_len, step=(step + inference_iterations))
                    write_to_console = lambda progress_text, bt=base_text: self.command_Text.write(bt + progress_text)

                    audio_file_base = f"{file_num}_{os.path.splitext(os.path.basename(audio_file))[0]}"
                    if not self.is_testing_audio_var.get() or is_ensemble:
                        pass
                    else:
                        audio_file_base = f"{round(time.time())}_{audio_file_base}"
                    if is_ensemble:
                        audio_file_base = f"{audio_file_base}_{current_model.model_basename}"
                    elif self.is_add_model_name_var.get():
                        audio_file_base = f"{audio_file_base}_{current_model.model_basename}"

                    if self.is_create_model_folder_var.get() and not is_ensemble:
                        export_path = os.path.join(Path(self.export_path_var.get()), current_model.model_basename, os.path.splitext(os.path.basename(audio_file))[0])
                        os.makedirs(export_path, exist_ok=True)

                    process_data = {
                        'model_data': current_model,
                        'export_path': export_path,
                        'audio_file_base': audio_file_base,
                        'audio_file': audio_file,
                        'set_progress_bar': set_progress_bar,
                        'write_to_console': write_to_console,
                        'process_iteration': self.process_iteration,
                        'cached_source_callback': self.cached_source_callback,
                        'cached_model_source_holder': self.cached_model_source_holder,
                        'list_all_models': self.all_models,
                        'is_ensemble_master': is_ensemble,
                        'is_4_stem_ensemble': self.ensemble_main_stem_var.get() in (FOUR_STEM_ENSEMBLE, MULTI_STEM_ENSEMBLE) and is_ensemble,
                    }

                    if current_model.process_method == VR_ARCH_TYPE:
                        separator = SeperateVR(current_model, process_data)
                    elif current_model.process_method == MDX_ARCH_TYPE:
                        separator = SeperateMDXC(current_model, process_data) if current_model.is_mdx_c else SeperateMDX(current_model, process_data)
                    else:
                        separator = SeperateDemucs(current_model, process_data)

                    separator.seperate()
                    if is_ensemble:
                        self.command_Text.write('\n')

                if is_ensemble and ensemble is not None and current_model is not None:
                    audio_file_base = audio_file_base.replace(f"_{current_model.model_basename}", "")
                    self.command_Text.write(base_text + ENSEMBLING_OUTPUTS)
                    if self.ensemble_main_stem_var.get() in (FOUR_STEM_ENSEMBLE, MULTI_STEM_ENSEMBLE):
                        for output_stem in extract_stems(audio_file_base, export_path):
                            ensemble.ensemble_outputs(audio_file_base, export_path, output_stem, is_4_stem=True)
                    else:
                        if not self.is_secondary_stem_only_var.get():
                            ensemble.ensemble_outputs(audio_file_base, export_path, PRIMARY_STEM)
                        if not self.is_primary_stem_only_var.get():
                            ensemble.ensemble_outputs(audio_file_base, export_path, SECONDARY_STEM)
                            ensemble.ensemble_outputs(audio_file_base, export_path, SECONDARY_STEM, is_inst_mix=True)
                    self.command_Text.write(DONE)

                if is_sample and os.path.isfile(audio_file):
                    os.remove(audio_file)

                clear_gpu_cache()

            if is_ensemble and os.path.isdir(export_path) and len(os.listdir(export_path)) == 0:
                shutil.rmtree(export_path)

            if total_len == 1 and not is_verified_audio:
                self.command_Text.write(f'{error_text_console}\n{PROCESS_FAILED}')
                self.command_Text.write(time_elapsed())
                if self.is_task_complete_var.get():
                    play_chime(FAIL_CHIME)
            else:
                self.process_update_progress(total_files=total_len, step=1.0)
                self.command_Text.write(PROCESS_COMPLETE)
                self.command_Text.write(time_elapsed())
                if self.is_task_complete_var.get():
                    play_chime(COMPLETE_CHIME)

            self.process_end()
        except Exception as e:
            self.error_log_var.set(f"{error_text(self.chosen_process_method_var.get(), e)}{self.get_settings_list()}")
            self.command_Text.write(f'\n\n{PROCESS_FAILED}')
            self.command_Text.write(time_elapsed())
            if self.is_task_complete_var.get():
                play_chime(FAIL_CHIME)
            self.process_end(error=e)

    # -- Settings Load / Save --

    def auto_save(self):
        try:
            self.save_values(app_close=False, is_auto_save=True)
        except Exception as e:
            print(e)

    def load_to_default_confirm(self):
        if self.thread_check(self.active_processing_thread):
            self.error_dialoge(SET_TO_DEFAULT_PROCESS_ERROR)
            return
        if not self.ask_yes_no_threadsafe(RESET_ALL_TO_DEFAULT_WARNING[0], RESET_ALL_TO_DEFAULT_WARNING[1]):
            return
        self.load_saved_settings(DEFAULT_DATA, is_default_reset=True)
        self.update_checkbox_text()
        if self.pre_proc_model_toggle is not None and self.is_open_menu_advanced_demucs_options.get():
            self.pre_proc_model_toggle()
        if self.change_state_lambda is not None and (
            self.is_open_menu_advanced_vr_options.get()
            or self.is_open_menu_advanced_mdx_options.get()
            or self.is_open_menu_advanced_demucs_options.get()
        ):
            self.change_state_lambda()

    def load_saved_vars(self, data):
        data = merge_missing_defaults(data)

        self.chosen_process_method_var = StringVar(value=data['chosen_process_method'])

        # VR Architecture Vars
        self.vr_model_var = StringVar(value=data['vr_model'])
        self.aggression_setting_var = StringVar(value=data['aggression_setting'])
        self.window_size_var = StringVar(value=data['window_size'])
        self.mdx_segment_size_var = StringVar(value=data['mdx_segment_size'])
        self.batch_size_var = StringVar(value=data['batch_size'])
        self.crop_size_var = StringVar(value=data['crop_size'])
        self.is_tta_var = BooleanVar(value=data['is_tta'])
        self.is_output_image_var = BooleanVar(value=data['is_output_image'])
        self.is_post_process_var = BooleanVar(value=data['is_post_process'])
        self.is_high_end_process_var = BooleanVar(value=data['is_high_end_process'])
        self.post_process_threshold_var = StringVar(value=data['post_process_threshold'])
        self.vr_voc_inst_secondary_model_var = StringVar(value=data['vr_voc_inst_secondary_model'])
        self.vr_other_secondary_model_var = StringVar(value=data['vr_other_secondary_model'])
        self.vr_bass_secondary_model_var = StringVar(value=data['vr_bass_secondary_model'])
        self.vr_drums_secondary_model_var = StringVar(value=data['vr_drums_secondary_model'])
        self.vr_is_secondary_model_activate_var = BooleanVar(value=data['vr_is_secondary_model_activate'])
        self.vr_voc_inst_secondary_model_scale_var = StringVar(value=data['vr_voc_inst_secondary_model_scale'])
        self.vr_other_secondary_model_scale_var = StringVar(value=data['vr_other_secondary_model_scale'])
        self.vr_bass_secondary_model_scale_var = StringVar(value=data['vr_bass_secondary_model_scale'])
        self.vr_drums_secondary_model_scale_var = StringVar(value=data['vr_drums_secondary_model_scale'])

        # Demucs Vars
        self.demucs_model_var = StringVar(value=data['demucs_model'])
        self.segment_var = StringVar(value=data['segment'])
        self.overlap_var = StringVar(value=data['overlap'])
        self.overlap_mdx_var = StringVar(value=data['overlap_mdx'])
        self.overlap_mdx23_var = StringVar(value=data['overlap_mdx23'])
        self.shifts_var = StringVar(value=data['shifts'])
        self.chunks_demucs_var = StringVar(value=data['chunks_demucs'])
        self.margin_demucs_var = StringVar(value=data['margin_demucs'])
        self.is_chunk_demucs_var = BooleanVar(value=data['is_chunk_demucs'])
        self.is_chunk_mdxnet_var = BooleanVar(value=False)
        self.is_primary_stem_only_Demucs_var = BooleanVar(value=data['is_primary_stem_only_Demucs'])
        self.is_secondary_stem_only_Demucs_var = BooleanVar(value=data['is_secondary_stem_only_Demucs'])
        self.is_split_mode_var = BooleanVar(value=data['is_split_mode'])
        self.is_demucs_combine_stems_var = BooleanVar(value=data['is_demucs_combine_stems'])
        self.is_mdx23_combine_stems_var = BooleanVar(value=data['is_mdx23_combine_stems'])
        self.demucs_voc_inst_secondary_model_var = StringVar(value=data['demucs_voc_inst_secondary_model'])
        self.demucs_other_secondary_model_var = StringVar(value=data['demucs_other_secondary_model'])
        self.demucs_bass_secondary_model_var = StringVar(value=data['demucs_bass_secondary_model'])
        self.demucs_drums_secondary_model_var = StringVar(value=data['demucs_drums_secondary_model'])
        self.demucs_is_secondary_model_activate_var = BooleanVar(value=data['demucs_is_secondary_model_activate'])
        self.demucs_voc_inst_secondary_model_scale_var = StringVar(value=data['demucs_voc_inst_secondary_model_scale'])
        self.demucs_other_secondary_model_scale_var = StringVar(value=data['demucs_other_secondary_model_scale'])
        self.demucs_bass_secondary_model_scale_var = StringVar(value=data['demucs_bass_secondary_model_scale'])
        self.demucs_drums_secondary_model_scale_var = StringVar(value=data['demucs_drums_secondary_model_scale'])
        self.demucs_pre_proc_model_var = StringVar(value=data['demucs_pre_proc_model'])
        self.is_demucs_pre_proc_model_activate_var = BooleanVar(value=data['is_demucs_pre_proc_model_activate'])
        self.is_demucs_pre_proc_model_inst_mix_var = BooleanVar(value=data['is_demucs_pre_proc_model_inst_mix'])

        # MDX-Net Vars
        self.mdx_net_model_var = StringVar(value=data['mdx_net_model'])
        self.chunks_var = StringVar(value=data['chunks'])
        self.margin_var = StringVar(value=data['margin'])
        self.compensate_var = StringVar(value=data['compensate'])
        self.denoise_option_var = StringVar(value=data['denoise_option'])
        self.phase_option_var = StringVar(value=data['phase_option'])
        self.phase_shifts_var = StringVar(value=data['phase_shifts'])
        self.is_save_align_var = BooleanVar(value=data['is_save_align'])
        self.is_match_silence_var = BooleanVar(value=data['is_match_silence'])
        self.is_spec_match_var = BooleanVar(value=data['is_spec_match'])
        self.is_match_frequency_pitch_var = BooleanVar(value=data['is_match_frequency_pitch'])
        self.is_mdx_c_seg_def_var = BooleanVar(value=data['is_mdx_c_seg_def'])
        self.is_invert_spec_var = BooleanVar(value=data['is_invert_spec'])
        self.is_deverb_vocals_var = BooleanVar(value=data['is_deverb_vocals'])
        self.deverb_vocal_opt_var = StringVar(value=data['deverb_vocal_opt'])
        self.voc_split_save_opt_var = StringVar(value=data['voc_split_save_opt'])
        self.is_mixer_mode_var = BooleanVar(value=data['is_mixer_mode'])
        self.mdx_batch_size_var = StringVar(value=data['mdx_batch_size'])
        self.mdx_voc_inst_secondary_model_var = StringVar(value=data['mdx_voc_inst_secondary_model'])
        self.mdx_other_secondary_model_var = StringVar(value=data['mdx_other_secondary_model'])
        self.mdx_bass_secondary_model_var = StringVar(value=data['mdx_bass_secondary_model'])
        self.mdx_drums_secondary_model_var = StringVar(value=data['mdx_drums_secondary_model'])
        self.mdx_is_secondary_model_activate_var = BooleanVar(value=data['mdx_is_secondary_model_activate'])
        self.mdx_voc_inst_secondary_model_scale_var = StringVar(value=data['mdx_voc_inst_secondary_model_scale'])
        self.mdx_other_secondary_model_scale_var = StringVar(value=data['mdx_other_secondary_model_scale'])
        self.mdx_bass_secondary_model_scale_var = StringVar(value=data['mdx_bass_secondary_model_scale'])
        self.mdx_drums_secondary_model_scale_var = StringVar(value=data['mdx_drums_secondary_model_scale'])
        self.is_mdxnet_c_model_var = BooleanVar(value=False)

        # Ensemble Vars
        self.is_save_all_outputs_ensemble_var = BooleanVar(value=data['is_save_all_outputs_ensemble'])
        self.is_append_ensemble_name_var = BooleanVar(value=data['is_append_ensemble_name'])

        # Audio Tool Vars
        self.chosen_audio_tool_var = StringVar(value=data['chosen_audio_tool'])
        self.choose_algorithm_var = StringVar(value=data['choose_algorithm'])
        self.time_stretch_rate_var = StringVar(value=data['time_stretch_rate'])
        self.pitch_rate_var = StringVar(value=data['pitch_rate'])
        self.is_time_correction_var = BooleanVar(value=data['is_time_correction'])

        # Shared Vars
        self.semitone_shift_var = StringVar(value=data['semitone_shift'])
        self.mp3_bit_set_var = StringVar(value=data['mp3_bit_set'])
        self.save_format_var = StringVar(value=data['save_format'])
        self.wav_type_set_var = StringVar(value=data['wav_type_set'])
        self.device_set_var = StringVar(value=data['device_set'])
        self.user_code_var = StringVar(value=data['user_code'])
        self.is_gpu_conversion_var = BooleanVar(value=data['is_gpu_conversion'])
        self.is_primary_stem_only_var = BooleanVar(value=data['is_primary_stem_only'])
        self.is_secondary_stem_only_var = BooleanVar(value=data['is_secondary_stem_only'])
        self.is_testing_audio_var = BooleanVar(value=data['is_testing_audio'])
        self.is_auto_update_model_params_var = BooleanVar(value=True)
        self.is_auto_update_model_params = data['is_auto_update_model_params']
        self.is_add_model_name_var = BooleanVar(value=data['is_add_model_name'])
        self.is_accept_any_input_var = BooleanVar(value=data['is_accept_any_input'])
        self.is_task_complete_var = BooleanVar(value=data['is_task_complete'])
        self.is_normalization_var = BooleanVar(value=data['is_normalization'])
        self.is_use_opencl_var = BooleanVar(value=False)
        self.is_wav_ensemble_var = BooleanVar(value=data['is_wav_ensemble'])
        self.is_create_model_folder_var = BooleanVar(value=data['is_create_model_folder'])
        self.help_hints_var = BooleanVar(value=data['help_hints_var'])
        self.model_sample_mode_var = BooleanVar(value=data['model_sample_mode'])
        self.model_sample_mode_duration_var = StringVar(value=data['model_sample_mode_duration'])
        self.model_sample_mode_duration_checkbox_var = StringVar(value=SAMPLE_MODE_CHECKBOX(self.model_sample_mode_duration_var.get()))
        self.model_sample_mode_duration_label_var = StringVar(value=f'{self.model_sample_mode_duration_var.get()} {SECONDS_TEXT}')
        self.set_vocal_splitter_var = StringVar(value=data['set_vocal_splitter'])
        self.is_set_vocal_splitter_var = BooleanVar(value=data['is_set_vocal_splitter'])
        self.is_save_inst_set_vocal_splitter_var = BooleanVar(value=data['is_save_inst_set_vocal_splitter'])

        # Path Vars
        self.export_path_var = StringVar(value=data['export_path'])
        self.inputPaths = tuple(data['input_paths']) if data['input_paths'] else ()
        self.lastDir = data['lastDir']

        # DualPaths-Align
        self.time_window_var = StringVar(value=data['time_window'])
        self.intro_analysis_var = StringVar(value=data['intro_analysis'])
        self.db_analysis_var = StringVar(value=data['db_analysis'])
        self.fileOneEntry_var = StringVar(value=data['fileOneEntry'])
        self.fileOneEntry_Full_var = StringVar(value=data['fileOneEntry_Full'])
        self.fileTwoEntry_var = StringVar(value=data['fileTwoEntry'])
        self.fileTwoEntry_Full_var = StringVar(value=data['fileTwoEntry_Full'])
        self.DualBatch_inputPaths = list(data['DualBatch_inputPaths']) if data['DualBatch_inputPaths'] else []

    def load_saved_settings(self, loaded_setting: dict, process_method=None, is_default_reset=False):
        loaded_setting = merge_missing_defaults(loaded_setting)
        is_default_reset = True if (process_method == ENSEMBLE_MODE or is_default_reset) else False

        if process_method == VR_ARCH_PM or is_default_reset:
            self.vr_model_var.set(loaded_setting['vr_model'])
            self.aggression_setting_var.set(loaded_setting['aggression_setting'])
            self.window_size_var.set(loaded_setting['window_size'])
            self.mdx_segment_size_var.set(loaded_setting['mdx_segment_size'])
            self.batch_size_var.set(loaded_setting['batch_size'])
            self.crop_size_var.set(loaded_setting['crop_size'])
            self.is_tta_var.set(loaded_setting['is_tta'])
            self.is_output_image_var.set(loaded_setting['is_output_image'])
            self.is_post_process_var.set(loaded_setting['is_post_process'])
            self.is_high_end_process_var.set(loaded_setting['is_high_end_process'])
            self.post_process_threshold_var.set(loaded_setting['post_process_threshold'])
            self.vr_voc_inst_secondary_model_var.set(loaded_setting['vr_voc_inst_secondary_model'])
            self.vr_other_secondary_model_var.set(loaded_setting['vr_other_secondary_model'])
            self.vr_bass_secondary_model_var.set(loaded_setting['vr_bass_secondary_model'])
            self.vr_drums_secondary_model_var.set(loaded_setting['vr_drums_secondary_model'])
            self.vr_is_secondary_model_activate_var.set(loaded_setting['vr_is_secondary_model_activate'])
            self.vr_voc_inst_secondary_model_scale_var.set(loaded_setting['vr_voc_inst_secondary_model_scale'])
            self.vr_other_secondary_model_scale_var.set(loaded_setting['vr_other_secondary_model_scale'])
            self.vr_bass_secondary_model_scale_var.set(loaded_setting['vr_bass_secondary_model_scale'])
            self.vr_drums_secondary_model_scale_var.set(loaded_setting['vr_drums_secondary_model_scale'])

        if process_method == DEMUCS_ARCH_TYPE or is_default_reset:
            self.demucs_model_var.set(loaded_setting['demucs_model'])
            self.segment_var.set(loaded_setting['segment'])
            self.overlap_var.set(loaded_setting['overlap'])
            self.shifts_var.set(loaded_setting['shifts'])
            self.chunks_demucs_var.set(loaded_setting['chunks_demucs'])
            self.margin_demucs_var.set(loaded_setting['margin_demucs'])
            self.is_chunk_demucs_var.set(loaded_setting['is_chunk_demucs'])
            self.is_chunk_mdxnet_var.set(loaded_setting['is_chunk_mdxnet'])
            self.is_primary_stem_only_Demucs_var.set(loaded_setting['is_primary_stem_only_Demucs'])
            self.is_secondary_stem_only_Demucs_var.set(loaded_setting['is_secondary_stem_only_Demucs'])
            self.is_split_mode_var.set(loaded_setting['is_split_mode'])
            self.is_demucs_combine_stems_var.set(loaded_setting['is_demucs_combine_stems'])
            self.is_mdx23_combine_stems_var.set(loaded_setting['is_mdx23_combine_stems'])
            self.demucs_voc_inst_secondary_model_var.set(loaded_setting['demucs_voc_inst_secondary_model'])
            self.demucs_other_secondary_model_var.set(loaded_setting['demucs_other_secondary_model'])
            self.demucs_bass_secondary_model_var.set(loaded_setting['demucs_bass_secondary_model'])
            self.demucs_drums_secondary_model_var.set(loaded_setting['demucs_drums_secondary_model'])
            self.demucs_is_secondary_model_activate_var.set(loaded_setting['demucs_is_secondary_model_activate'])
            self.demucs_voc_inst_secondary_model_scale_var.set(loaded_setting['demucs_voc_inst_secondary_model_scale'])
            self.demucs_other_secondary_model_scale_var.set(loaded_setting['demucs_other_secondary_model_scale'])
            self.demucs_bass_secondary_model_scale_var.set(loaded_setting['demucs_bass_secondary_model_scale'])
            self.demucs_drums_secondary_model_scale_var.set(loaded_setting['demucs_drums_secondary_model_scale'])
            self.demucs_stems_var.set(loaded_setting['demucs_stems'])
            self.mdxnet_stems_var.set(loaded_setting['mdx_stems'])
            self.update_stem_checkbox_labels(self.demucs_stems_var.get(), demucs=True)
            self.demucs_pre_proc_model_var.set(loaded_setting['demucs_pre_proc_model'])
            self.is_demucs_pre_proc_model_activate_var.set(loaded_setting['is_demucs_pre_proc_model_activate'])
            self.is_demucs_pre_proc_model_inst_mix_var.set(loaded_setting['is_demucs_pre_proc_model_inst_mix'])

        if process_method == MDX_ARCH_TYPE or is_default_reset:
            self.mdx_net_model_var.set(loaded_setting['mdx_net_model'])
            self.chunks_var.set(loaded_setting['chunks'])
            self.margin_var.set(loaded_setting['margin'])
            self.compensate_var.set(loaded_setting['compensate'])
            self.denoise_option_var.set(loaded_setting['denoise_option'])
            self.is_match_frequency_pitch_var.set(loaded_setting['is_match_frequency_pitch'])
            self.overlap_mdx_var.set(loaded_setting['overlap_mdx'])
            self.overlap_mdx23_var.set(loaded_setting['overlap_mdx23'])
            self.is_mdx_c_seg_def_var.set(loaded_setting['is_mdx_c_seg_def'])
            self.is_invert_spec_var.set(loaded_setting['is_invert_spec'])
            self.is_mixer_mode_var.set(loaded_setting['is_mixer_mode'])
            self.mdx_batch_size_var.set(loaded_setting['mdx_batch_size'])
            self.mdx_voc_inst_secondary_model_var.set(loaded_setting['mdx_voc_inst_secondary_model'])
            self.mdx_other_secondary_model_var.set(loaded_setting['mdx_other_secondary_model'])
            self.mdx_bass_secondary_model_var.set(loaded_setting['mdx_bass_secondary_model'])
            self.mdx_drums_secondary_model_var.set(loaded_setting['mdx_drums_secondary_model'])
            self.mdx_is_secondary_model_activate_var.set(loaded_setting['mdx_is_secondary_model_activate'])
            self.mdx_voc_inst_secondary_model_scale_var.set(loaded_setting['mdx_voc_inst_secondary_model_scale'])
            self.mdx_other_secondary_model_scale_var.set(loaded_setting['mdx_other_secondary_model_scale'])
            self.mdx_bass_secondary_model_scale_var.set(loaded_setting['mdx_bass_secondary_model_scale'])
            self.mdx_drums_secondary_model_scale_var.set(loaded_setting['mdx_drums_secondary_model_scale'])

        if is_default_reset:
            self.is_save_all_outputs_ensemble_var.set(loaded_setting['is_save_all_outputs_ensemble'])
            self.is_append_ensemble_name_var.set(loaded_setting['is_append_ensemble_name'])
            self.choose_algorithm_var.set(loaded_setting['choose_algorithm'])
            self.time_stretch_rate_var.set(loaded_setting['time_stretch_rate'])
            self.pitch_rate_var.set(loaded_setting['pitch_rate'])
            self.is_time_correction_var.set(loaded_setting['is_time_correction'])
            self.is_primary_stem_only_var.set(loaded_setting['is_primary_stem_only'])
            self.is_secondary_stem_only_var.set(loaded_setting['is_secondary_stem_only'])
            self.is_testing_audio_var.set(loaded_setting['is_testing_audio'])
            self.is_auto_update_model_params_var.set(loaded_setting['is_auto_update_model_params'])
            self.is_add_model_name_var.set(loaded_setting['is_add_model_name'])
            self.is_accept_any_input_var.set(loaded_setting['is_accept_any_input'])
            self.is_task_complete_var.set(loaded_setting['is_task_complete'])
            self.is_create_model_folder_var.set(loaded_setting['is_create_model_folder'])
            self.mp3_bit_set_var.set(loaded_setting['mp3_bit_set'])
            self.semitone_shift_var.set(loaded_setting['semitone_shift'])
            self.save_format_var.set(loaded_setting['save_format'])
            self.wav_type_set_var.set(loaded_setting['wav_type_set'])
            self.device_set_var.set(loaded_setting['device_set'])
            self.user_code_var.set(loaded_setting['user_code'])
            self.phase_option_var.set(loaded_setting['phase_option'])
            self.phase_shifts_var.set(loaded_setting['phase_shifts'])
            self.is_save_align_var.set(loaded_setting['is_save_align'])
            self.time_window_var.set(loaded_setting['time_window'])
            self.is_match_silence_var.set(loaded_setting['is_match_silence'])
            self.is_spec_match_var.set(loaded_setting['is_spec_match'])
            self.intro_analysis_var.set(loaded_setting['intro_analysis'])
            self.db_analysis_var.set(loaded_setting['db_analysis'])
            self.fileOneEntry_var.set(loaded_setting['fileOneEntry'])
            self.fileOneEntry_Full_var.set(loaded_setting['fileOneEntry_Full'])
            self.fileTwoEntry_var.set(loaded_setting['fileTwoEntry'])
            self.fileTwoEntry_Full_var.set(loaded_setting['fileTwoEntry_Full'])
            self.DualBatch_inputPaths = []

        self.is_gpu_conversion_var.set(loaded_setting['is_gpu_conversion'])
        self.is_normalization_var.set(loaded_setting['is_normalization'])
        self.is_use_opencl_var.set(False)
        self.is_wav_ensemble_var.set(loaded_setting['is_wav_ensemble'])
        self.help_hints_var.set(loaded_setting['help_hints_var'])
        self.set_vocal_splitter_var.set(loaded_setting['set_vocal_splitter'])
        self.is_set_vocal_splitter_var.set(loaded_setting['is_set_vocal_splitter'])
        self.is_save_inst_set_vocal_splitter_var.set(loaded_setting['is_save_inst_set_vocal_splitter'])
        self.deverb_vocal_opt_var.set(loaded_setting['deverb_vocal_opt'])
        self.voc_split_save_opt_var.set(loaded_setting['voc_split_save_opt'])
        self.is_deverb_vocals_var.set(loaded_setting['is_deverb_vocals'])
        self.model_sample_mode_var.set(loaded_setting['model_sample_mode'])
        self.model_sample_mode_duration_var.set(loaded_setting['model_sample_mode_duration'])
        self.model_sample_mode_duration_checkbox_var.set(SAMPLE_MODE_CHECKBOX(self.model_sample_mode_duration_var.get()))
        self.model_sample_mode_duration_label_var.set(f'{self.model_sample_mode_duration_var.get()} {SECONDS_TEXT}')

    def save_values(self, app_close=True, is_restart=False, is_auto_save=False):
        main_settings = {
            'vr_model': self.vr_model_var.get(),
            'aggression_setting': self.aggression_setting_var.get(),
            'window_size': self.window_size_var.get(),
            'mdx_segment_size': self.mdx_segment_size_var.get(),
            'batch_size': self.batch_size_var.get(),
            'crop_size': self.crop_size_var.get(),
            'is_tta': self.is_tta_var.get(),
            'is_output_image': self.is_output_image_var.get(),
            'is_post_process': self.is_post_process_var.get(),
            'is_high_end_process': self.is_high_end_process_var.get(),
            'post_process_threshold': self.post_process_threshold_var.get(),
            'vr_voc_inst_secondary_model': self.vr_voc_inst_secondary_model_var.get(),
            'vr_other_secondary_model': self.vr_other_secondary_model_var.get(),
            'vr_bass_secondary_model': self.vr_bass_secondary_model_var.get(),
            'vr_drums_secondary_model': self.vr_drums_secondary_model_var.get(),
            'vr_is_secondary_model_activate': self.vr_is_secondary_model_activate_var.get(),
            'vr_voc_inst_secondary_model_scale': self.vr_voc_inst_secondary_model_scale_var.get(),
            'vr_other_secondary_model_scale': self.vr_other_secondary_model_scale_var.get(),
            'vr_bass_secondary_model_scale': self.vr_bass_secondary_model_scale_var.get(),
            'vr_drums_secondary_model_scale': self.vr_drums_secondary_model_scale_var.get(),
            'demucs_model': self.demucs_model_var.get(),
            'segment': self.segment_var.get(),
            'overlap': self.overlap_var.get(),
            'overlap_mdx': self.overlap_mdx_var.get(),
            'overlap_mdx23': self.overlap_mdx23_var.get(),
            'shifts': self.shifts_var.get(),
            'chunks_demucs': self.chunks_demucs_var.get(),
            'margin_demucs': self.margin_demucs_var.get(),
            'is_chunk_demucs': self.is_chunk_demucs_var.get(),
            'is_chunk_mdxnet': self.is_chunk_mdxnet_var.get(),
            'is_primary_stem_only_Demucs': self.is_primary_stem_only_Demucs_var.get(),
            'is_secondary_stem_only_Demucs': self.is_secondary_stem_only_Demucs_var.get(),
            'is_split_mode': self.is_split_mode_var.get(),
            'is_demucs_combine_stems': self.is_demucs_combine_stems_var.get(),
            'is_mdx23_combine_stems': self.is_mdx23_combine_stems_var.get(),
            'demucs_voc_inst_secondary_model': self.demucs_voc_inst_secondary_model_var.get(),
            'demucs_other_secondary_model': self.demucs_other_secondary_model_var.get(),
            'demucs_bass_secondary_model': self.demucs_bass_secondary_model_var.get(),
            'demucs_drums_secondary_model': self.demucs_drums_secondary_model_var.get(),
            'demucs_is_secondary_model_activate': self.demucs_is_secondary_model_activate_var.get(),
            'demucs_voc_inst_secondary_model_scale': self.demucs_voc_inst_secondary_model_scale_var.get(),
            'demucs_other_secondary_model_scale': self.demucs_other_secondary_model_scale_var.get(),
            'demucs_bass_secondary_model_scale': self.demucs_bass_secondary_model_scale_var.get(),
            'demucs_drums_secondary_model_scale': self.demucs_drums_secondary_model_scale_var.get(),
            'demucs_pre_proc_model': self.demucs_pre_proc_model_var.get(),
            'is_demucs_pre_proc_model_activate': self.is_demucs_pre_proc_model_activate_var.get(),
            'is_demucs_pre_proc_model_inst_mix': self.is_demucs_pre_proc_model_inst_mix_var.get(),
            'mdx_net_model': self.mdx_net_model_var.get(),
            'chunks': self.chunks_var.get(),
            'margin': self.margin_var.get(),
            'compensate': self.compensate_var.get(),
            'denoise_option': self.denoise_option_var.get(),
            'is_match_frequency_pitch': self.is_match_frequency_pitch_var.get(),
            'phase_option': self.phase_option_var.get(),
            'phase_shifts': self.phase_shifts_var.get(),
            'is_save_align': self.is_save_align_var.get(),
            'is_match_silence': self.is_match_silence_var.get(),
            'is_spec_match': self.is_spec_match_var.get(),
            'is_mdx_c_seg_def': self.is_mdx_c_seg_def_var.get(),
            'is_invert_spec': self.is_invert_spec_var.get(),
            'is_deverb_vocals': self.is_deverb_vocals_var.get(),
            'deverb_vocal_opt': self.deverb_vocal_opt_var.get(),
            'voc_split_save_opt': self.voc_split_save_opt_var.get(),
            'is_mixer_mode': self.is_mixer_mode_var.get(),
            'mdx_batch_size': self.mdx_batch_size_var.get(),
            'mdx_voc_inst_secondary_model': self.mdx_voc_inst_secondary_model_var.get(),
            'mdx_other_secondary_model': self.mdx_other_secondary_model_var.get(),
            'mdx_bass_secondary_model': self.mdx_bass_secondary_model_var.get(),
            'mdx_drums_secondary_model': self.mdx_drums_secondary_model_var.get(),
            'mdx_is_secondary_model_activate': self.mdx_is_secondary_model_activate_var.get(),
            'mdx_voc_inst_secondary_model_scale': self.mdx_voc_inst_secondary_model_scale_var.get(),
            'mdx_other_secondary_model_scale': self.mdx_other_secondary_model_scale_var.get(),
            'mdx_bass_secondary_model_scale': self.mdx_bass_secondary_model_scale_var.get(),
            'mdx_drums_secondary_model_scale': self.mdx_drums_secondary_model_scale_var.get(),
            'is_save_all_outputs_ensemble': self.is_save_all_outputs_ensemble_var.get(),
            'is_append_ensemble_name': self.is_append_ensemble_name_var.get(),
            'chosen_audio_tool': self.chosen_audio_tool_var.get(),
            'choose_algorithm': self.choose_algorithm_var.get(),
            'time_stretch_rate': self.time_stretch_rate_var.get(),
            'pitch_rate': self.pitch_rate_var.get(),
            'is_time_correction': self.is_time_correction_var.get(),
            'is_gpu_conversion': self.is_gpu_conversion_var.get(),
            'is_primary_stem_only': self.is_primary_stem_only_var.get(),
            'is_secondary_stem_only': self.is_secondary_stem_only_var.get(),
            'is_testing_audio': self.is_testing_audio_var.get(),
            'is_auto_update_model_params': self.is_auto_update_model_params_var.get(),
            'is_add_model_name': self.is_add_model_name_var.get(),
            'is_accept_any_input': self.is_accept_any_input_var.get(),
            'is_task_complete': self.is_task_complete_var.get(),
            'is_normalization': self.is_normalization_var.get(),
            'is_use_opencl': self.is_use_opencl_var.get(),
            'is_wav_ensemble': self.is_wav_ensemble_var.get(),
            'is_create_model_folder': self.is_create_model_folder_var.get(),
            'mp3_bit_set': self.mp3_bit_set_var.get(),
            'semitone_shift': self.semitone_shift_var.get(),
            'save_format': self.save_format_var.get(),
            'wav_type_set': self.wav_type_set_var.get(),
            'device_set': self.device_set_var.get(),
            'user_code': self.user_code_var.get(),
            'help_hints_var': self.help_hints_var.get(),
            'set_vocal_splitter': self.set_vocal_splitter_var.get(),
            'is_set_vocal_splitter': self.is_set_vocal_splitter_var.get(),
            'is_save_inst_set_vocal_splitter': self.is_save_inst_set_vocal_splitter_var.get(),
            'model_sample_mode': self.model_sample_mode_var.get(),
            'model_sample_mode_duration': self.model_sample_mode_duration_var.get(),
        }
        other_data = {
            'chosen_process_method': self.chosen_process_method_var.get(),
            'input_paths': list(self.inputPaths),
            'lastDir': self.lastDir,
            'export_path': self.export_path_var.get(),
            'time_window': self.time_window_var.get(),
            'intro_analysis': self.intro_analysis_var.get(),
            'db_analysis': self.db_analysis_var.get(),
            'fileOneEntry': self.fileOneEntry_var.get(),
            'fileOneEntry_Full': self.fileOneEntry_Full_var.get(),
            'fileTwoEntry': self.fileTwoEntry_var.get(),
            'fileTwoEntry_Full': self.fileTwoEntry_Full_var.get(),
            'DualBatch_inputPaths': self.DualBatch_inputPaths,
        }
        user_saved_extras = {
            'demucs_stems': self.demucs_stems_var.get(),
            'mdx_stems': self.mdxnet_stems_var.get(),
        }

        if app_close:
            save_data(data={**main_settings, **other_data})
            if self.thread_check(self.active_download_thread):
                self.error_dialoge(EXIT_DOWNLOAD_ERROR)
                return False
            if self.thread_check(self.active_processing_thread):
                self.error_dialoge(EXIT_HALTED_PROCESS_ERROR if self.is_process_stopped else EXIT_PROCESS_ERROR)
                return False

            if self._timer.IsRunning():
                self._timer.Stop()
            remove_temps(ENSEMBLE_TEMP_PATH)
            remove_temps(SAMPLE_CLIP_PATH)
            self.delete_temps()

            if is_restart:
                entry = os.path.join(BASE_PATH, 'UVR_wx.py')
                try:
                    subprocess.Popen([sys.executable, entry])
                except Exception:
                    pass
            self.Destroy()
            return True

        if is_auto_save:
            save_data(data={**main_settings, **other_data})
            return None
        return {**main_settings, **user_saved_extras}

    def get_settings_list(self):
        settings_dict = self.save_values(app_close=False)
        settings_list = '\n'.join(f"{k}: {v}" for k, v in settings_dict.items() if k != 'user_code')
        return f"\n{FULL_APP_SET_TEXT}:\n\n{settings_list}"

    def _on_close(self, event):
        closed = self.save_values(app_close=True)
        if closed is False and event.CanVeto():
            event.Veto()
