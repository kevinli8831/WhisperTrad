# model_manager.py - the one deep seam for the 模型管理 (model manager) feature.
#
# Ownership split: settings owns the config shape/validation and the 已安裝模型
# registry *reads* (``installed_models`` / ``installed_entry`` /
# ``installed_for_source`` / ``is_installed``); model_resolution owns "which
# model runs" (preset/installed id → engine, source, label — the one id
# table); this module owns the registry *mutations* and lifecycle —
# ``adopt_builtins``, ``catalog`` / ``search`` / ``recommend``, ``install``,
# ``uninstall``, ``can_uninstall`` and ``resolve_dir``. Consumers read the
# registry through settings and resolution through model_resolution, and
# drive lifecycle through this seam.
#
# The network + conversion machinery is an injectable hub backend (the
# "acquirer"), the only thing that touches the outside world — tests fake it.
import copy
import os
import re
import shutil

import model_resolution
import paths
import settings as settings_mod

# ---- curated bundled metadata ----

# The 模型目錄 (curated catalog). `convert` marks Whisper-architecture HF
# fine-tunes that need in-app CTranslate2 conversion before they are loadable.
# Engine facts are not stored per row: catalog entries derive their engine
# from model_resolution's one id table.
CATALOG = {
    "sensevoice": {
        "repo": "FunAudioLLM/SenseVoiceSmall",
        "languages": ["zh", "yue", "en", "ja", "ko"],
        "size_bytes": 940_000_000,
        "description": "SenseVoiceSmall: 快 (~5x Whisper small), 官方支援 "
                       "中/粵/英/日/韓, 非自迴歸架構.",
        "convert": False,
    },
    "whisper-tiny": {
        "repo": "Systran/faster-whisper-tiny",
        "languages": ["多語言"],
        "size_bytes": 75_000_000,
        "description": "Whisper tiny: 最細最快, 質素最低, 適合慳資源.",
        "convert": False,
    },
    "whisper-base": {
        "repo": "Systran/faster-whisper-base",
        "languages": ["多語言"],
        "size_bytes": 145_000_000,
        "description": "Whisper base: 細, 中英都仲可以.",
        "convert": False,
    },
    "whisper-small": {
        "repo": "Systran/faster-whisper-small",
        "languages": ["多語言"],
        "size_bytes": 480_000_000,
        "description": "Whisper small: 平衡之選, 多語言通用.",
        "convert": False,
    },
    "whisper-medium": {
        "repo": "Systran/faster-whisper-medium",
        "languages": ["多語言"],
        "size_bytes": 1_500_000_000,
        "description": "Whisper medium: 準過 small, 大過 small.",
        "convert": False,
    },
    "whisper-large-v3": {
        "repo": "Systran/faster-whisper-large-v3",
        "languages": ["多語言"],
        "size_bytes": 2_900_000_000,
        "description": "Whisper large-v3: 最準, 覆蓋 ~99 語言, 最食顯卡.",
        "convert": False,
    },
    "whisper-large-v3-turbo": {
        "repo": "mobiuslabsgmbh/faster-whisper-large-v3-turbo",
        "languages": ["多語言"],
        "size_bytes": 1_620_000_000,
        "description": "Whisper large-v3-turbo: 大型模型質素 + 快, 常用推介.",
        "convert": False,
    },
    "whisper-small-cantonese": {
        "repo": "alvanlii/whisper-small-cantonese",
        "languages": ["yue", "zh", "en"],
        "size_bytes": 480_000_000,
        "description": "Whisper small 廣東話 fine-tune (alvanlii), 轉換後即用.",
        "convert": True,
    },
    "whisper-large-v2-cantonese": {
        "repo": "simonl0909/whisper-large-v2-cantonese",
        "languages": ["yue", "zh", "en"],
        "size_bytes": 1_490_000_000,
        "description": "Whisper large-v2 廣東話 fine-tune (simonl0909), "
                       "轉換後即用.",
        "convert": True,
    },
}

# 語言→模型推介表: language -> ordered catalog ids (by recommendation rank).
LANGUAGE_SHORTLIST = {
    "ja": ["whisper-large-v3-turbo", "sensevoice", "whisper-large-v3"],
    "ko": ["whisper-large-v3", "whisper-large-v3-turbo", "sensevoice"],
    "en": ["whisper-large-v3-turbo", "whisper-large-v3", "sensevoice"],
    "yue": ["whisper-large-v2-cantonese", "sensevoice", "whisper-large-v3"],
    "zh": ["sensevoice", "whisper-large-v3"],
}

# Search aliases -> canonical language key. Ordered: longer terms first so
# "日文" matches before generic terms.
LANGUAGE_ALIASES = [
    ("日文", "ja"), ("日本語", "ja"), ("japanese", "ja"), ("japan", "ja"),
    ("ja", "ja"), ("日語", "ja"), ("日", "ja"),
    ("韓文", "ko"), ("韓語", "ko"), ("한국어", "ko"), ("korean", "ko"),
    ("korea", "ko"), ("ko", "ko"),
    ("英文", "en"), ("english", "en"), ("eng", "en"), ("en", "en"),
    ("英文", "en"), ("英文", "en"),
    ("廣東話", "yue"), ("粵語", "yue"), ("cantonese", "yue"), ("yue", "yue"),
    ("中文", "zh"), ("普通話", "zh"), ("chinese", "zh"), ("zh", "zh"),
    ("mandarin", "zh"), ("國語", "zh"), ("简体", "zh"), ("简体中文", "zh"),
]

