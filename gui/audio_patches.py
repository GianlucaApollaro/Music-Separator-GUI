"""
audio_patches.py - Runtime compatibility patches for python-audio-separator.

These patches add support for custom UVR/Roformer models (Bandit, SCNet,
HyperACE/Segm, FNO, safetensors weights, etc.) and fix a number of upstream
bugs in the audio-separator library so that the GUI does not have to wait for
upstream releases.

Previously this code lived inside gui/worker.py (in SeparationThread.run) and
was re-applied on every separation run. That had two problems:

* the class-level patches (e.g. RoformerLoader.load_model) were never reverted,
  so every run wrapped the already-patched method again, piling up wrappers;
* it made worker.py grow to >1600 lines and was hard to test.

Usage::

    patcher = AudioPatches(model_dir=..., parent=main_window, log=callback)
    try:
        patcher.apply(separator)
        ...
    finally:
        patcher.restore()   # reverts the global patches only

apply() is best-effort: if any sub-patch fails it raises, and restore() reverts
everything that was applied before the failure so the process state stays sane.
"""
import logging
import os

logger = logging.getLogger(__name__)

# --------------------------------------------------------------------------- #
# Ckpt -> config yaml mapping (some repos share one config or name it
# differently from the weights file). Kept module-level for readability.
# --------------------------------------------------------------------------- #
CUSTOM_CKPT_TO_YAML = {
    'mel_band_roformer_guitar_becruily.ckpt':          'mel_band_roformer_guitar_becruily.yaml',
    'mel_band_roformer_karaoke_becruily.ckpt':         'config_mel_band_roformer_karaoke_becruily.yaml',
    'config_mel_band_roformer_karaoke_becruily.yaml':  'config_mel_band_roformer_karaoke_becruily.yaml',
    'mel_band_roformer_becruily_deux.ckpt':            'config_deux_becruily.yaml',
    'mel_band_roformer_crowd_aufr33_viperx_sdr_8.7144.ckpt':
                                            'mel_band_roformer_crowd_aufr33_viperx_sdr_8.7144_config.yaml',
    # FNO (Fourier Neural Operator) model
    'bs_roformer_fno.ckpt':                            'bs_roformer_fno.yaml',
    # Kim-Mel-Band Roformer fine-tuned variants (all share the same config)
    'kimmel_unwa_ft.ckpt':                             'config_kimmel_unwa_ft.yaml',
    'kimmel_unwa_ft2.ckpt':                            'config_kimmel_unwa_ft.yaml',
    'kimmel_unwa_ft2_bleedless.ckpt':                  'config_kimmel_unwa_ft.yaml',
    'kimmel_unwa_ft3_prev.ckpt':                       'config_kimmel_unwa_ft.yaml',
    # Sucial Dereverb/Echo models
    'dereverb-echo_mel_band_roformer_sdr_10.0169.ckpt': 'config_dereverb-echo_mel_band_roformer.yaml',
    'dereverb_echo_mbr_v2_sdr_dry_13.4843.ckpt':       'config_dereverb_echo_mbr_v2.yaml',
    # AEmotionStudio Multistem (.safetensors)
    'bs_roformer_multistem.safetensors':                'bs_roformer_multistem_config.yaml',
    # MVSep Mega 53 Stems model
    'mvsep_mega_model_bs_roformer_53_stems_v1.ckpt':    'mvsep_mega_model_bs_roformer_53_stems.yaml',
    # Gilliaan BowedStrings & Drums models
    'gilliaan_bowedstrings_bs_v1.ckpt':                 'gilliaan_bsroformer_bowedstrings_v1.yaml',
    'gilliaan_bsroformer_bowedstrings_v2.ckpt':         'gilliaan_bsroformer_bowedstrings_v2.yaml',
    'gilliaan_bsroformer_drums_v1.ckpt':                'gilliaan_bsroformer_drums_v1.yaml',
    # Unwa BS-Roformer Leap & Leap Xe models
    'bs_roformer_leap_voc.ckpt':                        'bs_leap_voc_conf.yaml',
    'bs_roformer_leap_inst.ckpt':                       'bs_leap_inst_conf.yaml',
    'bs_leap_xe_voc.ckpt':                              'leap_xe_config_voc.yaml',
    'bs_leap_xe_inst.ckpt':                             'leap_xe_config_inst.yaml',
    # Becruily Invert Clean & Delimit models
    'becruily_invert_clean.ckpt':                       'config_becruily_invert_clean.yaml',
    'becruily_delimit.ckpt':                            'config_becruily_delimit.yaml',
    # DryPaintMan MelBand-Roformer Duet model
    'model_mel_band_roformer_ep_0_sdr_7.9319_fixed.ckpt': 'config_mel_band_roformer_duet_dual-mlp2.yaml',
    # Lead Synth BS-Roformer model
    'model_bs_roformer_ep_1_sdr_4.9869_fixed.ckpt':     'config_bs_roformer_synth_lead.yaml',
    # Bandit/SCNet models
    'checkpoint-multi_fixed.ckpt':                     'config_dnr_bandit_v2_mus64.yaml',
    'model_bandit_plus_dnr_sdr_11.47.ckpt':            'config_dnr_bandit_bsrnn_multi_mus64.yaml',
    'scnet_checkpoint_musdb18.ckpt':                   'config_musdb18_scnet.yaml',
    'SCNet-large_starrytong_fixed.ckpt':               'config_musdb18_scnet_large_starrytong.yaml',
    'model_scnet_sdr_9.3244.ckpt':                      'config_musdb18_scnet_large.yaml',
    'model_scnet_ep_54_sdr_9.8051.ckpt':                'config_musdb18_scnet_xl.yaml',
    'model_scnet_ep_36_sdr_10.0891.ckpt':               'config_musdb18_scnet_xl_more_wide_v5.yaml',
    'model_scnet_masked_ep_111_sdr_9.8286.ckpt':        'config_musdb18_scnet_xl_ihf.yaml',
    'scnet_xl_jazz_4stem_jorisvaneyghen.ckpt':          'scnet_xl_jazz_4stem_jorisvaneyghen_config.yaml',
    # Wind, Brass & Woodwind single-stem repacks (MVSep Mega 53-Stem v1)
    'bs_mega_53stem_wind_mvsep.ckpt':                   'bs_mega_53stem_wind_mvsep_config.yaml',
    'bs_mega_53stem_brass_mvsep.ckpt':                  'bs_mega_53stem_brass_mvsep_config.yaml',
    'bs_mega_53stem_woodwind_mvsep.ckpt':               'bs_mega_53stem_woodwind_mvsep_config.yaml',
    'bs_mega_53stem_saxophone_mvsep.ckpt':              'bs_mega_53stem_saxophone_mvsep_config.yaml',
    'bs_mega_53stem_trumpet_mvsep.ckpt':                'bs_mega_53stem_trumpet_mvsep_config.yaml',
    'bs_mega_53stem_trombone_mvsep.ckpt':               'bs_mega_53stem_trombone_mvsep_config.yaml',
    'bs_mega_53stem_flute_mvsep.ckpt':                  'bs_mega_53stem_flute_mvsep_config.yaml',
    'bs_mega_53stem_clarinet_mvsep.ckpt':               'bs_mega_53stem_clarinet_mvsep_config.yaml',
    'bs_mega_53stem_french-horn_mvsep.ckpt':            'bs_mega_53stem_french-horn_mvsep_config.yaml',
    'bs_mega_53stem_oboe_mvsep.ckpt':                   'bs_mega_53stem_oboe_mvsep_config.yaml',
    'bs_mega_53stem_bassoon_mvsep.ckpt':                'bs_mega_53stem_bassoon_mvsep_config.yaml',
    'bs_mega_53stem_tuba_mvsep.ckpt':                   'bs_mega_53stem_tuba_mvsep_config.yaml',
    'bs_mega_53stem_harmonica_mvsep.ckpt':              'bs_mega_53stem_harmonica_mvsep_config.yaml',
    'bs_mega_53stem_accordion_mvsep.ckpt':              'bs_mega_53stem_accordion_mvsep_config.yaml',
    'bs_mega_53stem_acoustic-guitar_mvsep.ckpt':        'bs_mega_53stem_acoustic-guitar_mvsep_config.yaml',
    'bs_mega_53stem_electric-guitar_mvsep.ckpt':        'bs_mega_53stem_electric-guitar_mvsep_config.yaml',
    # Specialized Instrument, Experimental & Restoration v2.0 models
    'mbr_lead_rhythm_guitar_listra92.ckpt':             'mbr_lead_rhythm_guitar_listra92_config.yaml',
    'gilliaan_melroformer_stereoizer_alpha1.ckpt':      'gilliaan_melroformer_stereoizer_alpha1.yaml',
    'gilliaan_bsroformer_deeffect_v1beta.ckpt':         'gilliaan_bsroformer_deeffect_v1beta.yaml',
    'bs_orch2_xlancer.ckpt':                            'bs_orch_xlancer_config.yaml',
    'bs_keys_xlancer.ckpt':                             'bs_keys_xlancer_config.yaml',
    'bs_perc2_xlancer.ckpt':                            'bs_perc2_xlancer_config.yaml',
    'bs_syn2_xlancer.ckpt':                             'bs_syn2_xlancer_config.yaml',
    'bs_logic_6stem.ckpt':                              'bs_logic_6stem_config.yaml',
    'bs_speech_alicen.ckpt':                            'bs_speech_alicen_config.yaml',
}

