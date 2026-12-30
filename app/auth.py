"""
Mimir — Kullanıcı Hesapları ve Oturum (Giriş) Yönetimi (app/auth.py).

Ek bağımlılık gerektirmeden Python standart kütüphanesiyle çalışır:
  - Kullanıcılar ve oturumlar `data/app/app.db` SQLite veritabanında tutulur.
  - Şifreler `hashlib.scrypt` (rastgele tuz + yavaş özet fonksiyonu) ile saklanır; düz metin şifre tutulmaz.
  - Giriş başarılı olunca rastgele bir oturum anahtarı üretilir; tarayıcıya yalnızca bu anahtar
    HttpOnly çerez olarak verilir, veritabanında ise anahtarın SHA-256 özeti saklanır.
  - Aynı e-posta için kısa sürede çok sayıda hatalı deneme yapılırsa giriş geçici olarak engellenir.
  - Kullanıcı başına TEK oturum vardır: yeni giriş, aynı hesabın diğer cihazlardaki oturumlarını kapatır.
  - Tüm oturum olayları (giriş, başarısız giriş, engelleme, çıkış, kapatılan oturum, kayıt) IP ve
    tarayıcı bilgisiyle `auth_events` tablosuna kalıcı olarak yazılır.
"""

from __future__ import annotations

from datetime import datetime, timedelta
import hashlib
import hmac
import os
from pathlib import Path
import re
import secrets
import sqlite3
import threading
import time
from typing import Any, Dict, List, Optional

PROJECT_ROOT = Path(__file__).resolve().parents[1]
APP_DATA_DIR = PROJECT_ROOT / "data" / "app"
DB_PATH = APP_DATA_DIR / "app.db"

SESSION_COOKIE_NAME = "mevzuat_oturum"
SESSION_TTL_HOURS = int(os.getenv("SESSION_TTL_HOURS", "12"))
MIN_PASSWORD_LENGTH = 8
MAX_PASSWORD_LENGTH = 128  # çok uzun şifre ile yavaş özet fonksiyonu yorulmasın
MAX_EMAIL_LENGTH = 254
MAX_NAME_LENGTH = 100
AUTH_EVENTS_KEEP_DAYS = 180  # oturum olay kayıtlarının varsayılan saklama süresi

# scrypt parametreleri (OWASP önerisi: N=2^14, r=8, p=1 ≈ 16 MB bellek / deneme)
_SCRYPT_N, _SCRYPT_R, _SCRYPT_P = 2**14, 8, 1

_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")

# Kaba kuvvet koruması. Sınırlar (5 dakikalık pencere):
#   - aynı IP'den aynı e-postaya en fazla 5 hatalı deneme (başka IP'deki gerçek kullanıcı kilitlenmez),
#   - aynı IP'den toplam en fazla 20 hatalı deneme (çok sayıda e-postayı tarayan saldırgan durur).
# Ayrıca aynı IP'den saatte en fazla 10 yeni hesap açılabilir.
_MAX_FAILED_PER_EMAIL_IP = 5
_MAX_FAILED_PER_IP = 20
_FAILED_WINDOW_SEC = 300
_MAX_REGISTER_PER_IP = 10
_REGISTER_WINDOW_SEC = 3600
_RATE_TABLE_MAX_KEYS = 10_000  # sayaç sözlüğü sınırsız büyümesin

# Sık kullanılan / tahmin edilmesi kolay şifreler (küçük harfle)
_COMMON_PASSWORDS = {
    "12345678", "123456789", "1234567890", "password", "password1", "qwerty123", "qwertyui",
    "11111111", "00000000", "abc12345", "abcd1234", "sifre123", "parola123", "asdf1234",
    "1q2w3e4r", "q1w2e3r4", "iloveyou", "admin123", "welcome1",
}
# Kısa ad + sıralı rakam ("kurum1234")
_KISALTMA_SIFRE = re.compile(r"^[^\W\d_]{3,6}123\d{0,3}$")


class AuthError(Exception):
    """Kullanıcıya gösterilebilecek kimlik doğrulama hatası. `reason` yalnızca olay günlüğü içindir."""

    def __init__(self, message: str, reason: str = "") -> None:
        super().__init__(message)
        self.reason = reason


