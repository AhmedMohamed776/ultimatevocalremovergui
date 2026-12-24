"""Shared paths, OS helpers, persistence, and non-GUI utility functions for UVR wxPython."""

from collections import Counter
import base64
import json
import os
import pickle
import queue
import re
import shutil
import ssl
import subprocess
import sys
import time
import warnings

import psutil
from cryptography.fernet import Fernet
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
from kthread import KThread

from __version__ import VERSION, PATCH, PATCH_MAC, PATCH_LINUX
from gui_data.constants import *
from gui_data.old_data_check import file_check, remove_unneeded_yamls, remove_temps

if getattr(sys, 'frozen', False):
    BASE_PATH = sys._MEIPASS
else:
    BASE_PATH = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

if OPERATING_SYSTEM == "Windows":
    for _dll_dir in (
        os.path.join(BASE_PATH, 'torch', 'lib'),
        os.path.join(BASE_PATH, '_internal', 'torch', 'lib'),
    ):
        if os.path.isdir(_dll_dir):
            if hasattr(os, 'add_dll_directory'):
                try:
                    os.add_dll_directory(_dll_dir)
                except OSError:
                    pass
            _cur_path = os.environ.get('PATH', '')
            if _dll_dir not in _cur_path:
                os.environ['PATH'] = f"{_dll_dir};{_cur_path}"

try:
    from separate import (
        SeperateDemucs,
        SeperateMDX,
        SeperateMDXC,
        SeperateVR,
        save_format,
        clear_gpu_cache,
        cuda_available,
        mps_available,
    )
except Exception as _sep_err:  # pragma: no cover - allows inspecting GUI on machines without ML deps
    SeperateDemucs = None
    SeperateMDX = None
    SeperateMDXC = None
    SeperateVR = None
    save_format = None
    def clear_gpu_cache():
        return None
    cuda_available = False
    mps_available = False
    _SEPARATE_IMPORT_ERROR = _sep_err
else:
    _SEPARATE_IMPORT_ERROR = None

is_gpu_available = bool(cuda_available or mps_available)

PREVIOUS_PATCH_WIN = 'UVR_Patch_10_6_23_4_27'

if OPERATING_SYSTEM == "Darwin":
    OPEN_FILE_func = lambda input_string: subprocess.Popen(["open", str(input_string)])
    dnd_path_check = MAC_DND_CHECK
    current_patch = PATCH_MAC
    is_windows = False
    is_macos = True
    application_extension = ".dmg"
elif OPERATING_SYSTEM == "Linux":
    OPEN_FILE_func = lambda input_string: subprocess.Popen(["xdg-open", str(input_string)])
    dnd_path_check = LINUX_DND_CHECK
    current_patch = PATCH_LINUX
    is_windows = False
    is_macos = False
    application_extension = ".zip"
elif OPERATING_SYSTEM == "Windows":
    OPEN_FILE_func = lambda input_string: os.startfile(str(input_string))
    dnd_path_check = WINDOWS_DND_CHECK
    current_patch = PATCH
    is_windows = True
    is_macos = False
    application_extension = ".exe"
else:
    OPEN_FILE_func = lambda input_string: subprocess.Popen(["xdg-open", str(input_string)])
    dnd_path_check = LINUX_DND_CHECK
    current_patch = PATCH_LINUX
    is_windows = False
    is_macos = False
    application_extension = ".zip"

if not is_windows:
    ssl._create_default_https_context = ssl._create_unverified_context

# -- Paths --
SPLASH_DOC = os.path.join(BASE_PATH, 'tmp', 'splash.txt')
MODELS_DIR = os.path.join(BASE_PATH, 'models')
VR_MODELS_DIR = os.path.join(MODELS_DIR, 'VR_Models')
MDX_MODELS_DIR = os.path.join(MODELS_DIR, 'MDX_Net_Models')
DEMUCS_MODELS_DIR = os.path.join(MODELS_DIR, 'Demucs_Models')
DEMUCS_NEWER_REPO_DIR = os.path.join(DEMUCS_MODELS_DIR, 'v3_v4_repo')
MDX_MIXER_PATH = os.path.join(BASE_PATH, 'lib_v5', 'mixer.ckpt')

