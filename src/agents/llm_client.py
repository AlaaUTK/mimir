"""
Merkezi ve hata toleranslı LLM istemcisi (EvrenLLMClient).

Bu modül, Evren API üzerindeki sohbet modelini (MODEL_LLM, varsayılan qwen3.8-flash-next) çağırarak:
  - Markdown kod bloklarını (```json ... ```) ve düşünme (thinking) bloklarını temizler,
  - Yanıtı verilen Pydantic v2 şeması (response_model.model_validate_json) ile doğrular,
  - JSON ayrıştırma veya Pydantic doğrulama hatası durumunda hatayı geçmişe ekleyerek
    max_retries (varsayılan 3) defaya kadar kendi kendini düzelterek (self-correction) yeniden dener.
"""

from __future__ import annotations

import json
import os
import re
import threading
import time
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple, Type, TypeVar

import httpx
from dotenv import load_dotenv
from pydantic import BaseModel, ValidationError

PROJECT_ROOT = Path(__file__).resolve().parents[2]
load_dotenv(PROJECT_ROOT / ".env")

T = TypeVar("T", bound=BaseModel)

from src.agents import model_settings  # noqa: E402

DEFAULT_MODEL_LLM = model_settings.DEFAULT_MODEL_LLM

# Düşünme (reasoning) adım bazında açılır. Adımlar: hedef (çok turlu niyet/hedef sınıflandırma), niyet,
# taslak, denetim (Kırmızı Duvar), danisman, es_madde, son_kontrol, triyaj, sohbet_plan, sohbet_bilgi,
# sohbet_sohbet, sohbet_fikir. denetim / taslak / es_madde / son_kontrol / sohbet_fikir yönetici hesabının "Model Ayarları"
# sayfasından açılıp kapatılır (src/agents/model_settings.py); diğerleri .env'deki LLM_THINKING_STEPS'e bakar.
# Model karşılaştırmasına göre qwen3.8-flash-next'te yalnızca denetimin düşünmesi kaliteyi korurken
# ortalama turu ~3,3 kat hızlandırır. Sohbetteki değişiklik fikrinde düşünme
# denemelerde her seferinde süre sınırına takılıp boşa gittiği için varsayılan olarak kapalıdır.
DEFAULT_THINKING_STEPS = model_settings.DEFAULT_THINKING_STEPS


def thinking_for(step: str) -> bool:
    """Verilen adımda modelin düşünme aşaması açık mı? (Model Ayarları, yoksa .env LLM_THINKING_STEPS)"""
    managed = model_settings.thinking_enabled(step)
    if managed is not None:
        return managed
    raw = os.getenv("LLM_THINKING_STEPS", DEFAULT_THINKING_STEPS)
    return step.lower() in {s.strip().lower() for s in raw.split(",") if s.strip()}


# Düşünme süresi sınırı (sn). qwen3.8-flash-next'in düşünmesi aynı soruda 12 sn ile 300+ sn arasında
# oynayabiliyor ve Evren API reasoning_effort / thinking_budget gibi bütçe
# parametrelerini uygulamıyor; max_tokens ise cevabı boş bırakıyor. Bu yüzden düşünen çağrılar akışla
# alınır: cevap başlamadan düşünme bu süreyi aşarsa istek kesilir ve aynı adım düşünmesiz tekrarlanır.
def thinking_budget_sec() -> float:
    if os.getenv("LLM_THINKING_BUDGET_SEC_FORCE"):  # testler için: ayar sayfasının sınırlarını aşan değer
        return float(os.environ["LLM_THINKING_BUDGET_SEC_FORCE"])
    return float(model_settings.get("thinking_budget_sec"))


def request_timeout() -> httpx.Timeout:
    """Okuma zaman aşımı Model Ayarları'ndan gelir; bağlantı kurma 15 sn ile sınırlı."""
    return httpx.Timeout(float(model_settings.get("llm_timeout_sec")), connect=15.0)


class ThinkingBudgetExceeded(Exception):
    """Model, cevaba başlamadan düşünme süresi sınırını aştı."""


