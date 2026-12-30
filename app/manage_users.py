"""
Komut satırından kullanıcı yönetimi (app/manage_users.py).

Kullanım (proje klasöründe, sanal ortam etkinken):
    python -m app.manage_users olustur --email ad@ornek.edu.tr --ad "Ad Soyad" [--yonetici | --ogrenci]
    python -m app.manage_users rol --email ad@ornek.edu.tr --tur ogrenci|personel|yonetici
    python -m app.manage_users listele
    python -m app.manage_users sifre --email ad@ornek.edu.tr
    python -m app.manage_users oturumlar [--email ad@ornek.edu.tr] [--adet 100]
    python -m app.manage_users pasif|aktif|oturum-kapat --email ad@ornek.edu.tr
    python -m app.manage_users acik-oturumlar

Şifre, ekranda görünmeden sorulur (getpass).
"""

from __future__ import annotations

import argparse
import getpass
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app.auth import OGRENCI, PERSONEL, ROLLER, YONETICI, AuthError, AuthStore  # noqa: E402


def _ask_password() -> str:
    pw1 = getpass.getpass("Şifre: ")
    pw2 = getpass.getpass("Şifre (tekrar): ")
    if pw1 != pw2:
        raise AuthError("Şifreler eşleşmiyor.")
    return pw1


def main() -> int:
    parser = argparse.ArgumentParser(description="Mimir kullanıcı yönetimi")
    sub = parser.add_subparsers(dest="komut", required=True)

    p_create = sub.add_parser("olustur", help="Yeni kullanıcı oluştur")
    p_create.add_argument("--email", required=True)
    p_create.add_argument("--ad", required=True, help="Ad soyad")
    p_create.add_argument("--yonetici", action="store_true", help="Yönetici rolüyle oluştur")
    p_create.add_argument("--ogrenci", action="store_true", help="Öğrenci hesabı oluştur (verilmezse personel)")

    p_rol = sub.add_parser("rol", help="Hesap türünü değiştir / personel başvurusunu onayla")
    p_rol.add_argument("--email", required=True)
    p_rol.add_argument("--tur", required=True, choices=("ogrenci", "personel", "yonetici"))

    sub.add_parser("listele", help="Kullanıcıları listele")

    p_pw = sub.add_parser("sifre", help="Kullanıcının şifresini değiştir")
    p_pw.add_argument("--email", required=True)

    p_ev = sub.add_parser("oturumlar", help="Oturum olay günlüğünü göster (giriş, başarısız giriş, çıkış...)")
    p_ev.add_argument("--email", help="Yalnızca bu kullanıcının olayları")
    p_ev.add_argument("--adet", type=int, default=50, help="Gösterilecek olay sayısı (varsayılan 50)")

    for name, help_text in (
        ("pasif", "Hesabı devre dışı bırak (açık oturumları hemen kapatılır)"),
        ("aktif", "Devre dışı hesabı yeniden etkinleştir"),
        ("oturum-kapat", "Kullanıcının açık oturumlarını kapat (hesap aktif kalır)"),
    ):
        sub.add_parser(name, help=help_text).add_argument("--email", required=True)
    sub.add_parser("acik-oturumlar", help="Şu an açık olan oturumları listele")

    args = parser.parse_args()
    store = AuthStore()
    try:
        if args.komut == "olustur":
            user = store.create_user(
                args.email, args.ad, _ask_password(), role=YONETICI if args.yonetici else OGRENCI if args.ogrenci else PERSONEL
            )
            print(f"Kullanıcı oluşturuldu: {user['email']} ({ROLLER[user['role']]})")
        elif args.komut == "rol":
            kisi = next((u for u in store.list_users() if u["email"] == args.email.strip().lower()), None)
            if kisi is None:
                raise AuthError("Kullanıcı bulunamadı.")
            user = store.set_role(kisi["id"], PERSONEL if args.tur == "personel" else args.tur)
            store.log_event("ROL_DEGISTI", email=user["email"], ip="komut-satiri", detail=user["role"])
            print(f"{user['email']} artık {ROLLER[user['role']]}.")
        elif args.komut == "listele":
            for u in store.list_users():
                durum = "aktif" if u.get("is_active", True) else "PASİF"
                print(
                    f"{u['id']:>3}  {u['email']:<35} {ROLLER[u['role']] + (" (personel onayı bekliyor)" if u["personel_talebi"] else ""):<10} {durum:<6} son giriş: {u['last_login_at'] or '-'}"
                )
        elif args.komut == "sifre":
            store.set_password(args.email, _ask_password())
            store.log_event("SIFRE_DEGISTI", email=args.email, ip="komut-satiri", detail="manage_users sifre")
            print("Şifre güncellendi; kullanıcının açık oturumları kapatıldı.")
        elif args.komut in ("pasif", "aktif"):
            closed = store.set_active(args.email, args.komut == "aktif")
            store.log_event(
                "HESAP_PASIF" if args.komut == "pasif" else "HESAP_AKTIF",
                email=args.email, ip="komut-satiri", detail=f"kapatılan oturum: {closed}",
            )
            print(f"Hesap {'etkinleştirildi' if args.komut == 'aktif' else 'devre dışı bırakıldı'}"
                  + (f"; {closed} açık oturum kapatıldı." if closed else "."))
        elif args.komut == "oturum-kapat":
            closed = store.revoke_sessions(args.email)
            store.log_event("OTURUM_KAPATILDI", email=args.email, ip="komut-satiri", detail=f"yönetici: {closed} oturum")
            print(f"{closed} açık oturum kapatıldı.")
        elif args.komut == "acik-oturumlar":
            rows = store.active_sessions()
            for r in rows:
                print(f"{r['email']:<35} açılış: {r['created_at']}  bitiş: {r['expires_at']}")
            print(f"Toplam {len(rows)} açık oturum.")
        elif args.komut == "oturumlar":
            for e in store.list_events(limit=args.adet, email=args.email):
                print(
                    f"{e['ts']}  {e['event']:<17} {e['email'] or '-':<30} ip={e['ip'] or '-':<15} "
                    f"{e['detail'] or ''}"
                )
    except AuthError as exc:
        print(f"Hata: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
