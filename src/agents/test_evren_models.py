"""
Adım 1: Evren API (evren-llmapi.ssyz.org.tr) Entegrasyonu ve Model Sağlık Testi.

Test edilen modeller:
  1) qwen3-embedding-8b -> Örnek mevzuat cümlesi gönderilerek vektör boyutu (len(vector)) tespit edilir.
  2) MODEL_LLM        -> Yapısal JSON yanıt üretimi ve bağlantı doğrulanır.
  3) qwen3-reranker-8b  -> Model aktifliği ve yeniden sıralama (rerank) uç noktası kontrol edilir.
"""

import json
import os
import sys
from pathlib import Path

import httpx
from dotenv import load_dotenv

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)

# Proje kök dizinindeki .env dosyasını yükle
PROJECT_ROOT = Path(__file__).resolve().parents[2]
load_dotenv(PROJECT_ROOT / ".env")

EVREN_BASE_URL = os.getenv("EVREN_BASE_URL", "https://evren-llmapi.ssyz.org.tr/v1").rstrip("/")
EVREN_API_KEY = os.getenv("EVREN_API_KEY", "")
MODEL_EMBEDDING = os.getenv("MODEL_EMBEDDING", "qwen3-embedding-8b")
MODEL_RERANKER = os.getenv("MODEL_RERANKER", "qwen3-reranker-8b")
MODEL_LLM = os.getenv("MODEL_LLM", "qwen3.8-flash-next")


def get_headers() -> dict:
    return {
        "Authorization": f"Bearer {EVREN_API_KEY}",
        "Content-Type": "application/json",
    }


