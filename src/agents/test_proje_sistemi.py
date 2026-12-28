"""
Proje sistemi testi (LLM'siz).

ProjectStore'un kimlik, otomatik ad, ad değiştirme, kutucuk özeti, eski projelerin özetinin
geri doldurulması ve silme davranışını geçici bir klasörde sınar.

Çalıştırma:  python -m src.agents.test_proje_sistemi
"""

from __future__ import annotations

import os as _ortam

_ortam.environ.setdefault("VARSAYILAN_KUTUPHANE", "odtu")  # sorular ve beklenen maddeler bu kütüphaneye göre yazılmıştır

import json
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.library.profil import kisalt  # noqa: E402
from src.library.runtime import varsayilan_kutuphane  # noqa: E402
from app.projects import OVERVIEW_VERSION, ProjectNotFound, ProjectStore, build_overview  # noqa: E402

RESULTS: list[tuple[str, bool]] = []


def check(name: str, ok: bool) -> None:
    RESULTS.append((name, bool(ok)))
    print(f"[{'OK' if ok else 'HATA'}] {name}")


def ver(no: int, instr: str) -> dict:
    return {"version_no": no, "version_label": f"v{no}", "madde_id": "madde:x", "user_instruction": instr, "draft_text": "..."}


def snapshot(edits: int = 0, approved: bool = False, queue: list | None = None, impact: int = 0, idx: int | None = None) -> dict:
    stack = [ver(0, "Orijinal")] + [ver(i, f"Komut {i}") for i in range(1, edits + 1)]
    return {
        "primary_madde_id": "madde:x",
        "selected_mevzuat_id": "doc:x",
        "primary_approved": approved,
        "version_stacks": {"madde:x": stack},
        "active_version_index": {"madde:x": edits if idx is None else idx},
        "cached_contexts": {"madde:x": {"impact_analysis": {"total_affected_count": impact}}},
        "cascade_queue": queue or [],
    }


def test_sohbetten_proje_hatasi() -> None:
    """
    Sohbetten proje açılırken ilk taslak adımı hata verirse (LLM geçersiz yanıt):
    boş proje kalmamalı, önceden açık olan proje geri gelmeli, sohbetteki öneri işaretlenmemeli.
    Gerçek çalışma alanı geçici bir kullanıcı klasöründe kurulur; uç nokta fonksiyonu doğrudan çağrılır.
    """
    import app.user_sessions as us
    from app.api import deps, schemas
    from app.api.routers import chat as chat_api
    from fastapi import HTTPException  # noqa: F401

    with tempfile.TemporaryDirectory() as tmp:
        old_dir = us.USERS_DATA_DIR
        us.USERS_DATA_DIR = Path(tmp)
        try:
            ws = deps.registry.get({"id": 990001, "email": "test@example.com", "full_name": "Test", "role": "kullanici"})
            # Önceden açık bir proje: belge seçilmiş
            ws.new_project()
            ws.session.select_document("mevzuat:odtu_lisans_yonetmeligi")
            ws.autosave()
            before = ws.current_project_id
            conv = ws.new_conversation("Ek sınav başvurusunu elektronik ortama taşısak?")
            conv["messages"] = [
                {"role": "user", "content": "Ek sınav başvurusunu elektronik ortama taşısak?"},
                {"role": "assistant", "content": "...", "proposal": {
                    "madde_id": "madde:odtu_lisans_m35", "mevzuat_id": "mevzuat:odtu_lisans_yonetmeligi",
                    "talimat": "Başvuruların elektronik ortamda yapılabileceğini ekle."}},
            ]
            ws.save_conversation(conv)

            def boom(*_a, **_k):
                raise RuntimeError("EvrenLLMClient: geçersiz yanıt")
            ws.orchestrator.process_turn = boom
            req = schemas.ChatStartDraftRequest(conversation_id=conv["conversation_id"], message_index=1)
            try:
                chat_api.post_chat_start_draft(req, ws)
                check("sohbetten proje: LLM hatası kullanıcıya iletilir", False)
            except RuntimeError:
                check("sohbetten proje: LLM hatası kullanıcıya iletilir", True)
            ids = [p["project_id"] for p in ws.list_projects()]
            check("sohbetten proje: hata sonrası boş proje kalmıyor", ids == [before])
            check("sohbetten proje: önceden açık proje geri yüklenir",
                  ws.current_project_id == before and ws.session.selected_mevzuat_id == "mevzuat:odtu_lisans_yonetmeligi")
            msg = ws.get_conversation(conv["conversation_id"])["messages"][1]
            check("sohbetten proje: öneri 'projede açıldı' diye işaretlenmez", not msg.get("project_id") and not msg.get("status"))
            # Önceden açık proje yoksa masa boş kalır
            ws.reset()
            ws.orchestrator.process_turn = boom
            try:
                chat_api.post_chat_start_draft(req, ws)
            except RuntimeError:
                pass
            check("sohbetten proje: önceki proje yoksa masa boş, yeni proje yok",
                  ws.current_project_id is None and [p["project_id"] for p in ws.list_projects()] == [before])
        finally:
            us.USERS_DATA_DIR = old_dir


