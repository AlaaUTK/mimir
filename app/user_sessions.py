"""
Mimir — Çok Kullanıcılı Çalışma Alanı Yöneticisi (app/user_sessions.py).

Her kullanıcı kendi çalışma alanında çalışır; kullanıcılar birbirinin taslağını göremez ve ezemez.
Bu modülde:
  - Her kullanıcının kendi `UserWorkspace` nesnesi vardır: kendi orkestratörü, versiyon yığını,
    sohbet/işlem kayıtları, kilidi ve `data/users/<kullanıcı_id>/` altında kendi klasörü.
  - Kullanıcı bir mevzuat kütüphanesi seçer; masa, projeler ve sohbetler o kütüphaneyle çalışır. Yüklü
    kütüphaneler (belgeler, atıf grafı, arama motoru) salt okunurdur ve kullanıcılar arasında paylaşılır.
  - Kilit kullanıcı başınadır; bir kullanıcının uzun LLM çağrısı diğer kullanıcıları bekletmez.
  - Proje sistemi (app/projects.py): her proje açılışta kalıcı bir kimlik alır (P-0001 …) ve her
    işlemden sonra `projects/<kimlik>/proje.json` dosyasına otomatik yazılır. Her girişte masa BOŞ
    başlar; kullanıcı Projeler sayfasından bir projeye devam eder ya da yeni proje açar.
"""

from __future__ import annotations

from datetime import datetime
import json
import logging
from pathlib import Path
import re
import threading
import time
from typing import Any, Callable, Dict, List, Optional

from app.auth import OGRENCI, SESSION_TTL_HOURS
from app.components.graph_view import build_legislation_graph_data
from app.components.pdf_diff_viewer import serialize_comparison_view_for_api
from app.projects import ProjectNotFound, ProjectStore
from src.library.profil import kisalt
from src.agents.chat_agent import MevzuatChatAgent
from src.agents.llm_client import EvrenLLMClient
from src.agents.session_state import DraftSessionManager
from src.agents.stateful_orchestrator import StatefulMevzuatOrchestrator
from src.library.build import IslemYoneticisi
from src.library.runtime import Kutuphane, yukleyici
from src.library.store import KutuphaneHatasi, KutuphaneYok
from src.dilekce.depo import DilekceDeposu
from src.dilekce.sohbet import OGRENCI_KIPI
from src.sartname.store import SartnameStore

logger = logging.getLogger("mevzuat.workspace")

PROJECT_ROOT = Path(__file__).resolve().parents[1]
USERS_DATA_DIR = PROJECT_ROOT / "data" / "users"
# Ekranda gösterilen ve bellekte tutulan en fazla işlem kaydı (dosyada tamamı durur)
MAX_LOGS_IN_MEMORY = 500
# Bu kadar süre hiç istek gelmeyen çalışma alanı bellekten atılır. Oturum süresiyle aynıdır: o
# noktada oturum zaten bitmiştir ve yeni giriş masayı her durumda sıfırlar, kullanıcı fark görmez.
WORKSPACE_IDLE_SEC = SESSION_TTL_HOURS * 3600
WORKSPACE_SWEEP_EVERY_SEC = 600  # boştaki çalışma alanı taraması en fazla bu sıklıkla yapılır

_TR_ASCII = str.maketrans("çğıöşüÇĞİÖŞÜ", "cgiosuCGIOSU")