def test_evren_models() -> int:
    print("=" * 76)
    print("EVREN API ENTEGRASYONU VE MODEL SAĞLIK TESTİ BAŞLATILIYOR")
    print("=" * 76)
    print(f"Base URL        : {EVREN_BASE_URL}")
    print(f"Embedding Model : {MODEL_EMBEDDING}")
    print(f"Reranker Model  : {MODEL_RERANKER}")
    print(f"LLM Model       : {MODEL_LLM}\n")

    with httpx.Client(timeout=60.0) as client:
        # 1. Aktif Modellerin Listelenmesi (/v1/models)
        try:
            models_resp = client.get(f"{EVREN_BASE_URL}/models", headers=get_headers())
            if models_resp.status_code == 200:
                models_data = models_resp.json().get("data", [])
                model_ids = [m.get("id") for m in models_data]
                print(f"[1/4] /v1/models Başarılı -> Sunucudaki Modeller: {model_ids}")
            else:
                print(f"[1/4] /v1/models Durum Kodu: {models_resp.status_code}")
        except Exception as exc:
            print(f"[1/4] /v1/models Kontrolü Uyarısı: {exc}")

        # 2. Embedding Modeli Testi (qwen3-embedding-8b)
        sample_sentence = (
            "passage: [Orta Doğu Teknik Üniversitesi Lisans Eğitim-Öğretim Yönetmeliği] "
            "[ÜÇÜNCÜ BÖLÜM - Sınavlar, Değerlendirme ve Mezuniyet] Madde 35 - "
            "Azami eğitim-öğretim süresi sonunda yapılacak işlemler: "
            "(1) Azami süreler sonunda mezuniyet koşullarını sağlayamayan öğrenciler hakkında "
            "2547 sayılı Kanunun 44 üncü maddesi uyarınca Senatonun belirlediği uygulama "
            "usul ve esaslarına göre işlem yapılır."
        )
        emb_payload = {
            "model": MODEL_EMBEDDING,
            "input": sample_sentence,
        }
        emb_resp = client.post(
            f"{EVREN_BASE_URL}/embeddings",
            headers=get_headers(),
            json=emb_payload,
        )
        emb_resp.raise_for_status()
        emb_json = emb_resp.json()
        vector = emb_json["data"][0]["embedding"]
        dim = len(vector)
        print(f"\n[2/4] Embedding Testi ({MODEL_EMBEDDING}) BAŞARILI!")
        print(f"  • Tespit Edilen Vektör Boyutu (len(vector)) : {dim}")
        print(f"  • İlk 5 Vektör Değeri                       : {[round(v, 6) for v in vector[:5]]}")

        # 3. LLM Modeli Testi (MODEL_LLM - Yapısal JSON Yanıt Doğrulaması)
        llm_payload = {
            "model": MODEL_LLM,
            "messages": [
                {
                    "role": "system",
                    "content": (
                        "Sen bir Türk yükseköğretim mevzuatı uzmanısın. "
                        "Yanıtını SADECE geçerli bir JSON nesnesi olarak ver, "
                        "markdown kod bloğu kullanma."
                    ),
                },
                {
                    "role": "user",
                    "content": (
                        "Aşağıdaki madde metnindeki atfı analiz et ve JSON formatında "
                        '{"kaynak_madde": "Madde 35", "hedef_mevzuat": "2547 sayılı Kanun", '
                        '"hedef_madde": "Madde 44", "iliski_tipi": "DAYANAK_ALIR", "durum": "OK"} '
                        "şemasıyla yanıt ver:\n"
                        "'MADDE 35- (1) Azami süreler sonunda mezuniyet koşullarını sağlayamayan "
                        "öğrenciler hakkında 2547 sayılı Kanunun 44 üncü maddesi uyarınca işlem yapılır.'"
                    ),
                },
            ],
            "temperature": 0.0,
        }
        llm_resp = client.post(
            f"{EVREN_BASE_URL}/chat/completions",
            headers=get_headers(),
            json=llm_payload,
        )
        llm_resp.raise_for_status()
        llm_json = llm_resp.json()
        raw_content = llm_json["choices"][0]["message"]["content"].strip()
        # Eğer model ```json ... ``` içinde döndürdüyse temizle
        cleaned_content = raw_content
        if cleaned_content.startswith("```"):
            cleaned_content = cleaned_content.strip("`")
            if cleaned_content.lower().startswith("json"):
                cleaned_content = cleaned_content[4:].strip()
        parsed_llm_output = json.loads(cleaned_content)
        print(f"\n[3/4] LLM JSON Yanıt Testi ({MODEL_LLM}) BAŞARILI!")
        print(f"  • Dönen JSON Yanıtı : {json.dumps(parsed_llm_output, ensure_ascii=False)}")

        # 4. Reranker Modeli Testi (qwen3-reranker-8b)
        rerank_Url_candidates = [
            f"{EVREN_BASE_URL}/rerank",
            f"{EVREN_BASE_URL.replace('/v1', '')}/rerank",
            f"{EVREN_BASE_URL}/score",
        ]
        rerank_payload = {
            "model": MODEL_RERANKER,
            "query": "Azami öğrenim süresi sonunda ek sınav hakkı",
            "documents": [
                "Azami süreler sonunda mezuniyet koşullarını sağlayamayan öğrencilere iki ek sınav hakkı verilir.",
                "Öğrenciler sağlık ve psikolojik sorunları ile ilgili olarak SRM'ye başvurabilir.",
            ],
        }
        rerank_ok = False
        for r_url in rerank_Url_candidates:
            try:
                r_resp = client.post(r_url, headers=get_headers(), json=rerank_payload)
                if r_resp.status_code == 200:
                    r_json = r_resp.json()
                    print(f"\n[4/4] Reranker Testi ({MODEL_RERANKER}) BAŞARILI! (Endpoint: {r_url})")
                    print(f"  • Rerank JSON Anahtarları : {list(r_json.keys())}")
                    print(f"  • Rerank Sonuçları        : {json.dumps(r_json.get('results') or r_json.get('data'), ensure_ascii=False)}")
                    rerank_ok = True
                    break
            except Exception:
                pass
        if not rerank_ok:
            print(f"\n[4/4] Reranker Testi ({MODEL_RERANKER}) BAŞARISIZ: hiçbir rerank adresinden cevap alınamadı.")
            raise SystemExit(1)

    print("\n" + "=" * 76)
    print(f"TÜM EVREN API TESTLERİ TAMAMLANDI! (HNSW İNDEKS BOYUTU: {dim})")
    print("=" * 76)
    return dim


if __name__ == "__main__":
    test_evren_models()