class RateLimitedError(AuthError):
    """Çok sayıda hatalı deneme nedeniyle giriş geçici olarak engellendi."""


# Hesap türleri. "kullanici" eski veritabanlarından gelen addır; ekranda "Personel" görünür.
OGRENCI, PERSONEL, YONETICI = "ogrenci", "kullanici", "yonetici"
ROLLER = {OGRENCI: "Öğrenci", PERSONEL: "Personel", YONETICI: "Yönetici"}
MAX_UNIT_LENGTH = 120

# Oturum kapatılma nedenleri (auth_sessions.revoked_reason)
REVOKED_OTHER_LOGIN = "BASKA_GIRIS"
REVOKED_PASSWORD_CHANGE = "SIFRE_DEGISTI"
REVOKED_DEACTIVATED = "HESAP_PASIF"
REVOKED_BY_ADMIN = "YONETICI"


def validate_password(password: str, email: str = "") -> None:
    """Şifre kuralları — 8–128 karakter, en az bir harf ve bir rakam, yaygın/e-postaya benzer olmamalı."""
    pw = password or ""
    if len(pw) < MIN_PASSWORD_LENGTH:
        raise AuthError(f"Şifre en az {MIN_PASSWORD_LENGTH} karakter olmalıdır.", reason="şifre kısa")
    if len(pw) > MAX_PASSWORD_LENGTH:
        raise AuthError(f"Şifre en fazla {MAX_PASSWORD_LENGTH} karakter olabilir.", reason="şifre uzun")
    if not re.search(r"[^\W\d_]", pw) or not re.search(r"\d", pw):
        raise AuthError("Şifre en az bir harf ve bir rakam içermelidir.", reason="şifre zayıf")
    low = pw.lower()
    local = (email or "").strip().lower().split("@")[0]
    if low in _COMMON_PASSWORDS or _KISALTMA_SIFRE.match(low) or len(set(low)) < 4 or (len(local) >= 4 and local in low):
        raise AuthError(
            "Bu şifre kolay tahmin edilebilir. Lütfen e-posta adınızı içermeyen, daha farklı bir şifre seçin.",
            reason="şifre zayıf",
        )


def registration_allowed() -> bool:
    """`.env` içindeki ALLOW_REGISTRATION ayarı (varsayılan: açık) ile kendi kendine kayıt izni."""
    return os.getenv("ALLOW_REGISTRATION", "true").strip().lower() in ("1", "true", "evet", "yes")


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(
        password.encode("utf-8"), salt=salt, n=_SCRYPT_N, r=_SCRYPT_R, p=_SCRYPT_P, dklen=32
    )
    return f"scrypt${_SCRYPT_N}${_SCRYPT_R}${_SCRYPT_P}${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        algo, n, r, p, salt_hex, hash_hex = stored.split("$")
        if algo != "scrypt":
            return False
        digest = hashlib.scrypt(
            password.encode("utf-8"),
            salt=bytes.fromhex(salt_hex),
            n=int(n),
            r=int(r),
            p=int(p),
            dklen=len(bytes.fromhex(hash_hex)),
        )
        return hmac.compare_digest(digest.hex(), hash_hex)
    except (ValueError, TypeError):
        return False