def test_calisma_alani_atma() -> None:
    """
    Çıkışta ve uzun süre kullanılmayınca çalışma alanı bellekten atılır; ama masa meşgulken ya da
    arka planda LLM işi sürerken atılmaz. Atılmadan önce açık proje kaydedilir.
    """
    import app.user_sessions as us
    from app.api import deps

    reg = deps.registry
    user = {"id": 990002, "email": "atma@example.com", "full_name": "Atma Test", "role": "kullanici"}
    with tempfile.TemporaryDirectory() as tmp:
        old_dir = us.USERS_DATA_DIR
        us.USERS_DATA_DIR = Path(tmp)
        try:
            ws = reg.get(user)
            ws.new_project()
            ws.session.select_document("mevzuat:odtu_lisans_yonetmeligi")
            pid = None

            # Masa kilitliyken atılmaz
            ws.lock.acquire()
            check("atma: masa meşgulken çalışma alanı atılmaz", reg.release(user["id"]) is False and reg.get(user) is ws)
            ws.lock.release()
            # Arka planda sohbet cevabı / ön eleme sürerken atılmaz
            ws.begin_chat("sohbet_x")
            check("atma: sohbet cevabı sürerken atılmaz", reg.release(user["id"]) is False)
            ws.end_chat("sohbet_x")
            ws.triage_running = True
            check("atma: ön eleme sürerken atılmaz", reg.release(user["id"]) is False)
            ws.triage_running = False

            # Boştayken atılır; açık proje kaydedilmiş olur
            check("atma: boştaki çalışma alanı çıkışta atılır", reg.release(user["id"]) is True)
            pid = ws.current_project_id
            check("atma: atılmadan önce açık proje kaydedilir",
                  bool(pid) and any(p["project_id"] == pid for p in ws.projects.list()))
            ws2 = reg.get(user)
            check("atma: sonraki istekte yeni çalışma alanı kurulur", ws2 is not ws)

            # Uzun süre istek gelmeyen çalışma alanı, başka bir kullanıcının isteğinde taranıp atılır
            other = {"id": 990003, "email": "diger@example.com", "full_name": "Diğer", "role": "kullanici"}
            ws2.last_seen -= us.WORKSPACE_IDLE_SEC + 1
            reg._last_sweep -= us.WORKSPACE_SWEEP_EVERY_SEC + 1
            reg.get(other)
            check("atma: uzun süre kullanılmayan çalışma alanı taramada atılır", reg.get(user) is not ws2)
            reg.release(other["id"])

            # Sohbet sınırı: aynı anda gelen çok sayıda istekten yalnızca sınır kadarı kabul edilir
            import threading as _th
            ws3 = reg.get(user)
            barrier, results = _th.Barrier(20), []
            def ask(i: int) -> None:
                barrier.wait()
                results.append(ws3.begin_chat(f"sohbet_{i}", max_active=2))
            threads = [_th.Thread(target=ask, args=(i,)) for i in range(20)]
            for t in threads:
                t.start()
            for t in threads:
                t.join()
            check("sohbet sınırı: eşzamanlı 20 istekten tam 2'si kabul edilir",
                  results.count("ok") == 2 and results.count("limit") == 18)
            check("sohbet sınırı: aynı sohbete ikinci cevap 'busy' döner",
                  ws3.begin_chat(next(iter(ws3.chats_in_progress))) == "busy")
            for cid in list(ws3.chats_in_progress):
                ws3.end_chat(cid)
        finally:
            reg.release(user["id"])
            us.USERS_DATA_DIR = old_dir


