"""
Model ve sistem ayarları (src/agents/model_settings.py).

Yalnızca yönetici hesaplarının açabildiği "Model Ayarları" sayfasından değiştirilen ayarlar burada
tanımlanır ve data/app/model_ayarlari.json dosyasında saklanır. Panelden değiştirilmemiş bir ayar
.env'deki değeri (yoksa koddaki varsayılanı) kullanır. Ayarlar her çağrıda okunur (dosya değiştiyse
yeniden yüklenir); değişiklik sunucu yeniden başlatılmadan, bir sonraki istekten itibaren geçerlidir.
"""

from __future__ import annotations

import json
import os
import threading
from pathlib import Path
from typing import Any, Dict, List, Optional

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parents[2]
load_dotenv(PROJECT_ROOT / ".env")
SETTINGS_PATH = PROJECT_ROOT / "data" / "app" / "model_ayarlari.json"
# Önceki sürümdeki yalnızca-düşünme ayar dosyası (varsa bir kez içe aktarılır)
LEGACY_THINKING_PATH = PROJECT_ROOT / "data" / "app" / "llm_dusunme_ayarlari.json"

DEFAULT_MODEL_LLM = "qwen3.8-flash-next"
DEFAULT_THINKING_STEPS = "denetim"

# Panelden açılıp kapatılabilen düşünme adımları (anahtar → görünen ad, açıklama)
THINKING_STEP_INFO: Dict[str, Dict[str, str]] = {
    "denetim": {
        "label": "Kırmızı Duvar denetiminde düşünme",
        "desc": "Taslak üst normlara uygun mu diye denetlenirken model önce kendi içinde akıl yürütür. "
                "Daha temkinli olabilir; ama her taslakta 10-60 sn ek süre demektir.",
    },
    "taslak": {
        "label": "Taslak yazımında düşünme",
        "desc": "Madde metni (ana madde, eş madde ve uyum taslakları) yazılmadan önce model düşünür. "
                "Karmaşık talimatlarda daha isabetli olabilir; her taslağı belirgin şekilde yavaşlatır.",
    },
    "es_madde": {
        "label": "Eş madde taramasında düşünme",
        "desc": "Ana madde onaylandıktan sonra, aynı değişikliğin başka hangi maddelere de uygulanması gerektiğine "
                "karar verilirken model düşünür. Elemeyi daha dikkatli yapabilir; öneriler daha geç gelir.",
    },
    "son_kontrol": {
        "label": "Son kontrolde düşünme",
        "desc": "6. adımdaki son kontrolde, değişen bütün maddelerin son metinleri birbirleriyle ve üst normlarla "
                "tutarlı mı diye incelenirken model düşünür. Çelişkileri daha dikkatli yakalayabilir; kontrol "
                "10-60 sn uzar.",
    },
    "sohbet_fikir": {
        "label": "Sohbette değişiklik fikri değerlendirmesinde düşünme",
        "desc": "Sohbet Asistanı'nda \"şunu değiştirsek olur mu?\" sorularında model üst norm sınırlarını düşünerek "
                "karşılaştırır. Cevap 1-2 dakika sürebilir; kapalıyken 10-50 sn.",
    },
}

LLM_MODEL_OPTIONS = [
    {"value": "qwen3.8-flash-next", "label": "qwen3.8-flash-next"},
    {"value": "gemma-4-31b", "label": "gemma-4-31b"},
    {"value": "deepseek-v4.1-flash", "label": "deepseek-v4.1-flash"},
]


def router_models() -> List[str]:
    """9Router üzerinden sunulan modeller (.env ROUTER_MODELS, virgülle). ROUTER_BASE_URL boşsa liste de boştur."""
    if not os.getenv("ROUTER_BASE_URL", "").strip():
        return []
    evren = {o["value"] for o in LLM_MODEL_OPTIONS}
    adlar = [m.strip() for m in os.getenv("ROUTER_MODELS", "").split(",")]
    return [m for m in dict.fromkeys(adlar) if m and m not in evren]


def _env_bool_step(step: str) -> bool:
    raw = os.getenv("LLM_THINKING_STEPS", DEFAULT_THINKING_STEPS)
    return step in {s.strip().lower() for s in raw.split(",") if s.strip()}


def _env_float(name: str, default: float) -> float:
    try:
        return float(os.getenv(name, str(default)))
    except ValueError:
        return default