def _token_digest(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


# Kayıtlı olmayan e-postada da aynı süre harcansın diye kullanılan sahte özet. Olmayan hesapta
# şifre hiç hesaplanmasaydı cevap daha hızlı döner ve hangi e-postaların kayıtlı olduğunu ele verirdi.
_DUMMY_HASH = hash_password(secrets.token_urlsafe(16))


class AuthStore:
    """SQLite tabanlı kullanıcı ve oturum deposu (iş parçacığı güvenli)."""

    def __init__(self, db_path: Path = DB_PATH) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._rate_lock = threading.Lock()
        self._failed_attempts: Dict[str, List[float]] = {}
        self._init_schema()
        self.cleanup_expired_sessions()
        self.cleanup_old_events()

    def cleanup_old_events(self, keep_days: Optional[int] = None) -> int:
        """
        Saklama süresini aşan oturum olaylarını siler (sunucu açılışında). Süre `.env` içindeki
        AUTH_EVENTS_KEEP_DAYS ile ayarlanır (varsayılan 180 gün; 0 = hiç silme).
        """
        if keep_days is None:
            try:
                keep_days = int(os.getenv("AUTH_EVENTS_KEEP_DAYS", str(AUTH_EVENTS_KEEP_DAYS)))
            except ValueError:
                keep_days = AUTH_EVENTS_KEEP_DAYS
        if keep_days <= 0:
            return 0
        cutoff = (datetime.now() - timedelta(days=keep_days)).isoformat(timespec="seconds")
        with self._lock, self._connect() as conn:
            return conn.execute("DELETE FROM auth_events WHERE ts < ?", (cutoff,)).rowcount

    def cleanup_expired_sessions(self) -> int:
        """Süresi dolmuş oturum kayıtlarını siler (açılışta ve her girişte çağrılır)."""
        with self._lock, self._connect() as conn:
            return conn.execute(
                "DELETE FROM auth_sessions WHERE expires_at < ?", (datetime.now().isoformat(timespec="seconds"),)
            ).rowcount

    # ------------------------------------------------------------------
    # Deneme sayaçları (bellekte, boyutu sınırlı, iş parçacığı güvenli)
    # ------------------------------------------------------------------
    def _recent(self, key: str, window: int, now: float) -> List[float]:
        hits = [t for t in self._failed_attempts.get(key, []) if now - t < window]
        if hits:
            self._failed_attempts[key] = hits
        else:
            self._failed_attempts.pop(key, None)
        return hits

    def _hit(self, key: str) -> None:
        now = time.time()
        with self._rate_lock:
            self._failed_attempts.setdefault(key, []).append(now)
            if len(self._failed_attempts) > _RATE_TABLE_MAX_KEYS:
                # Önce süresi geçmiş sayaçlar, yetmezse en eski sayaçlar atılır
                for k in list(self._failed_attempts):
                    self._recent(k, max(_FAILED_WINDOW_SEC, _REGISTER_WINDOW_SEC), now)
                overflow = len(self._failed_attempts) - _RATE_TABLE_MAX_KEYS
                if overflow > 0:
                    oldest = sorted(self._failed_attempts, key=lambda k: self._failed_attempts[k][-1])[:overflow]
                    for k in oldest:
                        self._failed_attempts.pop(k, None)

    @staticmethod
    def _wait_minutes(hits: List[float], window: int, now: float) -> int:
        return max(1, int((window - (now - hits[0])) // 60) + 1)

    def check_register_limit(self, ip: Optional[str]) -> None:
        now = time.time()
        with self._rate_lock:
            hits = self._recent(f"reg:{ip}", _REGISTER_WINDOW_SEC, now)
        if len(hits) >= _MAX_REGISTER_PER_IP:
            raise RateLimitedError(
                "Bu bağlantıdan kısa sürede çok sayıda hesap oluşturuldu. Lütfen daha sonra tekrar deneyin.",
                reason=f"IP başına {_MAX_REGISTER_PER_IP} kayıt / saat",
            )

    def note_registration(self, ip: Optional[str]) -> None:
        self._hit(f"reg:{ip}")

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path, timeout=10)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        return conn

    def _init_schema(self) -> None:
        with self._lock, self._connect() as conn:
            # WAL kipinde okumalar (her istekteki oturum kontrolü) yazmaları (giriş, olay kaydı)
            # beklemez. Ayar veritabanı dosyasına yazılır, kalıcıdır. Yedekleme (app.yedek_al)
            # SQLite backup API'si kullandığı için -wal dosyasındaki son kayıtlar da yedeğe girer.
            conn.execute("PRAGMA journal_mode=WAL")
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS users (
                    id            INTEGER PRIMARY KEY AUTOINCREMENT,
                    email         TEXT NOT NULL UNIQUE,
                    full_name     TEXT NOT NULL,
                    password_hash TEXT NOT NULL,
                    role          TEXT NOT NULL DEFAULT 'kullanici',
                    is_active     INTEGER NOT NULL DEFAULT 1,
                    created_at    TEXT NOT NULL,
                    last_login_at TEXT,
                    birim         TEXT,
                    personel_talebi TEXT
                );
                CREATE TABLE IF NOT EXISTS auth_sessions (
                    token_hash TEXT PRIMARY KEY,
                    user_id    INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                    created_at TEXT NOT NULL,
                    expires_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_auth_sessions_user ON auth_sessions(user_id);
                CREATE TABLE IF NOT EXISTS auth_events (
                    id         INTEGER PRIMARY KEY AUTOINCREMENT,
                    ts         TEXT NOT NULL,
                    event      TEXT NOT NULL,
                    email      TEXT,
                    user_id    INTEGER,
                    ip         TEXT,
                    user_agent TEXT,
                    detail     TEXT
                );
                CREATE INDEX IF NOT EXISTS idx_auth_events_ts ON auth_events(ts);
                """
            )
            # Eski veritabanları için: oturum kapatma bilgisi sütunları
            cols = {r["name"] for r in conn.execute("PRAGMA table_info(auth_sessions)")}
            if "revoked_at" not in cols:
                conn.execute("ALTER TABLE auth_sessions ADD COLUMN revoked_at TEXT")
            if "revoked_reason" not in cols:
                conn.execute("ALTER TABLE auth_sessions ADD COLUMN revoked_reason TEXT")
            # birim: personelin çalıştığı birim; personel_talebi: onay bekleyen personel başvurusunun zamanı
            cols = {r["name"] for r in conn.execute("PRAGMA table_info(users)")}
            for ad in ("birim", "personel_talebi"):
                if ad not in cols:
                    try:
                        conn.execute(f"ALTER TABLE users ADD COLUMN {ad} TEXT")
                    except sqlite3.OperationalError as exc:  # sütunu aynı anda açılan başka bir süreç ekledi
                        if "duplicate column" not in str(exc):
                            raise

    # ------------------------------------------------------------------
    # Oturum olay günlüğü
    # ------------------------------------------------------------------
    def log_event(
        self,
        event: str,
        *,
        email: Optional[str] = None,
        user_id: Optional[int] = None,
        ip: Optional[str] = None,
        user_agent: Optional[str] = None,
        detail: str = "",
    ) -> None:
        """Olayı kalıcı olarak kaydeder; kayıt yazılamazsa kullanıcının işlemi kesilmez."""
        try:
            with self._lock, self._connect() as conn:
                conn.execute(
                    "INSERT INTO auth_events (ts, event, email, user_id, ip, user_agent, detail) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (
                        datetime.now().isoformat(timespec="seconds"),
                        event,
                        (email or "").strip().lower()[:254] or None,
                        user_id,
                        (ip or "")[:64] or None,
                        (user_agent or "")[:300] or None,
                        (detail or "")[:500],
                    ),
                )
        except sqlite3.Error:
            import logging

            logging.getLogger("mevzuat.auth").exception("Oturum olayı yazılamadı: %s %s", event, email)

    def list_events(self, limit: int = 50, email: Optional[str] = None) -> List[Dict[str, Any]]:
        sql = "SELECT * FROM auth_events"
        params: list = []
        if email:
            sql += " WHERE email = ?"
            params.append(email.strip().lower())
        sql += " ORDER BY id DESC LIMIT ?"
        params.append(int(limit))
        with self._connect() as conn:
            return [dict(r) for r in conn.execute(sql, params).fetchall()]

    @staticmethod
    def _public_user(row: sqlite3.Row) -> Dict[str, Any]:
        return {
            "id": row["id"],
            "email": row["email"],
            "full_name": row["full_name"],
            "role": row["role"],
            "created_at": row["created_at"],
            "last_login_at": row["last_login_at"],
            "is_active": bool(row["is_active"]),
            "birim": row["birim"] or "",
            "personel_talebi": row["personel_talebi"],
        }

    # ------------------------------------------------------------------
    # Kullanıcı işlemleri
    # ------------------------------------------------------------------
    def create_user(
        self, email: str, full_name: str, password: str, role: str = PERSONEL,
        varsayilan_rol: str = PERSONEL, birim: str = "", personel_talebi: bool = False,
    ) -> Dict[str, Any]:
        """
        role="auto": sistemdeki ilk hesap yönetici, sonrakiler `varsayilan_rol` olur.
        personel_talebi: hesap öğrenci olarak açılır, yönetici onaylayınca personel olur.
        """
        clean_email = (email or "").strip().lower()
        clean_name = (full_name or "").strip()
        if len(clean_email) > MAX_EMAIL_LENGTH or not _EMAIL_RE.fullmatch(clean_email):
            raise AuthError("Geçerli bir e-posta adresi girin.", reason="e-posta geçersiz")
        if len(clean_name) < 2:
            raise AuthError("Ad soyad en az 2 karakter olmalıdır.", reason="ad kısa")
        if len(clean_name) > MAX_NAME_LENGTH:
            raise AuthError(f"Ad soyad en fazla {MAX_NAME_LENGTH} karakter olabilir.", reason="ad uzun")
        validate_password(password, clean_email)
        if role not in (*ROLLER, "auto") or varsayilan_rol not in ROLLER:
            raise AuthError("Geçersiz kullanıcı rolü.")
        now = datetime.now().isoformat(timespec="seconds")
        password_hash = hash_password(password)  # yavaş işlem kilit dışında yapılır
        with self._lock, self._connect() as conn:
            # "İlk hesap yönetici olur" kararı, ekleme ile aynı kilit ve işlem (transaction) içinde verilir;
            # sayım kilit dışında yapılsaydı eşzamanlı kayıtların hepsi yönetici olabilirdi.
            conn.execute("BEGIN IMMEDIATE")
            exists = conn.execute("SELECT 1 FROM users WHERE email = ?", (clean_email,)).fetchone()
            if exists:
                raise AuthError("Bu e-posta adresiyle kayıtlı bir hesap zaten var.", reason="e-posta kayıtlı")
            if role == "auto":
                has_users = conn.execute("SELECT 1 FROM users LIMIT 1").fetchone()
                role = varsayilan_rol if has_users else YONETICI
            cur = conn.execute(
                "INSERT INTO users (email, full_name, password_hash, role, created_at, birim, personel_talebi) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                (clean_email, clean_name, password_hash, role, now, (birim or "").strip()[:MAX_UNIT_LENGTH],
                 now if personel_talebi and role == OGRENCI else None),
            )
            row = conn.execute("SELECT * FROM users WHERE id = ?", (cur.lastrowid,)).fetchone()
        return self._public_user(row)

    def set_password(self, email: str, new_password: str) -> None:
        validate_password(new_password, email)
        with self._lock, self._connect() as conn:
            cur = conn.execute(
                "UPDATE users SET password_hash = ? WHERE email = ?",
                (hash_password(new_password), (email or "").strip().lower()),
            )
            if cur.rowcount == 0:
                raise AuthError("Kullanıcı bulunamadı.")
            # Şifre değişince açık oturumların hepsi kapatılır
            conn.execute(
                "UPDATE auth_sessions SET revoked_at = ?, revoked_reason = ? "
                "WHERE revoked_at IS NULL AND user_id = (SELECT id FROM users WHERE email = ?)",
                (datetime.now().isoformat(timespec="seconds"), REVOKED_PASSWORD_CHANGE, (email or "").strip().lower()),
            )

    def set_role(self, user_id: int, role: str) -> Dict[str, Any]:
        """Hesap türünü değiştirir (bekleyen personel başvurusu da kapanır). Son yönetici yetkisiz bırakılamaz."""
        if role not in ROLLER:
            raise AuthError("Geçersiz kullanıcı rolü.")
        with self._lock, self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute("SELECT * FROM users WHERE id = ?", (int(user_id),)).fetchone()
            if not row:
                raise AuthError("Kullanıcı bulunamadı.")
            if row["role"] == YONETICI and role != YONETICI:
                kalan = conn.execute(
                    "SELECT COUNT(*) FROM users WHERE role = ? AND is_active = 1 AND id != ?", (YONETICI, row["id"])
                ).fetchone()[0]
                if not kalan:
                    raise AuthError("Sistemde en az bir yönetici kalmalı. Önce başka bir hesabı yönetici yapın.")
            conn.execute("UPDATE users SET role = ?, personel_talebi = NULL WHERE id = ?", (role, row["id"]))
            row = conn.execute("SELECT * FROM users WHERE id = ?", (row["id"],)).fetchone()
        return self._public_user(row)

    def personel_talebini_reddet(self, user_id: int) -> Dict[str, Any]:
        """Personel başvurusunu kapatır; hesap öğrenci olarak kalır."""
        with self._lock, self._connect() as conn:
            conn.execute("UPDATE users SET personel_talebi = NULL WHERE id = ?", (int(user_id),))
            row = conn.execute("SELECT * FROM users WHERE id = ?", (int(user_id),)).fetchone()
        if not row:
            raise AuthError("Kullanıcı bulunamadı.")
        return self._public_user(row)

    def list_users(self) -> List[Dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute("SELECT * FROM users ORDER BY id").fetchall()
        return [self._public_user(r) for r in rows]

    def _revoke_user_sessions(self, conn: sqlite3.Connection, user_id: int, reason: str) -> int:
        return conn.execute(
            "UPDATE auth_sessions SET revoked_at = ?, revoked_reason = ? WHERE user_id = ? AND revoked_at IS NULL",
            (datetime.now().isoformat(timespec="seconds"), reason, user_id),
        ).rowcount

    def set_active(self, email: str, active: bool) -> int:
        """Hesabı pasif/aktif yapar. Pasif yapılan hesabın açık oturumları hemen kapatılır."""
        clean = (email or "").strip().lower()
        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT id FROM users WHERE email = ?", (clean,)).fetchone()
            if not row:
                raise AuthError("Kullanıcı bulunamadı.")
            conn.execute("UPDATE users SET is_active = ? WHERE id = ?", (1 if active else 0, row["id"]))
            return 0 if active else self._revoke_user_sessions(conn, row["id"], REVOKED_DEACTIVATED)

    def revoke_sessions(self, email: str) -> int:
        """Kullanıcının tüm açık oturumlarını kapatır (hesap aktif kalır)."""
        clean = (email or "").strip().lower()
        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT id FROM users WHERE email = ?", (clean,)).fetchone()
            if not row:
                raise AuthError("Kullanıcı bulunamadı.")
            return self._revoke_user_sessions(conn, row["id"], REVOKED_BY_ADMIN)

    def active_sessions(self) -> List[Dict[str, Any]]:
        """Şu an açık olan oturumlar (kimin, ne zaman açtığı, ne zaman biteceği)."""
        now_iso = datetime.now().isoformat(timespec="seconds")
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT u.email, s.created_at, s.expires_at FROM auth_sessions s JOIN users u ON u.id = s.user_id "
                "WHERE s.revoked_at IS NULL AND s.expires_at > ? ORDER BY s.created_at DESC",
                (now_iso,),
            ).fetchall()
        return [dict(r) for r in rows]


    # ------------------------------------------------------------------
    # Giriş / çıkış ve oturum doğrulama
    # ------------------------------------------------------------------
    def _check_rate_limit(self, email: str, ip: Optional[str]) -> None:
        now = time.time()
        with self._rate_lock:
            per_pair = self._recent(f"login:{email}|{ip}", _FAILED_WINDOW_SEC, now)
            per_ip = self._recent(f"ip:{ip}", _FAILED_WINDOW_SEC, now)
        for hits, limit, label in (
            (per_pair, _MAX_FAILED_PER_EMAIL_IP, "e-posta+IP"),
            (per_ip, _MAX_FAILED_PER_IP, "IP"),
        ):
            if len(hits) >= limit:
                wait_min = self._wait_minutes(hits, _FAILED_WINDOW_SEC, now)
                raise RateLimitedError(
                    f"Çok sayıda hatalı deneme yapıldı. Lütfen yaklaşık {wait_min} dakika sonra tekrar deneyin.",
                    reason=f"{label} sınırı: {len(hits)} hatalı deneme / {_FAILED_WINDOW_SEC} sn",
                )

    def _note_failure(self, email: str, ip: Optional[str]) -> None:
        self._hit(f"login:{email}|{ip}")
        self._hit(f"ip:{ip}")

    def authenticate(
        self, email: str, password: str, ip: Optional[str] = None
    ) -> tuple[Dict[str, Any], str, int]:
        """
        E-posta ve şifreyi doğrular; başarılıysa (kullanıcı, oturum_anahtarı, kapatılan_oturum_sayısı) döndürür.
        Kullanıcı başına tek oturum: yeni giriş, aynı hesabın diğer açık oturumlarını kapatır.
        """
        clean_email = (email or "").strip().lower()
        self._check_rate_limit(clean_email, ip)
        if len(password or "") > MAX_PASSWORD_LENGTH:
            self._note_failure(clean_email, ip)
            raise AuthError("E-posta adresi veya şifre hatalı.", reason="şifre çok uzun")
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM users WHERE email = ?", (clean_email,)).fetchone()
        reason = ""
        if not row:
            verify_password(password or "", _DUMMY_HASH)  # süre farkı oluşmasın
            reason = "hesap yok"
        elif not verify_password(password or "", row["password_hash"]):
            reason = "şifre hatalı"
        elif not row["is_active"]:
            reason = "hesap pasif"
        if reason:
            self._note_failure(clean_email, ip)
            raise AuthError("E-posta adresi veya şifre hatalı.", reason=reason)
        with self._rate_lock:
            self._failed_attempts.pop(f"login:{clean_email}|{ip}", None)

        token = secrets.token_urlsafe(32)
        now = datetime.now()
        with self._lock, self._connect() as conn:
            conn.execute(
                "INSERT INTO auth_sessions (token_hash, user_id, created_at, expires_at) VALUES (?, ?, ?, ?)",
                (
                    _token_digest(token),
                    row["id"],
                    now.isoformat(timespec="seconds"),
                    (now + timedelta(hours=SESSION_TTL_HOURS)).isoformat(timespec="seconds"),
                ),
            )
            conn.execute(
                "UPDATE users SET last_login_at = ? WHERE id = ?",
                (now.isoformat(timespec="seconds"), row["id"]),
            )
            # Aynı hesabın diğer açık oturumları kapatılır. Kayıt silinmez, nedeni yazılır; böylece
            # eski cihaz bir sonraki isteğinde "başka bir cihazdan giriş yapıldı" bilgisini alır.
            revoked = conn.execute(
                "UPDATE auth_sessions SET revoked_at = ?, revoked_reason = ? "
                "WHERE user_id = ? AND token_hash != ? AND revoked_at IS NULL AND expires_at > ?",
                (
                    now.isoformat(timespec="seconds"),
                    REVOKED_OTHER_LOGIN,
                    row["id"],
                    _token_digest(token),
                    now.isoformat(timespec="seconds"),
                ),
            ).rowcount
            # Süresi dolmuş eski oturum kayıtlarını temizle
            conn.execute("DELETE FROM auth_sessions WHERE expires_at < ?", (now.isoformat(timespec="seconds"),))
            fresh = conn.execute("SELECT * FROM users WHERE id = ?", (row["id"],)).fetchone()
        return self._public_user(fresh), token, int(revoked or 0)

    def get_user_by_token(self, token: Optional[str]) -> Optional[Dict[str, Any]]:
        if not token:
            return None
        now_iso = datetime.now().isoformat(timespec="seconds")
        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT u.* FROM auth_sessions s JOIN users u ON u.id = s.user_id
                WHERE s.token_hash = ? AND s.expires_at > ? AND s.revoked_at IS NULL AND u.is_active = 1
                """,
                (_token_digest(token), now_iso),
            ).fetchone()
        return self._public_user(row) if row else None

    def revoked_reason(self, token: Optional[str]) -> Optional[str]:
        """Token kapatılmış bir oturuma aitse kapatılma nedenini döndürür (aksi halde None)."""
        if not token:
            return None
        with self._connect() as conn:
            row = conn.execute(
                "SELECT revoked_reason FROM auth_sessions WHERE token_hash = ? AND revoked_at IS NOT NULL",
                (_token_digest(token),),
            ).fetchone()
        return row["revoked_reason"] if row else None

    def logout(self, token: Optional[str]) -> Optional[Dict[str, Any]]:
        """Oturumu kapatır; olay günlüğü için oturumun sahibini döndürür."""
        if not token:
            return None
        user = self.get_user_by_token(token)
        with self._lock, self._connect() as conn:
            conn.execute("DELETE FROM auth_sessions WHERE token_hash = ?", (_token_digest(token),))
        return user
