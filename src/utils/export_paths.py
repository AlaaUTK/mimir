"""
Dışa aktarılan Word/PDF dosyaları için ortak adlandırma ve kaydetme yardımcıları.

- Her çalışma (oturum) kendi etiketini taşır; dosya adları bu etiketi içerir, böylece bir
  çalışmanın çıktıları başka bir çalışmanınkinin üzerine yazmaz.
- Hedef dosya Word/Acrobat'ta açık olduğu için Windows yazmayı reddederse (PermissionError)
  onay işlemi düşmez; dosya saat damgalı yeni bir adla kaydedilir.
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Callable


def new_export_tag() -> str:
    """Bir çalışmanın çıktı dosyalarına eklenecek etiket (örn. '20261125_141502')."""
    return datetime.now().strftime("%Y%m%d_%H%M%S")


def tagged_name(base: str, tag: str | None, suffix: str) -> str:
    """`base` + (varsa) etiket + uzantı: tagged_name('degisiklik_paketi', '2026...', '.docx')."""
    return f"{base}_{tag}{suffix}" if tag else f"{base}{suffix}"


def save_with_fallback(save_fn: Callable[[str], object], output_file: Path) -> Path:
    """`save_fn(path)` ile kaydeder; dosya kilitliyse saat damgalı bir kopya adıyla kaydeder."""
    try:
        save_fn(str(output_file))
        return output_file
    except PermissionError:
        stamp = datetime.now().strftime("%H%M%S_%f")
        alt = output_file.with_name(f"{output_file.stem}_{stamp}{output_file.suffix}")
        save_fn(str(alt))
        return alt
