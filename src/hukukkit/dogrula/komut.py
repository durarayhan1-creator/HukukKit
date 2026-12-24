"""Taslaktaki karar ve kanun maddesi atıflarını resmî kaynaktan doğrular.

  hukukkit dogrula DOSYA [--json] [--oku-yok] [--bekleme SN] [--onbellek KLASÖR] [--onbellek-yok]

DOSYA "-" ise standart girdiden okunur. Her atıf için doğrulama kartı, EK: OKUNAMAYANLAR ve
"## KAYNAK LİNKLERİ (doğrulama için)" bloğu yazılır (--json: aynı içerik sözlük olarak).

Sonuçlar: EŞLEŞTİ (tek resmî kayıtla bütün alanlar tutuyor), KISMİ (kayıt bulundu, ✘ alan var), BELİRSİZ (birden çok
kayıt), EŞLEŞMEDİ (arama tamamlandı, kayıt yok), DOĞRULANAMADI (erişilemedi, arama ucu yok ya da aranamadı).
Bulunamayan atıf için link ya da künye üretilmez. Kaynaklar: Bedesten, Anayasa Mahkemesi Kararlar Bilgi Bankası,
mevzuat.gov.tr. İstemcilerin hız sınırı ve engel kuralları geçerlidir; yineleme yalnız o kurallardaki durumlardadır
(zaman aşımı ve kopan bağlantı bir kez; 429'da kaynak başına 10 dakikada bir bekleme).

Çıkış kodu: 0 bütün atıflar EŞLEŞTİ (ya da atıf yok), 1 en az bir atıf EŞLEŞTİ değil, 2 kullanım hatası.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

from ..arg import Ayristirici
from ..ayar import AyarHatasi
from .hizmet import ESLESTI, dogrula_sozluk

EN_AZ_BEKLEME = 1.0
EN_COK_BOYUT = 2_000_000      # bayt


class _KullanimHatasi(Exception):
    pass


def _ayristirici(prog: str) -> Ayristirici:
    ap = Ayristirici(prog=prog, description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("dosya", metavar="DOSYA", help='taslak metin dosyası (Markdown/düz metin); "-" standart girdi')
    ap.add_argument("--json", action="store_true", help="çıktıyı JSON olarak yaz")
    ap.add_argument("--oku-yok", action="store_true", help="kararların tam metnini okuma (yalnız künye karşılaştırması)")
    ap.add_argument("--bekleme", metavar="SN", help=f"istekler arası bekleme, saniye ({EN_AZ_BEKLEME:g} sn'nin altına inmez)")
    ap.add_argument("--onbellek", metavar="KLASÖR", type=Path, help="önbellek klasörü")
    ap.add_argument("--onbellek-yok", action="store_true", help="yanıt önbelleğini okuma ve yazma")
    ap.add_argument("--yargitay-site", action="store_true",
                    help="Yargıtay atıflarını ayrıca canlı Yargıtay Karar Arama sitesinde (karararama-services.yargitay.gov.tr) "
                         "esas/karar numarasıyla ara (atıf başına bir istek)")
    ap.add_argument("--yargitay-kayit", metavar="DİZİN", type=Path,
                    help="Yargıtay atıflarını ayrıca bu klasördeki kaydedilmiş karararama.yargitay.gov.tr sayfalarında ara "
                         "(.html, .mhtml, .webarchive; ağsız)")
    return ap


def _metin(yol: str) -> str:
    if yol == "-":
        ham = getattr(sys.stdin, "buffer", None)
        if ham is None:
            return sys.stdin.read()
        veri = ham.read(EN_COK_BOYUT + 1)      # yerel kod sayfasına (Windows) bağlı kalmadan UTF-8
        if len(veri) > EN_COK_BOYUT:
            raise _KullanimHatasi(f"girdi çok büyük (en çok {EN_COK_BOYUT} bayt)")
        try:
            return veri.decode("utf-8-sig")
        except UnicodeDecodeError:
            raise _KullanimHatasi("girdi UTF-8 metin değil") from None
    p = Path(yol)
    if not p.is_file():
        raise _KullanimHatasi(f"dosya bulunamadı: {yol}")
    if p.stat().st_size > EN_COK_BOYUT:
        raise _KullanimHatasi(f"dosya çok büyük (en çok {EN_COK_BOYUT} bayt)")
    try:
        return p.read_text(encoding="utf-8-sig")
    except UnicodeDecodeError:
        raise _KullanimHatasi("dosya UTF-8 metin değil") from None
    except OSError as hata:
        raise _KullanimHatasi(f"dosya okunamadı ({type(hata).__name__})") from None


def _bekleme(deger: str | None) -> float | None:
    if deger is None:
        return None
    try:
        sn = float(str(deger).strip().replace(",", "."))
    except ValueError:
        raise _KullanimHatasi("bekleme saniye cinsinden sayı olmalı") from None
    if sn != sn or sn in (float("inf"), float("-inf")):
        raise _KullanimHatasi("bekleme saniye cinsinden sayı olmalı")
    if sn < EN_AZ_BEKLEME:
        print(f"NOT: bekleme {EN_AZ_BEKLEME:g} sn'nin altına inemez; {EN_AZ_BEKLEME:g} sn kullanılıyor.", file=sys.stderr)
        sn = EN_AZ_BEKLEME
    return sn


def _kaynak(a, tasiyici, aym_tasiyici, mevzuat_tasiyici, saat, uyu):
    from ..karar import Onbellek, onbellek_klasoru
    from .kaynak import ResmiKaynak
    try:
        kok = onbellek_klasoru(a.onbellek)
    except AyarHatasi as hata:
        raise _KullanimHatasi(str(hata)) from None
    saat = saat or time.time
    return ResmiKaynak.kur(Onbellek(kok, saat=saat), tasiyici=tasiyici, aym_tasiyici=aym_tasiyici,
                           mevzuat_tasiyici=mevzuat_tasiyici, saat=saat, uyu=uyu or time.sleep,
                           bekleme=_bekleme(a.bekleme), onbellek_kullan=not a.onbellek_yok,
                           yargitay_site=a.yargitay_site, yargitay_kayit=a.yargitay_kayit)


def _yaz(metin: str) -> None:
    try:
        print(metin)
    except UnicodeEncodeError:          # konsol kod sayfası ✔/✘ yazamıyor (Windows): UTF-8 bayt yazılır
        sys.stdout.flush()
        sys.stdout.buffer.write((metin + "\n").encode("utf-8"))
        sys.stdout.buffer.flush()


def main(argv: list[str] | None = None, prog: str = "hukukkit dogrula", *, kaynak=None, tasiyici=None, aym_tasiyici=None,
         mevzuat_tasiyici=None, saat=None, uyu=None) -> int:
    """`kaynak` (hazır doğrulama kaynağı) ve taşıyıcılar, `saat`, `uyu` yalnız test içindir (sahte ağ)."""
    a = _ayristirici(prog).parse_args(argv)
    try:
        if a.yargitay_kayit is not None and not Path(a.yargitay_kayit).expanduser().is_dir():
            raise _KullanimHatasi("--yargitay-kayit bir klasör olmalı")
        metin = _metin(a.dosya)
        if kaynak is None:
            kaynak = _kaynak(a, tasiyici, aym_tasiyici, mevzuat_tasiyici, saat, uyu)
        try:
            sonuc = dogrula_sozluk(metin, kaynak=kaynak, oku=not a.oku_yok)
        except (ValueError, TypeError) as hata:
            raise _KullanimHatasi(str(hata)) from None
    except _KullanimHatasi as hata:
        print(f"HATA: {hata}", file=sys.stderr)
        return 2
    _yaz(json.dumps(sonuc, ensure_ascii=False, indent=2) if a.json else sonuc["rapor"])
    return 0 if all(k["sonuc"] == ESLESTI for k in sonuc["kartlar"]) else 1


if __name__ == "__main__":
    sys.exit(main())
