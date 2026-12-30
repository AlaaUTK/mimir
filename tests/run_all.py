"""
Bütün testleri tek komutla çalıştırır.

    python -m tests.run_all                     # çevrimdışı testler (LLM gerekmez, ~30 sn)
    python -m tests.run_all --tarayici          # + gerçek tarayıcıda arayüz testleri (LLM gerekmez)
    python -m tests.run_all --tarayici --canli  # + canlı LLM testleri: API sağlığı, sohbet, domino ve
                                                #   canlı tarayıcı testleri (birkaç dakika)
    python -m tests.run_all --sadece domino     # adında "domino" geçen testler

Her test ayrı bir süreçte çalışır (testler ortam değişkenlerini kendileri ayarlar, birbirini etkilemez).
Tarayıcı testleri için sunucu boş bir portta otomatik başlatılır ve sonunda kapatılır; Playwright
(`pip install -r requirements-dev.txt`) ve bilgisayarda kurulu Google Chrome gerekir.
Çıkış kodu: bütün testler geçtiyse 0, değilse 1.
"""

from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
import os
import re
import socket
import subprocess
import sys
import time
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional

ROOT = Path(__file__).resolve().parents[1]
BROWSER_DIR = ROOT / "tests" / "tarayici"

# LLM gerektirmeyen testler (ajanlar sahte sürümlerle değiştirilir)
OFFLINE_TESTS = [
    "src.agents.test_degisiklik_akisi",
    "src.agents.test_cok_seviyeli_domino",
    "src.agents.test_es_madde",
    "src.agents.test_dusunme_siniri",
    "src.agents.test_son_kontrol",
    "src.agents.test_son_kontrol_etkilesimli",
    "src.agents.test_proje_sistemi",
    "src.agents.test_temel_altyapi",
    "src.agents.test_geri_alma_ve_paket",
    "tests.test_yedekleme",
    "tests.test_surum",
    "tests.test_kutuphane",
    "tests.test_belge_metni",
    "tests.test_soru_seti",
    "tests.test_kurum_bagimsizligi",
    "tests.test_atif_grafi",
    "tests.test_sartname",
    "tests.test_ogrenci",
]

# Canlı LLM / Evren API isteyen, tarayıcı gerektirmeyen testler (yalnızca --canli ile)
LIVE_TESTS = [
    "src.agents.test_evren_models",
    "src.agents.test_chat_agent",
    "src.agents.test_domino_cascade_and_ui",
]

TEST_TIMEOUT_SEC = 900
OFFLINE_PARALLEL = 4
SERVER_START_TIMEOUT_SEC = 120
_COUNT_RE = re.compile(r"(\d+)/(\d+) kontrol")


@dataclass
class Result:
    name: str
    ok: bool
    seconds: float
    passed: Optional[int] = None
    total: Optional[int] = None
    output: str = ""

    @property
    def summary(self) -> str:
        if self.passed is not None:
            return f"{self.passed}/{self.total}"
        return "geçti" if self.ok else "KALDI"


def run_module(module: str, env: Dict[str, str]) -> Result:
    t0 = time.perf_counter()
    try:
        proc = subprocess.run(
            [sys.executable, "-m", module], cwd=ROOT, env=env, capture_output=True,
            text=True, encoding="utf-8", errors="replace", timeout=TEST_TIMEOUT_SEC,
        )
        output, code = proc.stdout + proc.stderr, proc.returncode
    except subprocess.TimeoutExpired as exc:
        output, code = f"{exc.stdout or ''}{exc.stderr or ''}\nZAMAN AŞIMI ({TEST_TIMEOUT_SEC} sn)", 1
    counts = _COUNT_RE.findall(output)
    passed, total = (int(counts[-1][0]), int(counts[-1][1])) if counts else (None, None)
    ok = code == 0 and (passed is None or passed == total)
    return Result(module.rsplit(".", 1)[-1], ok, time.perf_counter() - t0, passed, total, output)