# Cache & Parameters
VR_HASH_DIR = os.path.join(VR_MODELS_DIR, 'model_data')
VR_HASH_JSON = os.path.join(VR_HASH_DIR, 'model_data.json')
MDX_HASH_DIR = os.path.join(MDX_MODELS_DIR, 'model_data')
MDX_HASH_JSON = os.path.join(MDX_HASH_DIR, 'model_data.json')
MDX_C_CONFIG_PATH = os.path.join(MDX_HASH_DIR, 'mdx_c_configs')

DEMUCS_MODEL_NAME_SELECT = os.path.join(DEMUCS_MODELS_DIR, 'model_data', 'model_name_mapper.json')
MDX_MODEL_NAME_SELECT = os.path.join(MDX_MODELS_DIR, 'model_data', 'model_name_mapper.json')
ENSEMBLE_CACHE_DIR = os.path.join(BASE_PATH, 'gui_data', 'saved_ensembles')
SETTINGS_CACHE_DIR = os.path.join(BASE_PATH, 'gui_data', 'saved_settings')
VR_PARAM_DIR = os.path.join(BASE_PATH, 'lib_v5', 'vr_network', 'modelparams')
SAMPLE_CLIP_PATH = os.path.join(BASE_PATH, 'temp_sample_clips')
ENSEMBLE_TEMP_PATH = os.path.join(BASE_PATH, 'ensemble_temps')
DOWNLOAD_MODEL_CACHE = os.path.join(BASE_PATH, 'gui_data', 'model_manual_download.json')

# CR Text
CR_TEXT = os.path.join(BASE_PATH, 'gui_data', 'cr_text.txt')

# Images
IMG_DIR = os.path.join(BASE_PATH, 'gui_data', 'img')
ICON_IMG_PATH = os.path.join(IMG_DIR, 'GUI-Icon.ico')
MAIN_ICON_IMG_PATH = os.path.join(IMG_DIR, 'GUI-Icon.png')
BANNER_IMG_PATH = os.path.join(IMG_DIR, 'UVR-banner.png')
CREDITS_IMG_PATH = os.path.join(IMG_DIR, 'credits.png')

# Other
COMPLETE_CHIME = os.path.join(BASE_PATH, 'gui_data', 'complete_chime.wav')
FAIL_CHIME = os.path.join(BASE_PATH, 'gui_data', 'fail_chime.wav')
CHANGE_LOG = os.path.join(BASE_PATH, 'gui_data', 'change_log.txt')

DENOISER_MODEL_PATH = os.path.join(VR_MODELS_DIR, 'UVR-DeNoise-Lite.pth')
DEVERBER_MODEL_PATH = os.path.join(VR_MODELS_DIR, 'UVR-DeEcho-DeReverb.pth')

MODEL_DATA_URLS = [VR_MODEL_DATA_LINK, MDX_MODEL_DATA_LINK, MDX_MODEL_NAME_DATA_LINK, DEMUCS_MODEL_NAME_DATA_LINK]
MODEL_DATA_FILES = [VR_HASH_JSON, MDX_HASH_JSON, MDX_MODEL_NAME_SELECT, DEMUCS_MODEL_NAME_SELECT]

model_hash_table = {}


def initialize_environment():
    """Mirror UVR.py startup directory prep safely."""
    os.chdir(BASE_PATH)

    if os.path.isfile(SPLASH_DOC):
        try:
            os.remove(SPLASH_DOC)
        except OSError:
            pass

    for path in (
        ENSEMBLE_CACHE_DIR,
        SETTINGS_CACHE_DIR,
        VR_MODELS_DIR,
        MDX_MODELS_DIR,
        DEMUCS_MODELS_DIR,
        DEMUCS_NEWER_REPO_DIR,
        VR_HASH_DIR,
        MDX_HASH_DIR,
        MDX_C_CONFIG_PATH,
    ):
        os.makedirs(path, exist_ok=True)

    if os.path.isdir(os.path.join(MODELS_DIR, 'Main_Models')):
        file_check(os.path.join(MODELS_DIR, 'Main_Models'), VR_MODELS_DIR)
    if os.path.isdir(os.path.join(DEMUCS_MODELS_DIR, 'v3_repo')):
        file_check(os.path.join(DEMUCS_MODELS_DIR, 'v3_repo'), DEMUCS_NEWER_REPO_DIR)
    if os.path.isdir(DEMUCS_MODELS_DIR):
        remove_unneeded_yamls(DEMUCS_MODELS_DIR)

    remove_temps(ENSEMBLE_TEMP_PATH)
    remove_temps(SAMPLE_CLIP_PATH)
    remove_temps(os.path.join(BASE_PATH, 'img'))

    os.makedirs(ENSEMBLE_TEMP_PATH, exist_ok=True)
    os.makedirs(SAMPLE_CLIP_PATH, exist_ok=True)


