"""Tek komut satırı girişi: `hukukkit kur|mcp|karar|mevzuat|dogrula ...`."""
from __future__ import annotations

import os
import sys

from . import __version__
from .arg import akislari_hazirla

YARDIM = """\
hukukkit {sürüm}: karar ve mevzuat arama, atıf doğrulama.

kullanım: hukukkit KOMUT ...

yapay zekâ uygulamasına bağlama:
  hukukkit kur [claude|chatgpt|antigravity|gemini-cli] [--kaldir] [--goster]
  hukukkit mcp [--http PORT]                                (MCP sunucusu; uygulama bunu kendisi başlatır)
  hukukkit mcp anahtar                                      (HTTP kipi için rastgele erişim anahtarı üretir)

karar ve mevzuat:
  hukukkit karar ara SORGU [--mahkeme TÜR,...] [--tarih-bas GG.AA.YYYY] [--tarih-bit GG.AA.YYYY] [--json]
  hukukkit karar getir KARAR_KİMLİĞİ [--json]
  hukukkit karar atif-listesi [KARTLAR.json] [--json]       (karar ve mevzuat kartları birlikte)
  hukukkit mevzuat ara SÖZCÜK [--tur TÜR] [--adet N] [--json]
  hukukkit mevzuat madde KANUN MADDE [--json]
  hukukkit mevzuat kart KANUN MADDE [MADDE ...] [--rg-denetle] [--rg-yok] [--json]
  hukukkit dogrula DOSYA [--json] [--oku-yok]               (metindeki karar ve madde atıflarını doğrular)

Her komutun yardımı: hukukkit KOMUT --help
Ayarlar: argüman, HUKUKKIT_* ortam değişkeni ya da ayar dosyası; varsayılan yoktur.
Çıktıları kullanmadan önce resmî kaynaktan denetleyin; hukuki değerlendirme ve sorumluluk avukattadır.
"""


def main(argv: list[str] | None = None) -> int:
    akislari_hazirla()
    try:
        kod = _calistir(argv)
        sys.stdout.flush()
        return kod
    except KeyboardInterrupt:
        print("durduruldu", file=sys.stderr)
        return 130
    except BrokenPipeError:             # çıktıyı okuyan (ör. head) kapandı; çıkıştaki boşaltma da hata vermesin
        try:
            os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
        except (OSError, ValueError):
            pass
        return 1


def _calistir(argv: list[str] | None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv or argv[0] in ("-h", "--help"):
        print(YARDIM.format(sürüm=__version__))
        return 0
    if argv[0] in ("--version", "-V"):
        print(__version__)
        return 0
    grup, kalan = argv[0], argv[1:]
    if grup == "kur":
        from .kur import main as kur_main
        return kur_main(kalan, prog="hukukkit kur")
    if grup == "karar":
        from .karar.komut import main as karar_main
        return karar_main(kalan, prog="hukukkit karar")
    if grup == "mevzuat":
        from .mevzuat.komut import main as mevzuat_main
        return mevzuat_main(kalan, prog="hukukkit mevzuat")
    if grup == "dogrula":
        from .dogrula.komut import main as dogrula_main
        return dogrula_main(kalan, prog="hukukkit dogrula")
    if grup == "mcp":
        from .mcp.komut import main as mcp_main
        return mcp_main(kalan, prog="hukukkit mcp")
    print(f"hukukkit: hata: bilinmeyen komut: {grup!r} (kur, mcp, karar, mevzuat ya da dogrula olmalı)", file=sys.stderr)
    print("yardım için: hukukkit --help", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