def browser_tests(include_live: bool) -> List[str]:
    """tests/tarayici/test_*.py; `LLM_GEREKIR = True` olanlar yalnızca --canli ile çalışır."""
    modules = []
    for path in sorted(BROWSER_DIR.glob("test_*.py")):
        needs_llm = re.search(r"^LLM_GEREKIR\s*=\s*True", path.read_text(encoding="utf-8"), re.M) is not None
        if include_live or not needs_llm:
            modules.append(f"tests.tarayici.{path.stem}")
    return modules


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def start_server(port: int, log_path: Path, env: Dict[str, str]) -> subprocess.Popen:
    log_path.parent.mkdir(parents=True, exist_ok=True)
    log = open(log_path, "w", encoding="utf-8")
    proc = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", str(port)],
        cwd=ROOT, env=env, stdout=log, stderr=subprocess.STDOUT,
    )
    deadline = time.time() + SERVER_START_TIMEOUT_SEC
    while time.time() < deadline:
        if proc.poll() is not None:
            raise RuntimeError(f"Sunucu başlatılamadı; ayrıntı: {log_path}")
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/health", timeout=2) as r:
                if r.status == 200:
                    return proc
        except OSError:
            time.sleep(0.5)
    proc.terminate()
    raise RuntimeError(f"Sunucu {SERVER_START_TIMEOUT_SEC} sn içinde hazır olmadı; ayrıntı: {log_path}")


def print_result(r: Result) -> None:
    mark = "GEÇTİ" if r.ok else "KALDI"
    print(f"  [{mark}] {r.name:<34} {r.summary:>8}   {r.seconds:5.1f} sn", flush=True)
    if not r.ok:
        tail = "\n".join(r.output.strip().splitlines()[-30:])
        print("  " + tail.replace("\n", "\n  "), flush=True)


def main() -> int:
    parser = argparse.ArgumentParser(description="Mimir testlerini çalıştırır.")
    parser.add_argument("--tarayici", action="store_true", help="tarayıcı testlerini de çalıştır")
    parser.add_argument("--canli", action="store_true", help="canlı LLM isteyen testleri de çalıştır")
    parser.add_argument("--sadece", metavar="METİN", help="yalnızca adında bu metin geçen testler")
    args = parser.parse_args()

    # Testlerdeki madde kimlikleri ODTÜ kütüphanesindendir; ana kütüphane değişse de testler etkilenmez
    env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUTF8="1", VARSAYILAN_KUTUPHANE="odtu")
    results: List[Result] = []

    offline = [m for m in OFFLINE_TESTS if not args.sadece or args.sadece in m]
    if offline:
        print("Çevrimdışı testler")
        with ThreadPoolExecutor(OFFLINE_PARALLEL) as pool:  # testler ayrı süreçlerdedir, birbirini etkilemez
            for result in pool.map(lambda m: run_module(m, env), offline):
                results.append(result)
                print_result(result)

    live = [m for m in LIVE_TESTS if args.canli and (not args.sadece or args.sadece in m)]
    if live:
        print("\nCanlı testler (Evren API / LLM)")
        for module in live:
            results.append(run_module(module, env))
            print_result(results[-1])

    if args.tarayici or args.canli:
        browser = [m for m in browser_tests(args.canli) if not args.sadece or args.sadece in m]
        if browser:
            try:
                import playwright  # noqa: F401
            except ImportError:
                print("\nTarayıcı testleri için Playwright gerekli:  pip install -r requirements-dev.txt")
                return 1
            port = free_port()
            out_dir = BROWSER_DIR / "_cikti"
            print(f"\nTarayıcı testleri (sunucu: http://127.0.0.1:{port})")
            server = start_server(port, out_dir / "sunucu.log", env)
            browser_env = dict(env, MEVZUAT_TEST_URL=f"http://127.0.0.1:{port}", MEVZUAT_TEST_CIKTI=str(out_dir))
            try:
                for module in browser:
                    results.append(run_module(module, browser_env))
                    print_result(results[-1])
            finally:
                server.terminate()
                try:
                    server.wait(timeout=15)
                except subprocess.TimeoutExpired:
                    server.kill()

    if not results:
        print("Çalıştırılacak test bulunamadı.")
        return 1
    failed = [r for r in results if not r.ok]
    checks = sum(r.passed or 0 for r in results)
    total_time = sum(r.seconds for r in results)
    print("\n" + "-" * 64)
    print(f"{len(results) - len(failed)}/{len(results)} test geçti ({checks} sayılı kontrol, {total_time:.0f} sn).")
    if failed:
        print("Kalan testler: " + ", ".join(r.name for r in failed))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