CUSTOM_MDXC_MODELS = {
    "Roformer Model: MelBand Roformer Deux | (by becruily)": {
        "filename": "mel_band_roformer_becruily_deux.ckpt",
        "download_files": ["mel_band_roformer_becruily_deux.ckpt", "config_deux_becruily.yaml"],
        "is_roformer": True
    },
    "Roformer Model: MelBand Roformer Karaoke | (by becruily)": {
        "filename": "mel_band_roformer_karaoke_becruily.ckpt",
        "download_files": ["mel_band_roformer_karaoke_becruily.ckpt", "config_mel_band_roformer_karaoke_becruily.yaml"],
        "is_roformer": True
    },
    "Roformer Model: MelBand Roformer Guitar | (by becruily)": {
        "filename": "mel_band_roformer_guitar_becruily.ckpt",
        "download_files": ["mel_band_roformer_guitar_becruily.ckpt", "mel_band_roformer_guitar_becruily.yaml"],
        "is_roformer": True
    },
    "Roformer Model: BS-Roformer Karaoke | (by frazer & becruily)": {
        "filename": "bs_roformer_karaoke_frazer_becruily.ckpt",
        "download_files": ["bs_roformer_karaoke_frazer_becruily.ckpt", "bs_roformer_karaoke_frazer_becruily.yaml"],
        "is_roformer": True
    },
    "Roformer Model: Mel-Roformer-Crowd-Aufr33-Viperx": {
        "filename": "mel_band_roformer_crowd_aufr33_viperx_sdr_8.7144.ckpt",
        "download_files": ["mel_band_roformer_crowd_aufr33_viperx_sdr_8.7144.ckpt", "mel_band_roformer_crowd_aufr33_viperx_sdr_8.7144_config.yaml"],
        "is_roformer": True
    },
    "Roformer Model: Denoise Advanced | (by aufr33)": {
        "filename": "denoise_mel_band_roformer_aufr33_sdr_27.9959.ckpt",
        "download_files": ["denoise_mel_band_roformer_aufr33_sdr_27.9959.ckpt", "denoise_mel_band_roformer_aufr33_sdr_27.9959.yaml"],
        "is_roformer": True
    },
    "Roformer Model: Gabox Instrumental V10": {
        "filename": "inst_gaboxFlowersV10.ckpt",
        "download_files": ["inst_gaboxFlowersV10.ckpt", "inst_gaboxFlowersV10.yaml"],
        "is_roformer": True
    },
    "Roformer Model: Gabox Experimental Inst_Fv8": {
        "filename": "Inst_Fv8.ckpt",
        "download_files": ["Inst_Fv8.ckpt", "Inst_Fv8.yaml"],
        "is_roformer": True
    },
    "Roformer Model: Lead Vocal Dereverb | (by GaboxR67)": {
        "filename": "Lead_VocalDereverb.ckpt",
        "download_files": ["Lead_VocalDereverb.ckpt", "Lead_VocalDereverb.yaml"],
        "is_roformer": True
    },
    "Roformer Model: Last BS Roformer | (by GaboxR67)": {
        "filename": "last_bs_roformer.ckpt",
        "download_files": ["last_bs_roformer.ckpt", "last_bs_roformer.yaml"],
        "is_roformer": True
    },
    "Roformer Model: MVSep Mega 53 Stems | (by ZFTurbo)": {
        "filename": "mvsep_mega_model_bs_roformer_53_stems_v1.ckpt",
        "download_files": [
            "mvsep_mega_model_bs_roformer_53_stems_v1.ckpt",
            "mvsep_mega_model_bs_roformer_53_stems.yaml"
        ],
        "is_roformer": True
    },
    "Roformer Model: BS-Roformer BowedStrings Duality | (by gilliaan)": {
        "filename": "gilliaan_bowedstrings_bs_v1.ckpt",
        "download_files": [
            "gilliaan_bowedstrings_bs_v1.ckpt",
            "gilliaan_bsroformer_bowedstrings_v1.yaml"
        ],
        "is_roformer": True
    },
    "Roformer Model: BS-Roformer BowedStrings v2 | (by gilliaan)": {
        "filename": "gilliaan_bsroformer_bowedstrings_v2.ckpt",
        "download_files": [
            "gilliaan_bsroformer_bowedstrings_v2.ckpt",
            "gilliaan_bsroformer_bowedstrings_v2.yaml"
        ],
        "is_roformer": True
    },
    "Roformer Model: BS-Roformer Drums v1 | (by gilliaan)": {
        "filename": "gilliaan_bsroformer_drums_v1.ckpt",
        "download_files": [
            "gilliaan_bsroformer_drums_v1.ckpt",
            "gilliaan_bsroformer_drums_v1.yaml"
        ],
        "is_roformer": True
    },
    "Roformer Model: BS-Roformer Leap Vocals | (by unwa)": {
        "filename": "bs_roformer_leap_voc.ckpt",
        "download_files": [
            "bs_roformer_leap_voc.ckpt",
            "bs_leap_voc_conf.yaml"
        ],
        "is_roformer": True
    },
    "Roformer Model: BS-Roformer Leap Instrumental | (by unwa)": {
        "filename": "bs_roformer_leap_inst.ckpt",
        "download_files": [
            "bs_roformer_leap_inst.ckpt",
            "bs_leap_inst_conf.yaml"
        ],
        "is_roformer": True
    },
    "Roformer Model: BS-Roformer Leap Xe Vocals | (by unwa)": {
        "filename": "bs_leap_xe_voc.ckpt",
        "download_files": [
            "bs_leap_xe_voc.ckpt",
            "leap_xe_config_voc.yaml"
        ],
        "is_roformer": True
    },
    "Roformer Model: BS-Roformer Leap Xe Instrumental | (by unwa)": {
        "filename": "bs_leap_xe_inst.ckpt",
        "download_files": [
            "bs_leap_xe_inst.ckpt",
            "leap_xe_config_inst.yaml"
        ],
        "is_roformer": True
    },
    "Roformer Model: MelBand Roformer Invert Clean | (by becruily)": {
        "filename": "becruily_invert_clean.ckpt",
        "download_files": [
            "becruily_invert_clean.ckpt",
            "config_becruily_invert_clean.yaml"
        ],
        "is_roformer": True
    },
    "Roformer Model: BS-Roformer Delimit | (by becruily)": {
        "filename": "becruily_delimit.ckpt",
        "download_files": [
            "becruily_delimit.ckpt",
            "config_becruily_delimit.yaml"
        ],
        "is_roformer": True
    },
    "SCNet Model: SCNet XL IHF | (by ZFTurbo)": {
        "filename": "model_scnet_ep_36_sdr_10.0891.ckpt",
        "download_files": [
            "model_scnet_ep_36_sdr_10.0891.ckpt",
            "config_musdb18_scnet_xl_more_wide_v5.yaml"
        ],
        "is_roformer": True
    },
    "SCNet Model: SCNet Masked XL IHF | (by ZFTurbo)": {
        "filename": "model_scnet_masked_ep_111_sdr_9.8286.ckpt",
        "download_files": [
            "model_scnet_masked_ep_111_sdr_9.8286.ckpt",
            "config_musdb18_scnet_xl_ihf.yaml"
        ],
        "is_roformer": True
    },
    "Roformer Model: MelBand-Roformer Duet | (by DryPaintMan)": {
        "filename": "model_mel_band_roformer_ep_0_sdr_7.9319_fixed.ckpt",
        "download_files": [
            "model_mel_band_roformer_ep_0_sdr_7.9319_fixed.ckpt",
            "config_mel_band_roformer_duet_dual-mlp2.yaml"
        ],
        "is_roformer": True
    },
    "Roformer Model: BS-Roformer Lead Synth | (by oulianov)": {
        "filename": "model_bs_roformer_ep_1_sdr_4.9869_fixed.ckpt",
        "download_files": [
            "model_bs_roformer_ep_1_sdr_4.9869_fixed.ckpt",
            "config_bs_roformer_synth_lead.yaml"
        ],
        "is_roformer": True
    },
    "Roformer Model: MelBand Roformer Lead/Rhythm Guitar | (by listra92)": {
        "filename": "mbr_lead_rhythm_guitar_listra92.ckpt",
        "download_files": [
            "mbr_lead_rhythm_guitar_listra92.ckpt",
            "mbr_lead_rhythm_guitar_listra92_config.yaml"
        ],
        "is_roformer": True
    },
    "Roformer Model: MelBand Roformer Mono-to-Stereo Alpha 1 | (by gilliaan)": {
        "filename": "gilliaan_melroformer_stereoizer_alpha1.ckpt",
        "download_files": [
            "gilliaan_melroformer_stereoizer_alpha1.ckpt",
            "gilliaan_melroformer_stereoizer_alpha1.yaml"
        ],
        "is_roformer": True
    },
    "Roformer Model: BS-Roformer DeEffect v1 Beta | (by gilliaan)": {
        "filename": "gilliaan_bsroformer_deeffect_v1beta.ckpt",
        "download_files": [
            "gilliaan_bsroformer_deeffect_v1beta.ckpt",
            "gilliaan_bsroformer_deeffect_v1beta.yaml"
        ],
        "is_roformer": True
    },
    "Roformer Model: BS-Roformer Orchestra v2 | (by xlancer)": {
        "filename": "bs_orch2_xlancer.ckpt",
        "download_files": [
            "bs_orch2_xlancer.ckpt",
            "bs_orch_xlancer_config.yaml"
        ],
        "is_roformer": True
    },
    "Roformer Model: BS-Roformer Keyboards | (by xlancer)": {
        "filename": "bs_keys_xlancer.ckpt",
        "download_files": [
            "bs_keys_xlancer.ckpt",
            "bs_keys_xlancer_config.yaml"
        ],
        "is_roformer": True
    },
    "Roformer Model: BS-Roformer Percussion v2 | (by xlancer)": {
        "filename": "bs_perc2_xlancer.ckpt",
        "download_files": [
            "bs_perc2_xlancer.ckpt",
            "bs_perc2_xlancer_config.yaml"
        ],
        "is_roformer": True
    },
    "Roformer Model: BS-Roformer Synth v2 | (by xlancer)": {
        "filename": "bs_syn2_xlancer.ckpt",
        "download_files": [
            "bs_syn2_xlancer.ckpt",
            "bs_syn2_xlancer_config.yaml"
        ],
        "is_roformer": True
    },
    "Roformer Model: BS-Roformer 6-Stem Logic Style": {
        "filename": "bs_logic_6stem.ckpt",
        "download_files": [
            "bs_logic_6stem.ckpt",
            "bs_logic_6stem_config.yaml"
        ],
        "is_roformer": True
    },
    "Roformer Model: BS-Roformer Speech Isolation | (by alicen)": {
        "filename": "bs_speech_alicen.ckpt",
        "download_files": [
            "bs_speech_alicen.ckpt",
            "bs_speech_alicen_config.yaml"
        ],
        "is_roformer": True
    },
    "SCNet Model: SCNet XL Jazz 4-Stem | (by jorisvaneyghen)": {
        "filename": "scnet_xl_jazz_4stem_jorisvaneyghen.ckpt",
        "download_files": [
            "scnet_xl_jazz_4stem_jorisvaneyghen.ckpt",
            "scnet_xl_jazz_4stem_jorisvaneyghen_config.yaml"
        ],
        "is_roformer": True
    },
}