# Geçici ağ/sunucu hatalarında (bağlantı kopması, zaman aşımı, 429, 5xx) en fazla bu kadar ek deneme
MAX_NETWORK_RETRIES = 1
NETWORK_RETRY_WAIT_SEC = 2.0


def _is_transient(exc: httpx.HTTPError) -> bool:
    """Yeniden denemeye değer hata mı? 4xx (429 hariç) istek hatasıdır; tekrar denemek düzeltmez."""
    if isinstance(exc, httpx.HTTPStatusError):
        code = exc.response.status_code
        return code == 429 or code >= 500
    if isinstance(exc, httpx.ReadTimeout):
        return False  # model 180 sn içinde yanıt vermediyse aynı isteği tekrar beklemek kullanıcıyı bekletir
    return isinstance(exc, httpx.TransportError)


class EvrenLLMClient:
    """
    Evren API (/v1/chat/completions) üzerinde çalışan, Pydantic v2 yapısal JSON çıktısı
    garantili ve hata toleranslı (retry destekli) merkezi LLM istemcisi.
    """

    def __init__(self, timeout: float = 180.0) -> None:
        self.base_url = os.getenv(
            "EVREN_BASE_URL", "https://evren-llmapi.ssyz.org.tr/v1"
        ).rstrip("/")
        self.api_key = os.getenv("EVREN_API_KEY", "")
        # Model Ayarları'nda bir 9Router modeli seçiliyse sohbet istekleri bu adrese gider;
        # gömme ve sıralama istekleri her zaman Evren API'de kalır.
        self.router_base_url = os.getenv("ROUTER_BASE_URL", "").strip().rstrip("/")
        self.router_api_key = os.getenv("ROUTER_API_KEY", "").strip()
        self._model_override: Optional[str] = None
        self.client = httpx.Client(timeout=timeout)
        # Metrikler iş parçacığına özeldir; paralel çağrılar (örn. arka planda üretilen domino
        # taslağı ile ön plandaki denetim) birbirinin gecikme ölçümünün üzerine yazmaz.
        self._metrics_local = threading.local()

    @property
    def model_llm(self) -> str:
        """Kullanılan model: Model Ayarları'ndan her çağrıda okunur (sunucu yeniden başlatılmadan değişir)."""
        return self._model_override or str(model_settings.get("model_llm"))

    @model_llm.setter
    def model_llm(self, value: Optional[str]) -> None:
        self._model_override = value or None

    @property
    def last_call_metrics(self) -> Dict[str, Any]:
        return getattr(self._metrics_local, "value", {})

    @last_call_metrics.setter
    def last_call_metrics(self, value: Dict[str, Any]) -> None:
        self._metrics_local.value = value

    def close(self) -> None:
        self.client.close()

    def __enter__(self) -> "EvrenLLMClient":
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        self.close()

    def _endpoint(self, model: str) -> Tuple[str, Dict[str, str]]:
        """İsteğin gideceği adres ve başlıklar: modele göre 9Router ya da Evren API."""
        if model in model_settings.router_models():
            base_url, api_key = self.router_base_url, self.router_api_key
        else:
            base_url, api_key = self.base_url, self.api_key
        headers = {"Content-Type": "application/json"}
        if api_key:
            headers["Authorization"] = f"Bearer {api_key}"
        return f"{base_url}/chat/completions", headers

    @staticmethod
    def _clean_json_text(raw_text: str) -> str:
        """
        Model yanıtındaki olası <think>...</think> bloklarını, ```json ... ``` markdown
        kod tırnaklarını ve JSON dışındaki açıklama metinlerini regex ile temizler.
        """
        text = raw_text.strip()

        # 1) <think>...</think> veya benzeri içsel düşünme bloklarını temizle
        text = re.sub(r"<think>.*?</think>", "", text, flags=re.DOTALL).strip()

        # 2) ```json ... ``` veya ``` ... ``` kod bloğu varsa içini al
        fenced_match = re.search(
            r"```(?:json)?\s*(\{.*\}|\[.*\])\s*```", text, flags=re.DOTALL | re.IGNORECASE
        )
        if fenced_match:
            return fenced_match.group(1).strip()

        # 3) Kod bloğu yoksa ilk '{' ile son '}' arasındaki JSON nesnesini yakala
        first_brace = text.find("{")
        last_brace = text.rfind("}")
        if first_brace != -1 and last_brace != -1 and last_brace > first_brace:
            return text[first_brace : last_brace + 1].strip()

        return text

    @staticmethod
    def _build_messages(system_prompt: str, user_prompt: str, response_model: Type[BaseModel]) -> List[Dict[str, str]]:
        schema_json = json.dumps(
            response_model.model_json_schema(), ensure_ascii=False, indent=2
        )
        enriched_system_prompt = (
            f"{system_prompt.strip()}\n\n"
            "DÜŞÜNME VE HIZ KURALI:\n"
            "İçsel düşünme (<think>) adımını gereksiz uzatma; en fazla 2-3 kısa cümleyle temel hukuki kontrolü yapıp doğrudan JSON çıktısına geç.\n\n"
            "ÇIKTI FORMATI KURALI:\n"
            "Yanıtını SADECE aşağıdaki JSON Şemasına (Pydantic modeline) tam uyumlu, "
            "geçerli bir JSON nesnesi olarak döndür. Kesinlikle açıklama veya markdown kod bloğu ekleme.\n"
            f"JSON Şeması:\n{schema_json}"
        )
        return [
            {"role": "system", "content": enriched_system_prompt},
            {"role": "user", "content": user_prompt},
        ]

    def _payload(self, messages: List[Dict[str, str]], temperature: float, thinking: bool, stream: bool = False) -> Dict[str, Any]:
        payload: Dict[str, Any] = {
            "model": self.model_llm,
            "messages": messages,
            "temperature": temperature,
        }
        if not thinking and payload["model"] not in model_settings.router_models():
            # vLLM sohbet şablonu (qwen3.8-flash-next ve gemma-4 aynı anahtarı kullanır): düşünme aşamasını kapatır.
            # Ölçüm (qwen3.8-flash-next): kapalıyken reasoning_tokens=0; düşünce "reasoning" alanında gelir.
            payload["chat_template_kwargs"] = {"enable_thinking": False}
        if stream:
            payload["stream"] = True
        elif payload["model"] in model_settings.router_models():
            payload["stream"] = False  # 9Router'da akış açıkça kapatılır
        return payload

    def _complete(self, messages: List[Dict[str, str]], temperature: float, thinking: bool) -> str:
        """
        Tek bir tamamlama isteği atar ve yanıt metnini döndürür.
        Düşünmesiz çağrı normal (akışsız) istektir. Düşünen çağrı akışla alınır: böylece uzun düşünmede
        okuma zaman aşımı oluşmaz ve cevap başlamadan düşünme süresi sınırı aşılırsa
        ThinkingBudgetExceeded fırlatılır. Bozuk yanıt gövdesinde "" döner (şema hatası olarak yeniden denenir).
        """
        payload = self._payload(messages, temperature, thinking, stream=thinking)
        url, headers = self._endpoint(payload["model"])
        if not thinking:
            resp = self.client.post(url, headers=headers, json=payload, timeout=request_timeout())
            resp.raise_for_status()
            try:
                # Düşünme açıkken içerik boş (None) dönebilir; şema hatası olarak yeniden denensin.
                return resp.json()["choices"][0]["message"].get("content") or ""
            except (ValueError, KeyError, IndexError, TypeError, AttributeError):
                return ""

        budget = thinking_budget_sec()
        t_start = time.perf_counter()
        content = ""
        with self.client.stream(
            "POST", url, headers=headers, json=payload, timeout=request_timeout(),
        ) as resp:
            resp.raise_for_status()
            for line in resp.iter_lines():
                if not line.startswith("data:"):
                    continue
                data_str = line[5:].strip()
                if not data_str or data_str == "[DONE]":
                    continue
                try:
                    chunk = json.loads(data_str)
                except json.JSONDecodeError:
                    continue
                choices = chunk.get("choices") or []
                if not choices:
                    continue
                delta = choices[0].get("delta") or {}
                content += delta.get("content") or ""
                if not content.strip() and time.perf_counter() - t_start > budget:
                    raise ThinkingBudgetExceeded(f"düşünme {budget:.0f} sn sınırını aştı")
        return content

    def generate_structured_output(
        self,
        system_prompt: str,
        user_prompt: str,
        response_model: Type[T],
        max_retries: int = 3,
        temperature: float = 0.1,
        thinking: bool = True,
        _messages: Optional[List[Dict[str, str]]] = None,
    ) -> T:
        """
        /v1/chat/completions uç noktasına temperature=0.1 ile istek atar,
        yanıtı temizleyip response_model.model_validate_json() ile doğrular.
        Hata durumunda hatayı prompta ekleyip max_retries defaya kadar yeniden dener.
        thinking=False: modelin düşünme aşaması kapatılır (çok daha hızlı; basit adımlar için).
        """
        messages = _messages or self._build_messages(system_prompt, user_prompt, response_model)

        t_start = time.perf_counter()
        last_error: Optional[Exception] = None
        cleaning_notes: List[str] = []
        network_retries_left = MAX_NETWORK_RETRIES
        use_thinking = thinking
        thinking_fallback = False

        for attempt in range(1, max_retries + 1):
            raw_content = ""
            try:
                try:
                    raw_content = self._complete(messages, temperature, use_thinking)
                except ThinkingBudgetExceeded as exc:
                    # Düşünme sınırı aşıldı: bu çağrının kalanı düşünmesiz sürer (yeniden denemeler dahil).
                    use_thinking = False
                    thinking_fallback = True
                    cleaning_notes.append(f"Deneme {attempt}: {exc}; düşünmesiz yeniden istendi.")
                    raw_content = self._complete(messages, temperature, False)
            except httpx.HTTPError as exc:
                # Ağ / sunucu hataları şema hatası gibi 3 kez denenmez: uzun zaman aşımının tekrarlanması
                # kullanıcıyı dakikalarca bekletir, 401/400 gibi hatalar da tekrarla düzelmez. Yalnızca geçici
                # hatalarda (bağlantı kopması, 429, 5xx) bir kez, kısa bir beklemeden sonra yeniden denenir.
                if network_retries_left <= 0 or not _is_transient(exc):
                    raise
                network_retries_left -= 1
                last_error = exc
                cleaning_notes.append(f"Deneme {attempt}: geçici servis hatası ({type(exc).__name__}), yeniden deneniyor.")
                time.sleep(NETWORK_RETRY_WAIT_SEC)
                continue
            try:
                if "```" in raw_content:
                    cleaning_notes.append(
                        f"Deneme {attempt}: Yanıttaki markdown ```json``` kod bloğu regex ile temizlendi."
                    )

                cleaned_json = self._clean_json_text(raw_content)
                validated_obj = response_model.model_validate_json(cleaned_json)

                total_ms = round((time.perf_counter() - t_start) * 1000, 2)
                self.last_call_metrics = {
                    "model": self.model_llm,
                    "attempts_used": attempt,
                    "llm_latency_ms": total_ms,
                    "had_markdown_fences": "```" in raw_content,
                    "cleaning_notes": cleaning_notes,
                    "thinking": thinking,
                    "thinking_fallback": thinking_fallback,
                }
                return validated_obj

            except (ValidationError, json.JSONDecodeError, KeyError, IndexError, TypeError) as exc:
                last_error = exc
                err_msg = str(exc)
                cleaning_notes.append(
                    f"Deneme {attempt} Hatası ({type(exc).__name__}): {err_msg[:240]}"
                )
                # Hatayı konuşma geçmişine ekleyerek modelin kendi çıktısını düzeltmesini sağla
                if raw_content:
                    messages.append({"role": "assistant", "content": raw_content})
                messages.append(
                    {
                        "role": "user",
                        "content": (
                            f"Ürettiğin yanıt JSON ayrıştırma veya Pydantic şema doğrulamasından geçemedi.\n"
                            f"Hata detayı:\n{err_msg}\n\n"
                            "Lütfen tüm zorunlu alanları ve enum değerlerini şemaya birebir uygun şekilde "
                            "doldurarak SADECE geçerli JSON nesnesi döndür."
                        ),
                    }
                )
                time.sleep(0.4)

        raise RuntimeError(
            f"EvrenLLMClient {max_retries} deneme sonunda geçerli bir {response_model.__name__} "
            f"üretebemedi. Son hata: {last_error}"
        )

    # ------------------------------------------------------------------
    # Akışlı (streaming) yapısal çıktı
    # ------------------------------------------------------------------
    def stream_structured_output(
        self,
        system_prompt: str,
        user_prompt: str,
        response_model: Type[T],
        stream_field: str,
        on_delta: Callable[[str], None],
        on_reasoning: Optional[Callable[[], None]] = None,
        max_retries: int = 3,
        temperature: float = 0.1,
        thinking: bool = True,
    ) -> T:
        """
        Yanıtı SSE ile parça parça alır; JSON nesnesindeki `stream_field` (ör. "cevap") metin alanını
        geldikçe çözüp yalnızca yeni eklenen kısmı `on_delta`'ya verir. Akış bitince tüm yanıt
        generate_structured_output ile aynı şekilde temizlenip Pydantic ile doğrulanır.
        Doğrulama başarısız olursa (veya akış koparsa) hata mesajı konuşmaya eklenerek akışsız
        retry yoluna geçilir; bu durumda on_delta("") ÇAĞRILMAZ, çağıran taraf nihai sonucu kullanır.
        on_reasoning: model düşünme (reasoning) parçası ürettikçe çağrılır (arayüzde "düşünüyor" göstermek için).
        """
        messages = self._build_messages(system_prompt, user_prompt, response_model)
        t_start = time.perf_counter()
        raw_content = ""
        first_token_ms: Optional[float] = None
        budget = thinking_budget_sec()
        try:
            payload = self._payload(messages, temperature, thinking, stream=True)
            url, headers = self._endpoint(payload["model"])
            emitted = 0
            with self.client.stream(
                "POST", url, headers=headers, json=payload, timeout=request_timeout(),
            ) as resp:
                resp.raise_for_status()
                for line in resp.iter_lines():
                    if not line.startswith("data:"):
                        continue
                    data_str = line[5:].strip()
                    if not data_str or data_str == "[DONE]":
                        continue
                    chunk = json.loads(data_str)
                    choices = chunk.get("choices") or []
                    if not choices:
                        continue  # son parça yalnızca usage taşır
                    delta = choices[0].get("delta") or {}
                    if (delta.get("reasoning") or delta.get("reasoning_content")) and on_reasoning:
                        on_reasoning()
                    piece = delta.get("content") or ""
                    if thinking and not (raw_content + piece).strip() and time.perf_counter() - t_start > budget:
                        raise ThinkingBudgetExceeded(f"düşünme {budget:.0f} sn sınırını aştı")
                    if not piece:
                        continue
                    if first_token_ms is None:
                        first_token_ms = round((time.perf_counter() - t_start) * 1000, 2)
                    raw_content += piece
                    partial = partial_json_string_field(raw_content, stream_field)
                    if partial is not None and len(partial) > emitted:
                        on_delta(partial[emitted:])
                        emitted = len(partial)

            validated_obj = response_model.model_validate_json(self._clean_json_text(raw_content))
            self.last_call_metrics = {
                "model": self.model_llm,
                "attempts_used": 1,
                "llm_latency_ms": round((time.perf_counter() - t_start) * 1000, 2),
                "first_token_ms": first_token_ms,
                "had_markdown_fences": "```" in raw_content,
                "cleaning_notes": [],
                "thinking": thinking,
                "streamed": True,
            }
            return validated_obj
        except ThinkingBudgetExceeded as exc:
            # Cevap henüz başlamadı (on_delta hiç çağrılmadı): düşünmesiz, akışsız olarak yeniden istenir.
            result = self.generate_structured_output(
                system_prompt, user_prompt, response_model,
                max_retries=max(1, max_retries - 1), temperature=temperature, thinking=False,
                _messages=messages,
            )
            metrics = dict(self.last_call_metrics)
            metrics["llm_latency_ms"] = round((time.perf_counter() - t_start) * 1000, 2)
            metrics["thinking"] = True
            metrics["thinking_fallback"] = True
            metrics["streamed"] = False
            metrics["stream_error"] = str(exc)
            self.last_call_metrics = metrics
            return result
        except (ValidationError, json.JSONDecodeError, KeyError, httpx.HTTPError) as exc:
            # Akışsız retry: modelin hatalı çıktısı ve hata mesajı geçmişe eklenir
            if raw_content:
                messages.append({"role": "assistant", "content": raw_content})
                messages.append(
                    {
                        "role": "user",
                        "content": (
                            "Ürettiğin yanıt JSON ayrıştırma veya Pydantic şema doğrulamasından geçemedi.\n"
                            f"Hata detayı:\n{str(exc)[:600]}\n\n"
                            "Lütfen tüm zorunlu alanları ve enum değerlerini şemaya birebir uygun şekilde "
                            "doldurarak SADECE geçerli JSON nesnesi döndür."
                        ),
                    }
                )
            result = self.generate_structured_output(
                system_prompt, user_prompt, response_model,
                max_retries=max(1, max_retries - 1), temperature=temperature, thinking=thinking,
                _messages=messages,
            )
            metrics = dict(self.last_call_metrics)
            metrics["llm_latency_ms"] = round((time.perf_counter() - t_start) * 1000, 2)
            metrics["streamed"] = False
            metrics["stream_error"] = f"{type(exc).__name__}: {str(exc)[:200]}"
            self.last_call_metrics = metrics
            return result


