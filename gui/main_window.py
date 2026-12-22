import sys
import wx
import os
import json
import threading
from gui.worker import SeparationThread
from gui.events import EVT_LOG_ID, EVT_DONE_ID, EVT_PROGRESS_ID
from gui.i18n_manager import i18n
from gui.utils import download_file
from gui.preset_manager import PresetManager
from gui.model_manager import ModelManager
from gui.config_manager import config
from gui.model_tree_picker import ModelTreePicker, EVT_MODEL_SELECTED
from gui.version import __version__
from gui import updater

class MainWindow(wx.Frame):
    def __init__(self, parent, title):
        super(MainWindow, self).__init__(parent, title=f"{i18n.tr('app_title')} v{__version__}", size=(620, 720))
        
        self.worker = None
        self._download_thread = None  # model download/resolve thread, tracked for OnClose
        self.model_manager = ModelManager()
        self.last_output_files = []  # paths of last generated stems, for playback
        # Mapping between display names (no extension) and actual filenames
        self.display_to_file: dict = {}
        self.file_to_display: dict = {}
        self.model_list: list = []
        self._cancel_event = threading.Event()

        self.InitUI()
        self.InitMenu()
        self.Centre()
        wx.CallAfter(self.OnPresetChange, None)   # Applica lo stato del preset salvato all'avvio
        wx.CallAfter(self.OnEnsembleCheck, None)  # Applica lo stato ensemble salvato all'avvio
        
        self.Bind(wx.EVT_CLOSE, self.OnClose)
        wx.CallAfter(self._check_ffmpeg)
        wx.CallAfter(updater.check_for_updates, self, False, True)
        
        # Bind Custom Events
        self.Connect(-1, -1, EVT_LOG_ID, self.OnLog)
        self.Connect(-1, -1, EVT_DONE_ID, self.OnDone)
        self.Connect(-1, -1, EVT_PROGRESS_ID, self.OnProgress)

        self.model_manager.add_ready_callback(self._populate_model_combobox)

    def _populate_model_combobox(self):
        old_val_1 = self.cb_model.GetValue()
        old_val_2 = self.cb_model_2.GetValue()

        self.display_to_file = {}
        self.file_to_display = {}

        # Build per-category display names (strip file extensions)
        raw_categories = self.model_manager.get_model_categories()
        display_categories = {}
        downloaded_display_names = []
        for category, models in raw_categories.items():
            display_models = []
            seen = set()
            for m in models:
                display_name = m
                for ext in ['.ckpt', '.onnx', '.yaml', '.safetensors', '.th', '.pth']:
                    if display_name.lower().endswith(ext):
                        display_name = display_name[:-len(ext)]
                        break
                if display_name not in seen:
                    seen.add(display_name)
                    self.display_to_file[display_name] = m
                    self.file_to_display[m] = display_name
                    display_models.append(display_name)
                    # Check if this model is downloaded locally
                    if self.model_manager.is_model_downloaded(m):
                        downloaded_display_names.append(display_name)
            if display_models:
                display_categories[category] = display_models

        # Add "Downloaded Models" category at the top if there are any
        if downloaded_display_names:
            downloaded_cat_name = i18n.tr("category_downloaded")
            new_display_categories = {downloaded_cat_name: downloaded_display_names}
            new_display_categories.update(display_categories)
            display_categories = new_display_categories

        self.model_list = list(self.display_to_file.keys())

        # Feed category data to both tree pickers
        self.cb_model.Populate(display_categories)
        self.cb_model_2.Populate(display_categories)

        # Restore model 1 selection
        if old_val_1 and old_val_1 in self.display_to_file:
            self.cb_model.SetValue(old_val_1)
        elif old_val_1 in self.file_to_display:
            self.cb_model.SetValue(self.file_to_display[old_val_1])
        else:
            default_m1 = config.get("model_1", self.model_list[0] if self.model_list else "")
            self.cb_model.SetValue(self.file_to_display.get(default_m1, default_m1))

        # Restore model 2 selection
        if old_val_2 and old_val_2 in self.display_to_file:
            self.cb_model_2.SetValue(old_val_2)
        elif old_val_2 in self.file_to_display:
            self.cb_model_2.SetValue(self.file_to_display[old_val_2])
        else:
            default_m2 = config.get("model_2", self.model_list[-1] if self.model_list else "")
            self.cb_model_2.SetValue(self.file_to_display.get(default_m2, default_m2))

    def InitMenu(self):
        menubar = wx.MenuBar()
        fileMenu = wx.Menu()
        
        # Preset Import / Export
        importPresetItem = fileMenu.Append(wx.ID_ANY, i18n.tr("menu_import_preset"))
        exportPresetItem = fileMenu.Append(wx.ID_ANY, i18n.tr("menu_export_preset"))
        self.Bind(wx.EVT_MENU, self.OnImportPreset, importPresetItem)
        self.Bind(wx.EVT_MENU, self.OnExportPreset, exportPresetItem)
        fileMenu.AppendSeparator()

        # Language Submenu
        langMenu = wx.Menu()
        enItem = langMenu.Append(wx.ID_ANY, i18n.tr("menu_english"), kind=wx.ITEM_RADIO)
        itItem = langMenu.Append(wx.ID_ANY, i18n.tr("menu_italian"), kind=wx.ITEM_RADIO)
        esItem = langMenu.Append(wx.ID_ANY, i18n.tr("menu_spanish"), kind=wx.ITEM_RADIO)
        
        if i18n.current_lang == 'en':
            enItem.Check()
        elif i18n.current_lang == 'es':
            esItem.Check()
        else:
            itItem.Check()

        self.Bind(wx.EVT_MENU, lambda e: self.OnLanguageChange('en'), enItem)
        self.Bind(wx.EVT_MENU, lambda e: self.OnLanguageChange('it'), itItem)
        self.Bind(wx.EVT_MENU, lambda e: self.OnLanguageChange('es'), esItem)

        fileMenu.AppendSubMenu(langMenu, i18n.tr("menu_language"))
        menubar.Append(fileMenu, i18n.tr("menu_file"))
        
        # Help Menu (Auto-Updater)
        helpMenu = wx.Menu()
        updateItem = helpMenu.Append(wx.ID_ANY, i18n.tr("menu_check_updates"))
        self.Bind(wx.EVT_MENU, self.OnCheckUpdates, updateItem)
        menubar.Append(helpMenu, i18n.tr("menu_help"))

        self.SetMenuBar(menubar)

    def InitUI(self):
        self.panel = wx.Panel(self)
        vbox = wx.BoxSizer(wx.VERTICAL)

        # --- Input File ---
        hbox1 = wx.BoxSizer(wx.HORIZONTAL)
        self.st1 = wx.StaticText(self.panel, label=i18n.tr("input_audio"))
        hbox1.Add(self.st1, flag=wx.RIGHT, border=8)
        self.tc_input = wx.TextCtrl(self.panel)
        self.tc_input.SetName(i18n.tr("input_audio"))
        hbox1.Add(self.tc_input, proportion=1)
        self.btn_input = wx.Button(self.panel, label=i18n.tr("browse"))
        self.btn_input.Bind(wx.EVT_BUTTON, self.OnBrowseInput)
        hbox1.Add(self.btn_input, flag=wx.LEFT, border=5)
        
        self.btn_input_dir = wx.Button(self.panel, label=i18n.tr("browse_folder"))
        self.btn_input_dir.Bind(wx.EVT_BUTTON, self.OnBrowseInputDir)
        hbox1.Add(self.btn_input_dir, flag=wx.LEFT, border=5)
        vbox.Add(hbox1, flag=wx.EXPAND|wx.LEFT|wx.RIGHT|wx.TOP, border=10)

        # --- Output Dir ---
        hbox2 = wx.BoxSizer(wx.HORIZONTAL)
        self.st2 = wx.StaticText(self.panel, label=i18n.tr("output_dir"))
        hbox2.Add(self.st2, flag=wx.RIGHT, border=15) # align with above
        self.tc_output = wx.TextCtrl(self.panel)
        self.tc_output.SetName(i18n.tr("output_dir"))
        # Default to configured folder or inside project folder
        self.tc_output.SetValue(config.get("output_dir", os.path.join(os.getcwd(), 'output')))
        hbox2.Add(self.tc_output, proportion=1)
        self.btn_output = wx.Button(self.panel, label=i18n.tr("browse"))
        self.btn_output.Bind(wx.EVT_BUTTON, self.OnBrowseOutput)
        hbox2.Add(self.btn_output, flag=wx.LEFT, border=5)
        vbox.Add(hbox2, flag=wx.EXPAND|wx.LEFT|wx.RIGHT|wx.TOP, border=10)

        # --- Model Selection ---
        self.st3 = wx.StaticText(self.panel, label=i18n.tr("model"))
        vbox.Add(self.st3, flag=wx.LEFT|wx.TOP, border=10)

        self.cb_model = ModelTreePicker(self.panel)
        self.cb_model.SetName(i18n.tr("model"))
        self.cb_model.SetToolTip(i18n.tr("model_tooltip"))
        vbox.Add(self.cb_model, flag=wx.EXPAND|wx.LEFT|wx.RIGHT|wx.TOP, border=4)

        # --- Ensemble Option ---
        hbox_ens_chk = wx.BoxSizer(wx.HORIZONTAL)
        self.chk_ensemble = wx.CheckBox(self.panel, label=i18n.tr("enable_ensemble"))
        self.chk_ensemble.SetValue(config.get("enable_ensemble", False))
        self.chk_ensemble.Bind(wx.EVT_CHECKBOX, self.OnEnsembleCheck)
        hbox_ens_chk.Add(self.chk_ensemble, flag=wx.ALIGN_CENTER_VERTICAL)
        vbox.Add(hbox_ens_chk, flag=wx.EXPAND|wx.LEFT|wx.RIGHT|wx.TOP, border=10)

        # --- Secondary Model (Ensemble) ---
        # Hidden by default; shown/hidden dynamically by OnEnsembleCheck.
        self.st_model_2 = wx.StaticText(self.panel, label=i18n.tr("secondary_model"))
        self.st_model_2.Disable()
        self.st_model_2.Hide()
        vbox.Add(self.st_model_2, flag=wx.LEFT|wx.TOP, border=10)

        self.cb_model_2 = ModelTreePicker(self.panel)
        self.cb_model_2.SetName(i18n.tr("secondary_model"))
        self.cb_model_2.Disable()
        self.cb_model_2.Hide()
        vbox.Add(self.cb_model_2, flag=wx.EXPAND|wx.LEFT|wx.RIGHT|wx.TOP, border=4)

        # --- Ensemble Algorithm ---
        self.ensemble_algorithms = [
            "avg_wave", "min_wave", "max_wave", "median_wave"
        ]
        hbox_ens_algo = wx.BoxSizer(wx.HORIZONTAL)
        self.st_ens_algo = wx.StaticText(self.panel, label=i18n.tr("ensemble_algorithm"))
        hbox_ens_algo.Add(self.st_ens_algo, flag=wx.RIGHT|wx.ALIGN_CENTER_VERTICAL, border=10)
        if sys.platform == 'darwin':
            self.cb_ens_algo = wx.Choice(self.panel, choices=self.ensemble_algorithms)
        else:
            self.cb_ens_algo = wx.ComboBox(self.panel, choices=self.ensemble_algorithms, style=wx.CB_DROPDOWN | wx.CB_READONLY)
        self.cb_ens_algo.SetName(i18n.tr("ensemble_algorithm"))
        self.cb_ens_algo.SetStringSelection("avg_wave")
        self.cb_ens_algo.SetToolTip(i18n.tr("ensemble_algorithm_tooltip"))
        self.cb_ens_algo.Disable()
        self.st_ens_algo.Disable()
        hbox_ens_algo.Add(self.cb_ens_algo, proportion=1, flag=wx.EXPAND)
        vbox.Add(hbox_ens_algo, flag=wx.EXPAND|wx.LEFT|wx.RIGHT|wx.TOP, border=10)

        # --- Pre-set Selection ---
        PresetManager.load_custom_presets()
        self.hbox_preset = wx.BoxSizer(wx.HORIZONTAL)
        self.st_preset = wx.StaticText(self.panel, label=i18n.tr("preset_label"))
        self.hbox_preset.Add(self.st_preset, flag=wx.RIGHT|wx.ALIGN_CENTER_VERTICAL, border=25)
        
        if sys.platform == 'darwin':
            self.cb_preset = wx.Choice(self.panel)
            self.cb_preset.Bind(wx.EVT_CHOICE, self.OnPresetChange)
        else:
            self.cb_preset = wx.ComboBox(self.panel, style=wx.CB_DROPDOWN | wx.CB_READONLY)
            self.cb_preset.Bind(wx.EVT_COMBOBOX, self.OnPresetChange)
        self.cb_preset.SetName(i18n.tr("preset_label"))
        for key in PresetManager.preset_keys:
            self.cb_preset.Append(PresetManager.get_preset_name(key, i18n))
        self.cb_preset.SetSelection(config.get("preset", 0))
        self.hbox_preset.Add(self.cb_preset, proportion=1, flag=wx.EXPAND)
        
        self.btn_add_preset = wx.Button(self.panel, label=i18n.tr("preset_btn_create"))
        self.btn_add_preset.SetName(i18n.tr("preset_add_tooltip"))
        self.btn_add_preset.SetToolTip(i18n.tr("preset_add_tooltip"))
        self.btn_add_preset.Bind(wx.EVT_BUTTON, self.OnCreatePreset)
        self.hbox_preset.Add(self.btn_add_preset, flag=wx.LEFT | wx.ALIGN_CENTER_VERTICAL, border=5)

        self.btn_import_preset = wx.Button(self.panel, label=i18n.tr("preset_btn_import"))
        self.btn_import_preset.SetName(i18n.tr("preset_import_tooltip"))
        self.btn_import_preset.SetToolTip(i18n.tr("preset_import_tooltip"))
        self.btn_import_preset.Bind(wx.EVT_BUTTON, self.OnImportPreset)
        self.hbox_preset.Add(self.btn_import_preset, flag=wx.LEFT | wx.ALIGN_CENTER_VERTICAL, border=5)

        self.btn_export_preset = wx.Button(self.panel, label=i18n.tr("preset_btn_export"))
        self.btn_export_preset.SetName(i18n.tr("preset_export_tooltip"))
        self.btn_export_preset.SetToolTip(i18n.tr("preset_export_tooltip"))
        self.btn_export_preset.Bind(wx.EVT_BUTTON, self.OnExportPreset)
        self.hbox_preset.Add(self.btn_export_preset, flag=wx.LEFT | wx.ALIGN_CENTER_VERTICAL, border=5)
        
        self.btn_delete_preset = wx.Button(self.panel, label="X", size=(28, 28))
        self.btn_delete_preset.SetName(i18n.tr("preset_delete_tooltip"))
        self.btn_delete_preset.SetToolTip(i18n.tr("preset_delete_tooltip"))
        self.btn_delete_preset.Bind(wx.EVT_BUTTON, self.OnDeletePreset)
        self.btn_delete_preset.Disable()
        self.hbox_preset.Add(self.btn_delete_preset, flag=wx.LEFT | wx.ALIGN_CENTER_VERTICAL, border=5)
        
        vbox.Add(self.hbox_preset, flag=wx.EXPAND|wx.LEFT|wx.RIGHT|wx.TOP, border=10)

        # --- Row 4: Processing Options (GPU & Chunking) ---
        hbox4 = wx.BoxSizer(wx.HORIZONTAL)
        self.chk_gpu = wx.CheckBox(self.panel, label=i18n.tr("use_gpu"))
        
        # Check GPU availability asynchronously: importing torch synchronously in
        # InitUI would freeze the window for seconds at startup.
        self.chk_gpu.SetValue(False)
        self.chk_gpu.SetToolTip(i18n.tr("gpu_tooltip"))
        threading.Thread(target=self._check_gpu_async, daemon=True).start()
            
        hbox4.Add(self.chk_gpu)

        self.chk_chunk = wx.CheckBox(self.panel, label=i18n.tr("chunk_enable"))
        self.chk_chunk.SetValue(config.get("chunk_enable", False))
        self.chk_chunk.Bind(wx.EVT_CHECKBOX, self.OnChunkCheck)
        hbox4.Add(self.chk_chunk, flag=wx.LEFT, border=15)

        hbox4.AddStretchSpacer(prop=1)
        self.st_chunk_dur = wx.StaticText(self.panel, label=i18n.tr("chunk_duration_label"))
        hbox4.Add(self.st_chunk_dur, flag=wx.RIGHT|wx.ALIGN_CENTER_VERTICAL, border=8)
        self.chunk_values = [60, 120, 300, 600, 900, 1200]
        self.chunk_choices = ["1 min", "2 min", "5 min", "10 min", "15 min", "20 min"]
        if sys.platform == 'darwin':
            self.cb_chunk = wx.Choice(self.panel, choices=self.chunk_choices, size=(90, -1))
        else:
            self.cb_chunk = wx.ComboBox(self.panel, choices=self.chunk_choices, style=wx.CB_DROPDOWN | wx.CB_READONLY, size=(90, -1))
        self.cb_chunk.SetName(i18n.tr("chunk_duration_label"))
        self.cb_chunk.SetSelection(config.get("chunk_size_idx", 0))
        if not self.chk_chunk.GetValue():
            self.st_chunk_dur.Disable()
            self.cb_chunk.Disable()
        hbox4.Add(self.cb_chunk, flag=wx.ALIGN_CENTER_VERTICAL)
        vbox.Add(hbox4, flag=wx.EXPAND|wx.LEFT|wx.RIGHT|wx.TOP, border=10)

        # --- Row 5: File & Folder Options ---
        hbox_files = wx.BoxSizer(wx.HORIZONTAL)
        self.chk_remove_numbers = wx.CheckBox(self.panel, label=i18n.tr("remove_leading_numbers"))
        self.chk_remove_numbers.SetValue(config.get("remove_leading_numbers", False))
        hbox_files.Add(self.chk_remove_numbers)

        self.chk_use_subfolder = wx.CheckBox(self.panel, label=i18n.tr("use_subfolder"))
        self.chk_use_subfolder.SetValue(config.get("use_subfolder", True))
        hbox_files.Add(self.chk_use_subfolder, flag=wx.LEFT, border=15)

        self.chk_delete_silent = wx.CheckBox(self.panel, label=i18n.tr("delete_silent_stems"))
        self.chk_delete_silent.SetValue(config.get("delete_silent_stems", False))
        self.chk_delete_silent.Bind(wx.EVT_CHECKBOX, self.OnToggleDeleteSilent)
        hbox_files.Add(self.chk_delete_silent, flag=wx.LEFT|wx.ALIGN_CENTER_VERTICAL, border=15)

        self.st_silent_threshold = wx.StaticText(self.panel, label=i18n.tr("silent_stem_threshold_label"))
        hbox_files.Add(self.st_silent_threshold, flag=wx.LEFT|wx.ALIGN_CENTER_VERTICAL, border=10)

        self.silent_threshold_values = [-20, -25, -30, -35, -40, -45, -50, -55, -60, -65, -70, -75, -80]
        self.silent_threshold_choices = [f"{val} dB" for val in self.silent_threshold_values]
        if sys.platform == 'darwin':
            self.cb_silent_threshold = wx.Choice(
                self.panel,
                choices=self.silent_threshold_choices,
                size=(85, -1)
            )
        else:
            self.cb_silent_threshold = wx.ComboBox(
                self.panel,
                choices=self.silent_threshold_choices,
                style=wx.CB_DROPDOWN | wx.CB_READONLY,
                size=(85, -1)
            )
        saved_threshold = config.get("silent_stem_threshold", -50)
        try:
            th_idx = self.silent_threshold_values.index(int(saved_threshold))
        except (ValueError, TypeError):
            th_idx = self.silent_threshold_values.index(-50)
        self.cb_silent_threshold.SetSelection(th_idx)
        self.cb_silent_threshold.SetName(i18n.tr("silent_stem_threshold_name"))
        self.cb_silent_threshold.SetHelpText(i18n.tr("silent_stem_threshold_name"))
        if not self.chk_delete_silent.GetValue():
            self.cb_silent_threshold.Disable()
            self.st_silent_threshold.Disable()
        hbox_files.Add(self.cb_silent_threshold, flag=wx.LEFT|wx.ALIGN_CENTER_VERTICAL, border=5)
        vbox.Add(hbox_files, flag=wx.EXPAND|wx.LEFT|wx.RIGHT|wx.TOP, border=10)

        # --- Row 6: Output Format, Quality/Bitdepth & Preview ---
        hbox_format = wx.BoxSizer(wx.HORIZONTAL)
        self.st_format = wx.StaticText(self.panel, label=i18n.tr("output_format"))
        hbox_format.Add(self.st_format, flag=wx.RIGHT|wx.ALIGN_CENTER_VERTICAL, border=5)
        if sys.platform == 'darwin':
            self.cb_format = wx.Choice(self.panel, choices=['WAV', 'FLAC', 'MP3', 'AIFF', 'ALAC'])
            self.cb_format.Bind(wx.EVT_CHOICE, self.OnFormatChanged)
        else:
            self.cb_format = wx.ComboBox(self.panel, choices=['WAV', 'FLAC', 'MP3', 'AIFF', 'ALAC'], style=wx.CB_DROPDOWN | wx.CB_READONLY)
            self.cb_format.Bind(wx.EVT_COMBOBOX, self.OnFormatChanged)
        self.cb_format.SetName(i18n.tr("output_format"))
        self.cb_format.SetStringSelection(config.get("output_format", 'WAV'))
        hbox_format.Add(self.cb_format, flag=wx.ALIGN_CENTER_VERTICAL)

        self.st_quality = wx.StaticText(self.panel, label=i18n.tr("bit_depth_label"))
        hbox_format.Add(self.st_quality, flag=wx.LEFT|wx.RIGHT|wx.ALIGN_CENTER_VERTICAL, border=10)
        if sys.platform == 'darwin':
            self.cb_quality = wx.Choice(self.panel, choices=[])
            self.cb_quality.Bind(wx.EVT_CHOICE, self.OnQualityChanged)
        else:
            self.cb_quality = wx.ComboBox(self.panel, choices=[], style=wx.CB_DROPDOWN | wx.CB_READONLY)
            self.cb_quality.Bind(wx.EVT_COMBOBOX, self.OnQualityChanged)
        hbox_format.Add(self.cb_quality, flag=wx.ALIGN_CENTER_VERTICAL)
        self._update_quality_combo(self.cb_format.GetStringSelection())
        
        self.chk_preview = wx.CheckBox(self.panel, label=i18n.tr("enable_preview"))
        self.chk_preview.SetValue(config.get("enable_preview", False))
        self.chk_preview.Bind(wx.EVT_CHECKBOX, self.OnTogglePreview)
        hbox_format.Add(self.chk_preview, flag=wx.LEFT|wx.ALIGN_CENTER_VERTICAL, border=20)
        
        preview_choices = [i18n.tr("preview_first_30"), i18n.tr("preview_final_30")]
        if sys.platform == 'darwin':
            self.cb_preview_mode = wx.Choice(self.panel, choices=preview_choices)
        else:
            self.cb_preview_mode = wx.ComboBox(self.panel, choices=preview_choices, style=wx.CB_DROPDOWN | wx.CB_READONLY)
        self.cb_preview_mode.SetName(i18n.tr("preview_mode_label"))
        preview_mode = config.get("preview_mode", "first")
        self.cb_preview_mode.SetSelection(1 if preview_mode == "final" else 0)
        self.cb_preview_mode.Show(self.chk_preview.GetValue())
        hbox_format.Add(self.cb_preview_mode, flag=wx.LEFT|wx.ALIGN_CENTER_VERTICAL, border=10)
        
        vbox.Add(hbox_format, flag=wx.EXPAND|wx.LEFT|wx.RIGHT|wx.TOP, border=10)

        # --- Row 7: Advanced Quality / Inference Options (Overlap, TTA, Pitch Shift) ---
        hbox_adv = wx.BoxSizer(wx.HORIZONTAL)

        self.st_overlap = wx.StaticText(self.panel, label=i18n.tr("overlap_label"))
        hbox_adv.Add(self.st_overlap, flag=wx.RIGHT|wx.ALIGN_CENTER_VERTICAL, border=5)
        self.overlap_values = [None, 2, 4, 8, 16]
        overlap_choices = [i18n.tr("overlap_auto"), "2", "4", "8", "16"]
        if sys.platform == 'darwin':
            self.cb_overlap = wx.Choice(self.panel, choices=overlap_choices)
        else:
            self.cb_overlap = wx.ComboBox(self.panel, choices=overlap_choices, style=wx.CB_DROPDOWN | wx.CB_READONLY)
        self.cb_overlap.SetName(i18n.tr("overlap_label"))
        self.cb_overlap.SetToolTip(i18n.tr("overlap_tooltip"))
        saved_ov = config.get("overlap_override", None)
        try:
            ov_idx = self.overlap_values.index(int(saved_ov) if saved_ov not in (None, "", 0) else None)
        except (ValueError, TypeError):
            ov_idx = 0
        self.cb_overlap.SetSelection(ov_idx)
        hbox_adv.Add(self.cb_overlap, flag=wx.ALIGN_CENTER_VERTICAL)

        self.chk_tta = wx.CheckBox(self.panel, label=i18n.tr("enable_tta"))
        self.chk_tta.SetValue(bool(config.get("enable_tta", False)))
        self.chk_tta.SetName(i18n.tr("enable_tta"))
        self.chk_tta.SetToolTip(i18n.tr("tta_tooltip"))
        hbox_adv.Add(self.chk_tta, flag=wx.LEFT|wx.ALIGN_CENTER_VERTICAL, border=18)

        self.st_pitch_shift = wx.StaticText(self.panel, label=i18n.tr("pitch_shift_label"))
        hbox_adv.Add(self.st_pitch_shift, flag=wx.LEFT|wx.RIGHT|wx.ALIGN_CENTER_VERTICAL, border=18)
        saved_pitch = config.get("pitch_shift", 0)
        try:
            saved_pitch_int = max(-2, min(2, int(saved_pitch)))
        except (ValueError, TypeError):
            saved_pitch_int = 0
        self.sp_pitch_shift = wx.SpinCtrl(
            self.panel,
            value=str(saved_pitch_int),
            min=-2,
            max=2,
            initial=saved_pitch_int,
            size=(72, -1),
        )
        self.sp_pitch_shift.SetName(i18n.tr("pitch_shift_label"))
        self.sp_pitch_shift.SetToolTip(i18n.tr("pitch_shift_tooltip"))
        hbox_adv.Add(self.sp_pitch_shift, flag=wx.ALIGN_CENTER_VERTICAL)

        vbox.Add(hbox_adv, flag=wx.EXPAND|wx.LEFT|wx.RIGHT|wx.TOP, border=10)

        # --- Row 7b: Optional Pre-Processing (De-Limit) ---
        hbox_pre = wx.BoxSizer(wx.HORIZONTAL)
        self.chk_delimit = wx.CheckBox(self.panel, label=i18n.tr("enable_delimit"))
        self.chk_delimit.SetValue(bool(config.get("enable_delimit", False)))
        self.chk_delimit.SetName(i18n.tr("enable_delimit"))
        self.chk_delimit.SetToolTip(i18n.tr("delimit_tooltip"))
        hbox_pre.Add(self.chk_delimit, flag=wx.ALIGN_CENTER_VERTICAL)
        vbox.Add(hbox_pre, flag=wx.EXPAND|wx.LEFT|wx.RIGHT|wx.TOP, border=6)


        # --- Buttons ---
        hbox5 = wx.BoxSizer(wx.HORIZONTAL)
        self.btn_start = wx.Button(self.panel, label=i18n.tr("start_separation"))
        self.btn_start.Bind(wx.EVT_BUTTON, self.OnStart)
        hbox5.Add(self.btn_start, proportion=1)
        
        self.btn_stop = wx.Button(self.panel, label=i18n.tr("stop"))
        self.btn_stop.Bind(wx.EVT_BUTTON, self.OnStop)
        self.btn_stop.Disable()
        hbox5.Add(self.btn_stop, flag=wx.LEFT, border=10)

        self.btn_play_stem = wx.Button(self.panel, label=i18n.tr("play_stem"))
        self.btn_play_stem.Bind(wx.EVT_BUTTON, self.OnPlayStem)
        self.btn_play_stem.Disable()
        hbox5.Add(self.btn_play_stem, flag=wx.LEFT, border=10)
        
        vbox.Add(hbox5, flag=wx.EXPAND|wx.LEFT|wx.RIGHT|wx.TOP, border=15)

        # --- Progress Bar ---
        self.gauge = wx.Gauge(self.panel, range=100, size=(250, 15))
        vbox.Add(self.gauge, flag=wx.EXPAND|wx.LEFT|wx.RIGHT|wx.TOP, border=15)

        # --- Log / Output ---
        self.st_log = wx.StaticText(self.panel, label=i18n.tr("logs"))
        vbox.Add(self.st_log, flag=wx.LEFT|wx.TOP, border=10)
        
        self.tc_log = wx.TextCtrl(self.panel, style=wx.TE_MULTILINE|wx.TE_READONLY|wx.HSCROLL)
        self.tc_log.SetName(i18n.tr("logs"))
        font = wx.Font(9, wx.FONTFAMILY_TELETYPE, wx.FONTSTYLE_NORMAL, wx.FONTWEIGHT_NORMAL)
        self.tc_log.SetFont(font)
        vbox.Add(self.tc_log, proportion=1, flag=wx.EXPAND|wx.ALL, border=10)

        self.panel.SetSizer(vbox)

    def OnEnsembleCheck(self, event):
        is_checked = self.chk_ensemble.GetValue()
        if is_checked:
            self.st_model_2.Show()
            self.st_model_2.Enable()
            self.cb_model_2.Show()
            self.cb_model_2.Enable()
            self.cb_ens_algo.Enable()
            self.st_ens_algo.Enable()
            self.cb_preset.Hide()
            self.st_preset.Hide()
        else:
            self.cb_model_2.Disable()
            self.cb_model_2.Hide()
            self.st_model_2.Disable()
            self.st_model_2.Hide()
            self.cb_ens_algo.Disable()
            self.st_ens_algo.Disable()
            self.cb_preset.Show()
            self.st_preset.Show()
        self.panel.Layout()
        self.Layout()
        if event is not None:
            config.set("enable_ensemble", is_checked)

    def OnChunkCheck(self, event):
        is_checked = self.chk_chunk.GetValue()
        if is_checked:
            self.st_chunk_dur.Enable()
            self.cb_chunk.Enable()
        else:
            self.st_chunk_dur.Disable()
            self.cb_chunk.Disable()

    def OnTogglePreview(self, event):
        show = self.chk_preview.GetValue()
        self.cb_preview_mode.Show(show)
        self.panel.Layout()

    def OnFormatChanged(self, event=None):
        fmt = self.cb_format.GetStringSelection()
        self._update_quality_combo(fmt)
        config.set("output_format", fmt)
        self.panel.Layout()

    def OnQualityChanged(self, event=None):
        fmt = self.cb_format.GetStringSelection().upper()
        val = self.cb_quality.GetStringSelection()
        if fmt == "WAV":
            config.set("wav_bit_depth", val)
        elif fmt == "AIFF":
            config.set("aiff_bit_depth", val)
        elif fmt == "FLAC":
            config.set("flac_bit_depth", val)
        elif fmt == "ALAC":
            config.set("alac_bit_depth", val)
        elif fmt == "MP3":
            config.set("mp3_bitrate", val)

    def _update_quality_combo(self, fmt):
        fmt = (fmt or "WAV").upper()
        current_val = self.cb_quality.GetStringSelection()
        self.cb_quality.Clear()
        if fmt == "WAV":
            self.st_quality.SetLabel(i18n.tr("bit_depth_label"))
            self.cb_quality.SetName(i18n.tr("bit_depth_name_wav"))
            choices = ["16-bit", "24-bit", "32-bit Float"]
            self.cb_quality.Append(choices)
            saved = config.get("wav_bit_depth", "24-bit")
            if saved in choices:
                self.cb_quality.SetStringSelection(saved)
            else:
                self.cb_quality.SetSelection(1)
        elif fmt == "AIFF":
            self.st_quality.SetLabel(i18n.tr("bit_depth_label"))
            self.cb_quality.SetName(i18n.tr("bit_depth_name_aiff"))
            choices = ["16-bit", "24-bit", "32-bit Float"]
            self.cb_quality.Append(choices)
            saved = config.get("aiff_bit_depth", "24-bit")
            if saved in choices:
                self.cb_quality.SetStringSelection(saved)
            else:
                self.cb_quality.SetSelection(1)
        elif fmt == "FLAC":
            self.st_quality.SetLabel(i18n.tr("bit_depth_label"))
            self.cb_quality.SetName(i18n.tr("bit_depth_name_flac"))
            choices = ["16-bit", "24-bit"]
            self.cb_quality.Append(choices)
            saved = config.get("flac_bit_depth", "24-bit")
            if saved in choices:
                self.cb_quality.SetStringSelection(saved)
            else:
                self.cb_quality.SetSelection(1)
        elif fmt == "ALAC":
            self.st_quality.SetLabel(i18n.tr("bit_depth_label"))
            self.cb_quality.SetName(i18n.tr("bit_depth_name_alac"))
            choices = ["16-bit", "24-bit"]
            self.cb_quality.Append(choices)
            saved = config.get("alac_bit_depth", "24-bit")
            if saved in choices:
                self.cb_quality.SetStringSelection(saved)
            else:
                self.cb_quality.SetSelection(1)
        elif fmt == "MP3":
            self.st_quality.SetLabel(i18n.tr("bitrate_label"))
            self.cb_quality.SetName(i18n.tr("bitrate_name_mp3"))
            choices = ["320 kbps", "256 kbps", "192 kbps", "128 kbps"]
            self.cb_quality.Append(choices)
            saved = config.get("mp3_bitrate", "320 kbps")
            if saved in choices:
                self.cb_quality.SetStringSelection(saved)
            else:
                self.cb_quality.SetSelection(0)

    def OnToggleDeleteSilent(self, event):
        enable = self.chk_delete_silent.GetValue()
        self.cb_silent_threshold.Enable(enable)
        if hasattr(self, 'st_silent_threshold'):
            self.st_silent_threshold.Enable(enable)

    def OnPresetChange(self, event):
        idx = self.cb_preset.GetSelection()
        if idx == wx.NOT_FOUND:
            preset_key = "preset_none"
        else:
            preset_key = PresetManager.preset_keys[idx]
            
        if preset_key != "preset_none":
            self.cb_model.Disable()
            self.st3.Disable()
            self.chk_ensemble.Disable()
        else:
            self.cb_model.Enable()
            self.st3.Enable()
            self.chk_ensemble.Enable()
            
        is_custom = preset_key.startswith("custom_")
        self.btn_delete_preset.Enable(is_custom)

    def UpdateLabels(self):
        self.SetTitle(f"{i18n.tr('app_title')} v{__version__}")
        self.st1.SetLabel(i18n.tr("input_audio"))
        self.tc_input.SetName(i18n.tr("input_audio"))
        self.btn_input.SetLabel(i18n.tr("browse"))
        self.btn_input_dir.SetLabel(i18n.tr("browse_folder"))
        self.st2.SetLabel(i18n.tr("output_dir"))
        self.tc_output.SetName(i18n.tr("output_dir"))
        self.btn_output.SetLabel(i18n.tr("browse"))
        self.st3.SetLabel(i18n.tr("model"))
        self.cb_model.SetName(i18n.tr("model"))
        self.chk_ensemble.SetLabel(i18n.tr("enable_ensemble"))
        self.st_model_2.SetLabel(i18n.tr("secondary_model"))
        self.cb_model_2.SetName(i18n.tr("secondary_model"))
        self.st_ens_algo.SetLabel(i18n.tr("ensemble_algorithm"))
        self.cb_ens_algo.SetName(i18n.tr("ensemble_algorithm"))
        self.cb_ens_algo.SetToolTip(i18n.tr("ensemble_algorithm_tooltip"))
        self.chk_gpu.SetLabel(i18n.tr("use_gpu"))
        self.chk_remove_numbers.SetLabel(i18n.tr("remove_leading_numbers"))
        self.chk_use_subfolder.SetLabel(i18n.tr("use_subfolder"))
        self.chk_delete_silent.SetLabel(i18n.tr("delete_silent_stems"))
        if hasattr(self, 'st_silent_threshold'):
            self.st_silent_threshold.SetLabel(i18n.tr("silent_stem_threshold_label"))
        if hasattr(self, 'cb_silent_threshold'):
            self.cb_silent_threshold.SetName(i18n.tr("silent_stem_threshold_name"))
            self.cb_silent_threshold.SetHelpText(i18n.tr("silent_stem_threshold_name"))
        self.st_format.SetLabel(i18n.tr("output_format"))
        self.cb_format.SetName(i18n.tr("output_format"))
        self._update_quality_combo(self.cb_format.GetStringSelection())
        self.chk_preview.SetLabel(i18n.tr("enable_preview"))
        
        current_selection = self.cb_preview_mode.GetSelection()
        self.cb_preview_mode.Clear()
        self.cb_preview_mode.Append(i18n.tr("preview_first_30"))
        self.cb_preview_mode.Append(i18n.tr("preview_final_30"))
        self.cb_preview_mode.SetName(i18n.tr("preview_mode_label"))
        if current_selection == wx.NOT_FOUND:
            self.cb_preview_mode.SetSelection(0)
        else:
            self.cb_preview_mode.SetSelection(current_selection)
            
        self.chk_chunk.SetLabel(i18n.tr("chunk_enable"))
        self.st_chunk_dur.SetLabel(i18n.tr("chunk_duration_label"))
        self.cb_chunk.SetName(i18n.tr("chunk_duration_label"))

        if hasattr(self, 'st_overlap'):
            self.st_overlap.SetLabel(i18n.tr("overlap_label"))
            ov_sel = self.cb_overlap.GetSelection()
            self.cb_overlap.Clear()
            for item in [i18n.tr("overlap_auto"), "2", "4", "8", "16"]:
                self.cb_overlap.Append(item)
            self.cb_overlap.SetSelection(0 if ov_sel == wx.NOT_FOUND else ov_sel)
            self.cb_overlap.SetName(i18n.tr("overlap_label"))
            self.cb_overlap.SetToolTip(i18n.tr("overlap_tooltip"))
        if hasattr(self, 'chk_tta'):
            self.chk_tta.SetLabel(i18n.tr("enable_tta"))
            self.chk_tta.SetName(i18n.tr("enable_tta"))
            self.chk_tta.SetToolTip(i18n.tr("tta_tooltip"))
        if hasattr(self, 'st_pitch_shift'):
            self.st_pitch_shift.SetLabel(i18n.tr("pitch_shift_label"))
            self.sp_pitch_shift.SetName(i18n.tr("pitch_shift_label"))
            self.sp_pitch_shift.SetToolTip(i18n.tr("pitch_shift_tooltip"))
        if hasattr(self, 'chk_delimit'):
            self.chk_delimit.SetLabel(i18n.tr("enable_delimit"))
            self.chk_delimit.SetName(i18n.tr("enable_delimit"))
            self.chk_delimit.SetToolTip(i18n.tr("delimit_tooltip"))

        self.btn_start.SetLabel(i18n.tr("start_separation"))
        self.btn_stop.SetLabel(i18n.tr("stop"))
        self.btn_play_stem.SetLabel(i18n.tr("play_stem"))
        self.st_log.SetLabel(i18n.tr("logs"))
        self.tc_log.SetName(i18n.tr("logs"))
        
        self.cb_model.SetToolTip(i18n.tr("model_tooltip"))
        self.cb_model.UpdateSearchLabel()
        self.cb_model_2.UpdateSearchLabel()
        self.chk_gpu.SetToolTip(i18n.tr(
            "gpu_tooltip" if self.chk_gpu.IsEnabled() else "gpu_not_available_tooltip"
        ))
        
        self.st_preset.SetLabel(i18n.tr("preset_label"))
        if hasattr(self, "btn_add_preset") and self.btn_add_preset:
            self.btn_add_preset.SetLabel(i18n.tr("preset_btn_create"))
            self.btn_add_preset.SetToolTip(i18n.tr("preset_add_tooltip"))
        if hasattr(self, "btn_import_preset") and self.btn_import_preset:
            self.btn_import_preset.SetLabel(i18n.tr("preset_btn_import"))
            self.btn_import_preset.SetName(i18n.tr("preset_import_tooltip"))
            self.btn_import_preset.SetToolTip(i18n.tr("preset_import_tooltip"))
        if hasattr(self, "btn_export_preset") and self.btn_export_preset:
            self.btn_export_preset.SetLabel(i18n.tr("preset_btn_export"))
            self.btn_export_preset.SetName(i18n.tr("preset_export_tooltip"))
            self.btn_export_preset.SetToolTip(i18n.tr("preset_export_tooltip"))
        if hasattr(self, "btn_delete_preset") and self.btn_delete_preset:
            self.btn_delete_preset.SetName(i18n.tr("preset_delete_tooltip"))
            self.btn_delete_preset.SetToolTip(i18n.tr("preset_delete_tooltip"))
            
        old_sel = self.cb_preset.GetSelection()
        if old_sel == wx.NOT_FOUND:
            old_sel = 0
        self.cb_preset.Clear()
        for key in PresetManager.preset_keys:
            self.cb_preset.Append(PresetManager.get_preset_name(key, i18n))
        self.cb_preset.SetSelection(old_sel)
        
        # Re-init menu to update labels there too
        self.SetMenuBar(None)
        self.InitMenu()
        self._populate_model_combobox()
        self.panel.Layout()

    def OnLanguageChange(self, lang_code):
        i18n.load_language(lang_code)
        config.set("language", lang_code)
        self.UpdateLabels()

    def OnCheckUpdates(self, event):
        updater.check_for_updates(self, show_up_to_date=True, silent=False)

    def OnBrowseInput(self, event):
        with wx.FileDialog(self, i18n.tr("open_media_files"), wildcard="Media files (*.mp3;*.wav;*.flac;*.m4a;*.aiff;*.aif;*.mp4;*.mkv)|*.mp3;*.wav;*.flac;*.m4a;*.aiff;*.aif;*.mp4;*.mkv|All files (*.*)|*.*",
                           style=wx.FD_OPEN | wx.FD_FILE_MUST_EXIST | wx.FD_MULTIPLE) as fileDialog:
            if fileDialog.ShowModal() == wx.ID_CANCEL:
                return
            paths = fileDialog.GetPaths()
            self.tc_input.SetValue("|".join(paths))

    def OnBrowseInputDir(self, event):
        with wx.DirDialog(self, i18n.tr("choose_input_dir"),
                          style=wx.DD_DEFAULT_STYLE | wx.DD_DIR_MUST_EXIST) as dirDialog:
            if dirDialog.ShowModal() == wx.ID_CANCEL:
                return
            folder_path = dirDialog.GetPath()
            valid_exts = ['.wav', '.mp3', '.flac', '.ogg', '.m4a', '.aiff', '.aif', '.mp4', '.mkv']
            audio_files = []
            for root, dirs, files in os.walk(folder_path):
                for f in files:
                    if any(f.lower().endswith(ext) for ext in valid_exts):
                        audio_files.append(os.path.join(root, f))
            if audio_files:
                self.tc_input.SetValue("|".join(audio_files))
            else:
                wx.MessageBox(i18n.tr("no_audio_files_found"), i18n.tr("msg_no_files"), wx.OK | wx.ICON_WARNING)

    def OnBrowseOutput(self, event):
        with wx.DirDialog(self, i18n.tr("choose_output_dir"),
                          style=wx.DD_DEFAULT_STYLE | wx.DD_DIR_MUST_EXIST) as dirDialog:
            if dirDialog.ShowModal() == wx.ID_CANCEL:
                return
            self.tc_output.SetValue(dirDialog.GetPath())

    def OnLog(self, event):
        self.tc_log.AppendText(event.message + "\n")

    def OnProgress(self, event):
        self.gauge.SetRange(event.maximum)
        self.gauge.SetValue(event.value)

    def OnDone(self, event):
        self.worker = None
        self.btn_start.Enable()
        self.btn_stop.Disable()
        # Store output files and enable Play button if we have results
        if event.output_files:
            self.last_output_files = event.output_files
            self.btn_play_stem.Enable()

        status = getattr(event, "status", "success" if event.success else "error")
        if status == "cancelled" or (not event.success and self._cancel_event.is_set()):
            wx.MessageBox(
                event.message or i18n.tr("msg_cancelled"),
                i18n.tr("msg_cancelled_title") or i18n.tr("app_title"),
                wx.OK | wx.ICON_INFORMATION
            )
        elif event.success:
            self.gauge.SetValue(100)
            # Rebuild model categories dynamically to include any newly downloaded model
            self._populate_model_combobox()
            wx.MessageBox(i18n.tr("msg_success"), i18n.tr("msg_success_title"), wx.OK | wx.ICON_INFORMATION)
        else:
            wx.MessageBox(event.message or i18n.tr("msg_error"), i18n.tr("msg_error_title"), wx.OK | wx.ICON_ERROR)

    def OnStart(self, event):
        input_string = self.tc_input.GetValue()
        output_dir = self.tc_output.GetValue().strip().strip('"')
        
        display_name_1 = self.cb_model.GetValue()
        display_name_2 = self.cb_model_2.GetValue()
        
        # Map display names back to filenames
        model_name = self.display_to_file.get(display_name_1, display_name_1)
        model_name_2 = self.display_to_file.get(display_name_2, display_name_2)

        # Save user configuration (store the filenames/display names as seen in UI)
        out_format = self.cb_format.GetStringSelection()
        quality_val = self.cb_quality.GetStringSelection()
        
        ov_idx = self.cb_overlap.GetSelection()
        overlap_override = self.overlap_values[ov_idx] if ov_idx != wx.NOT_FOUND else None
        enable_tta = self.chk_tta.GetValue()
        pitch_shift = max(-2, min(2, int(self.sp_pitch_shift.GetValue())))
        enable_delimit = self.chk_delimit.GetValue()

        config.set_many({
            "output_dir": output_dir,
            "model_1": display_name_1,
            "model_2": display_name_2,
            "preset": self.cb_preset.GetSelection(),
            "enable_ensemble": self.chk_ensemble.GetValue(),
            "output_format": out_format,
            "wav_bit_depth": quality_val if out_format == "WAV" else config.get("wav_bit_depth", "24-bit"),
            "aiff_bit_depth": quality_val if out_format == "AIFF" else config.get("aiff_bit_depth", "24-bit"),
            "flac_bit_depth": quality_val if out_format == "FLAC" else config.get("flac_bit_depth", "24-bit"),
            "alac_bit_depth": quality_val if out_format == "ALAC" else config.get("alac_bit_depth", "24-bit"),
            "mp3_bitrate": quality_val if out_format == "MP3" else config.get("mp3_bitrate", "320 kbps"),
            "remove_leading_numbers": self.chk_remove_numbers.GetValue(),
            "use_subfolder": self.chk_use_subfolder.GetValue(),
            "delete_silent_stems": self.chk_delete_silent.GetValue(),
            "silent_stem_threshold": self.silent_threshold_values[self.cb_silent_threshold.GetSelection()] if self.cb_silent_threshold.GetSelection() != wx.NOT_FOUND else -50,
            "chunk_enable": self.chk_chunk.GetValue(),
            "chunk_size_idx": self.cb_chunk.GetSelection(),
            "enable_preview": self.chk_preview.GetValue(),
            "preview_mode": "final" if self.cb_preview_mode.GetSelection() == 1 else "first",
            "overlap_override": overlap_override,
            "enable_tta": enable_tta,
            "pitch_shift": pitch_shift,
            "enable_delimit": enable_delimit,
        })

        if not input_string:
            wx.MessageBox(i18n.tr("msg_select_input"), i18n.tr("msg_error_title"), wx.OK | wx.ICON_ERROR)
            return

        input_files = [p.strip().strip('"') for p in input_string.split("|") if os.path.exists(p.strip().strip('"'))]
        if not input_files:
            wx.MessageBox(i18n.tr("msg_select_input"), i18n.tr("msg_error_title"), wx.OK | wx.ICON_ERROR)
            return

        if not os.path.exists(output_dir):
            try:
                os.makedirs(output_dir)
            except OSError:
                wx.MessageBox(i18n.tr("msg_create_output_err"), i18n.tr("msg_error_title"), wx.OK | wx.ICON_ERROR)
                return

        # Resolve chunk_duration
        chunk_duration = None
        if self.chk_chunk.GetValue():
            idx = self.cb_chunk.GetSelection()
            chunk_duration = self.chunk_values[idx] if idx != wx.NOT_FOUND else 60

        self.tc_log.Clear()
        self.gauge.SetValue(0)
        self.btn_start.Disable()
        self.btn_stop.Enable()

        preset_config = None
        preset_idx = self.cb_preset.GetSelection()
        if not self.chk_ensemble.GetValue() and preset_idx > 0:
            preset_key = PresetManager.preset_keys[preset_idx]
            preset_config = PresetManager.get_preset_config(preset_key)

        out_format = self.cb_format.GetStringSelection()
        use_gpu = self.chk_gpu.GetValue()
        use_ensemble = self.chk_ensemble.GetValue()
        ensemble_algorithm = self.cb_ens_algo.GetStringSelection()
        remove_leading_numbers = self.chk_remove_numbers.GetValue()
        use_subfolder = self.chk_use_subfolder.GetValue()
        delete_silent_stems = self.chk_delete_silent.GetValue()
        silent_stem_threshold = self.silent_threshold_values[self.cb_silent_threshold.GetSelection()] if self.cb_silent_threshold.GetSelection() != wx.NOT_FOUND else -50
        enable_preview = self.chk_preview.GetValue()
        preview_mode = "final" if self.cb_preview_mode.GetSelection() == 1 else "first"

        # Thread-safe callbacks
        def logger_cb(msg):
            wx.CallAfter(self.tc_log.AppendText, msg)

        def progress_cb(current, total):
            if total > 0:
                percent = int((current / total) * 100)
                wx.CallAfter(self.gauge.SetValue, percent)

        def _abort():
            wx.CallAfter(self.btn_start.Enable)
            wx.CallAfter(self.btn_stop.Disable)

        self._cancel_event.clear()

        def _download_and_launch():
            """Background thread: resolves/downloads models, then starts SeparationThread."""
            if enable_delimit:
                is_delimit_only = (
                    not preset_config
                    and not use_ensemble
                    and os.path.basename(model_name or "").lower() == "becruily_delimit.ckpt"
                )
                if not is_delimit_only:
                    dm = self.model_manager.resolve_and_download(
                        "becruily_delimit.ckpt", logger_cb, progress_cb, stop_event=self._cancel_event
                    )
                    if not dm or self._cancel_event.is_set():
                        if self._cancel_event.is_set():
                            wx.CallAfter(self.tc_log.AppendText, (i18n.tr("msg_cancelled") or "Cancelled.") + "\n")
                        _abort()
                        return

            if preset_config:
                resolved_models = []
                step_idx = 1
                while True:
                    if self._cancel_event.is_set():
                        wx.CallAfter(self.tc_log.AppendText, (i18n.tr("msg_cancelled") or "Cancelled.") + "\n")
                        _abort()
                        return

                    m_key = f"model_{step_idx}"
                    if m_key not in preset_config:
                        break
                    m_val = self.model_manager.resolve_and_download(preset_config[m_key], logger_cb, progress_cb, stop_event=self._cancel_event)
                    if not m_val or self._cancel_event.is_set():
                        if self._cancel_event.is_set():
                            wx.CallAfter(self.tc_log.AppendText, (i18n.tr("msg_cancelled") or "Cancelled.") + "\n")
                        _abort()
                        return
                    resolved_models.append(m_val)
                    step_idx += 1

                m1 = resolved_models[0] if len(resolved_models) > 0 else None
                m2 = resolved_models[1] if len(resolved_models) > 1 else None
                m3 = resolved_models[2] if len(resolved_models) > 2 else None
                m4 = resolved_models[3] if len(resolved_models) > 3 else None
                m5 = resolved_models[4] if len(resolved_models) > 4 else None

                bit_depth = quality_val if out_format in ("WAV", "FLAC", "AIFF", "ALAC") else None
                bitrate = quality_val if out_format == "MP3" else None

                def _start_preset():
                    if self._cancel_event.is_set():
                        return
                    self.worker = SeparationThread(
                        self, input_files, output_dir, m1, use_gpu, out_format,
                        m2, m3, m4, m5, preset_config, chunk_duration=chunk_duration,
                        remove_leading_numbers=remove_leading_numbers,
                        use_subfolder=use_subfolder,
                        delete_silent_stems=delete_silent_stems,
                        silent_stem_threshold=silent_stem_threshold,
                        enable_preview=enable_preview,
                        preview_mode=preview_mode,
                        bit_depth=bit_depth,
                        bitrate=bitrate,
                        overlap_override=overlap_override,
                        enable_tta=enable_tta,
                        pitch_shift=pitch_shift,
                        enable_delimit=enable_delimit
                    )
                    self.worker.start()
                wx.CallAfter(_start_preset)
                return

            # Standard or ensemble
            if self._cancel_event.is_set():
                wx.CallAfter(self.tc_log.AppendText, (i18n.tr("msg_cancelled") or "Cancelled.") + "\n")
                _abort()
                return

            m1 = self.model_manager.resolve_and_download(model_name, logger_cb, progress_cb, stop_event=self._cancel_event)
            if not m1 or self._cancel_event.is_set():
                if self._cancel_event.is_set():
                    wx.CallAfter(self.tc_log.AppendText, (i18n.tr("msg_cancelled") or "Cancelled.") + "\n")
                _abort()
                return

            m2 = None
            algo = "avg_wave"
            if use_ensemble:
                m2 = self.model_manager.resolve_and_download(model_name_2, logger_cb, progress_cb, stop_event=self._cancel_event)
                if not m2 or self._cancel_event.is_set():
                    if self._cancel_event.is_set():
                        wx.CallAfter(self.tc_log.AppendText, (i18n.tr("msg_cancelled") or "Cancelled.") + "\n")
                    _abort()
                    return
                algo = ensemble_algorithm

            bit_depth = quality_val if out_format in ("WAV", "FLAC", "AIFF", "ALAC") else None
            bitrate = quality_val if out_format == "MP3" else None

            def _start_standard():
                if self._cancel_event.is_set():
                    return
                self.worker = SeparationThread(
                    self, input_files, output_dir, m1, use_gpu, out_format,
                    m2, ensemble_algorithm=algo, chunk_duration=chunk_duration,
                    remove_leading_numbers=remove_leading_numbers,
                    use_subfolder=use_subfolder,
                    delete_silent_stems=delete_silent_stems,
                    silent_stem_threshold=silent_stem_threshold,
                    enable_preview=enable_preview,
                    preview_mode=preview_mode,
                    bit_depth=bit_depth,
                    bitrate=bitrate,
                    overlap_override=overlap_override,
                    enable_tta=enable_tta,
                    pitch_shift=pitch_shift,
                    enable_delimit=enable_delimit
                )
                self.worker.start()
            wx.CallAfter(_start_standard)

        self._download_thread = threading.Thread(target=_download_and_launch, daemon=True)
        self._download_thread.start()

    def OnStop(self, event):
        self._cancel_event.set()
        if self.worker:
            self.worker.stop()
        self.tc_log.AppendText(i18n.tr("msg_stopping") + "\n")

    def OnPlayStem(self, event):
        if not self.last_output_files:
            wx.MessageBox(i18n.tr("stem_play_no_files"), i18n.tr("play_stem"), wx.OK | wx.ICON_INFORMATION)
            return
        # Show only basenames in the dialog, keep a map to full paths
        display_names = [os.path.basename(p) for p in self.last_output_files]
        dlg = wx.SingleChoiceDialog(
            self,
            i18n.tr("stem_play_dialog_title"),
            i18n.tr("play_stem"),
            display_names
        )
        if dlg.ShowModal() == wx.ID_OK:
            idx = dlg.GetSelection()
            full_path = self.last_output_files[idx]
            try:
                import sys
                if sys.platform == 'darwin':
                    import subprocess
                    subprocess.Popen(['open', full_path])
                elif sys.platform == 'win32':
                    os.startfile(full_path)
                else:
                    import subprocess
                    subprocess.Popen(['xdg-open', full_path])
            except Exception as e:
                wx.MessageBox(str(e), i18n.tr("msg_error_title"), wx.OK | wx.ICON_ERROR)
        dlg.Destroy()

    def _check_ffmpeg(self):
        import shutil
        if not shutil.which('ffmpeg'):
            dlg = wx.MessageDialog(
                self,
                i18n.tr("ffmpeg_not_found"),
                i18n.tr("warning"),
                wx.OK | wx.ICON_WARNING
            )
            dlg.ShowModal()

    def _check_gpu_async(self):
        try:
            import torch
            has_gpu = torch.cuda.is_available() or (
                hasattr(torch.backends, 'mps') and torch.backends.mps.is_available()
            )
        except Exception:
            has_gpu = False
        wx.CallAfter(self._apply_gpu_state, has_gpu)

    def _apply_gpu_state(self, has_gpu):
        try:
            self.chk_gpu.SetToolTip(i18n.tr(
                "gpu_tooltip" if has_gpu else "gpu_not_available_tooltip"
            ))
            if has_gpu:
                self.chk_gpu.SetValue(True)
            else:
                self.chk_gpu.SetValue(False)
                self.chk_gpu.Disable()
        except RuntimeError:
            pass  # window already destroyed

    def OnClose(self, event):
        # During a model download self.worker is None, but the background thread
        # still posts wx.CallAfter events: closing now would write to a destroyed
        # frame. Block the close until the download finishes.
        if self._download_thread and self._download_thread.is_alive():
            wx.MessageBox(
                i18n.tr("confirm_exit_during_download"),
                i18n.tr("confirm"),
                wx.OK | wx.ICON_INFORMATION
            )
            event.Veto()
            return

        if self.worker and self.worker.is_alive():
            dlg = wx.MessageDialog(
                self,
                i18n.tr("confirm_exit_during_processing"),
                i18n.tr("confirm"),
                wx.YES_NO | wx.ICON_QUESTION
            )
            if dlg.ShowModal() == wx.ID_YES:
                self.worker.stop()
                event.Skip()
            else:
                event.Veto()
        else:
            event.Skip()

    def OnCreatePreset(self, event):
        from gui.custom_preset_dialog import CustomPresetDialog
        model_list = sorted(self.model_manager.get_model_list())
        dlg = CustomPresetDialog(self, model_list, i18n, self.model_manager)
        if dlg.ShowModal() == wx.ID_OK:
            created_key = dlg.preset_key
            PresetManager.load_custom_presets()
            self.UpdatePresetDropdown(created_key)
        dlg.Destroy()

    def OnDeletePreset(self, event):
        idx = self.cb_preset.GetSelection()
        if idx == wx.NOT_FOUND:
            return
        preset_key = PresetManager.preset_keys[idx]
        if not preset_key.startswith("custom_"):
            return
            
        preset_name = PresetManager.get_preset_name(preset_key, i18n)
        confirm_msg = i18n.tr("preset_delete_confirm").format(name=preset_name)
        confirm_title = i18n.tr("preset_delete_confirm_title")
        
        if wx.MessageBox(confirm_msg, confirm_title, wx.YES_NO | wx.ICON_QUESTION) == wx.YES:
            PresetManager.delete_custom_preset(preset_key)
            PresetManager.load_custom_presets()
            self.UpdatePresetDropdown("preset_none")

    def OnExportPreset(self, event):
        custom_keys = [k for k in PresetManager.preset_keys if k.startswith("custom_")]
        if not custom_keys:
            wx.MessageBox(i18n.tr("preset_export_none"), i18n.tr("preset_export_title"), wx.OK | wx.ICON_INFORMATION)
            return

        with wx.FileDialog(
            self,
            message=i18n.tr("preset_export_title"),
            wildcard="JSON files (*.json)|*.json",
            defaultFile="music_separator_presets.json",
            style=wx.FD_SAVE | wx.FD_OVERWRITE_PROMPT
        ) as fileDialog:
            if fileDialog.ShowModal() == wx.ID_CANCEL:
                return
            save_path = fileDialog.GetPath()
            count, err = PresetManager.export_presets(save_path, custom_keys)
            if count > 0:
                wx.MessageBox(
                    i18n.tr("preset_export_success", count=count, path=save_path),
                    i18n.tr("preset_export_title"),
                    wx.OK | wx.ICON_INFORMATION
                )
            else:
                wx.MessageBox(
                    i18n.tr("preset_import_error", error=err),
                    i18n.tr("preset_export_title"),
                    wx.OK | wx.ICON_ERROR
                )

    def OnImportPreset(self, event):
        with wx.FileDialog(
            self,
            message=i18n.tr("preset_import_title"),
            wildcard="JSON files (*.json)|*.json",
            style=wx.FD_OPEN | wx.FD_FILE_MUST_EXIST
        ) as fileDialog:
            if fileDialog.ShowModal() == wx.ID_CANCEL:
                return
            open_path = fileDialog.GetPath()
            count, names, err = PresetManager.import_presets(open_path)
            if count > 0:
                PresetManager.load_custom_presets()
                self.UpdatePresetDropdown()
                names_str = ", ".join(names)
                wx.MessageBox(
                    i18n.tr("preset_import_success", count=count, names=names_str),
                    i18n.tr("preset_import_title"),
                    wx.OK | wx.ICON_INFORMATION
                )
            else:
                msg = i18n.tr("preset_import_invalid") if not err else i18n.tr("preset_import_error", error=err)
                wx.MessageBox(msg, i18n.tr("preset_import_title"), wx.OK | wx.ICON_ERROR)
            
    def UpdatePresetDropdown(self, select_key="preset_none"):
        self.cb_preset.Clear()
        selected_idx = 0
        for i, key in enumerate(PresetManager.preset_keys):
            self.cb_preset.Append(PresetManager.get_preset_name(key, i18n))
            if key == select_key:
                selected_idx = i
                
        self.cb_preset.SetSelection(selected_idx)
        self.OnPresetChange(None)