# ---- VRAM requirements (GPU 分析) ----

# Peak CUDA VRAM per (catalog id, compute type), measured with
# tools/measure_vram.py on an RTX 3080 10 GB (driver 621.40, ctranslate2 4.8.1,
# 2026-12-28): the highest nvidia-smi memory.used while loading the catalog
# checkpoint and transcribing the 14.4 s bench clip, minus the pre-load
# baseline. 最低 VRAM = the peak; 建議 VRAM = peak + VRAM_HEADROOM_MIB.
# A (model, compute_type) pair with no measurement is 未評估 — never guessed.
# SenseVoice is float16 only: its funasr loader hardcodes dtype="float16".
# Raw run: .scratch/gpu-analysis/vram-measurements.json
VRAM_HEADROOM_MIB = 1024

VRAM_PEAKS_MIB = {
    ("sensevoice", "float16"): 1294,
    ("whisper-tiny", "float16"): 374,
    ("whisper-tiny", "int8_float16"): 296,
    ("whisper-base", "float16"): 451,
    ("whisper-base", "int8_float16"): 372,
    ("whisper-small", "float16"): 961,
    ("whisper-small", "int8_float16"): 612,
    ("whisper-medium", "float16"): 2389,
    ("whisper-medium", "int8_float16"): 1356,
    ("whisper-large-v3", "float16"): 4131,
    ("whisper-large-v3", "int8_float16"): 2450,
    ("whisper-large-v3-turbo", "float16"): 2331,
    ("whisper-large-v3-turbo", "int8_float16"): 1362,
    ("whisper-small-cantonese", "float16"): 894,
    ("whisper-small-cantonese", "int8_float16"): 622,
    ("whisper-large-v2-cantonese", "float16"): 4333,
    ("whisper-large-v2-cantonese", "int8_float16"): 2419,
}


def vram_requirement(model_id, compute_type):
    """{min_mib, rec_mib} for a catalog model at a compute type, or None.

    None means 未評估: no measured peak for this (model, compute_type) pair.
    """
    peak = VRAM_PEAKS_MIB.get((model_id, compute_type))
    if peak is None:
        return None
    return {"min_mib": peak, "rec_mib": peak + VRAM_HEADROOM_MIB}

# Bundled models ship with the app and are adopted into the registry on first
# run; their metadata rows live in CATALOG above, and engine/label/source come
# from model_resolution (one id table for every catalog and preset id).


# ---- registry + adoption ----

def adopt_builtins(cfg):
    """Normalise the 已安裝模型 registry on startup.

    Historically this adopted the bundled models (builtin=True) into the
    registry; the bundle now ships no checkpoints, so those entries are
    phantom rows pointing at a vanished _internal/model dir and are dropped.
    User installs are never clobbered.
    """
    cfg = copy.deepcopy(cfg)
    cfg["model"]["installed"] = [
        e for e in settings_mod.installed_models(cfg) if not e.get("builtin")]
    return cfg


def resolve_dir(entry):
    """The on-disk checkpoint dir for an installed entry."""
    if not isinstance(entry, dict):
        return ""
    return entry.get("source_dir") or ""


# ---- catalog + search + recommendation ----

def catalog():
    """The 模型目錄 as {catalog_id: entry} (entry + curated description)."""
    return {pid: _entry_with_id(pid) for pid in CATALOG}


def _entry_with_id(pid):
    entry = copy.deepcopy(CATALOG[pid])
    entry["id"] = pid
    entry["engine"] = model_resolution.engine_of(pid)
    return entry


def search(query):
    """Filter the catalog by a free-text query.

    Matches the curated 語言→模型推介表 aliases (日文/日本語/japanese/ja ...)
    and any substring of a model's id, repo, languages, or description.
    """
    q = (query or "").strip().lower()
    if not q:
        return [_entry_with_id(pid) for pid in CATALOG]
    lang = _alias_language(q)
    if lang is not None:
        return _recommended_entries(lang)
    matched = []
    for pid, entry in CATALOG.items():
        haystack = " ".join([pid, entry["repo"],
                             (entry.get("description") or ""),
                             " ".join(entry["languages"])]).lower()
        if q in haystack:
            matched.append(_entry_with_id(pid))
    return matched


def recommend(language):
    """The curated 語言→模型推介 shortlist for a language key."""
    return _recommended_entries(language)


def _alias_language(q):
    for term, lang in LANGUAGE_ALIASES:
        if term in q:
            return lang
    return None


def _recommended_entries(lang):
    if lang in LANGUAGE_SHORTLIST:
        ids = LANGUAGE_SHORTLIST[lang]
        return [_entry_with_id(i) for i in ids if i in CATALOG]
    return []