def play_chime(sound_path: str):
    """Play notification chime safely without crashing background threads."""
    if not sound_path or not os.path.isfile(sound_path):
        return
    if is_windows:
        try:
            import winsound
            winsound.PlaySound(sound_path, winsound.SND_FILENAME | winsound.SND_ASYNC)
            return
        except Exception:
            pass
    try:
        from playsound import playsound
        playsound(sound_path)
    except Exception as exc:
        print(f"Chime playback skipped: {exc}")


def close_process(q: queue.Queue):
    def close_splash():
        name = "UVR_Launcher.exe"
        for process in psutil.process_iter(attrs=["name"]):
            process_name = process.info.get("name")
            if process_name == name:
                try:
                    process.terminate()
                    q.put(f"{name} terminated.")
                    break
                except psutil.NoSuchProcess as e:
                    q.put(f"Error terminating {name}: {e}")
                    try:
                        os.makedirs(os.path.dirname(SPLASH_DOC), exist_ok=True)
                        with open(SPLASH_DOC, 'w') as f:
                            f.write('1')
                    except Exception:
                        print('No splash screen.')

    thread = KThread(target=close_splash)
    thread.daemon = True
    thread.start()


def save_data(data: dict):
    """Saves given data as a .pkl (pickle) file."""
    data_path = os.path.join(BASE_PATH, 'data.pkl')
    with open(data_path, 'wb') as data_file:
        pickle.dump(data, data_file)


def load_data() -> dict:
    """Loads saved pkl file and returns the stored data."""
    data_path = os.path.join(BASE_PATH, 'data.pkl')
    try:
        with open(data_path, 'rb') as data_file:
            return pickle.load(data_file)
    except (ValueError, FileNotFoundError, EOFError, pickle.UnpicklingError):
        save_data(data=dict(DEFAULT_DATA))
        return dict(DEFAULT_DATA)


def load_model_hash_data(dictionary: str) -> dict:
    """Get the model hash dictionary."""
    if not os.path.isfile(dictionary):
        return {}
    with open(dictionary, 'r', encoding='utf-8') as d:
        return json.load(d)


def read_bulliten_text_mac(path: str, data: str) -> str:
    try:
        with open(path, 'w', encoding='utf-8') as f:
            f.write(data)
        if os.path.isfile(path):
            with open(path, 'r', encoding='utf-8') as file:
                data = file.read().replace("~", "•")
    except Exception:
        data = 'No information available.'
    return data


def vip_downloads(password: str, link_type=VIP_REPO):
    """Attempts to decrypt VIP model link with given input code."""
    try:
        kdf = PBKDF2HMAC(
            algorithm=hashes.SHA256(),
            length=32,
            salt=link_type[0],
            iterations=390000,
        )
        key = base64.urlsafe_b64encode(kdf.derive(bytes(password, 'utf-8')))
        f = Fernet(key)
        return str(f.decrypt(link_type[1]), 'UTF-8')
    except Exception:
        return NO_CODE


def extract_stems(audio_file_base: str, export_path: str):
    filenames = [file for file in os.listdir(export_path) if file.startswith(audio_file_base)]
    pattern = r'\(([^()]+)\)(?=[^()]*\.wav)'
    stem_list = []

    for filename in filenames:
        match = re.search(pattern, filename)
        if match:
            stem_list.append(match.group(1))

    counter = Counter(stem_list)
    filtered_lst = [item for item in stem_list if counter[item] > 1]
    return list(set(filtered_lst))


def merge_missing_defaults(source: dict) -> dict:
    """Return a copy of source with any missing keys populated from DEFAULT_DATA."""
    merged = dict(source) if isinstance(source, dict) else {}
    for key, value in DEFAULT_DATA.items():
        if key not in merged:
            merged[key] = list(value) if isinstance(value, list) else (dict(value) if isinstance(value, dict) else value)
    return merged


def get_separate_import_error():
    return _SEPARATE_IMPORT_ERROR