# Ayar tanımları: grup, tür, sınırlar, varsayılan (env'e bakan fonksiyon), görünen ad ve açıklama
SPECS: List[Dict[str, Any]] = [
    {
        "key": "model_llm", "group": "Dil modeli", "type": "select",
        "options": LLM_MODEL_OPTIONS + [{"value": m, "label": f"9Router: {m}"} for m in router_models()],
        "default": lambda: os.getenv("MODEL_LLM", DEFAULT_MODEL_LLM),
        "label": "Kullanılan dil modeli",
        "desc": "Taslak yazımı, Kırmızı Duvar denetimi, eş/bağlı madde değerlendirmesi ve Sohbet Asistanı bu modelle "
                "çalışır. Gömme ve sıralama modelleri değişmez. Model değiştirmek hızı ve yazım üslubunu doğrudan etkiler.",
    },
    *[
        {
            "key": f"thinking_{step}", "group": "Düşünme (reasoning)", "type": "bool",
            "default": (lambda s=step: _env_bool_step(s)),
            "label": info["label"], "desc": info["desc"],
        }
        for step, info in THINKING_STEP_INFO.items()
    ],
    {
        "key": "thinking_budget_sec", "group": "Düşünme (reasoning)", "type": "int", "min": 15, "max": 180, "step": 5,
        "unit": "sn", "default": lambda: int(_env_float("LLM_THINKING_BUDGET_SEC", 60)),
        "label": "Düşünme süresi sınırı",
        "desc": "Düşünme açık olan bir adımda model bu süre içinde cevaba başlamazsa istek kesilir ve aynı adım "
                "düşünmeden tekrarlanır. Düşük değer en kötü durumda bekleme süresini kısaltır; yüksek değer modelin "
                "düşünmesini tamamlama şansını artırır.",
    },
    {
        "key": "es_madde_enabled", "group": "Eş maddeler", "type": "bool", "default": lambda: True,
        "label": "Eş madde taramasını kullan",
        "desc": "Ana madde onaylanınca, ona atıf yapmayan ama aynı değişikliğin uygulanması gerekebilecek maddeler "
                "(ör. aynı 2,00 sınırını içeren maddeler) aranır ve kullanıcıya \"bunu da değiştirmek ister misiniz?\" "
                "diye sorulur. Kapalıyken doğrudan bağlı maddelere geçilir.",
    },
    {
        "key": "es_madde_limit", "group": "Eş maddeler", "type": "int", "min": 1, "max": 10, "step": 1,
        "unit": "madde", "default": lambda: 5,
        "label": "Eş madde önerisi üst sınırı",
        "desc": "Bir değişiklik için kullanıcıya en fazla kaç eş madde önerileceği. Öneriler önce aynı belgeden, "
                "sonra diğer belgelerden gelir. Yüksek değer daha çok maddeyi yakalar ama daha çok soru sorar.",
    },
    {
        "key": "cascade_max_depth", "group": "Bağlı maddeler (domino)", "type": "int", "min": 1, "max": 3, "step": 1,
        "unit": "seviye", "default": lambda: 3,
        "label": "Domino zincirinin en fazla derinliği",
        "desc": "1: yalnızca değişen maddeye doğrudan atıf yapan maddeler listelenir. 2-3: değiştirilerek onaylanan "
                "bağlı maddelerin kendi bağlı maddeleri de listeye eklenir. Yeni açılan zincirlere uygulanır.",
    },
    {
        "key": "chat_source_count", "group": "Sohbet Asistanı", "type": "int", "min": 3, "max": 12, "step": 1,
        "unit": "madde", "default": lambda: 6,
        "label": "Sohbette aramadan gelen kaynak sayısı",
        "desc": "Sohbet Asistanı'nın her soruda aramadan aldığı madde sayısı (üst normlar ve etkilenen maddeler ayrıca "
                "eklenir). Fazlası daha kapsamlı cevap verebilir ama istemi uzatır ve cevabı yavaşlatır.",
    },
    {
        "key": "llm_timeout_sec", "group": "Bağlantı", "type": "int", "min": 60, "max": 300, "step": 10,
        "unit": "sn", "default": lambda: 180,
        "label": "Model yanıtı için en uzun bekleme",
        "desc": "Model bu süre boyunca hiç veri göndermezse istek zaman aşımına uğrar ve kullanıcıya hata gösterilir. "
                "Sunucu yoğunken artırılabilir; düşük değer takılan isteklerin kullanıcıyı uzun süre bekletmesini önler.",
    },
]
_SPEC_BY_KEY = {s["key"]: s for s in SPECS}

