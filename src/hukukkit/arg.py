"""Türkçe argparse: yardım ve hata iletileri Türkçe olur. Yalnız standart kütüphane.

argparse'in sabit İngilizce iletileri modül düzeyindeki `_` işleviyle gelir; bu modül onu, bilinen
iletiler için Türkçe karşılıkla değiştirir (bilinmeyen ileti olduğu gibi kalır). Bu modülü içe aktaran
her süreçte etkilidir.
"""
from __future__ import annotations

import argparse
import gettext as _gettext
import sys

TR = {
    "usage: ": "kullanım: ",
    "positional arguments": "konumsal argümanlar",
    "options": "seçenekler",
    "optional arguments": "seçenekler",
    "show this help message and exit": "bu yardımı göster ve çık",
    "the following arguments are required: %s": "şu argümanlar gerekli: %s",
    "unrecognized arguments: %s": "tanınmayan argümanlar: %s",
    "expected one argument": "bir değer bekleniyordu",
    "expected at least one argument": "en az bir değer bekleniyordu",
    "invalid choice: %(value)r (choose from %(choices)s)": "geçersiz seçim: %(value)r (şunlardan biri olmalı: %(choices)s)",
    "argument %(argument_name)s: %(message)s": "argüman %(argument_name)s: %(message)s",
    "not allowed with argument %s": "%s argümanıyla birlikte kullanılamaz",
    "ambiguous option: %(option)s could match %(matches)s": "belirsiz seçenek: %(option)s şunlardan biri olabilir: %(matches)s",
    "invalid %(type)s value: %(value)r": "geçersiz %(type)s değeri: %(value)r",
    "error: %s\n": "hata: %s\n",
}


def _tr(metin: str) -> str:
    return TR.get(metin, _gettext.gettext(metin))


argparse._ = _tr  # type: ignore[attr-defined]


def akislari_hazirla() -> None:
    """stdout ve stderr'i UTF-8 yapar: Windows'ta (yönlendirilmiş çıktı) ve ASCII yerelde Türkçe harf ile ✘, ⟦ gibi işaretler
    UnicodeEncodeError vermesin. Kodlanamayan karakter (tek başına vekil yarım) kaçışla yazılır."""
    for akis in (sys.stdout, sys.stderr):
        yeniden = getattr(akis, "reconfigure", None)
        if yeniden is not None:
            try:
                yeniden(encoding="utf-8", errors="backslashreplace")
            except (OSError, ValueError):
                pass


class Ayristirici(argparse.ArgumentParser):
    """-h/--help ve hata iletileri Türkçe olan ArgumentParser."""

    def __init__(self, *args, **kw):
        kw["add_help"] = False
        super().__init__(*args, **kw)
        self._positionals.title = "konumsal argümanlar"
        self._optionals.title = "seçenekler"
        self.add_argument("-h", "--help", action="help", default=argparse.SUPPRESS,
                          help="bu yardımı göster ve çık")

    def error(self, message: str):  # noqa: D401
        self.print_usage(sys.stderr)
        self.exit(2, f"{self.prog}: hata: {message}\n")