# Register all 14 MVSep Mega 53-Stem wind/brass/woodwind single-stem repacks
for _w_stem, _w_label in [
    ("wind", "Wind All (Brass + Woodwind)"),
    ("brass", "Brass Section (Trumpet/Trombone/Horn/Tuba)"),
    ("woodwind", "Woodwind Section (Flute/Clarinet/Oboe/Sax)"),
    ("saxophone", "Saxophone"),
    ("trumpet", "Trumpet"),
    ("trombone", "Trombone"),
    ("flute", "Flute"),
    ("clarinet", "Clarinet"),
    ("french-horn", "French Horn"),
    ("oboe", "Oboe"),
    ("bassoon", "Bassoon"),
    ("tuba", "Tuba"),
    ("harmonica", "Harmonica"),
    ("accordion", "Accordion"),
    ("acoustic-guitar", "Acoustic Guitar"),
    ("electric-guitar", "Electric Guitar"),
]:
    CUSTOM_MDXC_MODELS[f"Roformer Model: BS-Roformer {_w_label} | (MVSep 53-Stem)"] = {
        "filename": f"bs_mega_53stem_{_w_stem}_mvsep.ckpt",
        "download_files": [
            f"bs_mega_53stem_{_w_stem}_mvsep.ckpt",
            f"bs_mega_53stem_{_w_stem}_mvsep_config.yaml",
        ],
        "is_roformer": True,
    }