_lock = threading.Lock()
_cache: Dict[str, Any] = {"mtime": None, "values": {}}


def _read_overrides() -> Dict[str, Any]:
    try:
        mtime = SETTINGS_PATH.stat().st_mtime
    except OSError:
        return _legacy_overrides()
    with _lock:
        if _cache["mtime"] != mtime:
            try:
                data = json.loads(SETTINGS_PATH.read_text(encoding="utf-8"))
                _cache["values"] = data if isinstance(data, dict) else {}
            except (OSError, ValueError):
                _cache["values"] = {}
            _cache["mtime"] = mtime
        return dict(_cache["values"])


def _legacy_overrides() -> Dict[str, Any]:
    """Eski düşünme ayar dosyası varsa (yeni dosya henüz yazılmadıysa) onu yorumlar."""
    try:
        data = json.loads(LEGACY_THINKING_PATH.read_text(encoding="utf-8"))
        steps = {str(s).lower() for s in data.get("thinking_steps", [])}
    except (OSError, ValueError, AttributeError):
        return {}
    return {f"thinking_{step}": step in steps for step in THINKING_STEP_INFO}


def _coerce(spec: Dict[str, Any], value: Any) -> Any:
    t = spec["type"]
    if t == "bool":
        if isinstance(value, bool):
            return value
        raise ValueError("Açık/kapalı değeri bekleniyor.")
    if t == "int":
        if isinstance(value, bool):
            raise ValueError("Sayı bekleniyor.")
        try:
            v = int(round(float(value)))
        except (TypeError, ValueError):
            raise ValueError("Sayı bekleniyor.") from None
        if not spec["min"] <= v <= spec["max"]:
            raise ValueError(f"Değer {spec['min']}-{spec['max']} arasında olmalı.")
        return v
    if t == "select":
        allowed = {o["value"] for o in spec["options"]}
        if value not in allowed:
            raise ValueError("Listede olmayan seçenek.")
        return value
    raise ValueError("Bilinmeyen ayar türü.")


def get(key: str) -> Any:
    """Ayarın geçerli değeri: panel ayarı, yoksa .env / varsayılan."""
    spec = _SPEC_BY_KEY[key]
    overrides = _read_overrides()
    if key in overrides:
        try:
            return _coerce(spec, overrides[key])
        except ValueError:
            pass  # bozuk kayıt: varsayılana düş
    return spec["default"]()


def _write(values: Dict[str, Any]) -> None:
    SETTINGS_PATH.parent.mkdir(parents=True, exist_ok=True)
    tmp = SETTINGS_PATH.with_suffix(".tmp")
    tmp.write_text(json.dumps(values, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, SETTINGS_PATH)


def set_value(key: str, value: Any) -> None:
    """Ayarı doğrulayıp kalıcı olarak kaydeder. value=None ise panel ayarı silinir (varsayılana döner)."""
    if key not in _SPEC_BY_KEY:
        raise ValueError("Bilinmeyen ayar.")
    values = _read_overrides()
    if value is None:
        values.pop(key, None)
    else:
        values[key] = _coerce(_SPEC_BY_KEY[key], value)
    _write(values)


def reset_all() -> None:
    _write({})


def describe() -> List[Dict[str, Any]]:
    """Ayarlar sayfası için gruplanmış tanımlar ve geçerli değerler."""
    overrides = _read_overrides()
    groups: Dict[str, List[Dict[str, Any]]] = {}
    for spec in SPECS:
        item = {k: v for k, v in spec.items() if k not in ("default", "group")}
        item["value"] = get(spec["key"])
        item["default_value"] = spec["default"]()
        item["changed"] = spec["key"] in overrides and overrides[spec["key"]] != item["default_value"]
        groups.setdefault(spec["group"], []).append(item)
    return [{"title": title, "settings": items} for title, items in groups.items()]


def thinking_enabled(step: str) -> Optional[bool]:
    """Panelden yönetilen bir adımsa açık/kapalı; değilse None (çağıran .env'e bakar)."""
    step = step.lower()
    if step in THINKING_STEP_INFO:
        return bool(get(f"thinking_{step}"))
    return None
