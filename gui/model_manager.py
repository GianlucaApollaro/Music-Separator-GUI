import os
import json
import threading
import logging
from typing import Dict, Optional, List, Callable
from gui.utils import download_file, get_app_data_dir
import wx

logger = logging.getLogger(__name__)

class ModelManager:
    def __init__(self, models_dir: str = None):
        self.models_dir = models_dir or os.path.join(get_app_data_dir(), 'models')
        os.makedirs(self.models_dir, exist_ok=True)

        self.downloadable_models: Dict[str, Dict[str, str]] = {}
        self.downloadable_models_by_file: Dict[str, Dict[str, str]] = {}
        self.downloadable_aliases: Dict[str, Dict[str, str]] = {}
        self._models_dir_files: Optional[set] = None  # cached listing, avoids hundreds of os.path.exists on the UI thread
        
        self.models_dict: Dict[str, List[str]] = {
            "Favorites": [
                "BS-Roformer-SW.ckpt",
                "UVR-MDX-NET-Inst_HQ_5.onnx",
                "mel_band_roformer_kim_ft_unwa.ckpt",
                "model_bs_roformer_ep_317_sdr_12.9755.ckpt"
            ],
            "Becruily & RoFormer Specific (User Req)": [
                "mel_band_roformer_becruily_deux.ckpt",
                "bs_roformer_karaoke_frazer_becruily.ckpt",
                "mel_band_roformer_guitar_becruily.ckpt",
                "mel_band_roformer_karaoke_becruily.ckpt",
                "mel_band_roformer_vocals_becruily.ckpt",
                "mel_band_roformer_instrumental_becruily.ckpt",
                "mel_band_roformer_denoise_debleed_gabox.ckpt",
                "becruily_invert_clean.ckpt",
                "becruily_delimit.ckpt"
            ],
            "De-Reverb / De-Echo": [
                "dereverb_mel_band_roformer_anvuew_sdr_19.1729.ckpt",
                "dereverb_mel_band_roformer_less_aggressive_anvuew_sdr_18.8050.ckpt",
                "dereverb-echo_mel_band_roformer_sdr_13.4843_v2.ckpt"
            ],
            "Voice Gender Split (Male/Female)": [
                "bs_roformer_male_female_by_aufr33_sdr_7.2889.ckpt",
                "model_chorus_bs_roformer_ep_267_sdr_24.1275.ckpt"
            ],
            "Karaoke / Backing Vocals": [
                "mel_band_roformer_karaoke_aufr33_viperx_sdr_10.1956.ckpt",
                "karaoke_bs_roformer_anvuew.ckpt"
            ],
            "Crowd / Applause Extraction": [
                "mel_band_roformer_crowd_aufr33_viperx_sdr_8.7144.ckpt",
                "UVR-MDX-NET_Crowd_HQ_1.onnx"
            ],
            "Drum Separation": [
                "MDX23C-DrumSep-aufr33-jarredou.ckpt",
                "gilliaan_bsroformer_drums_v1.ckpt"
            ],
            "Aspiration / Breath Elements": [
                "aspiration_mel_band_roformer_sdr_18.9845.ckpt"
            ],
            "Denoise": [
                "denoise_mel_band_roformer_aufr33_sdr_27.9959.ckpt"
            ],
            "Demucs v4 (Multi-Stem)": [
                "htdemucs.yaml",
                "htdemucs_ft.yaml",
                "htdemucs_6s.yaml",
                "hdemucs_mmi.yaml"
            ],
            "GaboxR67 Custom Models": [
                "inst_gaboxFlowersV10.ckpt",
                "Inst_Fv8.ckpt",
                "Lead_VocalDereverb.ckpt",
                "last_bs_roformer.ckpt"
            ],
            "Unwa Custom Models (High Quality)": [
                "bs_roformer_leap_voc.ckpt",
                "bs_roformer_leap_inst.ckpt",
                "bs_leap_xe_voc.ckpt",
                "bs_leap_xe_inst.ckpt",
                "bs_large_v2_inst.ckpt",
                "bs_roformer_inst_hyperacev2.ckpt",
                "bs_roformer_voc_hyperacev2.ckpt",
                "BS-Roformer-Resurrection.ckpt",
                "BS-Roformer-Resurrection-Inst.ckpt",
                "big_beta7.ckpt",
                "bs_roformer_revive.ckpt",
                "bs_roformer_revive2.ckpt",
                "bs_roformer_revive3e.ckpt",
                "melband_roformer_instvoc_duality_v1.ckpt",
                "melband_roformer_instvox_duality_v2.ckpt",
                "bs_roformer_fno.ckpt",
                "kimmel_unwa_ft.ckpt",
                "kimmel_unwa_ft2.ckpt",
                "kimmel_unwa_ft2_bleedless.ckpt",
                "kimmel_unwa_ft3_prev.ckpt"
            ],
            "Dereverb / Echo Models (by Sucial)": [
                "dereverb-echo_mel_band_roformer_sdr_10.0169.ckpt",
                "dereverb_echo_mbr_v2_sdr_dry_13.4843.ckpt",
            ],
            "Multi-Stem Models": [
                "bs_roformer_multistem.safetensors",
                "mvsep_mega_model_bs_roformer_53_stems_v1.ckpt",
                "bs_logic_6stem.ckpt",
                "scnet_xl_jazz_4stem_jorisvaneyghen.ckpt",
                "model_scnet_ep_36_sdr_10.0891.ckpt",
                "model_scnet_masked_ep_111_sdr_9.8286.ckpt"
            ],
            "Wind, Brass & Woodwind Models": [
                "bs_mega_53stem_wind_mvsep.ckpt",
                "bs_mega_53stem_brass_mvsep.ckpt",
                "bs_mega_53stem_woodwind_mvsep.ckpt",
                "bs_mega_53stem_saxophone_mvsep.ckpt",
                "bs_mega_53stem_trumpet_mvsep.ckpt",
                "bs_mega_53stem_trombone_mvsep.ckpt",
                "bs_mega_53stem_flute_mvsep.ckpt",
                "bs_mega_53stem_clarinet_mvsep.ckpt",
                "bs_mega_53stem_french-horn_mvsep.ckpt",
                "bs_mega_53stem_oboe_mvsep.ckpt",
                "bs_mega_53stem_bassoon_mvsep.ckpt",
                "bs_mega_53stem_tuba_mvsep.ckpt",
                "bs_mega_53stem_harmonica_mvsep.ckpt",
                "bs_mega_53stem_accordion_mvsep.ckpt"
            ],
            "Specialized Instrument Models": [
                "gilliaan_bowedstrings_bs_v1.ckpt",
                "gilliaan_bsroformer_bowedstrings_v2.ckpt",
                "model_bs_roformer_ep_1_sdr_4.9869_fixed.ckpt",
                "mel_band_roformer_guitar_becruily.ckpt",
                "mbr_lead_rhythm_guitar_listra92.ckpt",
                "bs_mega_53stem_acoustic-guitar_mvsep.ckpt",
                "bs_mega_53stem_electric-guitar_mvsep.ckpt",
                "bs_orch2_xlancer.ckpt",
                "bs_keys_xlancer.ckpt",
                "bs_perc2_xlancer.ckpt",
                "bs_syn2_xlancer.ckpt"
            ],
            "Experimental & Restoration": [
                "gilliaan_melroformer_stereoizer_alpha1.ckpt",
                "gilliaan_bsroformer_deeffect_v1beta.ckpt",
                "bs_speech_alicen.ckpt"
            ],
            "Duet & Vocal Separation": [
                "model_mel_band_roformer_ep_0_sdr_7.9319_fixed.ckpt"
            ],
            "anvuew Custom Models": [
                "bs_roformer_anvuew_sdr_12.45.ckpt",
                "bs_roformer_ft1_anvuew_sdr_12.55.ckpt",
                "bs_roformer_mag_anvuew.ckpt",
                "dereverb_bs_roformer_anvuew_sdr_22.5050.ckpt"
            ]
        }

        self._loading = True
        self._ready_event = threading.Event()
        self._observers: List[Callable] = []

        threading.Thread(target=self._sync_models_json, daemon=True).start()

    def add_ready_callback(self, cb: Callable):
        def _safe_call():
            try:
                if wx.GetApp():
                    wx.CallAfter(cb)
                else:
                    cb()
            except Exception:
                try:
                    cb()
                except Exception:
                    pass

        if not self._ready_event.is_set():
            # Wait for ready signal if not set yet
            threading.Thread(target=lambda: (self._ready_event.wait(), _safe_call()), daemon=True).start()
        else:
            _safe_call()
            self._observers.append(cb)

    def _sync_models_json(self):
        json_path = os.path.join(self.models_dir, 'download_checks.json')
        url = "https://raw.githubusercontent.com/TRvlvr/application_data/main/filelists/download_checks.json"
        
        try:
            try:
                download_file(url, json_path, overwrite=True, timeout=(5, 15))
            except Exception as e:
                logger.warning(f"Skipping model list sync: {e}")

            if os.path.exists(json_path):
                self._parse_models_json(json_path)

            # Custom models must be registered even if the catalog is missing or
            # corrupted, otherwise their download URLs are lost entirely.
            try:
                self._inject_custom_models()
            except Exception as e:
                logger.exception(f"Failed to inject custom models: {e}")

            # Add downloaded models to dictionary
            if self.downloadable_models:
                self.models_dict["From download_checks.json"] = list(self.downloadable_models.keys())
        finally:
            # Always signal readiness: without this, a missing catalog leaves every
            # consumer blocked on _ready_event.wait() and the model tree empty.
            self._loading = False
            self._ready_event.set()
            for cb in self._observers:
                try:
                    if wx.GetApp():
                        wx.CallAfter(cb)
                    else:
                        cb()
                except Exception:
                    try:
                        cb()
                    except Exception:
                        pass

    def _parse_models_json(self, json_path: str):
        try:
            with open(json_path, 'r', encoding='utf-8') as f:
                data = json.load(f)
            
            PUBLIC_REPO = "https://github.com/TRvlvr/model_repo/releases/download/all_public_uvr_models"
            VIP_REPO = "https://github.com/Anjok0109/ai_magic/releases/download/v5"
            CONFIG_BASE = "https://raw.githubusercontent.com/TRvlvr/application_data/main/mdx_model_data/mdx_c_configs"

            target_lists = [
                'roformer_download_list', 'mdx23c_download_list', 'mdx23_download_list', 
                'mdx23c_download_vip_list', 'mdx_download_list', 'mdx_download_vip_list', 
                'vr_download_list', 'demucs_download_list', 'other_network_list', 'other_network_list_new'
            ]
            
            for list_name in target_lists:
                if list_name in data:
                    is_vip = "vip" in list_name.lower()
                    repo_prefix = VIP_REPO if is_vip else PUBLIC_REPO
                    
                    for name, file_info in data[list_name].items():
                        normalized_info = {}
                        if isinstance(file_info, str):
                            normalized_info[file_info] = f"{repo_prefix}/{file_info}"
                        elif isinstance(file_info, dict):
                            for fname, val in file_info.items():
                                if not isinstance(val, str):
                                    # Valore non-stringa (es. ID numerico): costruisci solo l'URL del modello
                                    normalized_info[fname] = f"{repo_prefix}/{fname}"
                                elif val.startswith("http"):
                                    normalized_info[fname] = val
                                else:
                                    normalized_info[fname] = f"{repo_prefix}/{fname}"
                                    if '.' in val:
                                        normalized_info[val] = f"{CONFIG_BASE}/{val}"
                        
                        if normalized_info:
                            self.downloadable_models[name] = normalized_info
                            for fname in normalized_info.keys():
                                if any(fname.endswith(ext) for ext in ['.ckpt', '.onnx', '.th', '.pth']):
                                    self.downloadable_models_by_file[fname] = normalized_info
        except Exception as e:
            logger.exception(f"Error parsing model catalog: {e}")

    def _inject_custom_models(self):
        becruily_deux_info = {
            "mel_band_roformer_becruily_deux.ckpt": "https://huggingface.co/becruily/mel-band-roformer-deux/resolve/main/becruily_deux.ckpt",
            "config_deux_becruily.yaml": "https://huggingface.co/becruily/mel-band-roformer-deux/resolve/main/config_deux_becruily.yaml"
        }
        self.downloadable_models["Roformer Model: MelBand Roformer Deux | (by becruily)"] = becruily_deux_info
        self.downloadable_models_by_file["mel_band_roformer_becruily_deux.ckpt"] = becruily_deux_info

        becruily_kara_info = {
            "mel_band_roformer_karaoke_becruily.ckpt": "https://huggingface.co/becruily/mel-band-roformer-karaoke/resolve/main/mel_band_roformer_karaoke_becruily.ckpt",
            "config_mel_band_roformer_karaoke_becruily.yaml": "https://huggingface.co/becruily/mel-band-roformer-karaoke/resolve/main/config_karaoke_becruily.yaml"
        }
        self.downloadable_models_by_file["mel_band_roformer_karaoke_becruily.ckpt"] = becruily_kara_info

        becruily_guitar_info = {
            "mel_band_roformer_guitar_becruily.ckpt": "https://huggingface.co/becruily/mel-band-roformer-guitar/resolve/main/becruily_guitar.ckpt",
            "mel_band_roformer_guitar_becruily.yaml": "https://huggingface.co/becruily/mel-band-roformer-guitar/resolve/main/config_guitar_becruily.yaml"
        }
        self.downloadable_models_by_file["mel_band_roformer_guitar_becruily.ckpt"] = becruily_guitar_info

        frazer_kara_info = {
            "bs_roformer_karaoke_frazer_becruily.ckpt": "https://huggingface.co/becruily/bs-roformer-karaoke/resolve/main/bs_roformer_karaoke_frazer_becruily.ckpt",
            "bs_roformer_karaoke_frazer_becruily.yaml": "https://huggingface.co/becruily/bs-roformer-karaoke/resolve/main/config_karaoke_frazer_becruily.yaml"
        }
        self.downloadable_models_by_file["bs_roformer_karaoke_frazer_becruily.ckpt"] = frazer_kara_info

        crowd_info = {
            "mel_band_roformer_crowd_aufr33_viperx_sdr_8.7144.ckpt": "https://github.com/ZFTurbo/Music-Source-Separation-Training/releases/download/v.1.0.4/mel_band_roformer_crowd_aufr33_viperx_sdr_8.7144.ckpt",
            "mel_band_roformer_crowd_aufr33_viperx_sdr_8.7144_config.yaml": "https://github.com/ZFTurbo/Music-Source-Separation-Training/releases/download/v.1.0.4/model_mel_band_roformer_crowd.yaml"
        }
        self.downloadable_models_by_file["mel_band_roformer_crowd_aufr33_viperx_sdr_8.7144.ckpt"] = crowd_info

        drumsep_info = {
            "MDX23C-DrumSep-aufr33-jarredou.ckpt": "https://huggingface.co/Politrees/UVR_resources/resolve/main/models/MDX23C/MDX23C-DrumSep-aufr33-jarredou.ckpt",
            "config_drumsep_mdx23c.yaml": "https://huggingface.co/Politrees/UVR_resources/resolve/main/models/MDX23C/config_drumsep_mdx23c.yaml"
        }
        self.downloadable_models_by_file["MDX23C-DrumSep-aufr33-jarredou.ckpt"] = drumsep_info

        gabox_v10_info = {
            "inst_gaboxFlowersV10.ckpt": "https://huggingface.co/GaboxR67/MelBandRoformers/resolve/main/melbandroformers/instrumental/inst_gaboxFlowersV10.ckpt",
            "inst_gaboxFlowersV10.yaml": "https://huggingface.co/GaboxR67/MelBandRoformers/resolve/main/melbandroformers/instrumental/v10.yaml"
        }
        self.downloadable_models["Roformer Model: Gabox Instrumental V10"] = gabox_v10_info
        self.downloadable_models_by_file["inst_gaboxFlowersV10.ckpt"] = gabox_v10_info

        gabox_fv8_info = {
            "Inst_Fv8.ckpt": "https://huggingface.co/GaboxR67/MelBandRoformers/resolve/main/melbandroformers/experimental/Inst_Fv8.ckpt",
            "Inst_Fv8.yaml": "https://huggingface.co/GaboxR67/MelBandRoformers/resolve/main/melbandroformers/instrumental/v10.yaml"
        }
        self.downloadable_models["Roformer Model: Gabox Experimental Inst_Fv8"] = gabox_fv8_info
        self.downloadable_models_by_file["Inst_Fv8.ckpt"] = gabox_fv8_info

        gabox_dereverb_info = {
            "Lead_VocalDereverb.ckpt": "https://huggingface.co/GaboxR67/MelBandRoformers/resolve/main/melbandroformers/experimental/Lead_VocalDereverb.ckpt",
            "Lead_VocalDereverb.yaml": "https://huggingface.co/GaboxR67/MelBandRoformers/resolve/main/melbandroformers/instrumental/v10.yaml"
        }
        self.downloadable_models["Roformer Model: Lead Vocal Dereverb | (by GaboxR67)"] = gabox_dereverb_info
        self.downloadable_models_by_file["Lead_VocalDereverb.ckpt"] = gabox_dereverb_info

        gabox_last_bs_info = {
            "last_bs_roformer.ckpt": "https://huggingface.co/GaboxR67/MelBandRoformers/resolve/main/bsroformers/last_bs_roformer.ckpt",
            "last_bs_roformer.yaml": "https://huggingface.co/GaboxR67/MelBandRoformers/resolve/main/bsroformers/karaoke_bs_roformer.yaml"
        }
        self.downloadable_models["Roformer Model: Last BS Roformer | (by GaboxR67)"] = gabox_last_bs_info
        self.downloadable_models_by_file["last_bs_roformer.ckpt"] = gabox_last_bs_info

        # pcunwa models
        unwa_large_inst_info = {
            "bs_large_v2_inst.ckpt": "https://huggingface.co/pcunwa/BS-Roformer-Large-Inst/resolve/main/bs_large_v2_inst.ckpt",
            "bs_large_v2_inst.yaml": "https://huggingface.co/pcunwa/BS-Roformer-Large-Inst/resolve/main/config.yaml"
        }
        self.downloadable_models_by_file["bs_large_v2_inst.ckpt"] = unwa_large_inst_info

        unwa_hyperace_inst_info = {
            "bs_roformer_inst_hyperacev2.ckpt": "https://huggingface.co/pcunwa/BS-Roformer-HyperACE/resolve/main/v2_inst/bs_roformer_inst_hyperacev2.ckpt",
            "bs_roformer_inst_hyperacev2.yaml": "https://huggingface.co/pcunwa/BS-Roformer-HyperACE/resolve/main/v2_inst/config.yaml"
        }
        self.downloadable_models_by_file["bs_roformer_inst_hyperacev2.ckpt"] = unwa_hyperace_inst_info

        unwa_hyperace_voc_info = {
            "bs_roformer_voc_hyperacev2.ckpt": "https://huggingface.co/pcunwa/BS-Roformer-HyperACE/resolve/main/v2_voc/bs_roformer_voc_hyperacev2.ckpt",
            "bs_roformer_voc_hyperacev2.yaml": "https://huggingface.co/pcunwa/BS-Roformer-HyperACE/resolve/main/v2_voc/config.yaml"
        }
        self.downloadable_models_by_file["bs_roformer_voc_hyperacev2.ckpt"] = unwa_hyperace_voc_info

        unwa_resurrection_info = {
            "BS-Roformer-Resurrection.ckpt": "https://huggingface.co/pcunwa/BS-Roformer-Resurrection/resolve/main/BS-Roformer-Resurrection.ckpt",
            "BS-Roformer-Resurrection.yaml": "https://huggingface.co/pcunwa/BS-Roformer-Resurrection/resolve/main/BS-Roformer-Resurrection-Config.yaml"
        }
        self.downloadable_models_by_file["BS-Roformer-Resurrection.ckpt"] = unwa_resurrection_info

        unwa_resurrection_inst_info = {
            "BS-Roformer-Resurrection-Inst.ckpt": "https://huggingface.co/pcunwa/BS-Roformer-Resurrection/resolve/main/BS-Roformer-Resurrection-Inst.ckpt",
            "BS-Roformer-Resurrection-Inst.yaml": "https://huggingface.co/pcunwa/BS-Roformer-Resurrection/resolve/main/BS-Roformer-Resurrection-Inst-Config.yaml"
        }
        self.downloadable_models_by_file["BS-Roformer-Resurrection-Inst.ckpt"] = unwa_resurrection_inst_info

        unwa_big_beta7_info = {
            "big_beta7.ckpt": "https://huggingface.co/pcunwa/Mel-Band-Roformer-big/resolve/main/big_beta7.ckpt",
            "big_beta7.yaml": "https://huggingface.co/pcunwa/Mel-Band-Roformer-big/resolve/main/big_beta7.yaml"
        }
        self.downloadable_models_by_file["big_beta7.ckpt"] = unwa_big_beta7_info

        unwa_revive_info = {
            "bs_roformer_revive.ckpt": "https://huggingface.co/pcunwa/BS-Roformer-Revive/resolve/main/bs_roformer_revive.ckpt",
            "bs_roformer_revive2.ckpt": "https://huggingface.co/pcunwa/BS-Roformer-Revive/resolve/main/bs_roformer_revive2.ckpt",
            "bs_roformer_revive3e.ckpt": "https://huggingface.co/pcunwa/BS-Roformer-Revive/resolve/main/bs_roformer_revive3e.ckpt",
            "bs_roformer_revive.yaml": "https://huggingface.co/pcunwa/BS-Roformer-Revive/resolve/main/config.yaml"
        }
        self.downloadable_models_by_file["bs_roformer_revive.ckpt"] = unwa_revive_info
        self.downloadable_models_by_file["bs_roformer_revive2.ckpt"] = unwa_revive_info
        self.downloadable_models_by_file["bs_roformer_revive3e.ckpt"] = unwa_revive_info

        unwa_duality_info = {
            "melband_roformer_instvoc_duality_v1.ckpt": "https://huggingface.co/pcunwa/Mel-Band-Roformer-InstVoc-Duality/resolve/main/melband_roformer_instvoc_duality_v1.ckpt",
            "melband_roformer_instvox_duality_v2.ckpt": "https://huggingface.co/pcunwa/Mel-Band-Roformer-InstVoc-Duality/resolve/main/melband_roformer_instvox_duality_v2.ckpt",
            "melband_roformer_instvoc_duality.yaml": "https://huggingface.co/pcunwa/Mel-Band-Roformer-InstVoc-Duality/resolve/main/config_melbandroformer_instvoc_duality.yaml"
        }
        self.downloadable_models_by_file["melband_roformer_instvoc_duality_v1.ckpt"] = unwa_duality_info
        self.downloadable_models_by_file["melband_roformer_instvox_duality_v2.ckpt"] = unwa_duality_info

        unwa_fno_info = {
            "bs_roformer_fno.ckpt": "https://huggingface.co/pcunwa/BS-Roformer-Inst-FNO/resolve/main/bs_roformer_fno.ckpt",
            "bs_roformer_fno.yaml": "https://huggingface.co/pcunwa/BS-Roformer-Inst-FNO/resolve/main/bsrofo_fno.yaml"
        }
        self.downloadable_models_by_file["bs_roformer_fno.ckpt"] = unwa_fno_info

        # All kimmel variants share the same config YAML (config_kimmel_unwa_ft.yaml)
        _kimmel_yaml = "config_kimmel_unwa_ft.yaml"
        _kimmel_yaml_url = "https://huggingface.co/pcunwa/Kim-Mel-Band-Roformer-FT/resolve/main/config_kimmel_unwa_ft.yaml"
        _kimmel_base = "https://huggingface.co/pcunwa/Kim-Mel-Band-Roformer-FT/resolve/main/"
        
        for _fname in ["kimmel_unwa_ft.ckpt", "kimmel_unwa_ft2.ckpt", "kimmel_unwa_ft2_bleedless.ckpt", "kimmel_unwa_ft3_prev.ckpt"]:
            self.downloadable_models_by_file[_fname] = {
                _fname: _kimmel_base + _fname,
                _kimmel_yaml: _kimmel_yaml_url,
            }

        # Sucial Dereverb/Echo models (MelBandRoformer, standard architecture)
        _sucial_base = "https://huggingface.co/Sucial/Dereverb-Echo_Mel_Band_Roformer/resolve/main/"
        # v1: large model (836 MB), 2 stems (dry + other)
        dereverb_v1_info = {
            "dereverb-echo_mel_band_roformer_sdr_10.0169.ckpt": _sucial_base + "dereverb-echo_mel_band_roformer_sdr_10.0169.ckpt",
            "config_dereverb-echo_mel_band_roformer.yaml": _sucial_base + "config_dereverb-echo_mel_band_roformer.yaml",
        }
        self.downloadable_models_by_file["dereverb-echo_mel_band_roformer_sdr_10.0169.ckpt"] = dereverb_v1_info

        # v2: lighter model (456 MB), 1 stem (dry only, SDR 13.48)
        dereverb_v2_info = {
            "dereverb_echo_mbr_v2_sdr_dry_13.4843.ckpt": _sucial_base + "dereverb_echo_mbr_v2_sdr_dry_13.4843.ckpt",
            "config_dereverb_echo_mbr_v2.yaml": _sucial_base + "config_dereverb_echo_mbr_v2.yaml",
        }
        self.downloadable_models_by_file["dereverb_echo_mbr_v2_sdr_dry_13.4843.ckpt"] = dereverb_v2_info

        # AEmotionStudio BS-Roformer Multistem (4 stems: drums, bass, other, vocals)
        # Uses .safetensors format — handled by the patched loader in worker.py
        _aemotion_base = "https://huggingface.co/AEmotionStudio/roformer-models/resolve/main/bs_roformer/multistem/"
        multistem_info = {
            "bs_roformer_multistem.safetensors": _aemotion_base + "model.safetensors",
            "bs_roformer_multistem_config.yaml": _aemotion_base + "config.yaml",
        }
        self.downloadable_models_by_file["bs_roformer_multistem.safetensors"] = multistem_info

        # -----------------------------------------------------------------------
        # anvuew Custom Models
        # All are BS-Roformer architecture. Their official YAML configs already
        # include 'model_type: bs_roformer', so no structural patching is needed.
        # We only add 'is_roformer: true' if missing (safe, non-destructive).
        # Each model uses a unique YAML filename to avoid collisions in models_dir.
        # -----------------------------------------------------------------------
        _anvuew_karaoke_base = "https://huggingface.co/anvuew/karaoke_bs_roformer/resolve/main/"
        anvuew_karaoke_info = {
            # In the repo the files are already named with _anvuew suffix
            "karaoke_bs_roformer_anvuew.ckpt": _anvuew_karaoke_base + "karaoke_bs_roformer_anvuew.ckpt",
            "karaoke_bs_roformer_anvuew.yaml": _anvuew_karaoke_base + "karaoke_bs_roformer_anvuew.yaml",
        }
        self.downloadable_models["Roformer Model: Karaoke BS-Roformer | (by anvuew)"] = anvuew_karaoke_info
        self.downloadable_models_by_file["karaoke_bs_roformer_anvuew.ckpt"] = anvuew_karaoke_info

        _anvuew_bs_base = "https://huggingface.co/anvuew/BS-RoFormer/resolve/main/"
        # Both bs and ft1 share the same config.yaml; we save it locally as bs_roformer_anvuew.yaml
        anvuew_bs_info = {
            "bs_roformer_anvuew_sdr_12.45.ckpt": _anvuew_bs_base + "bs_roformer_anvuew_sdr_12.45.ckpt",
            "bs_roformer_anvuew.yaml": _anvuew_bs_base + "config.yaml",
        }
        self.downloadable_models["Roformer Model: BS-Roformer | (by anvuew)"] = anvuew_bs_info
        self.downloadable_models_by_file["bs_roformer_anvuew_sdr_12.45.ckpt"] = anvuew_bs_info

        anvuew_bs_ft1_info = {
            "bs_roformer_ft1_anvuew_sdr_12.55.ckpt": _anvuew_bs_base + "bs_roformer_ft1_anvuew_sdr_12.55.ckpt",
            "bs_roformer_anvuew.yaml": _anvuew_bs_base + "config.yaml",
        }
        self.downloadable_models["Roformer Model: BS-Roformer FT1 | (by anvuew)"] = anvuew_bs_ft1_info
        self.downloadable_models_by_file["bs_roformer_ft1_anvuew_sdr_12.55.ckpt"] = anvuew_bs_ft1_info

        _anvuew_mag_base = "https://huggingface.co/anvuew/BS_RoFormer_mag/resolve/main/"
        # YAML in repo is config.yaml; saved locally as bs_roformer_mag_anvuew.yaml
        anvuew_mag_info = {
            "bs_roformer_mag_anvuew.ckpt": _anvuew_mag_base + "bs_roformer_mag_anvuew.ckpt",
            "bs_roformer_mag_anvuew.yaml": _anvuew_mag_base + "config.yaml",
        }
        self.downloadable_models["Roformer Model: BS-Roformer Magnitude | (by anvuew)"] = anvuew_mag_info
        self.downloadable_models_by_file["bs_roformer_mag_anvuew.ckpt"] = anvuew_mag_info

        _anvuew_dereverb_base = "https://huggingface.co/anvuew/dereverb_bs_roformer/resolve/main/"
        # YAML in repo is config.yaml; saved locally as dereverb_bs_roformer_anvuew.yaml
        anvuew_dereverb_info = {
            "dereverb_bs_roformer_anvuew_sdr_22.5050.ckpt": _anvuew_dereverb_base + "dereverb_bs_roformer_anvuew_sdr_22.5050.ckpt",
            "dereverb_bs_roformer_anvuew.yaml": _anvuew_dereverb_base + "config.yaml",
        }
        self.downloadable_models["Roformer Model: Dereverb BS-Roformer | (by anvuew)"] = anvuew_dereverb_info
        self.downloadable_models_by_file["dereverb_bs_roformer_anvuew_sdr_22.5050.ckpt"] = anvuew_dereverb_info

        # -----------------------------------------------------------------------
        # MVSep Mega 53 Stems Model (ZFTurbo v1.0.21)
        # BS-Roformer architecture separating 53 distinct musical stems.
        # -----------------------------------------------------------------------
        _mvsep_53_base = "https://github.com/ZFTurbo/Music-Source-Separation-Training/releases/download/v1.0.21/"
        mvsep_53_info = {
            "mvsep_mega_model_bs_roformer_53_stems_v1.ckpt": _mvsep_53_base + "mvsep_mega_model_bs_roformer_53_stems_v1.ckpt",
            "mvsep_mega_model_bs_roformer_53_stems.yaml": _mvsep_53_base + "mvsep_mega_model_bs_roformer_53_stems.yaml",
        }
        self.downloadable_models["Roformer Model: MVSep Mega 53 Stems | (by ZFTurbo)"] = mvsep_53_info
        self.downloadable_models_by_file["mvsep_mega_model_bs_roformer_53_stems_v1.ckpt"] = mvsep_53_info
        self.downloadable_aliases["53_stems"] = mvsep_53_info
        self.downloadable_aliases["53stems"] = mvsep_53_info
        self.downloadable_aliases["mvsep_mega"] = mvsep_53_info

        # -----------------------------------------------------------------------
        # BS-Roformer BowedStrings Duality (gilliaan)
        # -----------------------------------------------------------------------
        _bowed_strings_base = "https://huggingface.co/oulianov/BS-Roformer-BowedStrings-Duality/resolve/main/"
        bowed_strings_info = {
            "gilliaan_bowedstrings_bs_v1.ckpt": _bowed_strings_base + "gilliaan_bowedstrings_bs_v1.ckpt",
            "gilliaan_bsroformer_bowedstrings_v1.yaml": _bowed_strings_base + "gilliaan_bsroformer_bowedstrings_v1.yaml",
        }
        self.downloadable_models["Roformer Model: BS-Roformer BowedStrings Duality | (by gilliaan)"] = bowed_strings_info
        self.downloadable_models_by_file["gilliaan_bowedstrings_bs_v1.ckpt"] = bowed_strings_info
        self.downloadable_aliases["bowed_strings"] = bowed_strings_info
        self.downloadable_aliases["bowedstrings"] = bowed_strings_info
        self.downloadable_aliases["strings_duality"] = bowed_strings_info
        self.downloadable_aliases["archi"] = bowed_strings_info

        # -----------------------------------------------------------------------
        # MelBand-Roformer Duet (DryPaintMan)
        # -----------------------------------------------------------------------
        _duet_base = "https://huggingface.co/DryPaintMan/MelBandRoformer-Duet/resolve/main/"
        duet_info = {
            "model_mel_band_roformer_ep_0_sdr_7.9319_fixed.ckpt": _duet_base + "model_mel_band_roformer_ep_0_sdr_7.9319_fixed.ckpt",
            "config_mel_band_roformer_duet_dual-mlp2.yaml": _duet_base + "config_mel_band_roformer_duet_dual-mlp2.yaml",
        }
        self.downloadable_models["Roformer Model: MelBand-Roformer Duet | (by DryPaintMan)"] = duet_info
        self.downloadable_models_by_file["model_mel_band_roformer_ep_0_sdr_7.9319_fixed.ckpt"] = duet_info
        self.downloadable_aliases["duet"] = duet_info
        self.downloadable_aliases["duetto"] = duet_info
        self.downloadable_aliases["melband_duet"] = duet_info

        # -----------------------------------------------------------------------
        # BS-Roformer Lead Synth (oulianov)
        # -----------------------------------------------------------------------
        _synth_base = "https://huggingface.co/oulianov/bsroformer-lead-synth/resolve/main/"
        synth_info = {
            "model_bs_roformer_ep_1_sdr_4.9869_fixed.ckpt": _synth_base + "model_bs_roformer_ep_1_sdr_4.9869_fixed.ckpt",
            "config_bs_roformer_synth_lead.yaml": _synth_base + "config_bs_roformer_synth_lead.yaml",
        }
        self.downloadable_models["Roformer Model: BS-Roformer Lead Synth | (by oulianov)"] = synth_info
        self.downloadable_models_by_file["model_bs_roformer_ep_1_sdr_4.9869_fixed.ckpt"] = synth_info
        self.downloadable_aliases["lead_synth"] = synth_info
        self.downloadable_aliases["synth"] = synth_info
        self.downloadable_aliases["synth_lead"] = synth_info

        # -----------------------------------------------------------------------
        # Gilliaan BowedStrings v2 & Drums v1 (gilliaan/Stem-Separation-Models)
        # -----------------------------------------------------------------------
        _gilliaan_base = "https://huggingface.co/gilliaan/Stem-Separation-Models/resolve/main/"
        bowed_strings_v2_info = {
            "gilliaan_bsroformer_bowedstrings_v2.ckpt": _gilliaan_base + "BowedStrings/BandSplitRoformer/gilliaan_bsroformer_bowedstrings_v2.ckpt",
            "gilliaan_bsroformer_bowedstrings_v2.yaml": _gilliaan_base + "BowedStrings/BandSplitRoformer/gilliaan_bsroformer_bowedstrings_v2.yaml",
        }
        self.downloadable_models["Roformer Model: BS-Roformer BowedStrings v2 | (by gilliaan)"] = bowed_strings_v2_info
        self.downloadable_models_by_file["gilliaan_bsroformer_bowedstrings_v2.ckpt"] = bowed_strings_v2_info
        self.downloadable_aliases["bowed_strings_v2"] = bowed_strings_v2_info
        self.downloadable_aliases["bowedstrings_v2"] = bowed_strings_v2_info
        self.downloadable_aliases["archi_v2"] = bowed_strings_v2_info

        gilliaan_drums_v1_info = {
            "gilliaan_bsroformer_drums_v1.ckpt": _gilliaan_base + "Drums/BandSplitRoformer/gilliaan_bsroformer_drums_v1.ckpt",
            "gilliaan_bsroformer_drums_v1.yaml": _gilliaan_base + "Drums/BandSplitRoformer/gilliaan_bsroformer_drums_v1.yaml",
        }
        self.downloadable_models["Roformer Model: BS-Roformer Drums v1 | (by gilliaan)"] = gilliaan_drums_v1_info
        self.downloadable_models_by_file["gilliaan_bsroformer_drums_v1.ckpt"] = gilliaan_drums_v1_info

        # -----------------------------------------------------------------------
        # Unwa BS-Roformer Leap & Leap Xe (pcunwa/BS-Roformer-Leap)
        # -----------------------------------------------------------------------
        _unwa_leap_base = "https://huggingface.co/pcunwa/BS-Roformer-Leap/resolve/main/"
        leap_voc_info = {
            "bs_roformer_leap_voc.ckpt": _unwa_leap_base + "bs_roformer_leap_voc.ckpt",
            "bs_leap_voc_conf.yaml": _unwa_leap_base + "bs_leap_voc_conf.yaml",
        }
        self.downloadable_models["Roformer Model: BS-Roformer Leap Vocals | (by unwa)"] = leap_voc_info
        self.downloadable_models_by_file["bs_roformer_leap_voc.ckpt"] = leap_voc_info

        leap_inst_info = {
            "bs_roformer_leap_inst.ckpt": _unwa_leap_base + "bs_roformer_leap_inst.ckpt",
            "bs_leap_inst_conf.yaml": _unwa_leap_base + "bs_leap_inst_conf.yaml",
        }
        self.downloadable_models["Roformer Model: BS-Roformer Leap Instrumental | (by unwa)"] = leap_inst_info
        self.downloadable_models_by_file["bs_roformer_leap_inst.ckpt"] = leap_inst_info

        leap_xe_voc_info = {
            "bs_leap_xe_voc.ckpt": _unwa_leap_base + "Xe/bs_leap_xe_voc.ckpt",
            "leap_xe_config_voc.yaml": _unwa_leap_base + "Xe/leap_xe_config_voc.yaml",
        }
        self.downloadable_models["Roformer Model: BS-Roformer Leap Xe Vocals | (by unwa)"] = leap_xe_voc_info
        self.downloadable_models_by_file["bs_leap_xe_voc.ckpt"] = leap_xe_voc_info

        leap_xe_inst_info = {
            "bs_leap_xe_inst.ckpt": _unwa_leap_base + "Xe/bs_leap_xe_inst.ckpt",
            "leap_xe_config_inst.yaml": _unwa_leap_base + "Xe/leap_xe_config_inst.yaml",
        }
        self.downloadable_models["Roformer Model: BS-Roformer Leap Xe Instrumental | (by unwa)"] = leap_xe_inst_info
        self.downloadable_models_by_file["bs_leap_xe_inst.ckpt"] = leap_xe_inst_info

        # -----------------------------------------------------------------------
        # Becruily Invert Clean & Delimit
        # -----------------------------------------------------------------------
        becruily_invert_clean_info = {
            "becruily_invert_clean.ckpt": "https://huggingface.co/becruily/mel-band-roformer-invert-clean/resolve/main/becruily_invert_clean.ckpt",
            "config_becruily_invert_clean.yaml": "https://huggingface.co/becruily/mel-band-roformer-invert-clean/resolve/main/config_becruily_invert_clean.yaml",
        }
        self.downloadable_models["Roformer Model: MelBand Roformer Invert Clean | (by becruily)"] = becruily_invert_clean_info
        self.downloadable_models_by_file["becruily_invert_clean.ckpt"] = becruily_invert_clean_info

        becruily_delimit_info = {
            "becruily_delimit.ckpt": "https://huggingface.co/becruily/bs-roformer-delimit/resolve/main/becruily_delimit.ckpt",
            "config_becruily_delimit.yaml": "https://huggingface.co/becruily/bs-roformer-delimit/resolve/main/config_becruily_delimit.yaml",
        }
        self.downloadable_models["Roformer Model: BS-Roformer Delimit | (by becruily)"] = becruily_delimit_info
        self.downloadable_models_by_file["becruily_delimit.ckpt"] = becruily_delimit_info

        # -----------------------------------------------------------------------
        # ZFTurbo SCNet XL IHF & SCNet Masked XL IHF (4 stems: drums, bass, other, vocals)
        # -----------------------------------------------------------------------
        scnet_xl_ihf_info = {
            "model_scnet_ep_36_sdr_10.0891.ckpt": "https://github.com/ZFTurbo/Music-Source-Separation-Training/releases/download/v1.0.15/model_scnet_ep_36_sdr_10.0891.ckpt",
            "config_musdb18_scnet_xl_more_wide_v5.yaml": "https://github.com/ZFTurbo/Music-Source-Separation-Training/releases/download/v1.0.15/config_musdb18_scnet_xl_more_wide_v5.yaml",
        }
        self.downloadable_models["SCNet Model: SCNet XL IHF | (by ZFTurbo)"] = scnet_xl_ihf_info
        self.downloadable_models_by_file["model_scnet_ep_36_sdr_10.0891.ckpt"] = scnet_xl_ihf_info

        scnet_masked_ihf_info = {
            "model_scnet_masked_ep_111_sdr_9.8286.ckpt": "https://github.com/ZFTurbo/Music-Source-Separation-Training/releases/download/v1.0.17/model_scnet_masked_ep_111_sdr_9.8286.ckpt",
            "config_musdb18_scnet_xl_ihf.yaml": "https://github.com/ZFTurbo/Music-Source-Separation-Training/releases/download/v1.0.17/config_musdb18_scnet_xl_ihf.yaml",
        }
        self.downloadable_models["SCNet Model: SCNet Masked XL IHF | (by ZFTurbo)"] = scnet_masked_ihf_info
        self.downloadable_models_by_file["model_scnet_masked_ep_111_sdr_9.8286.ckpt"] = scnet_masked_ihf_info

        # -----------------------------------------------------------------------
        # Wind, Brass & Woodwind Single-Stem Repacks (MVSep Mega 53-Stem v1)
        # -----------------------------------------------------------------------
        _mega53_v1_base = "https://huggingface.co/noblebarkrr/BS-Roformer-MVSep-Mega-53-stems/resolve/main/v1/"
        _wind_specs = [
            ("wind", "Wind All (Brass + Woodwind)", ["wind", "fiati"]),
            ("brass", "Brass Section (Trumpet/Trombone/Horn/Tuba)", ["brass", "ottoni"]),
            ("woodwind", "Woodwind Section (Flute/Clarinet/Oboe/Sax)", ["woodwind", "legni"]),
            ("saxophone", "Saxophone", ["saxophone", "sax"]),
            ("trumpet", "Trumpet", ["trumpet", "tromba"]),
            ("trombone", "Trombone", ["trombone"]),
            ("flute", "Flute", ["flute", "flauto"]),
            ("clarinet", "Clarinet", ["clarinet", "clarinetto"]),
            ("french-horn", "French Horn", ["french_horn", "french-horn", "corno"]),
            ("oboe", "Oboe", ["oboe"]),
            ("bassoon", "Bassoon", ["bassoon", "fagotto"]),
            ("tuba", "Tuba", ["tuba"]),
            ("harmonica", "Harmonica", ["harmonica", "armonica"]),
            ("accordion", "Accordion", ["accordion", "fisarmonica"]),
            ("acoustic-guitar", "Acoustic Guitar", ["acoustic_guitar", "acoustic-guitar", "chitarra_acustica"]),
            ("electric-guitar", "Electric Guitar", ["electric_guitar", "electric-guitar", "chitarra_elettrica"]),
        ]
        for _stem_id, _label, _aliases in _wind_specs:
            _ckpt = f"bs_mega_53stem_{_stem_id}_mvsep.ckpt"
            _cfg = f"bs_mega_53stem_{_stem_id}_mvsep_config.yaml"
            _info = {
                _ckpt: _mega53_v1_base + _ckpt,
                _cfg: _mega53_v1_base + _cfg,
            }
            self.downloadable_models[f"Roformer Model: BS-Roformer {_label} | (MVSep 53-Stem)"] = _info
            self.downloadable_models_by_file[_ckpt] = _info
            for _al in _aliases:
                self.downloadable_aliases[_al] = _info

        # -----------------------------------------------------------------------
        # Specialized Instrument, Experimental & Multi-Stem v2.0 Models
        # -----------------------------------------------------------------------
        _mvsepless_bs = "https://huggingface.co/noblebarkrr/mvsepless_resources/resolve/main/bs_roformer/"
        _mvsepless_mbr = "https://huggingface.co/noblebarkrr/mvsepless_resources/resolve/main/mel_band_roformer/"
        _mvsepless_scnet = "https://huggingface.co/noblebarkrr/mvsepless_resources/resolve/main/scnet/"

        lead_rhythm_info = {
            "mbr_lead_rhythm_guitar_listra92.ckpt": _mvsepless_mbr + "mbr_lead_rhythm_guitar_listra92.ckpt",
            "mbr_lead_rhythm_guitar_listra92_config.yaml": _mvsepless_mbr + "mbr_lead_rhythm_guitar_listra92_config.yaml",
        }
        self.downloadable_models["Roformer Model: MelBand Roformer Lead/Rhythm Guitar | (by listra92)"] = lead_rhythm_info
        self.downloadable_models_by_file["mbr_lead_rhythm_guitar_listra92.ckpt"] = lead_rhythm_info
        self.downloadable_aliases["lead_rhythm_guitar"] = lead_rhythm_info

        _stereoizer_base = "https://huggingface.co/gilliaan/Stereoize-Models/resolve/main/MelbandRoformer/"
        stereoizer_info = {
            "gilliaan_melroformer_stereoizer_alpha1.ckpt": _stereoizer_base + "gilliaan_melroformer_stereoizer_alpha1.ckpt",
            "gilliaan_melroformer_stereoizer_alpha1.yaml": _stereoizer_base + "gilliaan_melroformer_stereoizer_alpha1.yaml",
        }
        self.downloadable_models["Roformer Model: MelBand Roformer Mono-to-Stereo Alpha 1 | (by gilliaan)"] = stereoizer_info
        self.downloadable_models_by_file["gilliaan_melroformer_stereoizer_alpha1.ckpt"] = stereoizer_info
        self.downloadable_aliases["stereoizer"] = stereoizer_info
        self.downloadable_aliases["mono_to_stereo"] = stereoizer_info

        gilliaan_deeffect_info = {
            "gilliaan_bsroformer_deeffect_v1beta.ckpt": _gilliaan_base + "DeEffect/BandSplitRoformer/gilliaan_bsroformer_deeffect_v1beta.ckpt",
            "gilliaan_bsroformer_deeffect_v1beta.yaml": _gilliaan_base + "DeEffect/BandSplitRoformer/gilliaan_bsroformer_deeffect_v1beta.yaml",
        }
        self.downloadable_models["Roformer Model: BS-Roformer DeEffect v1 Beta | (by gilliaan)"] = gilliaan_deeffect_info
        self.downloadable_models_by_file["gilliaan_bsroformer_deeffect_v1beta.ckpt"] = gilliaan_deeffect_info
        self.downloadable_aliases["deeffect"] = gilliaan_deeffect_info

        _xlancer_specs = [
            ("bs_orch2_xlancer.ckpt", "bs_orch_xlancer_config.yaml", "Roformer Model: BS-Roformer Orchestra v2 | (by xlancer)"),
            ("bs_keys_xlancer.ckpt", "bs_keys_xlancer_config.yaml", "Roformer Model: BS-Roformer Keyboards | (by xlancer)"),
            ("bs_perc2_xlancer.ckpt", "bs_perc2_xlancer_config.yaml", "Roformer Model: BS-Roformer Percussion v2 | (by xlancer)"),
            ("bs_syn2_xlancer.ckpt", "bs_syn2_xlancer_config.yaml", "Roformer Model: BS-Roformer Synth v2 | (by xlancer)"),
            ("bs_logic_6stem.ckpt", "bs_logic_6stem_config.yaml", "Roformer Model: BS-Roformer 6-Stem Logic Style"),
            ("bs_speech_alicen.ckpt", "bs_speech_alicen_config.yaml", "Roformer Model: BS-Roformer Speech Isolation | (by alicen)"),
        ]
        for _ckpt, _cfg, _friendly in _xlancer_specs:
            _info = {
                _ckpt: _mvsepless_bs + _ckpt,
                _cfg: _mvsepless_bs + _cfg,
            }
            self.downloadable_models[_friendly] = _info
            self.downloadable_models_by_file[_ckpt] = _info

        scnet_jazz_info = {
            "scnet_xl_jazz_4stem_jorisvaneyghen.ckpt": _mvsepless_scnet + "scnet_xl_jazz_4stem_jorisvaneyghen.ckpt",
            "scnet_xl_jazz_4stem_jorisvaneyghen_config.yaml": _mvsepless_scnet + "scnet_xl_jazz_4stem_jorisvaneyghen_config.yaml",
        }
        self.downloadable_models["SCNet Model: SCNet XL Jazz 4-Stem | (by jorisvaneyghen)"] = scnet_jazz_info
        self.downloadable_models_by_file["scnet_xl_jazz_4stem_jorisvaneyghen.ckpt"] = scnet_jazz_info
        self.downloadable_aliases["scnet_jazz"] = scnet_jazz_info

        # Demucs aliases to help resolve and download
        self.downloadable_aliases["htdemucs"] = {"htdemucs.yaml": ""}
        self.downloadable_aliases["htdemucs_ft"] = {"htdemucs_ft.yaml": ""}
        self.downloadable_aliases["htdemucs_6s"] = {"htdemucs_6s.yaml": ""}
        self.downloadable_aliases["hdemucs_mmi"] = {"hdemucs_mmi.yaml": ""}

    def get_model_list(self) -> List[str]:
        """Wait up to 5 seconds for the model catalog to be ready."""
        if not self._ready_event.wait(timeout=5.0):
            logger.warning("Model catalog not ready yet, returning partial list.")
            
        model_list = []
        for category, mods in self.models_dict.items():
            for m in mods:
                model_list.append(m)
        return model_list

    def resolve_model_filename(self, name: str) -> str:
        """Convert a display name (e.g. 'Roformer Model: MelBand Roformer Deux | (by becruily)')
        to the actual model filename (e.g. 'mel_band_roformer_becruily_deux.ckpt').
        If the name is already a filename (found in downloadable_models_by_file or ends with
        a known extension), it is returned as-is."""
        known_exts = ('.ckpt', '.onnx', '.th', '.pth', '.yaml', '.safetensors')
        # If it already looks like a filename, return as-is
        if any(name.endswith(ext) for ext in known_exts):
            return name
        # Look up in downloadable_models: {display_name: {filename: url, ...}}
        if name in self.downloadable_models:
            info = self.downloadable_models[name]
            # Return the first key that is a model file (not a yaml config)
            for fname in info.keys():
                if any(fname.endswith(ext) for ext in ('.ckpt', '.onnx', '.th', '.pth', '.safetensors')):
                    return fname
        # Not found — return the original value and let the separator report the error
        return name

    def get_model_categories(self) -> Dict[str, List[str]]:
        """Wait up to 5 seconds for the model catalog to be ready and return
        models grouped by category: {category_name: [filename, ...]}."""
        if not self._ready_event.wait(timeout=5.0):
            logger.warning("Model catalog not ready yet, returning partial categories.")
        return self.models_dict

    def _get_model_files(self) -> set:
        """Cached set of filenames present in models_dir (one listdir instead of
        hundreds of os.path.exists calls). Invalidated when a model is downloaded."""
        if self._models_dir_files is None:
            try:
                self._models_dir_files = set(os.listdir(self.models_dir))
            except OSError:
                self._models_dir_files = set()
        return self._models_dir_files

    def _invalidate_model_files_cache(self):
        self._models_dir_files = None

    def is_model_downloaded(self, model_name: str) -> bool:
        """Check if all required files for a model are present locally."""
        files_to_download = {}
        if model_name in self.downloadable_models:
            files_to_download = self.downloadable_models[model_name]
        elif model_name in self.downloadable_aliases:
            files_to_download = self.downloadable_aliases[model_name]
        elif model_name in self.downloadable_models_by_file:
            files_to_download = self.downloadable_models_by_file[model_name]

        local_files = self._get_model_files()

        if not files_to_download:
            return model_name in local_files

        return all(fname in local_files for fname in files_to_download.keys())

    def resolve_and_download(self, model_name: str, logger_callback: Callable[[str], None], progress_callback: Callable[[float, float], None], stop_event: Optional[threading.Event] = None) -> Optional[str]:
        files_to_download = {}
        target_model_filename = model_name

        if model_name in self.downloadable_models:
            files_to_download = self.downloadable_models[model_name]
            target_model_filename = self._get_target_from_files(model_name, files_to_download)
        elif model_name in self.downloadable_aliases:
            files_to_download = self.downloadable_aliases[model_name]
            target_model_filename = self._get_target_from_files(model_name, files_to_download)
        elif model_name in self.downloadable_models_by_file:
            files_to_download = self.downloadable_models_by_file[model_name]
            target_model_filename = model_name
        
        if not files_to_download:
            # Maybe it's a built-in model that requires no download and we haven't mapped it yet
            return model_name

        downloaded_files = []
        try:
            if stop_event and stop_event.is_set():
                return None

            logger_callback(f"Checking models: {model_name}\n")
            for fname, url in files_to_download.items():
                if stop_event and stop_event.is_set():
                    return None

                dest_path = os.path.join(self.models_dir, fname)
                if not os.path.exists(dest_path):
                    logger_callback(f"Downloading {fname}...\n")
                    if not download_file(url, dest_path, progress_callback, timeout=(15, 60), stop_event=stop_event):
                        if stop_event and stop_event.is_set():
                            return None
                        raise Exception(f"Failed to download {fname}")
                    downloaded_files.append(dest_path)
                    self._invalidate_model_files_cache()
                    logger_callback(f"Downloaded {fname}\n")
                else:
                    logger_callback(f"Found local: {fname}\n")
                
                if dest_path.endswith('.yaml'):
                    self._patch_yaml_config(dest_path)

            return target_model_filename
        except Exception as e:
            # Cleanup partially downloaded files
            for f in downloaded_files:
                try:
                    if os.path.exists(f):
                        os.remove(f)
                except Exception:
                    pass
            logger_callback(f"Download failed: {e}\n")
            return None

    def _patch_yaml_config(self, yaml_path: str):
        """Fixes common compatibility issues in custom YAML configs for python-audio-separator."""
        basename = os.path.basename(yaml_path)
        # Whitelist of models to patch
        unwa_yamls = [
            "bs_large_v2_inst.yaml", "bs_roformer_inst_hyperacev2.yaml", "bs_roformer_voc_hyperacev2.yaml",
            "BS-Roformer-Resurrection.yaml", "BS-Roformer-Resurrection-Inst.yaml", "big_beta7.yaml",
            "bs_roformer_revive.yaml", "melband_roformer_instvoc_duality.yaml", "bs_roformer_fno.yaml",
            "config_kimmel_unwa_ft.yaml",
            "config_dereverb-echo_mel_band_roformer.yaml", "config_dereverb_echo_mbr_v2.yaml",
            "bs_roformer_multistem_config.yaml",
        ]
        # anvuew models: their official YAMLs already have 'model_type: bs_roformer'
        # so only the safe 'is_roformer: true' injection is applied (if missing).
        # No dim/depth or num_subbands patches are applied to these.
        anvuew_yamls = [
            "karaoke_bs_roformer_anvuew.yaml",
            "bs_roformer_anvuew.yaml",
            "bs_roformer_mag_anvuew.yaml",
            "dereverb_bs_roformer_anvuew.yaml",
        ]
        if basename not in (["inst_gaboxFlowersV10.yaml", "Inst_Fv8.yaml", "Lead_VocalDereverb.yaml", "last_bs_roformer.yaml"]
                            + unwa_yamls + anvuew_yamls):
            return

        try:
            with open(yaml_path, 'r', encoding='utf-8') as f:
                content = f.read()
            
            changed = False
            
            # Force audio-separator to recognize this as a Roformer
            if "is_roformer:" not in content:
                content = "is_roformer: true\n" + content
                changed = True

            # Explicitly declare model architecture so roformer_loader doesn't guess
            if "model_type:" not in content:
                # anvuew models already ship with model_type, so this only fires for
                # older/third-party YAMLs that lack it.
                is_bs = any(x in basename for x in [
                    "last_bs_roformer", "bs_large", "hyperace", "Resurrection", "revive", "fno",
                    "bs_roformer_anvuew", "karaoke_bs_roformer_anvuew", "bs_roformer_mag_anvuew",
                    "dereverb_bs_roformer_anvuew"
                ])
                mtype = "bs_roformer" if is_bs else "mel_band_roformer"
                content = f"model_type: {mtype}\n" + content
                changed = True
                
            # Experimental models (Inst_Fv8, Dereverb) use dim: 384 and depth: 6, unlike v10 which uses 256/12
            if basename in ["Inst_Fv8.yaml", "Lead_VocalDereverb.yaml"]:
                if "  dim: 256" in content:
                    content = content.replace("  dim: 256", "  dim: 384")
                    changed = True
                if "  depth: 12" in content:
                    content = content.replace("  depth: 12", "  depth: 6")
                    changed = True
                
            # Revert any broken num_subbands/norm/act replacements from previous faulty runs
            if "  norm: Identity" in content:
                content = content.replace("  norm: Identity\n  act: GELU\n", "")
                changed = True
            if "  num_subbands:" in content:
                content = content.replace("  num_subbands:", "  num_bands:")
                changed = True

            if changed:
                with open(yaml_path, 'w', encoding='utf-8') as f:
                    f.write(content)
                logger.info(f"Patched compatibility issues in {yaml_path}")
        except Exception as e:
            logger.warning(f"Failed to patch YAML {yaml_path}: {e}")

    def _get_target_from_files(self, model_name: str, files_to_download: dict) -> str:
        demucs_names = ["htdemucs", "htdemucs_ft", "htdemucs_6s", "hdemucs_mmi", "mdx", "mdx_extra", "mdx_q", "mdx_extra_q"]
        is_demucs = (model_name in demucs_names or 
                     "htdemucs" in model_name or 
                     "Demucs" in model_name or
                     any('demucs' in f.lower() for f in files_to_download.keys()))
        
        if is_demucs:
            # Search for .th file (model weights)
            for f in files_to_download.keys():
                if f.endswith('.th'):
                    return f
            # Or .yaml if no .th is explicitly in download_files
            for f in files_to_download.keys():
                if f.endswith('.yaml'):
                    return f
        else:
            for f in files_to_download.keys():
                if any(f.endswith(ext) for ext in ['.ckpt', '.onnx', '.pth', '.safetensors']):
                    return f
        return list(files_to_download.keys())[0] if files_to_download else model_name