def main() -> int:
    with tempfile.TemporaryDirectory() as tmp:
        store = ProjectStore(Path(tmp))

        # --- Kimlik ve otomatik ad ---
        a = store.create()
        b = store.create(name="Benim projem")
        check("kimlikler sıralı (P-0001, P-0002)", a["project_id"] == "P-0001" and b["project_id"] == "P-0002")
        check("ad verilmeyen proje otomatik adlı", a["auto_name"] is True and b["auto_name"] is False)
        check("yeni projenin özeti var", (a.get("overview") or {}).get("v") == OVERVIEW_VERSION)

        # --- Kısa ad ---
        check(
            "kurum adı kısaltılıyor",
            kisalt("Orta Doğu Teknik Üniversitesi Lisans Eğitim-Öğretim Yönetmeliği — Madde 28", varsayilan_kutuphane().doc_loader)
            == "ODTÜ Lisans Eğitim-Öğretim Yönetmeliği — Madde 28",
        )
        check("başka belge adı değişmiyor", kisalt("2547 Sayılı Kanun — Madde 44", varsayilan_kutuphane().doc_loader) == "2547 Sayılı Kanun — Madde 44")

        # --- Özet ---
        o = build_overview(snapshot(edits=3, impact=2, idx=2))
        check("düzenleme sayısı etkin sürüme göre (geri alınan sayılmaz)", o["edit_count"] == 2)
        check("ilk değişiklik komutu özetleniyor", o["first_change"] == "Komut 1")
        check("etki sayısı", o["impact_count"] == 2)
        q = [{"status": "ONAYLANDI"}, {"status": "ONAYLANMADI"}, {"status": "BEKLIYOR"}, {"status": "DUZENLENIYOR"}]
        o = build_overview(snapshot(edits=1, approved=True, queue=q))
        check(
            "bağlı madde sayıları",
            (o["linked_total"], o["linked_approved"], o["linked_rejected"], o["linked_pending"]) == (4, 1, 1, 2),
        )
        long = build_overview({**snapshot(edits=1), "version_stacks": {"madde:x": [ver(0, ""), ver(1, "x" * 400)]}})
        check("uzun komut kırpılıyor", len(long["first_change"]) <= 180 and long["first_change"].endswith("…"))
        empty = build_overview({})
        check("boş projede özet güvenli", empty["has_document"] is False and empty["edit_count"] == 0)

        # --- Kayıtta özet ve otomatik ad ---
        store.save_state("P-0001", {"snapshot": snapshot(edits=1, impact=3)}, name="ODTÜ Lisans — Madde 35", auto_label="ODTÜ Lisans — Madde 35", stage=4)
        p1 = store.get("P-0001")
        check("kayıtta özet güncelleniyor", p1["overview"]["edit_count"] == 1 and p1["overview"]["impact_count"] == 3)
        check("otomatik ad özete yazılıyor", p1["overview"]["auto_label"] == "ODTÜ Lisans — Madde 35")

        # --- Ad değiştirme ---
        store.rename("P-0001", "  Ek sınav   elektronik başvuru ")
        p1 = store.get("P-0001")
        check("ad değişiyor ve boşluklar sadeleşiyor", p1["name"] == "Ek sınav elektronik başvuru" and p1["auto_name"] is False)
        store.save_state("P-0001", {"snapshot": snapshot(edits=2)}, auto_label="ODTÜ Lisans — Madde 35")
        check("kullanıcının verdiği ad kayıtta ezilmiyor", store.get("P-0001")["name"] == "Ek sınav elektronik başvuru")
        store.rename("P-0001", "   ")
        p1 = store.get("P-0001")
        check("boş ad otomatik ada döndürüyor", p1["name"] == "ODTÜ Lisans — Madde 35" and p1["auto_name"] is True)
        try:
            store.rename("P-9999", "x")
            check("olmayan proje yeniden adlandırılamıyor", False)
        except ProjectNotFound:
            check("olmayan proje yeniden adlandırılamıyor", True)

        # --- Eski projelerin geri doldurulması (veri korunur, sıra bozulmaz) ---
        old_dir = store.root / "P-0003"
        old_dir.mkdir()
        old_raw = {
            "project_id": "P-0003",
            "name": "Orta Doğu Teknik Üniversitesi Çift Ana Dal Programı Yönergesi — Madde 7",
            "auto_name": True,
            "origin": "Yeni proje",
            "created_at": "30.11.2026 10:00",
            "updated_at": "30.11.2026 10:00",
            "summary": "",
            "stage": 6,
            "state": {"snapshot": snapshot(edits=1, approved=True, queue=[{"status": "ONAYLANMADI"}]), "chat_history": [{"x": 1}]},
        }
        (old_dir / "proje.json").write_text(json.dumps(old_raw, ensure_ascii=False), encoding="utf-8")
        os.utime(old_dir / "proje.json", (1_000_000_000, 1_000_000_000))  # en eski proje
        listed = store.list()
        ids = [x["project_id"] for x in listed]
        old = next(x for x in listed if x["project_id"] == "P-0003")
        check("eski projeye özet eklendi", (old.get("overview") or {}).get("linked_rejected") == 1)
        check("eski projenin otomatik adı saklandı", old["overview"]["auto_label"] == old["name"])
        check("geri doldurma liste sırasını bozmadı", ids[-1] == "P-0003")
        disk = json.loads((old_dir / "proje.json").read_text(encoding="utf-8"))
        check(
            "eski projenin çalışma durumu korundu",
            disk["state"] == old_raw["state"] and disk["updated_at"] == old_raw["updated_at"] and disk["stage"] == 6,
        )
        check("geri doldurmada dosya zamanı korunuyor", os.path.getmtime(old_dir / "proje.json") == 1_000_000_000)

        # Kullanıcının verdiği ad geri doldurmada değişmez
        (old_dir / "proje.json").write_text(
            json.dumps({**old_raw, "auto_name": False, "name": "Orta Doğu Teknik Üniversitesi notu"}, ensure_ascii=False),
            encoding="utf-8",
        )
        store.list()
        check("kullanıcı adı geri doldurmada değişmiyor", store.get("P-0003")["name"] == "Orta Doğu Teknik Üniversitesi notu")

        # --- Silme ---
        store.delete("P-0002")
        st = store.status("P-0002")
        check("silinen proje 'silindi' olarak görünüyor", st["exists"] is False and st["deleted"] is True)
        check("silinen kimlik tekrar verilmiyor", store.create()["project_id"] == "P-0004")
        try:
            store.get("../x")
            check("geçersiz kimlik reddediliyor", False)
        except ProjectNotFound:
            check("geçersiz kimlik reddediliyor", True)

        # --- Başarısız yeni projenin iz bırakmadan kaldırılması ---
        e = store.create()
        store.discard(e["project_id"])
        st = store.status(e["project_id"])
        check("discard: proje yok ve 'silindi' kaydı bırakılmıyor", st["exists"] is False and st["deleted"] is False)
        check("discard: kimlik tekrar verilmiyor", store.create()["project_id"] != e["project_id"])

    test_sohbetten_proje_hatasi()
    test_calisma_alani_atma()

    failed = [n for n, ok in RESULTS if not ok]
    print(f"\n{len(RESULTS) - len(failed)}/{len(RESULTS)} kontrol geçti.")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