def language_label(lang):
    """Display label for a canonical language key (ja -> 日文)."""
    return {
        "ja": "日文", "ko": "韓文", "en": "英文",
        "yue": "廣東話", "zh": "中文",
    }.get(lang, lang)


# ---- install ----

def install(cfg, spec, backend, progress=None, cancel=None, base_dir=None):
    """Install a model through a hub backend and register it.

    ``spec`` carries id/engine/repo/convert/languages/size_bytes/label. The
    backend is injected (the only network-touching piece); tests fake it with
    local fixture copies. Returns an updated config with the model registered.
    Raises ``RuntimeError`` on a blocked install or backend failure.
    """
    entry_id = spec["id"]
    existing = settings_mod.installed_entry(cfg, entry_id)
    if existing is not None and os.path.isdir(existing.get("source_dir") or ""):
        raise RuntimeError("模型已經安裝: " + entry_id)
    dest = os.path.join(base_dir or paths.user_models_dir(), entry_id)
    _check_disk(dest, spec, backend)
    _clean_dest(dest)
    os.makedirs(dest)
    try:
        backend.install(spec, dest, progress or _noop, cancel)
    except Exception:
        shutil.rmtree(dest, ignore_errors=True)
        raise
    new_entry = {
        "id": entry_id,
        "engine": spec["engine"],
        "repo": spec["repo"],
        "source_dir": dest,
        "languages": spec.get("languages") or [],
        "size_bytes": spec.get("size_bytes"),
        "builtin": False,
        "label": spec.get("label") or _clean_label(spec["repo"]),
    }
    cfg = copy.deepcopy(cfg)
    cfg["model"]["installed"] = [
        e for e in settings_mod.installed_models(cfg) if e["id"] != entry_id
    ] + [new_entry]
    return cfg


def spec_from_repo(repo_id):
    """Build an install spec for a custom Hugging Face repo id (自訂 repo 安裝).

    Format (CT2 vs openai-whisper) is detected at install time, so
    ``convert`` is left None here.
    """
    repo_id = (repo_id or "").strip()
    if "/" not in repo_id:
        raise RuntimeError("Hugging Face repo 格式要係 owner/name")
    name = repo_id.split("/")[-1]
    slug = re.sub(r"[^A-Za-z0-9._-]+", "-", name)
    return {
        "id": slug,
        "engine": "whisper",
        "repo": repo_id,
        "convert": None,
        "languages": ["多語言"],
        "size_bytes": None,
        "label": name,
    }


def _clean_label(repo):
    return repo.split("/")[-1].replace("-", " ").title()


def _noop(*args, **kwargs):
    return None


def _check_disk(dest, spec, backend):
    """Refuse an install that won't fit (conversion needs ~2x the bytes)."""
    try:
        planned = backend.planned_size(spec)
    except Exception:
        planned = spec.get("size_bytes")
    if not planned:
        return
    needed = planned * (2 if spec.get("convert") else 1)
    parent = os.path.dirname(dest) or dest
    try:
        usage = shutil.disk_usage(parent)
    except OSError:
        return
    if usage.free < needed:
        raise RuntimeError("磁碟空間不足: 需要 ~%.1f GB, 得返 %.1f GB"
                           % (needed / 1e9, usage.free / 1e9))


def _clean_dest(dest):
    if os.path.lexists(dest):
        shutil.rmtree(dest, ignore_errors=True)


# ---- delete ----

def can_uninstall(cfg, model_id):
    """Why deleting `model_id` is blocked, or None when it is allowed.

    模型刪除規則: only the active preset's model is protected. Zero installed
    models is a legal state — the app then points the user at 模型管理 — so
    the last remaining model stays deletable.
    """
    entry = settings_mod.installed_entry(cfg, model_id)
    if entry is None:
        return "模型未安裝"
    if _is_active(cfg, model_id):
        return "呢個係而家 active 緊嘅模型, 請先轉去第二個"
    return None


def _is_active(cfg, model_id):
    preset = cfg.get("model", {}).get("preset", "")
    if preset == model_id:
        return True
    if preset.startswith(settings_mod.INSTALLED_PREFIX) and \
            preset[len(settings_mod.INSTALLED_PREFIX):] == model_id:
        return True
    return False


def uninstall(cfg, model_id):
    """Delete an installed model: remove files + drop it from the registry.

    Returns the updated config. Raises ``RuntimeError`` when the delete is
    blocked (see :func:`can_uninstall`).
    """
    reason = can_uninstall(cfg, model_id)
    if reason:
        raise RuntimeError(reason)
    cfg = copy.deepcopy(cfg)
    entry = settings_mod.installed_entry(cfg, model_id)
    kept = [e for e in settings_mod.installed_models(cfg) if e["id"] != model_id]
    cfg["model"]["installed"] = kept
    if entry:
        _remove_files(entry["source_dir"])
    return cfg


def _remove_files(directory):
    """Physically delete a checkpoint dir if it exists; swallow read-only errors."""
    if not directory or not os.path.isdir(directory):
        return
    try:
        shutil.rmtree(directory)
    except OSError:
        pass  # read-only install location (e.g. Program Files): surface at save