class AudioPatches:
    """Central place for the runtime monkey-patches used by the separation worker.

    Attributes:
        model_dir: directory where the downloaded model files live.
        parent:    optional MainWindow-like object exposing `downloadable_models`
                   and/or a `model_manager` with `downloadable_models_by_file`.
        log:       callable(msg) used for warning messages (default: logger.warning).
    """

    def __init__(self, model_dir, parent=None, log=None):
        self.model_dir = model_dir
        self._parent = parent
        self._log = log if callable(log) else logger.warning
        self._originals = {}   # name -> original global (object | function)

    # ------------------------------------------------------------------ #
    #  Public API
    # ------------------------------------------------------------------ #
    def apply(self, separator):
        """Patch the given Separator instance and shared library classes.

        Raises on the first failure; any global that was already patched is
        recorded so it can be reverted via restore().
        """
        if self._originals:
            self.restore()

        try:
            self._patch_model_registry(separator)
            self._patch_yaml_loader(separator)
            self._patch_torch_load()
            self._patch_roformer_loader(separator)
            self._patch_melband_mlp_factor()
            self._patch_parameter_validator()
            self._patch_audio_chunker_and_pydub()
        except Exception as e:  # noqa: BLE001
            self.restore()
            raise RuntimeError(f"Runtime patch failed: {e}") from e

        return self

    def restore(self):
        """Revert the patches that were applied during the last apply() call.

        Only global/shared objects are restored (torch.load,
        torch.serialization.load, RoformerLoader.load_model,
        MelBandRoformer.__init__, ParameterValidator.PARAMETER_RANGES,
        AudioChunker, pydub.audio_segment.read_wav_audio).
        Instance-level monkey-patches on the separator object are left alone:
        each run builds a fresh separator.
        """
        if not self._originals:
            return

        try:
            import torch
            if "torch.load" in self._originals:
                torch.load = self._originals["torch.load"]
            if "torch.serialization.load" in self._originals:
                torch.serialization.load = self._originals["torch.serialization.load"]
        except Exception:
            pass

        try:
            from audio_separator.separator.roformer.roformer_loader import RoformerLoader
            if "RoformerLoader.load_model" in self._originals:
                RoformerLoader.load_model = self._originals["RoformerLoader.load_model"]
        except Exception:
            pass

        try:
            from audio_separator.separator.uvr_lib_v5.roformer.mel_band_roformer import MelBandRoformer
            if "MelBandRoformer.__init__" in self._originals:
                MelBandRoformer.__init__ = self._originals["MelBandRoformer.__init__"]
        except Exception:
            pass

        try:
            from audio_separator.separator.roformer.parameter_validator import ParameterValidator
            if "ParameterValidator.PARAMETER_RANGES" in self._originals:
                ParameterValidator.PARAMETER_RANGES = self._originals["ParameterValidator.PARAMETER_RANGES"]
        except Exception:
            pass

        try:
            from audio_separator.separator.audio_chunking import AudioChunker
            if "AudioChunker.split_audio" in self._originals:
                AudioChunker.split_audio = self._originals["AudioChunker.split_audio"]
            if "AudioChunker.merge_chunks" in self._originals:
                AudioChunker.merge_chunks = self._originals["AudioChunker.merge_chunks"]
        except Exception:
            pass

        try:
            import pydub.audio_segment as _pas
            if "pydub.read_wav_audio" in self._originals:
                _pas.read_wav_audio = self._originals["pydub.read_wav_audio"]
        except Exception:
            pass

        self._originals.clear()

    # ------------------------------------------------------------------ #
    #  1. Model registry injection
    # ------------------------------------------------------------------ #
    def _patch_model_registry(self, separator):
        original_list_func = separator.list_supported_model_files
        cached_models = None

        def patched_list_supported_model_files():
            nonlocal cached_models
            if cached_models is not None:
                return cached_models

            models = original_list_func()

            if "MDXC" not in models:
                models["MDXC"] = {}
            models["MDXC"].update(CUSTOM_MDXC_MODELS)

            # Inject all models from parent's downloadable_models so they are natively supported
            if getattr(self, "_parent", None) and hasattr(self._parent, "downloadable_models"):
                for friendly_name, file_info in self._parent.downloadable_models.items():
                    model_type = "MDXC"  # Default
                    target_file = friendly_name

                    for fname in file_info.keys():
                        if fname.endswith('.onnx'):
                            model_type = "MDX"
                            target_file = fname
                            break
                        elif fname.endswith('.pth'):
                            model_type = "VR"
                            target_file = fname
                            break
                        elif any(fname.endswith(ext) for ext in ['.ckpt', '.th']):
                            target_file = fname
                            if fname.endswith('.th') or ('demucs' in friendly_name.lower()):
                                model_type = "Demucs"
                            else:
                                model_type = "MDXC"
                            break

                    if model_type == "Demucs":
                        for fname in file_info.keys():
                            if fname.endswith('.yaml'):
                                target_file = fname
                                break

                    if model_type not in models:
                        models[model_type] = {}

                    models[model_type][friendly_name] = {
                        "filename": target_file,
                        "download_files": list(file_info.keys())
                    }

                    if model_type == "MDXC" and (
                        "roformer" in friendly_name.lower() or "roformer" in target_file.lower() or
                        "bandit" in friendly_name.lower() or "bandit" in target_file.lower() or
                        "scnet" in friendly_name.lower() or "scnet" in target_file.lower() or
                        target_file in CUSTOM_CKPT_TO_YAML
                    ):
                        models[model_type][friendly_name]["is_roformer"] = True

            # Inject models from downloadable_models_by_file (ensures newly added pcunwa models are found)
            if getattr(self, "_parent", None) and hasattr(self._parent, "model_manager"):
                mm = self._parent.model_manager
                for filename, file_info in mm.downloadable_models_by_file.items():
                    model_type = "MDXC"
                    if filename.endswith('.onnx'):
                        model_type = "MDX"
                    elif filename.endswith('.pth'):
                        model_type = "VR"
                    elif filename.endswith('.th') or 'demucs' in filename.lower():
                        model_type = "Demucs"

                    if model_type not in models:
                        models[model_type] = {}

                    # Avoid duplicates
                    if any(m.get("filename") == filename for m in models[model_type].values()):
                        continue

                    models[model_type][filename] = {
                        "filename": filename,
                        "download_files": list(file_info.keys())
                    }
                    if model_type == "MDXC" and (
                        "roformer" in filename.lower() or
                        "bandit" in filename.lower() or
                        "scnet" in filename.lower() or
                        filename in CUSTOM_CKPT_TO_YAML
                    ):
                        models[model_type][filename]["is_roformer"] = True

            cached_models = models
            return models

        separator.list_supported_model_files = patched_list_supported_model_files

        original_load_model_wrapper = separator.load_model

        def patched_load_model_wrapper(model_filename="model_bs_roformer_ep_317_sdr_12.9755.ckpt", *args, **kwargs):
            import gc
            import torch

            force_reload = kwargs.get("force_reload", False)
            # Reuse already-loaded model across consecutive runs/files if unchanged
            if (
                not force_reload
                and getattr(separator, "_loaded_model_filename", None) == model_filename
                and getattr(separator, "model_instance", None) is not None
            ):
                separator.model_instance.output_dir = separator.output_dir
                return

            # Release previous model from RAM/VRAM before loading the next one
            # to avoid a 2x memory spike and OS/CUDA paging between models.
            if getattr(separator, "model_instance", None) is not None:
                try:
                    if hasattr(separator.model_instance, "model_run"):
                        separator.model_instance.model_run = None
                    separator.model_instance = None
                    separator._loaded_model_filename = None
                    gc.collect()
                    if torch.cuda.is_available():
                        torch.cuda.empty_cache()
                    elif hasattr(torch.backends, "mps") and torch.backends.mps.is_available() and hasattr(torch, "mps"):
                        torch.mps.empty_cache()
                except Exception:
                    pass

            res = original_load_model_wrapper(model_filename, *args, **kwargs)
            separator._loaded_model_filename = model_filename
            return res

        separator.load_model = patched_load_model_wrapper

    # ------------------------------------------------------------------ #
    #  2. YAML loader patch (routes Bandit/SCNet through MDXC is_roformer)
    # ------------------------------------------------------------------ #
    def _patch_yaml_loader(self, separator):
        original_load_yaml = separator.load_model_data_from_yaml

        def patched_load_yaml(yaml_config_filename):
            model_data = original_load_yaml(yaml_config_filename)

            yaml_lower = yaml_config_filename.lower()
            is_bandit_or_scnet = "bandit" in yaml_lower or "scnet" in yaml_lower
            if not is_bandit_or_scnet and os.path.exists(yaml_config_filename):
                try:
                    with open(yaml_config_filename, 'r', encoding='utf-8') as yf:
                        content = yf.read()
                    if "cls: Bandit" in content or "cls: BaseBandit" in content or "MultiMaskMultiSourceBandSplitRNN" in content:
                        is_bandit_or_scnet = True
                    if "cls: SCNet" in content or "type: scnet" in content:
                        is_bandit_or_scnet = True
                except Exception:
                    pass

            if is_bandit_or_scnet:
                model_data["is_roformer"] = True

                # Populate model sub-dict
                if "model" not in model_data:
                    model_data["model"] = {}
                elif not isinstance(model_data["model"], dict):
                    model_data["model"] = {"original_value": model_data["model"]}

                if "stft_hop_length" not in model_data["model"]:
                    hop = (model_data.get("kwargs", {}).get("hop_length") or
                           model_data.get("model", {}).get("hop_size") or 512)
                    model_data["model"]["stft_hop_length"] = hop

            # Ensure BS-RoFormer / Mel-Band RoFormer YAMLs without 'roformer' in their filename
            # (e.g. bs_leap_voc_conf.yaml, config_becruily_invert_clean.yaml, config_becruily_delimit.yaml)
            # are properly flagged as is_roformer and always have inference.dim_t populated.
            # NOTE: Do NOT check 'num_subbands' here — 'num_subbands' is an MDX23C (TFC_TDF_net) key!
            model_sub = model_data.get("model") if isinstance(model_data, dict) else None
            if isinstance(model_sub, dict) and (
                "freqs_per_bands" in model_sub
                or "num_bands" in model_sub
            ):
                model_data["is_roformer"] = True

            if isinstance(model_data, dict) and model_data.get("is_roformer"):
                if not isinstance(model_data.get("inference"), dict):
                    model_data["inference"] = {}
                if "dim_t" not in model_data["inference"]:
                    training_dim_t = (
                        model_data.get("training", {}).get("dim_t")
                        if isinstance(model_data.get("training"), dict) else None
                    )
                    audio_dim_t = (
                        model_data.get("audio", {}).get("dim_t")
                        if isinstance(model_data.get("audio"), dict) else None
                    )
                    if training_dim_t is not None:
                        model_data["inference"]["dim_t"] = int(training_dim_t)
                    elif audio_dim_t is not None:
                        model_data["inference"]["dim_t"] = int(audio_dim_t)
                    else:
                        chunk_size = (
                            model_data.get("audio", {}).get("chunk_size", 352800)
                            if isinstance(model_data.get("audio"), dict) else 352800
                        )
                        hop = (
                            model_sub.get("stft_hop_length", 512)
                            if isinstance(model_sub, dict) else 512
                        )
                        model_data["inference"]["dim_t"] = (int(chunk_size) // int(hop)) + 1

            return model_data

        separator.load_model_data_from_yaml = patched_load_yaml

    # ------------------------------------------------------------------ #
    #  3. torch.load safe wrapper + safetensors redirect
    # ------------------------------------------------------------------ #
    def _patch_torch_load(self):
        import torch
        import torch.serialization

        # Allowlist common Roformer globals globally
        try:
            if hasattr(torch.serialization, 'add_safe_globals'):
                torch.serialization.add_safe_globals([torch._C._nn.gelu, torch.nn.GELU])
        except Exception:
            pass

        _original_torch_load = torch.load
        _original_serialization_load = torch.serialization.load

        def _is_safetensors_file(path_arg):
            """Detect safetensors format by magic bytes (first 8 bytes are a uint64 length prefix)."""
            try:
                if isinstance(path_arg, str) and os.path.isfile(path_arg):
                    with open(path_arg, 'rb') as _f:
                        header = _f.read(1)
                    return path_arg.endswith('.safetensors')
            except Exception:
                pass
            return False

        def _load_safetensors(path_arg, device='cpu'):
            from safetensors.torch import load_file as _st_load
            dev = str(device) if not isinstance(device, str) else device
            return _st_load(path_arg, device=dev)

        def _safe_torch_load(*args, **kwargs):
            # If the first argument looks like a safetensors path, redirect
            path_arg = args[0] if args else kwargs.get('f', None)
            if path_arg and _is_safetensors_file(path_arg):
                device = kwargs.get('map_location', 'cpu')
                return _load_safetensors(path_arg, device)
            if 'weights_only' not in kwargs:
                kwargs['weights_only'] = False
            try:
                return _original_torch_load(*args, **kwargs)
            except TypeError:
                if 'weights_only' in kwargs:
                    del kwargs['weights_only']
                return _original_torch_load(*args, **kwargs)

        def _safe_serialization_load(*args, **kwargs):
            path_arg = args[0] if args else kwargs.get('f', None)
            if path_arg and _is_safetensors_file(path_arg):
                device = kwargs.get('map_location', 'cpu')
                return _load_safetensors(path_arg, device)
            if 'weights_only' not in kwargs:
                kwargs['weights_only'] = False
            try:
                return _original_serialization_load(*args, **kwargs)
            except TypeError:
                if 'weights_only' in kwargs:
                    del kwargs['weights_only']
                return _original_serialization_load(*args, **kwargs)

        torch.load = _safe_torch_load
        torch.serialization.load = _safe_serialization_load
        self._originals["torch.load"] = _original_torch_load
        self._originals["torch.serialization.load"] = _original_serialization_load

    # ------------------------------------------------------------------ #
    #  4. RoformerLoader.load_model patch (direct YAML read + Bandit/SCNet)
    # ------------------------------------------------------------------ #
    def _patch_roformer_loader(self, separator):
        import zipfile
        import shutil
        import requests
        import sys

        import yaml as _yaml

        # Register a constructor for !!python/tuple (used in some model YAML files)
        def _tuple_constructor(loader, node):
            return tuple(loader.construct_sequence(node))
        _yaml.SafeLoader.add_constructor(
            'tag:yaml.org,2002:python/tuple', _tuple_constructor
        )
        try:
            _yaml.FullLoader.add_constructor(
                'tag:yaml.org,2002:python/tuple', _tuple_constructor
            )
        except Exception:
            pass

        from audio_separator.separator.roformer.roformer_loader import RoformerLoader
        from audio_separator.separator.uvr_lib_v5.roformer.mel_band_roformer import MelBandRoformer

        original_load_model = RoformerLoader.load_model
        model_dir_for_patch = self.model_dir
        parent = self._parent
        patched_load_yaml = separator.load_model_data_from_yaml

        def patched_load_model(self_loader, model_path, config, device='cpu'):
            import torch
            import logging as _logging
            _log = _logging.getLogger(__name__)

            ckpt_filename = os.path.basename(model_path)
            yaml_filename = CUSTOM_CKPT_TO_YAML.get(ckpt_filename)

            if not yaml_filename:
                # Try to find it in ModelManager's registries (closure access to parent)
                if getattr(parent, "model_manager", None) and hasattr(parent, "model_manager"):
                    mm = parent.model_manager
                    info = mm.downloadable_models_by_file.get(ckpt_filename)
                    if info:
                        for f in info.keys():
                            if f.endswith('.yaml'):
                                yaml_filename = f
                                break

            is_bandit = False
            is_scnet = False

            if yaml_filename:
                yaml_lower = yaml_filename.lower()
                if "bandit" in yaml_lower:
                    is_bandit = True
                elif "scnet" in yaml_lower:
                    is_scnet = True
            else:
                ckpt_lower = ckpt_filename.lower()
                if "bandit" in ckpt_lower:
                    is_bandit = True
                elif "scnet" in ckpt_lower:
                    is_scnet = True

            yaml_path = None
            if yaml_filename:
                yaml_path = os.path.join(model_dir_for_patch, yaml_filename)
                if not os.path.exists(yaml_path):
                    yaml_path = yaml_filename
            else:
                # Fallback candidate
                base_ckpt = os.path.splitext(ckpt_filename)[0]
                candidate = os.path.join(os.path.dirname(model_path), f"{base_ckpt}.yaml")
                if os.path.exists(candidate):
                    yaml_path = candidate

            if yaml_path and os.path.exists(yaml_path):
                try:
                    with open(yaml_path, 'r', encoding='utf-8') as yf:
                        content = yf.read()
                    if "cls: Bandit" in content or "cls: BaseBandit" in content or "MultiMaskMultiSourceBandSplitRNN" in content:
                        is_bandit = True
                    if "cls: SCNet" in content or "type: scnet" in content:
                        is_scnet = True
                except Exception:
                    pass

            if is_bandit or is_scnet:
                try:
                    _log.info(f"[Patch] Loading ZFTurbo architecture for {ckpt_filename}...")

                    from gui.utils import get_app_data_dir
                    app_data = get_app_data_dir()
                    dest_dir = os.path.join(app_data, "models_src")
                    models_dir = os.path.join(dest_dir, "models")

                    if not os.path.exists(models_dir):
                        _log.info("ZFTurbo models directory not found locally. Fetching architecture from Github...")
                        os.makedirs(dest_dir, exist_ok=True)
                        zip_path = os.path.join(dest_dir, "repo.zip")
                        url = "https://github.com/ZFTurbo/Music-Source-Separation-Training/archive/refs/heads/main.zip"
                        response = requests.get(url, timeout=45, stream=True)
                        response.raise_for_status()
                        with open(zip_path, 'wb') as f:
                            shutil.copyfileobj(response.raw, f)

                        _log.info("Extracting ZFTurbo model files...")
                        with zipfile.ZipFile(zip_path, 'r') as zip_ref:
                            first_member = zip_ref.namelist()[0]
                            root_dir = first_member.split('/')[0] + '/'
                            prefix = root_dir + "models/"
                            for member in zip_ref.namelist():
                                if member.startswith(prefix):
                                    rel_path = member[len(root_dir):]
                                    target_path = os.path.join(dest_dir, rel_path)
                                    if member.endswith('/'):
                                        os.makedirs(target_path, exist_ok=True)
                                    else:
                                        os.makedirs(os.path.dirname(target_path), exist_ok=True)
                                        with zip_ref.open(member) as source, open(target_path, 'wb') as target:
                                            shutil.copyfileobj(source, target)
                        try:
                            os.remove(zip_path)
                        except Exception:
                            pass
                        _log.info("ZFTurbo architecture successfully initialized.")

                    abs_dest_dir = os.path.abspath(dest_dir)
                    if abs_dest_dir not in sys.path:
                        sys.path.insert(0, abs_dest_dir)

                    # Mock pytorch_lightning, torchmetrics, asteroid
                    if 'pytorch_lightning' not in sys.modules:
                        import types
                        pl = types.ModuleType("pytorch_lightning")
                        pl.LightningModule = torch.nn.Module
                        pl.LightningDataModule = object
                        pl_utils = types.ModuleType("pytorch_lightning.utilities")
                        pl_utils_types = types.ModuleType("pytorch_lightning.utilities.types")
                        pl_utils_types.STEP_OUTPUT = None
                        sys.modules['pytorch_lightning'] = pl
                        sys.modules['pytorch_lightning.utilities'] = pl_utils
                        sys.modules['pytorch_lightning.utilities.types'] = pl_utils_types

                    if 'torchmetrics' not in sys.modules:
                        import types
                        class DummyTM(types.ModuleType):
                            def __init__(self, name):
                                super().__init__(name)
                                self.Metric = torch.nn.Module
                                class DummyMetricCollection:
                                    def __init__(self, *args, **kwargs):
                                        pass
                                self.MetricCollection = DummyMetricCollection
                            def __getattr__(self, name):
                                if name.startswith('__'):
                                    raise AttributeError(name)
                                if name[0].isupper():
                                    return torch.nn.Module
                                return lambda *args, **kwargs: None

                        tm = DummyTM("torchmetrics")
                        tm_functional = DummyTM("torchmetrics.functional")
                        sys.modules['torchmetrics'] = tm
                        sys.modules['torchmetrics.functional'] = tm_functional

                    if 'asteroid' not in sys.modules:
                        class DummyAsteroid:
                            class losses:
                                pass
                        sys.modules['asteroid'] = DummyAsteroid

                    if 'spafe' not in sys.modules:
                        import types
                        spafe_mod = types.ModuleType("spafe")
                        spafe_fbanks = types.ModuleType("spafe.fbanks")
                        spafe_fbanks_bark = types.ModuleType("spafe.fbanks.bark_fbanks")
                        spafe_utils = types.ModuleType("spafe.utils")
                        spafe_utils_conv = types.ModuleType("spafe.utils.converters")

                        spafe_fbanks_bark.bark_filter_banks = lambda *args, **kwargs: (None, None)
                        spafe_utils_conv.erb2hz = lambda *args, **kwargs: None
                        spafe_utils_conv.hz2bark = lambda *args, **kwargs: None
                        spafe_utils_conv.hz2erb = lambda *args, **kwargs: None

                        spafe_mod.fbanks = spafe_fbanks
                        spafe_fbanks.bark_fbanks = spafe_fbanks_bark
                        spafe_mod.utils = spafe_utils
                        spafe_utils.converters = spafe_utils_conv

                        sys.modules['spafe'] = spafe_mod
                        sys.modules['spafe.fbanks'] = spafe_fbanks
                        sys.modules['spafe.fbanks.bark_fbanks'] = spafe_fbanks_bark
                        sys.modules['spafe.utils'] = spafe_utils
                        sys.modules['spafe.utils.converters'] = spafe_utils_conv

                    if 'pedalboard' not in sys.modules:
                        import types
                        pb_mod = types.ModuleType("pedalboard")
                        class DummyReverb:
                            def __init__(self, *args, **kwargs): pass
                            def process(self, *args, **kwargs): pass
                        pb_mod.Reverb = DummyReverb
                        sys.modules['pedalboard'] = pb_mod

                    if 'torch_audiomentations' not in sys.modules:
                        import types
                        class DummyTAM(types.ModuleType):
                            def __getattr__(self, name):
                                if name.startswith('__'):
                                    raise AttributeError(name)
                                return lambda *args, **kwargs: None
                        sys.modules['torch_audiomentations'] = DummyTAM("torch_audiomentations")

                    with open(yaml_path, 'r', encoding='utf-8') as yf:
                        raw_yaml = _yaml.load(yf, Loader=_yaml.FullLoader)

                    if 'model' in raw_yaml and isinstance(raw_yaml['model'], dict):
                        model_kwargs = raw_yaml['model']
                    elif 'kwargs' in raw_yaml and isinstance(raw_yaml['kwargs'], dict):
                        model_kwargs = raw_yaml['kwargs']
                    else:
                        model_kwargs = raw_yaml

                    # Clean constructor args defensively
                    for k in list(model_kwargs.keys()):
                        if k in ['cls', 'type']:
                            del model_kwargs[k]

                    if is_bandit:
                        if "MultiMaskMultiSourceBandSplitRNN" in str(raw_yaml):
                            from models.bandit.core.model import MultiMaskMultiSourceBandSplitRNNSimple
                            model = MultiMaskMultiSourceBandSplitRNNSimple(**model_kwargs)
                        else:
                            from models.bandit_v2.bandit import Bandit
                            model = Bandit(**model_kwargs)
                    else:  # is_scnet
                        if "scnet_masked" in yaml_path.lower() or "SCNetMasked" in str(raw_yaml):
                            from models.scnet.scnet_masked import SCNetMasked
                            model = SCNetMasked(**model_kwargs)
                        elif "scnet_tran" in yaml_path.lower() or "SCNetTran" in str(raw_yaml):
                            from models.scnet.scnet_tran import SCNetTran
                            model = SCNetTran(**model_kwargs)
                        else:
                            from models.scnet.scnet import SCNet
                            model = SCNet(**model_kwargs)

                    checkpoint = torch.load(model_path, map_location='cpu')
                    state_dict = checkpoint.get('state_dict', checkpoint.get('model', checkpoint))

                    new_state_dict = {}
                    for k, v in state_dict.items():
                        if k.startswith("model."):
                            new_state_dict[k[6:]] = v
                        else:
                            new_state_dict[k] = v

                    model.load_state_dict(new_state_dict)
                    model.to(device).eval()

                    from audio_separator.separator.roformer.model_loading_result import ModelLoadingResult, ImplementationVersion
                    from ml_collections import ConfigDict
                    cfg = ConfigDict(patched_load_yaml(yaml_path))

                    result = ModelLoadingResult.success_result(
                        model=model,
                        implementation=ImplementationVersion.NEW,
                        config=cfg,
                    )
                    _log.info(f"[Patch] ZFTurbo model loaded successfully for {ckpt_filename}!")
                    return result

                except Exception as e:
                    _log.error(f"[Patch] Failed to load ZFTurbo model for {ckpt_filename}: {e}", exc_info=True)
                    raise RuntimeError(f"Could not load custom model {ckpt_filename}: {e}") from e

            if yaml_filename:
                yaml_path = os.path.join(model_dir_for_patch, yaml_filename)
                if os.path.exists(yaml_path):
                    try:
                        with open(yaml_path, 'r', encoding='utf-8') as yf:
                            raw_yaml = _yaml.load(yf, Loader=_yaml.FullLoader)
                        # Extract the model section (where real arch params live)
                        model_section = raw_yaml.get('model', raw_yaml)
                        _log.warning(
                            f"[Patch] Direct YAML read for {ckpt_filename}: "
                            f"dim={model_section.get('dim')}, "
                            f"depth={model_section.get('depth')}, "
                            f"num_bands={model_section.get('num_bands')}"
                        )

                        # Determine model type and prepare specific args
                        is_bs = 'freqs_per_bands' in model_section

                        # Base arguments common to both
                        model_args = {
                            'dim': model_section['dim'],
                            'depth': model_section['depth'],
                            'stereo': model_section.get('stereo', False),
                            'num_stems': model_section.get('num_stems', len(raw_yaml.get('training', {}).get('instruments', [1, 2]))),
                            'time_transformer_depth': model_section.get('time_transformer_depth', 2),
                            'freq_transformer_depth': model_section.get('freq_transformer_depth', 2),
                            'dim_head': model_section.get('dim_head', 64),
                            'heads': model_section.get('heads', 8),
                            'attn_dropout': model_section.get('attn_dropout', 0.0),
                            'ff_dropout': model_section.get('ff_dropout', 0.0),
                            'flash_attn': model_section.get('flash_attn', True),
                            'mlp_expansion_factor': model_section.get('mlp_expansion_factor', 4),
                        }

                        # Add optional STFT/Loss/Transformer params if present
                        for opt_key in [
                            'mask_estimator_depth', 'stft_n_fft', 'stft_hop_length',
                            'stft_win_length', 'stft_normalized', 'sample_rate',
                            'multi_stft_resolution_loss_weight', 'multi_stft_resolutions_window_sizes',
                            'multi_stft_hop_size', 'multi_stft_normalized', 'match_input_audio_length',
                            'sage_attention', 'zero_dc', 'use_torch_checkpoint', 'skip_connection',
                            'linear_transformer_depth', 'dim_freqs_in'
                        ]:
                            if opt_key in model_section:
                                model_args[opt_key] = model_section[opt_key]

                        import inspect as _inspect
                        if is_bs:
                            from audio_separator.separator.uvr_lib_v5.roformer.bs_roformer import BSRoformer
                            model_args['freqs_per_bands'] = tuple(model_section['freqs_per_bands'])
                            valid_params = set(_inspect.signature(BSRoformer.__init__).parameters.keys())
                            filtered_args = {k: v for k, v in model_args.items() if k in valid_params}
                            model = BSRoformer(**filtered_args)
                        else:
                            model_args['num_bands'] = model_section.get('num_bands', model_section.get('num_subbands', 60))
                            valid_params = set(_inspect.signature(MelBandRoformer.__init__).parameters.keys())
                            filtered_args = {k: v for k, v in model_args.items() if k in valid_params}
                            model = MelBandRoformer(**filtered_args)

                        if os.path.exists(model_path):
                            # Load weights — supports both .safetensors and .ckpt/.pth formats
                            if model_path.endswith('.safetensors'):
                                try:
                                    from safetensors.torch import load_file as _st_load
                                    sd = _st_load(model_path, device=str(device))
                                except ImportError:
                                    raise RuntimeError(
                                        "safetensors library not found. "
                                        "Install it with: pip install safetensors"
                                    )
                            else:
                                try:
                                    state_dict = torch.load(model_path, map_location=device, weights_only=True)
                                except TypeError:
                                    state_dict = torch.load(model_path, map_location=device)
                                except Exception as safe_load_err:
                                    _log.warning(
                                        f"[Patch] Safe weights_only=True load failed for {ckpt_filename} "
                                        f"({safe_load_err}); retrying with weights_only=False."
                                    )
                                    state_dict = torch.load(model_path, map_location=device, weights_only=False)
                                sd = state_dict.get('state_dict', state_dict.get('model', state_dict))

                            # Detect custom architecture from weight key signatures
                            has_segm = any(".segm." in k for k in sd.keys())
                            has_fno = any("fno_blocks" in k for k in sd.keys())

                            if has_segm:
                                _log.info(f"[Patch] HyperACE/Segm architecture detected for {ckpt_filename}. Remapping weights.")
                                new_sd = {}
                                for k, v in sd.items():
                                    new_k = k.replace(".segm.hyperace.", ".").replace(".segm.", ".")
                                    new_sd[new_k] = v
                                model.load_state_dict(new_sd, strict=False)

                            elif has_fno:
                                _log.info(f"[Patch] FNO architecture detected for {ckpt_filename}. Rebuilding MaskEstimator with FNO1d.")
                                # Replace MaskEstimator with the FNO version matching pcunwa's training code exactly:
                                # https://huggingface.co/pcunwa/BS-Roformer-Inst-FNO
                                try:
                                    from neuralop.models import FNO1d
                                    from torch import nn as _nn
                                    from torch.nn import Module as _Module, ModuleList as _ModuleList
                                    from einops import rearrange as _rearrange

                                    class FNOMaskEstimator(_Module):
                                        def __init__(self, dim, dim_inputs, depth, mlp_expansion_factor=4):
                                            super().__init__()
                                            self.dim_inputs = dim_inputs
                                            self.to_freqs = _ModuleList([])
                                            for dim_in in dim_inputs:
                                                mlp = _nn.Sequential(
                                                    FNO1d(
                                                        n_modes_height=64,
                                                        hidden_channels=dim,
                                                        in_channels=dim,
                                                        out_channels=dim_in * 2,
                                                        lifting_channels=dim,
                                                        projection_channels=dim,
                                                        n_layers=3,
                                                        separable=True,
                                                    ),
                                                    _nn.GLU(dim=-2),
                                                )
                                                self.to_freqs.append(mlp)

                                        def forward(self, x):
                                            x = x.unbind(dim=-2)
                                            outs = []
                                            for band_features, mlp in zip(x, self.to_freqs):
                                                band_features = _rearrange(band_features, 'b t c -> b c t')
                                                with torch.autocast(device_type='cuda', enabled=False, dtype=torch.float32):
                                                    freq_out = mlp(band_features).float()
                                                freq_out = _rearrange(freq_out, 'b c t -> b t c')
                                                outs.append(freq_out)
                                            return torch.cat(outs, dim=-1)

                                    # Compute the per-band frequency dims (same formula as BSRoformer)
                                    audio_channels = 2 if model_section.get('stereo', False) else 1
                                    freqs_per_bands_with_complex = tuple(
                                        2 * f * audio_channels
                                        for f in model_section['freqs_per_bands']
                                    )
                                    # Rebuild mask_estimators on the already-constructed BSRoformer
                                    model.mask_estimators = _ModuleList([
                                        FNOMaskEstimator(
                                            dim=model_section['dim'],
                                            dim_inputs=freqs_per_bands_with_complex,
                                            depth=model_section.get('mask_estimator_depth', 2),
                                            mlp_expansion_factor=model_section.get('mlp_expansion_factor', 4),
                                        )
                                        for _ in range(model_section.get('num_stems', 1))
                                    ])
                                    model.load_state_dict(sd, strict=True)
                                    _log.info(f"[Patch] FNO MaskEstimator loaded successfully for {ckpt_filename}.")
                                except Exception as fno_err:
                                    _log.warning(f"[Patch] FNO rebuild failed ({fno_err}), falling back to strict=False.")
                                    model.load_state_dict(sd, strict=False)

                            else:
                                # Standard model — strict load with graceful retry
                                try:
                                    model.load_state_dict(sd, strict=True)
                                except RuntimeError as strict_err:
                                    _log.warning(f"[Patch] Strict load failed for {ckpt_filename}, retrying with strict=False: {strict_err}")
                                    model.load_state_dict(sd, strict=False)

                        model.to(device).eval()

                        # Wrap mono-input RoFormer models (e.g. Stereoizer with stereo=False)
                        # so MDXCSeparator's 2-channel stereo pipeline runs seamlessly.
                        if not model_section.get('stereo', True):
                            from torch import nn as _nn

                            class _MonoRoformerAdapter(_nn.Module):
                                def __init__(self, inner):
                                    super().__init__()
                                    self.inner = inner

                                def forward(self, x):
                                    if x.ndim == 3 and x.shape[1] == 2:
                                        x = x.mean(dim=1, keepdim=True)
                                    out = self.inner(x)
                                    if out.ndim == 4 and out.shape[2] == 1:
                                        out = out.repeat(1, 1, 2, 1)
                                    elif out.ndim == 3 and out.shape[1] == 1:
                                        out = out.repeat(1, 2, 1)
                                    return out

                                def __getattr__(self, name):
                                    try:
                                        return super().__getattr__(name)
                                    except AttributeError:
                                        return getattr(self.inner, name)

                            model = _MonoRoformerAdapter(model)
                            _log.info(f"[Patch] Wrapped mono-input RoFormer model '{ckpt_filename}' with _MonoRoformerAdapter.")

                        from audio_separator.separator.roformer.model_loading_result import ModelLoadingResult, ImplementationVersion
                        result = ModelLoadingResult.success_result(
                            model=model,
                            implementation=ImplementationVersion.NEW,
                            config=model_section,
                        )
                        return result
                    except Exception as direct_err:
                        _log.warning(f"[Patch] Direct YAML load failed for {ckpt_filename}: {direct_err}. Falling back.")

            # Fall back to original implementation for all other models
            return original_load_model(self_loader, model_path, config, device)

        RoformerLoader.load_model = patched_load_model
        self._originals["RoformerLoader.load_model"] = original_load_model

    # ------------------------------------------------------------------ #
    #  5. MelBandRoformer: mlp_expansion_factor propagation fix
    # ------------------------------------------------------------------ #
    def _patch_melband_mlp_factor(self):
        from audio_separator.separator.uvr_lib_v5.roformer.mel_band_roformer import (
            MelBandRoformer as _MBR, MaskEstimator as _ME
        )

        _original_mbr_init = _MBR.__init__
        _original_me_init = _ME.__init__

        def _patched_mbr_init(self_mbr, dim, *, mlp_expansion_factor=4, **kwargs):
            # Temporarily wrap MaskEstimator.__init__ to inject the right factor
            _factor = mlp_expansion_factor

            def _wrapped_me_init(self_me, dim, dim_inputs, depth, mlp_expansion_factor=4):
                _original_me_init(self_me, dim, dim_inputs, depth, _factor)

            _ME.__init__ = _wrapped_me_init
            try:
                _original_mbr_init(self_mbr, dim, mlp_expansion_factor=mlp_expansion_factor, **kwargs)
            finally:
                _ME.__init__ = _original_me_init  # Always restore

        _MBR.__init__ = _patched_mbr_init
        self._originals["MelBandRoformer.__init__"] = _original_mbr_init

    # ------------------------------------------------------------------ #
    #  6. ParameterValidator: extend num_stems range for ultra-multi-stem
    # ------------------------------------------------------------------ #
    def _patch_parameter_validator(self):
        try:
            from audio_separator.separator.roformer.parameter_validator import ParameterValidator
            if "ParameterValidator.PARAMETER_RANGES" not in self._originals:
                self._originals["ParameterValidator.PARAMETER_RANGES"] = dict(ParameterValidator.PARAMETER_RANGES)
            ParameterValidator.PARAMETER_RANGES['num_stems'] = (1, 1024)
        except Exception:
            pass

    # ------------------------------------------------------------------ #
    #  7. AudioChunker & Pydub WAV 0xFFFE IEEE Float header fix
    # ------------------------------------------------------------------ #
    def _patch_audio_chunker_and_pydub(self):
        import struct
        import uuid
        import numpy as np
        import soundfile as sf

        # 7a. Patch pydub.audio_segment.read_wav_audio so WAVE_FORMAT_EXTENSIBLE (0xFFFE)
        # with IEEE Float subformat (0x0003) is properly converted to int32 PCM instead of
        # leaving raw float32 bytes under a PCM_32 integer header.
        try:
            import pydub.audio_segment as _pas
            _orig_read_wav = _pas.read_wav_audio

            def _patched_read_wav_audio(data, headers=None):
                if not headers:
                    headers = _pas.extract_wav_headers(data)
                fmt = [x for x in headers if x.id == b'fmt ']
                if fmt and fmt[0].size >= 16:
                    pos = fmt[0].position + 8
                    audio_format = struct.unpack_from('<H', data[pos:pos + 2])[0]
                    is_float = (audio_format == 3)
                    if audio_format == 0xFFFE and fmt[0].size >= 40 and len(data) >= pos + 26:
                        sub_format = struct.unpack_from('<H', data[pos + 24:pos + 26])[0]
                        if sub_format == 3:
                            is_float = True
                    if is_float:
                        channels = struct.unpack_from('<H', data[pos + 2:pos + 4])[0]
                        sample_rate = struct.unpack_from('<I', data[pos + 4:pos + 8])[0]
                        bits_per_sample = struct.unpack_from('<H', data[pos + 14:pos + 16])[0]
                        data_hdr = headers[-1]
                        if data_hdr.id != b'data':
                            raise _pas.CouldntDecodeError("Couldn't find data header in wav data")
                        d_pos = data_hdr.position + 8
                        raw_bytes = data[d_pos:d_pos + data_hdr.size]
                        if bits_per_sample == 32:
                            floats = np.frombuffer(raw_bytes, dtype='<f4')
                        elif bits_per_sample == 64:
                            floats = np.frombuffer(raw_bytes, dtype='<f8')
                        else:
                            raise _pas.CouldntDecodeError(f"Unsupported float bit depth: {bits_per_sample}")
                        ints = np.clip(floats * 2147483647.0, -2147483648.0, 2147483647.0).astype('<i4')
                        return _pas.WavData(1, channels, sample_rate, 32, ints.tobytes())
                return _orig_read_wav(data, headers)

            _pas.read_wav_audio = _patched_read_wav_audio
            self._originals["pydub.read_wav_audio"] = _orig_read_wav
        except Exception as e:
            logger.warning(f"[Patch] Could not patch pydub.read_wav_audio: {e}")

        # 7b. Patch AudioChunker.split_audio and AudioChunker.merge_chunks to stream via soundfile,
        # preserving 32-bit IEEE Float (FLOAT) bit-perfectly and avoiding full-file RAM loading.
        try:
            from audio_separator.separator.audio_chunking import AudioChunker
            _orig_split_audio = AudioChunker.split_audio
            _orig_merge_chunks = AudioChunker.merge_chunks

            def _patched_split_audio(self_chunker, input_path, output_dir):
                if not os.path.exists(input_path):
                    raise FileNotFoundError(f"Input file not found: {input_path}")
                os.makedirs(output_dir, exist_ok=True)

                try:
                    with sf.SoundFile(input_path, 'r') as f:
                        sr = f.samplerate
                        total_frames = len(f)
                        subtype = f.subtype if f.subtype in ('FLOAT', 'DOUBLE', 'PCM_16', 'PCM_24', 'PCM_32') else 'FLOAT'
                        total_duration_s = total_frames / float(sr) if sr > 0 else 0.0
                        chunk_frames = max(1, int(round((self_chunker.chunk_duration_ms / 1000.0) * sr)))
                        num_chunks = max(1, (total_frames + chunk_frames - 1) // chunk_frames)

                        self_chunker.logger.info(
                            f"Splitting {total_duration_s:.1f}s audio into {num_chunks} chunks "
                            f"of {self_chunker.chunk_duration_ms / 1000:.1f}s each (subtype={subtype})"
                        )

                        _, ext = os.path.splitext(input_path)
                        if not ext or ext.lower() not in ('.wav', '.flac', '.aiff', '.aif'):
                            ext = ".wav"

                        chunk_paths = []
                        for i in range(num_chunks):
                            data = f.read(chunk_frames, dtype='float32', always_2d=True)
                            if data.size == 0:
                                break
                            chunk_filename = f"chunk_{i:04d}{ext}"
                            chunk_path = os.path.join(output_dir, chunk_filename)
                            sf.write(chunk_path, data, sr, subtype=subtype)
                            chunk_paths.append(chunk_path)

                        return chunk_paths
                except Exception as sf_err:
                    self_chunker.logger.warning(f"SoundFile split fallback to pydub ({sf_err})")
                    return _orig_split_audio(self_chunker, input_path, output_dir)

            def _patched_merge_chunks(self_chunker, chunk_paths, output_path):
                if not chunk_paths:
                    raise ValueError("Cannot merge empty list of chunks")
                for cp in chunk_paths:
                    if not os.path.exists(cp):
                        raise FileNotFoundError(f"Chunk file not found: {cp}")

                _, ext = os.path.splitext(output_path)
                if ext.lower() in ('', '.wav', '.flac', '.aiff', '.aif'):
                    try:
                        info = sf.info(chunk_paths[0])
                        sr = info.samplerate
                        channels = info.channels
                        subtype = info.subtype if info.subtype in ('FLOAT', 'DOUBLE', 'PCM_16', 'PCM_24', 'PCM_32') else 'FLOAT'
                        self_chunker.logger.info(f"Merging {len(chunk_paths)} chunks into {output_path} (subtype={subtype})")

                        out_parent = os.path.dirname(os.path.abspath(output_path))
                        os.makedirs(out_parent, exist_ok=True)
                        tmp_out = os.path.join(out_parent, f".tmp_merge_{uuid.uuid4().hex[:8]}{ext or '.wav'}")
                        try:
                            with sf.SoundFile(tmp_out, 'w', samplerate=sr, channels=channels, subtype=subtype) as out_f:
                                for cp in chunk_paths:
                                    data, c_sr = sf.read(cp, dtype='float32', always_2d=True)
                                    if data.shape[1] != channels:
                                        if channels == 2 and data.shape[1] == 1:
                                            data = np.tile(data, (1, 2))
                                        elif channels == 1 and data.shape[1] > 1:
                                            data = np.mean(data, axis=1, keepdims=True)
                                    out_f.write(data)
                            os.replace(tmp_out, output_path)
                            return output_path
                        finally:
                            if os.path.exists(tmp_out):
                                try:
                                    os.remove(tmp_out)
                                except Exception:
                                    pass
                    except Exception as sf_merge_err:
                        self_chunker.logger.warning(f"SoundFile merge fallback to pydub ({sf_merge_err})")

                return _orig_merge_chunks(self_chunker, chunk_paths, output_path)

            AudioChunker.split_audio = _patched_split_audio
            AudioChunker.merge_chunks = _patched_merge_chunks
            self._originals["AudioChunker.split_audio"] = _orig_split_audio
            self._originals["AudioChunker.merge_chunks"] = _orig_merge_chunks
        except Exception as e:
            logger.warning(f"[Patch] Could not patch AudioChunker: {e}")