_ESCAPES = {'"': '"', "\\": "\\", "/": "/", "b": "\b", "f": "\f", "n": "\n", "r": "\r", "t": "\t"}


def partial_json_string_field(buffer: str, field: str) -> Optional[str]:
    """
    Henüz tamamlanmamış bir JSON metninde `"field": "...` string değerinin şu ana kadar gelen
    kısmını çözer (kaçış dizileri dahil). Alan henüz başlamadıysa None döner.
    Yarım kalmış bir kaçış dizisi (ör. sonda tek '\\' veya eksik \\uXXXX) bir sonraki parçaya bırakılır.
    """
    m = re.search(r'"' + re.escape(field) + r'"\s*:\s*"', buffer)
    if not m:
        return None
    out: List[str] = []
    i = m.end()
    n = len(buffer)
    while i < n:
        ch = buffer[i]
        if ch == '"':
            break  # alan tamamlandı
        if ch != "\\":
            out.append(ch)
            i += 1
            continue
        if i + 1 >= n:
            break  # yarım kaçış: sonraki parçayı bekle
        esc = buffer[i + 1]
        if esc == "u":
            hex_part = buffer[i + 2 : i + 6]
            if len(hex_part) < 4:
                break
            try:
                code = int(hex_part, 16)
            except ValueError:
                i += 2
                continue
            # UTF-16 vekil çifti (surrogate pair)
            if 0xD800 <= code <= 0xDBFF:
                if buffer[i + 6 : i + 8] != "\\u" or len(buffer[i + 8 : i + 12]) < 4:
                    break
                try:
                    low = int(buffer[i + 8 : i + 12], 16)
                    out.append(chr(0x10000 + ((code - 0xD800) << 10) + (low - 0xDC00)))
                except ValueError:
                    pass
                i += 12
                continue
            out.append(chr(code))
            i += 6
            continue
        out.append(_ESCAPES.get(esc, esc))
        i += 2
    return "".join(out)