class UserWorkspace:
    """Tek bir kullanıcıya ait tüm oturum durumu ve işlemleri."""

    def __init__(
        self,
        user: Dict[str, Any],
        kutuphane_al: Callable[[Dict[str, Any], Optional[str]], Kutuphane],
    ) -> None:
        self.user = user
        self._kutuphane_al = kutuphane_al
        self.lock = threading.Lock()
        # Sohbet dosyaları için ayrı kilit: uzun sohbet cevabı beklenirken masa kilitlenmesin
        self.chat_lock = threading.Lock()
        self.base_dir = USERS_DATA_DIR / str(user["id"])
        self.exports_dir = self.base_dir / "exports"
        self.chats_dir = self.base_dir / "chats"
        # İşlem geçmişi kullanıcıya aittir ve diskte tutulur (sunucu yeniden başlasa da silinmez).
        # Her satır bir JSON kaydıdır; yeni kayıt dosyanın sonuna eklenir.
        self.logs_path = self.base_dir / "islem_gecmisi.jsonl"
        # "Geçmişi temizle" kayıtları silmez; bu kimliğe kadar olan kayıtlar yalnızca ekrandan gizlenir
        self.logs_hidden_path = self.base_dir / "islem_gecmisi_gizleme.json"
        # İşlem kaydı ekleme kilidi: masa (ws.lock) dışında çalışan sohbet de kayıt yazar
        self.log_lock = threading.Lock()
        self._next_log_id = 1
        self._logs_hidden_up_to = 0
        # Cevabı beklenen sohbetler; aynı sohbete ikinci mesaj, ilki bitmeden kabul edilmez
        self.chats_in_progress: set[str] = set()
        # Yeni giriş çalışma alanı meşgulken geldiyse, masa ilk boşaldığında sıfırlanır
        self.fresh_pending = False
        # Son istek zamanı: uzun süre kullanılmayan çalışma alanı bellekten atılır (WorkspaceRegistry)
        self.last_seen = time.monotonic()
        for d in (self.exports_dir, self.chats_dir):
            d.mkdir(parents=True, exist_ok=True)

        # LLM istemcisi kullanıcı başına ayrıdır (gecikme metrikleri kullanıcılar arasında karışmasın)
        self._llm = EvrenLLMClient()
        self._chat_llm = EvrenLLMClient()
        self._chat_agents: Dict[tuple, MevzuatChatAgent] = {}
        self.tercih_path = self.base_dir / "tercihler.json"
        self._baglan(self._tercih_edilen_kutuphane())
        # Not: chat_history masanın komut geçmişidir; Mevzuat Sohbeti konuşmaları chats/ klasöründe tutulur
        self.chat_history: List[Dict[str, Any]] = []
        self.audit_logs: List[Dict[str, Any]] = []
        self.last_turn_result: Optional[Dict[str, Any]] = None
        self.pending_adaptation_madde_id: Optional[str] = None
        self.adapting_cascade_ids: set[str] = set()
        self.triage_running: bool = False  # domino ön elemesi (LLM) sürüyor mu
        self.peer_search_running: bool = False  # eş madde taraması (LLM) sürüyor mu
        self.review_drafting: bool = False  # son kontrol düzeltme taslağı (LLM) yazılıyor mu
        self.review_prefetching: set = set()  # toplu düzenlemede arka planda önceden yazılan maddeler
        # Çalışma alanındaki oturum her değiştiğinde (taslağa devam, kayıt yükleme, sıfırlama) artar.
        # Kilit dışında süren LLM çağrısının sonucu, bu sayı değiştiyse yeni oturuma yazılmaz.
        self.session_epoch: int = 0
        # Projeler: her proje kalıcı bir kimlik alır (P-0001 …); açık projenin kimliği ve kaynağı
        self.projects = ProjectStore(self.base_dir)
        # Yüklenen şartnameler; kendi kilidi vardır, masa kilidini beklemez
        self.sartname = SartnameStore(self.base_dir / "sartnameler")
        # Öğrencinin dilekçeleri; aynı anda tek taslak yazılır
        self.dilekceler = DilekceDeposu(self.base_dir / "dilekceler")
        self.dilekce_llm = EvrenLLMClient()
        self.dilekce_kilidi = threading.Lock()
        self.current_project_id: Optional[str] = None
        self.project_origin: str = "Yeni proje"
        self.audit_logs = self._load_logs()
        self._sweep_orphan_exports()

    # ------------------------------------------------------------------
    # Mevzuat kütüphanesi
    # ------------------------------------------------------------------
    def _tercih_edilen_kutuphane(self) -> Kutuphane:
        """Kullanıcının son seçtiği kütüphane; yoksa ya da artık kullanılamıyorsa ana kütüphane."""
        try:
            secim = json.loads(self.tercih_path.read_text(encoding="utf-8")).get("kutuphane")
            return self._kutuphane_al(self.user, secim)
        except (OSError, ValueError):  # KutuphaneHatasi da ValueError'dır
            return self._kutuphane_al(self.user, None)

    def _baglan(self, kutuphane: Kutuphane) -> None:
        """Masayı bir kütüphaneye bağlar; masadaki oturum boş başlar."""
        self.kutuphane = kutuphane
        self.orchestrator = StatefulMevzuatOrchestrator(
            session_manager=DraftSessionManager(doc_loader=kutuphane.doc_loader, exports_dir=self.exports_dir),
            llm_client=self._llm,
            retriever=kutuphane.retriever,
        )

    def _kutuphaneyi_yenile(self, kimlik: Optional[str] = None) -> None:
        """
        Boş masada çağrılır: istenen kütüphanenin yayındaki sürümüne geçer. Kütüphane bu arada yeniden
        işlendiyse yeni sürüm bağlanır; silindiyse ya da erişim kalktıysa ana kütüphaneye dönülür.
        """
        try:
            k = self._kutuphane_al(self.user, kimlik or self.kutuphane.id)
        except KutuphaneHatasi:
            if kimlik:
                raise
            k = self._kutuphane_al(self.user, None)
        if k is not self.kutuphane:
            self._baglan(k)

    def kutuphane_sec(self, kimlik: str) -> None:
        """Çalışılan kütüphaneyi değiştirir; açık proje kaydedilir ve masa boş açılır."""
        self._kutuphane_al(self.user, kimlik)  # erişim ve hazır olma denetimi; hata varsa açık iş bozulmaz
        self.autosave()
        self.reset()
        self._kutuphaneyi_yenile(kimlik)
        self.tercih_path.write_text(json.dumps({"kutuphane": kimlik}), encoding="utf-8")

    @property
    def chat_agent(self) -> MevzuatChatAgent:
        """Seçili kütüphanenin sohbet ajanı."""
        return self._chat_agent(self.kutuphane)

    def chat_agent_for(self, conv: Dict[str, Any]) -> MevzuatChatAgent:
        """Sohbetin açıldığı kütüphanenin ajanı: sohbet, sonradan seçilen kütüphaneden etkilenmez."""
        kimlik = conv.get("kutuphane")
        return self.chat_agent if not kimlik else self._chat_agent(self._kutuphane_al(self.user, kimlik))

    def _chat_agent(self, k: Kutuphane) -> MevzuatChatAgent:
        with self.chat_lock:
            ogrenci = self.user.get("role") == OGRENCI
            anahtar = (k.id, k.surum, ogrenci)
            if anahtar not in self._chat_agents:
                # Aynı kütüphanenin eski sürümü bırakılır (bellekte kalmasın)
                self._chat_agents = {a: v for a, v in self._chat_agents.items() if a[0] != k.id}
                self._chat_agents[anahtar] = MevzuatChatAgent(
                    retriever=k.retriever, llm_client=self._chat_llm, kip=OGRENCI_KIPI if ogrenci else None
                )
            return self._chat_agents[anahtar]

    # ------------------------------------------------------------------
    # Çıktı klasörü temizliği
    # ------------------------------------------------------------------
    def _sweep_orphan_exports(self) -> None:
        """
        Hiçbir projeye ait olmayan Word/PDF çıktılarını siler (silinmiş projelerden kalan dosyalar).
        Çıktılar her zaman proje verisinden yeniden üretilebildiği için kayıp olmaz ve klasör sınırsız
        büyümez. Çalışma alanı oluşurken açık bir çalışma olmadığından yalnızca kayıtlı projelerin
        etiketleri korunur.
        """
        try:
            tags = self.projects.export_tags()
            removed = 0
            for f in self.exports_dir.iterdir():
                if f.is_file() and f.suffix.lower() in (".docx", ".pdf") and not any(t in f.name for t in tags):
                    f.unlink()
                    removed += 1
            if removed:
                logger.info("Kullanıcı %s: projesiz %d çıktı dosyası silindi", self.user.get("id"), removed)
        except OSError:
            logger.exception("Çıktı klasörü temizlenemedi (kullanıcı %s)", self.user.get("id"))

    def _remove_exports_with_tag(self, tag: Optional[str]) -> None:
        if not tag:
            return
        for f in self.exports_dir.glob(f"*{tag}*"):
            try:
                f.unlink()
            except OSError:
                logger.warning("Çıktı dosyası silinemedi: %s", f.name)

    def resolve_export(self, filename: str) -> Optional[Path]:
        """
        İndirilecek dosyayı hazırlar: çıktılar güncel değilse şimdi üretilir (her kararda değil,
        yalnızca indirmede). Kilitli dosya yüzünden farklı adla kaydedildiyse gerçek ad kullanılır.
        """
        safe = Path(filename).name  # dizin gezinmesine (../) karşı koruma
        session = self.session
        current = {Path(p).name for p in (session.consolidated_docx_path, session.comparison_pdf_path) if p}
        for d in session.modified_document_exports:
            current |= {n for n in (d.get("full_docx_filename"), d.get("updated_pdf_filename")) if n}
        if safe in current:
            if session.exports_dirty:
                session.ensure_exports()
                self.autosave()  # "çıktılar güncel" bilgisi projeye yazılsın; tekrar açılışta yeniden üretilmez
            safe = session.resolve_export_name(safe)
        path = self.exports_dir / safe
        return path if path.exists() else None

    # ------------------------------------------------------------------
    # İşlem geçmişi (kalıcı, kullanıcıya özel)
    # ------------------------------------------------------------------
    def _load_logs(self) -> List[Dict[str, Any]]:
        """
        Diskteki işlem geçmişini yükler; en yeni kayıt en başta olacak şekilde döndürür.
        Ekrandan gizlenmiş kayıtlar dosyada kalır ama listeye alınmaz. Kayıt kimlik sayacı
        dosyadaki TÜM kayıtlardan hesaplanır; böylece gizlemeden sonra kimlikler baştan başlamaz.
        """
        self._logs_hidden_up_to = 0
        if self.logs_hidden_path.exists():
            try:
                self._logs_hidden_up_to = int(
                    json.loads(self.logs_hidden_path.read_text(encoding="utf-8")).get("hidden_up_to_id", 0)
                )
            except (OSError, ValueError, json.JSONDecodeError):
                logger.warning("Geçmiş gizleme dosyası okunamadı (kullanıcı %s)", self.user.get("id"))
        if not self.logs_path.exists():
            self._next_log_id = max(1, self._logs_hidden_up_to + 1)
            return []
        logs: List[Dict[str, Any]] = []
        try:
            for line in self.logs_path.read_text(encoding="utf-8").splitlines():
                line = line.strip()
                if not line:
                    continue
                try:
                    logs.append(json.loads(line))
                except json.JSONDecodeError:
                    logger.warning("İşlem geçmişinde bozuk satır atlandı (kullanıcı %s)", self.user.get("id"))
        except OSError:
            logger.exception("İşlem geçmişi okunamadı (kullanıcı %s)", self.user.get("id"))
        max_id = max((int(log.get("id", 0) or 0) for log in logs), default=0)
        self._next_log_id = max(max_id, self._logs_hidden_up_to) + 1
        logs = [log for log in logs if int(log.get("id", 0) or 0) > self._logs_hidden_up_to]
        logs.reverse()
        return logs[:MAX_LOGS_IN_MEMORY]

    def add_log(self, entry: Dict[str, Any]) -> Dict[str, Any]:
        """Kayda kimlik verir, bellekteki listeye ve kalıcı dosyaya ekler (iş parçacığı güvenli)."""
        with self.log_lock:
            entry = {"id": self._next_log_id, **entry}
            self._next_log_id += 1
            self.audit_logs.insert(0, entry)
            del self.audit_logs[MAX_LOGS_IN_MEMORY:]
            self._append_logs([entry])  # kalıcı geçmiş: sunucu yeniden başlasa da kaybolmaz
        return entry

    def _append_logs(self, entries: List[Dict[str, Any]]) -> None:
        """Kayıtları dosyanın sonuna ekler (eskiden yeniye sırayla)."""
        if not entries:
            return
        try:
            with self.logs_path.open("a", encoding="utf-8") as fh:
                for entry in entries:
                    fh.write(json.dumps(entry, ensure_ascii=False, default=str) + "\n")
        except OSError:  # Kayıt yazılamasa da kullanıcının işlemi kesilmemeli
            logger.exception("İşlem geçmişi yazılamadı (kullanıcı %s)", self.user.get("id"))

    @property
    def session(self) -> DraftSessionManager:
        return self.orchestrator.session

    # ------------------------------------------------------------------
    # Projeler
    # Her proje açılışta kalıcı bir kimlik alır (P-0001, P-0002, …) ve her işlemden sonra
    # kendi klasörüne otomatik yazılır. Kullanıcı silmedikçe hiçbir proje kaybolmaz.
    # ------------------------------------------------------------------
    def _payload(self) -> Dict[str, Any]:
        return {
            "snapshot": self.session.export_session_snapshot(),
            "chat_history": self.chat_history,
            "last_turn_result": self.serialize_turn_result(self.last_turn_result),
        }

    def work_stage(self) -> int:
        """
        Açık projenin ilerleme aşaması:
          0 → henüz değişiklik üretilmedi, 4 → en az bir değişiklik üretildi,
          5 → ana madde onaylandı, 6 → bağlı maddeler dahil tüm kararlar verildi.
        """
        session = self.session
        if session.is_all_cascade_completed():
            return 6
        if session.primary_approved:
            return 5
        if any(len(stack) > 1 for stack in session.version_stacks.values()) or session.package_decisions:
            return 4
        return 0

    def _primary_label(self) -> str:
        p_id = self.session.primary_madde_id or self.session.active_madde_id or self.session.preselected_madde_id
        p_doc = self.session.doc_loader.get_article(p_id) if p_id else None
        if p_doc:
            return kisalt(f"{p_doc.get('mevzuat_adi', '')} — {p_doc.get('madde_no', '')}".strip(" —"), self.session.doc_loader)
        # Henüz madde seçilmediyse seçili belgenin adı (madde seçilince madde adına güncellenir)
        doc_id = self.session.selected_mevzuat_id
        if doc_id:
            for d in self.session.doc_loader.list_all_documents():
                if d.get("mevzuat_id") == doc_id:
                    return kisalt(d.get("mevzuat_adi", ""), self.session.doc_loader)
        return ""

    def _has_work(self) -> bool:
        s = self.session
        return bool(s.active_madde_id or s.primary_madde_id or s.preselected_madde_id or s.selected_mevzuat_id)

    def new_project(
        self, origin: str = "Yeni proje", conversation_id: Optional[str] = None, lazy: bool = False,
        kutuphane: Optional[str] = None,
    ) -> Optional[Dict[str, Any]]:
        """
        Açık projeyi kaydeder, masayı boşaltır ve yeni bir proje başlatır.
        lazy=True: proje kimliği hemen verilmez; ilk iş yapıldığında (belge/madde seçimi) autosave
        projeyi oluşturur. Böylece "Yeni proje"ye basıp vazgeçmek boş proje bırakmaz.
        kutuphane verilirse proje o kütüphanede açılır (ör. başka kütüphanede başlamış sohbetten).
        """
        self.autosave()
        self.reset()
        if kutuphane:
            self._kutuphaneyi_yenile(kutuphane)
        self.project_origin = origin
        if lazy:
            return None
        info = self.projects.create(origin=origin, conversation_id=conversation_id, kutuphane=self.kutuphane.ozet())
        self.current_project_id = info["project_id"]
        return info

    def autosave(self) -> None:
        """
        Her değişiklikten sonra çağrılır; açık projenin durumunu kendi klasörüne yazar.
        Proje açılmadan iş başlatıldıysa (ör. Kütüphane'den "Bu belgede çalış") o anda yeni kimlikli
        bir proje açılır. Boş masa (giriş sonrası) proje olarak saklanmaz.
        """
        try:
            if not self.current_project_id:
                if not self._has_work():
                    return
                self.current_project_id = self.projects.create(
                    origin=self.project_origin, kutuphane=self.kutuphane.ozet()
                )["project_id"]
            label = self._primary_label()
            meta: Dict[str, Any] = {"stage": self.work_stage(), "auto_label": label}
            if label:
                # Kullanıcı adı değiştirmediyse (otomatik ad) proje adı ana maddeye göre güncellenir
                current = self.projects.get(self.current_project_id)
                if current.get("auto_name", True):
                    meta["name"] = label
            self.projects.save_state(self.current_project_id, self._payload(), **meta)
        except ProjectNotFound:
            # Proje başka bir sekmeden silindiyse açık iş artık hiçbir projeye yazılmaz
            self.current_project_id = None
        except Exception:  # Otomatik kayıt başarısız olsa da kullanıcının işlemi kesilmemeli
            logger.exception("Proje kaydedilemedi (kullanıcı %s)", self.user.get("id"))

    def list_projects(self) -> List[Dict[str, Any]]:
        items = self.projects.list()
        for item in items:
            item["is_current"] = item.get("project_id") == self.current_project_id
            item["completed"] = int(item.get("stage") or 0) >= 6
        return items

    def open_project(self, project_id: str) -> Dict[str, Any]:
        """Projeyi kaldığı yerden açar. Yoksa / silindiyse ProjectNotFound."""
        raw = self.projects.get(project_id)  # önce var mı bak; yoksa açık iş bozulmasın
        hedef = (raw.get("kutuphane") or {}).get("id")
        if hedef:
            try:
                self._kutuphane_al(self.user, hedef)
            except KutuphaneHatasi as exc:
                ad = raw["kutuphane"].get("ad", "")
                raise KutuphaneHatasi(f"Bu proje “{ad}” kütüphanesinde açılmıştı; kütüphane artık kullanılamıyor.") from exc
        self.autosave()  # açık proje varsa son hali kendi klasörüne yazılsın
        state = raw.get("state") or {}
        self.session.reset_session()
        self._kutuphaneyi_yenile(hedef)
        self.session.load_session_snapshot(state.get("snapshot") or {})
        self.chat_history = list(state.get("chat_history") or [])
        self.pending_adaptation_madde_id = None
        self.adapting_cascade_ids.clear()
        self.triage_running = False
        self.peer_search_running = False
        self.review_drafting = False
        self.review_prefetching = set()
        self.session_epoch += 1
        self.current_project_id = raw["project_id"]
        self.project_origin = raw.get("origin", "Yeni proje")
        self.last_turn_result = {
            "turn_action": "PROJECT_OPENED",
            "status_message": f"{raw['project_id']} · {raw.get('name', '')} projesine kaldığınız yerden devam ediyorsunuz.",
            "comparison_view": self.session.get_active_comparison_view() if self.session.active_madde_id else None,
            "docx_path": self.session.consolidated_docx_path,
            "metrics": {"total_turn_latency_ms": 0.0},
        }
        return self.projects._summary(raw)  # noqa: SLF001

    def rename_project(self, project_id: str, name: str) -> Dict[str, Any]:
        """Projeye ad verir; boş ad otomatik ada (belge — madde) döndürür."""
        if project_id == self.current_project_id:
            self.autosave()  # açık projenin otomatik adı güncel olsun (boş ad ona döner)
        return self.projects.rename(project_id, name)

    def delete_project(self, project_id: str) -> None:
        tag = self.projects.export_tag_of(project_id)
        self.projects.delete(project_id)
        self._remove_exports_with_tag(tag)
        if project_id == self.current_project_id:
            # Açık proje silindiyse masa da temizlenir
            self.reset()

    def discard_new_project(self, project_id: str, previous_project_id: Optional[str]) -> None:
        """
        Yeni açılan proje ilk adımda başarısız olduysa (LLM hatası) boş proje bırakılmaz:
        proje kaldırılır ve kullanıcının önceden açık olan projesi geri yüklenir.
        """
        try:
            self.projects.discard(project_id)
        except Exception:  # temizlik başarısız olsa da asıl hata kullanıcıya iletilsin
            logger.exception("Başarısız proje kaldırılamadı: %s", project_id)
        self.current_project_id = None
        self.reset()
        if previous_project_id:
            try:
                self.open_project(previous_project_id)
                self.last_turn_result = None
            except ProjectNotFound:
                self.current_project_id = None

    def start_fresh(self) -> None:
        """Girişte çağrılır: açık proje kaydedilir ve masa boş açılır (proje seçilmemiş)."""
        self.autosave()
        self.reset()

    # ------------------------------------------------------------------
    # Mevzuat Sohbeti konuşmaları (kullanıcıya özel chats/ klasörü)
    # ------------------------------------------------------------------
    def _chat_path(self, conversation_id: str) -> Path:
        return self.chats_dir / f"{Path(conversation_id or '').name}.json"

    def new_conversation(self, first_message: str) -> Dict[str, Any]:
        now = datetime.now()
        title = re.sub(r"\s+", " ", first_message).strip()
        return {
            "conversation_id": f"sohbet_{now.strftime('%Y%m%d_%H%M%S_%f')}",
            "title": (title[:70] + "…") if len(title) > 70 else (title or "Yeni sohbet"),
            "created_at": now.strftime("%d.%m.%Y %H:%M"),
            "updated_at": now.strftime("%d.%m.%Y %H:%M"),
            "kutuphane": self.kutuphane.id,
            "kutuphane_adi": self.kutuphane.kisa_ad,
            "messages": [],
        }

    def list_conversations(self) -> List[Dict[str, Any]]:
        items: List[Dict[str, Any]] = []
        with self.chat_lock:
            files = sorted(self.chats_dir.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True)
            for fpath in files:
                try:
                    raw = json.loads(fpath.read_text(encoding="utf-8"))
                except Exception:
                    logger.warning("Bozuk sohbet dosyası atlandı: %s", fpath.name)
                    continue
                items.append(
                    {
                        "conversation_id": fpath.stem,
                        "title": raw.get("title", fpath.stem),
                        "updated_at": raw.get("updated_at", ""),
                        "message_count": len(raw.get("messages") or []),
                        # Cevabı hâlâ hazırlanan sohbet (kenar çubuğunda dönen işaret gösterilir)
                        "pending": fpath.stem in self.chats_in_progress,
                    }
                )
        return items

    def get_conversation(self, conversation_id: str) -> Optional[Dict[str, Any]]:
        fpath = self._chat_path(conversation_id)
        with self.chat_lock:
            if not fpath.exists():
                return None
            return json.loads(fpath.read_text(encoding="utf-8"))

    def save_conversation(self, conv: Dict[str, Any]) -> None:
        conv["updated_at"] = datetime.now().strftime("%d.%m.%Y %H:%M")
        fpath = self._chat_path(conv["conversation_id"])
        with self.chat_lock:
            tmp = fpath.with_suffix(".tmp")
            tmp.write_text(json.dumps(conv, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
            tmp.replace(fpath)

    def delete_conversation(self, conversation_id: str) -> None:
        fpath = self._chat_path(conversation_id)
        with self.chat_lock:
            if fpath.exists():
                fpath.unlink()

    # ------------------------------------------------------------------
    # Oturum sıfırlama ve kayıtlar
    # ------------------------------------------------------------------
    def reset(self) -> None:
        """Masayı boşaltır. Açık proje zaten kendi klasöründe kayıtlı olduğu için silinmez."""
        self.session.reset_session()
        self._kutuphaneyi_yenile()
        self.chat_history.clear()
        self.last_turn_result = None
        self.pending_adaptation_madde_id = None
        self.adapting_cascade_ids.clear()
        self.triage_running = False
        self.peer_search_running = False
        self.review_drafting = False
        self.review_prefetching = set()
        self.session_epoch += 1
        self.current_project_id = None
        self.project_origin = "Yeni proje"

    def record_chat(self, question: str, reply: Dict[str, Any], conversation_id: str) -> None:
        """Sohbet Asistanı soruları da kullanıcının işlem geçmişine yazılır."""
        sources = reply.get("kaynaklar") or []
        self.add_log(
            {
                "timestamp": datetime.now().strftime("%d.%m.%Y %H:%M:%S"),
                "user_email": self.user.get("email"),
                "user_query": f"[Sohbet] {question[:500]}",
                "turn_action": f"CHAT_{reply.get('niyet') or 'CEVAP'}",
                "target_madde_id": "-",
                "target_mevzuat": "-",
                "version_label": "-",
                "conflict_level": "UYUMLU",
                "ihlal_edilen_ust_norm": "Yok",
                "gerekce": (reply.get("content") or "")[:300],
                "impact_score": 0,
                "risk_level": "DUSUK",
                "docx_filename": None,
                "total_sec": round(float((reply.get("metrics") or {}).get("total_ms", 0.0)) / 1000.0, 2),
                "conversation_id": conversation_id,
                "source_count": len(sources),
            }
        )

    # ------------------------------------------------------------------
    # Sohbet mesajlarının güvenli eklenmesi
    # ------------------------------------------------------------------
    def begin_chat(self, conversation_id: str, max_active: Optional[int] = None) -> str:
        """
        Sohbet için cevap üretimi başlatır. Dönüş: "ok"; eşzamanlı cevap sınırı (max_active) doluysa
        "limit"; aynı sohbette süren bir cevap varsa "busy". Sınır kontrolü ve işaretleme aynı kilit
        altındadır; aynı anda gelen iki istek sınırı aşamaz.
        """
        with self.chat_lock:
            if max_active is not None and len(self.chats_in_progress) >= max_active:
                return "limit"
            if conversation_id in self.chats_in_progress:
                return "busy"
            self.chats_in_progress.add(conversation_id)
            return "ok"

    def end_chat(self, conversation_id: str) -> None:
        with self.chat_lock:
            self.chats_in_progress.discard(conversation_id)

    def has_background_work(self) -> bool:
        """Masa kilidi dışında süren bir LLM işi (sohbet cevabı, ön eleme, taslak…) var mı?"""
        with self.chat_lock:
            if self.chats_in_progress:
                return True
        return bool(
            self.triage_running or self.peer_search_running or self.review_drafting
            or self.review_prefetching or self.adapting_cascade_ids
        )

    def close_clients(self) -> None:
        """LLM istemcilerinin HTTP bağlantılarını kapatır (çalışma alanı bellekten atılırken)."""
        for client in (self._llm, self._chat_llm):
            try:
                if client is not None:
                    client.close()
            except Exception:  # noqa: BLE001 - kapatma hatası atmayı engellemesin
                logger.debug("LLM istemcisi kapatılamadı", exc_info=True)

    def append_chat_messages(self, base_conv: Dict[str, Any], new_messages: List[Dict[str, Any]]) -> Dict[str, Any]:
        """
        Mesajları sohbetin DİSKTEKİ son haline ekleyip kaydeder (okuma-ekleme-yazma tek kilit altında).
        Böylece cevap beklenirken sohbete eklenen mesajlar kaybolmaz.
        """
        fpath = self._chat_path(base_conv["conversation_id"])
        with self.chat_lock:
            conv = base_conv
            if fpath.exists():
                try:
                    conv = json.loads(fpath.read_text(encoding="utf-8"))
                except (OSError, json.JSONDecodeError):
                    logger.warning("Sohbet dosyası okunamadı, bellekteki kopya kullanılıyor: %s", fpath.name)
            conv.setdefault("messages", []).extend(new_messages)
            conv["updated_at"] = datetime.now().strftime("%d.%m.%Y %H:%M")
            tmp = fpath.with_suffix(".tmp")
            tmp.write_text(json.dumps(conv, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
            tmp.replace(fpath)
        return conv

    def _write_conv(self, fpath: Path, conv: Dict[str, Any]) -> None:
        conv["updated_at"] = datetime.now().strftime("%d.%m.%Y %H:%M")
        tmp = fpath.with_suffix(".tmp")
        tmp.write_text(json.dumps(conv, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
        tmp.replace(fpath)

    def finish_pending_question(self, conversation_id: str, pending_id: str, reply: Dict[str, Any]) -> Dict[str, Any]:
        """
        Soru gönderilir gönderilmez sohbete "bekleyen" olarak yazılır; cevap gelince bu fonksiyon
        sorunun bekleme işaretini kaldırıp cevabı sohbetin diskteki son haline ekler.
        """
        fpath = self._chat_path(conversation_id)
        with self.chat_lock:
            conv = json.loads(fpath.read_text(encoding="utf-8")) if fpath.exists() else {
                "conversation_id": conversation_id, "title": "Sohbet", "messages": []}
            for m in conv.setdefault("messages", []):
                if m.get("pending_id") == pending_id:
                    m.pop("pending_id", None)
            conv["messages"].append(reply)
            self._write_conv(fpath, conv)
        return conv

    def drop_pending_question(self, conversation_id: str, pending_id: str) -> None:
        """Cevap üretilemezse bekleyen soru sohbetten geri alınır; sohbet boş kaldıysa silinir."""
        fpath = self._chat_path(conversation_id)
        with self.chat_lock:
            if not fpath.exists():
                return
            conv = json.loads(fpath.read_text(encoding="utf-8"))
            conv["messages"] = [m for m in conv.get("messages") or [] if m.get("pending_id") != pending_id]
            if conv["messages"]:
                self._write_conv(fpath, conv)
            else:
                fpath.unlink()

    def update_chat_message(self, conversation_id: str, message_index: int, fields: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """Sohbetin diskteki son halinde tek bir mesajın alanlarını günceller (ör. öneri durumu)."""
        fpath = self._chat_path(conversation_id)
        with self.chat_lock:
            if not fpath.exists():
                return None
            conv = json.loads(fpath.read_text(encoding="utf-8"))
            msgs = conv.get("messages") or []
            if 0 <= message_index < len(msgs):
                target = msgs[message_index].get("proposal")
                if isinstance(target, dict):
                    target.update(fields)
            conv["updated_at"] = datetime.now().strftime("%d.%m.%Y %H:%M")
            tmp = fpath.with_suffix(".tmp")
            tmp.write_text(json.dumps(conv, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
            tmp.replace(fpath)
        return conv

    @staticmethod
    def serialize_turn_result(res: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
        if not res:
            return None
        return {
            "turn_action": res.get("turn_action"),
            "turn_classification": res.get("turn_classification"),
            "status_message": res.get("status_message"),
            "conflict_report": res.get("conflict_report"),
            "advisor_response": res.get("advisor_response"),
            "blocked_stage": res.get("blocked_stage"),
            "self_correction": res.get("self_correction"),
            "limit": res.get("limit"),
            "draft_output": res.get("draft_output"),
            "cascade_item": res.get("cascade_item"),
            "docx_path": res.get("docx_path"),
            "docx_filename": Path(res["docx_path"]).name if res.get("docx_path") else None,
            "metrics": res.get("metrics"),
        }

    def record_turn(self, user_text: str, res: Dict[str, Any]) -> None:
        now_str = datetime.now().strftime("%d.%m.%Y %H:%M:%S")
        short_time = datetime.now().strftime("%H:%M:%S")
        turn_action = res.get("turn_action", "INFO_RESPONSE")
        conflict = res.get("conflict_report") or {}
        advisor = res.get("advisor_response") or {}
        draft = res.get("draft_output") or {}
        impact = res.get("impact_analysis") or {}
        comp = res.get("comparison_view") or {}
        curr_ver = comp.get("current_version")
        ver_label = curr_ver.version_label if hasattr(curr_ver, "version_label") else "v0"
        docx_name = Path(res["docx_path"]).name if res.get("docx_path") else None

        self.chat_history.append({"role": "user", "content": user_text, "timestamp": short_time})
        self.chat_history.append(
            {
                "role": "assistant",
                "turn_action": turn_action,
                "status_message": res.get("status_message", ""),
                "active_madde_id": comp.get("madde_id"),
                "version_label": ver_label,
                "conflict_report": conflict,
                "advisor_response": advisor,
                "draft_output": draft,
                "impact_score": impact.get("impact_score", 0),
                "risk_level": impact.get("risk_level", "DUSUK"),
                "docx_filename": docx_name,
                "metrics": res.get("metrics") or {},
                "timestamp": short_time,
            }
        )
        doc_bundle = comp.get("document_bundle") or {}
        total_ms = float((res.get("metrics") or {}).get("total_turn_latency_ms", 0.0))
        log_entry = {
                "timestamp": now_str,
                "user_email": self.user.get("email"),
                "user_query": user_text,
                "turn_action": turn_action,
                "target_madde_id": comp.get("madde_id") or "-",
                "target_mevzuat": doc_bundle.get("mevzuat_adi") or "-",
                "version_label": ver_label,
                "conflict_level": conflict.get("conflict_level") or "UYUMLU",
                "ihlal_edilen_ust_norm": conflict.get("ihlal_edilen_ust_norm_id") or "Yok",
                "gerekce": conflict.get("gerekce") or draft.get("degisiklik_gerekcesi") or res.get("status_message"),
                "impact_score": impact.get("impact_score", 0),
                "risk_level": impact.get("risk_level", "DUSUK"),
                "docx_filename": docx_name,
                "total_sec": round(total_ms / 1000.0, 2),
        }
        self.add_log(log_entry)

    # ------------------------------------------------------------------
    # Ön yüze gönderilen durum paketi
    # ------------------------------------------------------------------
    def build_client_state(self) -> Dict[str, Any]:
        session = self.session
        active_id = session.active_madde_id
        comp_raw = session.get_active_comparison_view() if active_id else None
        comp_serialized = serialize_comparison_view_for_api(comp_raw) if comp_raw else None

        versions_list: List[Dict[str, Any]] = []
        active_ver_idx = 0
        if active_id and active_id in session.version_stacks:
            active_ver_idx = session.active_version_index.get(active_id, 0)
            approved_ver = session.approved_articles.get(active_id)
            for idx, v in enumerate(session.version_stacks[active_id]):
                versions_list.append(
                    {
                        "index": idx,
                        "version_no": v.version_no,
                        "version_label": v.version_label,
                        "user_instruction": v.user_instruction,
                        "rationale": v.rationale,
                        "conflict_level": v.conflict_level,
                        "is_approved": bool(approved_ver and approved_ver.version_no == v.version_no),
                        "is_active": idx == active_ver_idx,
                        "created_at": getattr(v, "timestamp", ""),
                    }
                )

        cached = (session.get_cached_context(active_id) if active_id else None) or (
            session.get_cached_context(session.primary_madde_id) if session.primary_madde_id else None
        )
        impact_data = (cached or {}).get("impact_analysis") or {}
        context_articles = (cached or {}).get("context_articles") or []
        target_article = (comp_raw or {}).get("document_bundle", {}).get("target_article") if comp_raw else None
        focus_graph = (
            build_legislation_graph_data(
                session.doc_loader,
                target_madde=target_article or {},
                context_articles=context_articles,
                impact_data=impact_data,
            )
            if active_id
            else None
        )

        # Çıktı adları dosya üretilmeden bilinir; dosyalar ilk indirmede üretilir (resolve_export)
        consolidated_filename = Path(session.consolidated_docx_path).name if session.consolidated_docx_path else None

        selected_doc_id = session.selected_mevzuat_id
        selected_doc_view = (
            session.doc_loader.get_full_document(selected_doc_id) if (selected_doc_id and not active_id) else None
        )

        primary_article_info = None
        if session.primary_madde_id:
            p_doc = session.doc_loader.get_article(session.primary_madde_id) or {}
            primary_article_info = {
                "madde_id": session.primary_madde_id,
                "mevzuat_adi": p_doc.get("mevzuat_adi", ""),
                "madde_no": p_doc.get("madde_no", ""),
                "madde_basligi": p_doc.get("madde_basligi", ""),
            }

        preselected_info = None
        if session.preselected_madde_id:
            pre = session.doc_loader.get_article(session.preselected_madde_id) or {}
            preselected_info = {
                "madde_id": session.preselected_madde_id,
                "madde_no": pre.get("madde_no", ""),
                "madde_basligi": pre.get("madde_basligi", ""),
                "tam_metin": pre.get("tam_metin", ""),
            }

        cascade_queue_serialized = []
        active_is_unadapted_cascade = False
        for item in session.cascade_queue:
            d = item.model_dump(mode="json")
            has_draft = len(session.version_stacks.get(item.madde_id, [])) > 1
            d["has_draft"] = has_draft
            d["is_adapting"] = item.madde_id in self.adapting_cascade_ids
            decided = item.status in ("ONAYLANDI", "ONAYLANMADI")
            suggestion = item.status == "ONERI"  # eş madde önerisi: taslak kullanıcı "evet" derse yazılır
            if item.madde_id == active_id and session.primary_approved and not has_draft and not decided and not suggestion:
                active_is_unadapted_cascade = True
            cascade_queue_serialized.append(d)

        effective_needs_adaptation = self.pending_adaptation_madde_id or (
            active_id if active_is_unadapted_cascade else None
        )

        return {
            "user": self.user,
            "kutuphane": self.kutuphane.ozet(),
            "has_active_article": bool(active_id),
            "active_madde_id": active_id,
            "primary_madde_id": session.primary_madde_id,
            "primary_article_info": primary_article_info,
            "primary_approved": session.primary_approved,
            "all_cascade_completed": session.is_all_cascade_completed(),
            "needs_llm_adaptation_for": effective_needs_adaptation,
            "selected_mevzuat_id": selected_doc_id,
            "preselected_madde_id": session.preselected_madde_id,
            "preselected_article": preselected_info,
            "selected_document_view": selected_doc_view,
            "full_check_report": session.full_check_report,
            "active_version_index": active_ver_idx,
            "versions": versions_list,
            "comparison_view": comp_serialized,
            "impact_analysis": impact_data,
            "context_articles": context_articles,
            "focus_graph_data": focus_graph,
            "projects": self.list_projects(),
            "current_project_id": self.current_project_id,
            "work_stage": self.work_stage(),
            "cascade_queue": cascade_queue_serialized,
            "cascade_active_pos": session.cascade_active_pos,
            "cascade_triaging": self.triage_running,
            "peer_phase": session.peer_phase,
            "peer_searching": self.peer_search_running,
            "package_decisions": session.package_decisions,
            "last_turn": self.serialize_turn_result(self.last_turn_result),
            "docx_filename": consolidated_filename,
            "modified_document_exports": session.modified_document_exports,
            "comparison_pdf_filename": Path(session.comparison_pdf_path).name if session.comparison_pdf_path else None,
            "chat_history": self.chat_history[-60:],
            "audit_logs": self.audit_logs[:200],
            # Etkileşimli son kontrol
            "review_notes": session.review_notes,
            "review_kept": session.review_kept,
            "review_edit": self._review_edit_view(),
            "full_check_stale": session.full_check_stale,
            "review_queue": session.review_queue,
            "review_prefetched": list(session.review_prefetch),
            "review_prefetching": sorted(self.review_prefetching),
        }

    def _review_edit_view(self) -> Optional[Dict[str, Any]]:
        """Açık son kontrol düzeltmesinin istemciye giden özeti (geri dönüş verisi gönderilmez)."""
        snap = self.session.review_edit
        if not snap:
            return None
        art = self.session.doc_loader.get_article(snap["madde_id"]) or {}
        return {
            "madde_id": snap["madde_id"],
            "etiket": f"{art.get('mevzuat_adi', '')} — {art.get('madde_no', '')}".strip(" —"),
            "gerekce": snap.get("gerekce", ""),
            "kaynak": snap.get("kaynak", ""),
            "draft_ready": bool(snap.get("draft_ready")),
            "had_decision": bool(snap.get("package_decision")),
            "drafting": self.review_drafting,
        }


class WorkspaceRegistry:
    """Mevzuat kütüphanelerini ve kullanıcı başına çalışma alanlarını yönetir."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._workspaces: Dict[int, UserWorkspace] = {}
        self.kutuphaneler = yukleyici()
        self.depo = self.kutuphaneler.depo
        self.islemler = IslemYoneticisi(self.depo)
        self._last_sweep = time.monotonic()

    def _evict_locked(self, uid: int) -> Optional[UserWorkspace]:
        """
        Çalışma alanı tamamen boştaysa (masa kilidi serbest, arka planda LLM işi yok) açık projesini
        kaydedip kayıttan çıkarır. Meşgulse dokunmaz, None döner. self._lock altında çağrılır; böylece
        atma sırasında aynı kullanıcı için yeni bir çalışma alanı oluşturulamaz.
        """
        ws = self._workspaces.get(uid)
        if ws is None or not ws.lock.acquire(blocking=False):
            return None
        try:
            if ws.has_background_work():
                return None
            ws.autosave()
            del self._workspaces[uid]
        finally:
            ws.lock.release()
        return ws

    def release(self, user_id: int) -> bool:
        """Çıkışta çağrılır: kullanıcının çalışma alanı boştaysa bellekten atılır."""
        with self._lock:
            ws = self._evict_locked(int(user_id))
        if ws is not None:
            ws.close_clients()
            logger.info("Kullanıcı %s: çalışma alanı bellekten atıldı (çıkış)", user_id)
        return ws is not None

    def _sweep_idle_locked(self, now: float) -> List[UserWorkspace]:
        """Uzun süredir istek gelmeyen çalışma alanlarını atar (self._lock altında)."""
        if now - self._last_sweep < WORKSPACE_SWEEP_EVERY_SEC:
            return []
        self._last_sweep = now
        evicted = []
        for uid, ws in list(self._workspaces.items()):
            if now - ws.last_seen >= WORKSPACE_IDLE_SEC:
                try:
                    gone = self._evict_locked(uid)
                except Exception:  # noqa: BLE001 - bir kullanıcının hatası taramayı durdurmasın
                    logger.exception("Kullanıcı %s: boştaki çalışma alanı atılamadı", uid)
                    continue
                if gone is not None:
                    evicted.append(gone)
        return evicted

    def get(self, user: Dict[str, Any]) -> UserWorkspace:
        uid = int(user["id"])
        now = time.monotonic()
        with self._lock:
            evicted = self._sweep_idle_locked(now)
            ws = self._workspaces.get(uid)
            if ws is None:
                ws = UserWorkspace(
                    user=user,
                    kutuphane_al=self.kutuphane_al,
                )
                self._workspaces[uid] = ws
            else:
                ws.user = user
            ws.last_seen = now
        for old in evicted:
            old.close_clients()
            logger.info("Kullanıcı %s: çalışma alanı uzun süre kullanılmadığı için bellekten atıldı", old.user.get("id"))
        return ws

    @staticmethod
    def gorebilir(user: Dict[str, Any], tanim: Dict[str, Any]) -> bool:
        """Ortak kütüphaneleri herkes, özel kütüphaneyi yalnızca sahibi görür."""
        return tanim.get("sahip") is None or int(tanim["sahip"]) == int(user["id"])

    @classmethod
    def yonetebilir(cls, user: Dict[str, Any], tanim: Dict[str, Any]) -> bool:
        """Ortak kütüphaneyi yönetici, özel kütüphaneyi sahibi düzenler."""
        return user.get("role") == "yonetici" if tanim.get("sahip") is None else cls.gorebilir(user, tanim)

    def kutuphane_al(self, user: Dict[str, Any], kimlik: Optional[str] = None) -> Kutuphane:
        """Kullanıcının erişebildiği, işlenmiş kütüphane (kimlik verilmezse ana kütüphane)."""
        if kimlik and not self.gorebilir(user, self.depo.oku(kimlik)):
            raise KutuphaneYok("Kütüphane bulunamadı.")
        return self.kutuphaneler.al(kimlik)

    def corpus_info(self, kutuphane: Optional[Kutuphane] = None) -> Dict[str, Any]:
        k = kutuphane or self.kutuphaneler.al()
        docs = k.doc_loader.list_all_documents()
        return {
            "kutuphane": k.ozet(),
            "tanitim": k.doc_loader.profil.get("tanitim") or "",
            "documents": docs,
            "document_count": len(docs),
            "article_count": sum(d["article_count"] for d in docs),
            "edge_count": len(k.doc_loader.graph.all_edges()),
        }
