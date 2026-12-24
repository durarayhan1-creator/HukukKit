"""Atıftaki künye ile resmî kaynaktan bulunan künyenin alan alan karşılaştırılması. Ağ erişimi yoktur.

Sonuç sözcükleri:
- EŞLEŞTİ: atıfta yazılı her alan (daire, esas, karar, tarih, başvuru no) tek bir resmî kayıtla aynı.
- KISMİ: kayıt numarayla (esas, karar ya da başvuru no) bulundu, en az iki alan tutuyor ama en az bir alan uyuşmuyor;
  uyuşmayan alan iki değeriyle yazılır (✘). ✘ alan düzeltilmeden atıf yapılmaz.
- BELİRSİZ: atıfla uyuşan birden çok farklı kayıt var; künye tek karara indirgenemedi (daire ya da tarih eklenmeli).
- EŞLEŞMEDİ: arama tamamlandı ama atıfla uyuşan kayıt bulunamadı. Link ve künye ÜRETİLMEZ.
- DOĞRULANAMADI: kaynağa erişilemedi, merci için arama ucu yok ya da atıf aranabilir değil. Link ve künye ÜRETİLMEZ.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from .. import daire as _daire

ESLESTI, KISMI, BELIRSIZ, ESLESMEDI, DOGRULANAMADI = "EŞLEŞTİ", "KISMİ", "BELİRSİZ", "EŞLEŞMEDİ", "DOĞRULANAMADI"
SONUCLAR = (ESLESTI, KISMI, BELIRSIZ, ESLESMEDI, DOGRULANAMADI)
AYNI, FARKLI, BICIM, YOK = "aynı", "farklı", "biçim farkı", "atıfta yok"

_R_NO = re.compile(r"\s*(\d{4})\s*/\s*(?:(\d{1,3})\s*[-–]\s*)?(\d{1,7})\s*")
_R_TARIH = re.compile(r"\s*(\d{1,2})[./-](\d{1,2})[./-](\d{4})\s*")
_R_TARIH_ISO = re.compile(r"\s*(\d{4})-(\d{2})-(\d{2})")


@dataclass(frozen=True)
class Alan:
    ad: str             # "daire" | "esas" | "karar" | "tarih" | "başvuru no"
    atif: str | None
    kaynak: str | None
    sonuc: str          # AYNI | FARKLI | BICIM | YOK


def no_karsilastir(atif: str | None, kaynak: str | None) -> str:
    """"YYYY/N" numaraları: aynı / biçim farkı (HGK "YYYY/3-N" ile "YYYY/N") / farklı."""
    if not atif:
        return YOK
    a, k = _R_NO.fullmatch(atif or ""), _R_NO.fullmatch(kaynak or "")
    if not a or not k:
        return FARKLI
    if (a.group(1), int(a.group(3))) != (k.group(1), int(k.group(3))):
        return FARKLI
    ek_a, ek_k = a.group(2), k.group(2)
    if ek_a and ek_k and int(ek_a) != int(ek_k):      # "2012/3-320" ile "2012/9-320": iki ayrı daire eki
        return FARKLI
    return AYNI if (ek_a or "") == (ek_k or "") else BICIM


def tarih_coz(s: str | None):
    if not s:
        return None
    m = _R_TARIH.fullmatch(s)
    if m:
        return int(m.group(3)), int(m.group(2)), int(m.group(1))
    m = _R_TARIH_ISO.match(s)
    if m:
        return int(m.group(1)), int(m.group(2)), int(m.group(3))
    return None


def tarih_karsilastir(atif: str | None, kaynak: str | None) -> str:
    if not atif:
        return YOK
    a, k = tarih_coz(atif), tarih_coz(kaynak)
    return AYNI if a is not None and a == k else FARKLI


# Daire/kurul normalleştirmesi bütün kaynaklar için tek yerdedir (hukukkit.daire); burada yalnız yeniden adlandırılır.
sade = _daire.sade
daire_norm = _daire.daire_norm


def daire_karsilastir(atif: str | None, kaynak: str | None) -> str:
    """Daire adı: atıftaki sözcükler kaynağın içinde ve sayılar birebir aynıysa aynı. "3. Hukuk Dairesi" ~ "3. HD";
    "İstanbul BAM 5. HD" ile "Ankara BAM 5. HD" farklıdır."""
    g = daire_norm(atif)
    if not g:
        return YOK
    k = daire_norm(kaynak)
    if not k:
        return FARKLI
    gt, kt = set(g.split()), set(k.split())
    if {x for x in gt if x.isdigit()} != {x for x in kt if x.isdigit()}:
        return FARKLI
    return AYNI if gt <= kt else FARKLI


KIMLIK_ALANLARI = ("esas", "karar", "başvuru no")


def degerlendir(atif_alanlari: dict, kaynak_alanlari: dict) -> tuple[bool, bool, tuple[Alan, ...]]:
    """(tam, kısmi, alanlar). Tam: karşılaştırılan her alan tutuyor ve en az bir numara tutuyor. Kısmi: bir numara tutuyor,
    en az iki alan tutuyor ama tam değil."""
    alanlar: list[Alan] = []
    for ad, islev in (("daire", daire_karsilastir), ("esas", no_karsilastir), ("karar", no_karsilastir),
                      ("başvuru no", no_karsilastir), ("tarih", tarih_karsilastir)):
        a, k = atif_alanlari.get(ad), kaynak_alanlari.get(ad)
        if a is None and k is None:
            continue
        alanlar.append(Alan(ad, a, k, islev(a, k)))
    tutan = [x for x in alanlar if x.sonuc in (AYNI, BICIM)]
    karsilastirilan = [x for x in alanlar if x.sonuc != YOK]
    kimlik = any(x.ad in KIMLIK_ALANLARI for x in tutan)
    tam = kimlik and bool(karsilastirilan) and len(tutan) == len(karsilastirilan)
    # AYM başvuru numarası kararı tek başına belirler: tutuyorsa öteki alan farkı KISMİ'dir (EŞLEŞMEDİ değil).
    basvuru = any(x.ad == "başvuru no" for x in tutan)
    kismi = kimlik and not tam and (len(tutan) >= 2 or basvuru)
    return tam, kismi, tuple(alanlar)


def karsilastir(atif_alanlari: dict, kaynak_alanlari: dict) -> tuple[str, tuple[Alan, ...]]:
    """Tek kayıt için (sonuç, alanlar): EŞLEŞTİ, KISMİ, EŞLEŞMEDİ ya da (karşılaştırılacak alan yoksa) DOĞRULANAMADI."""
    tam, kismi, alanlar = degerlendir(atif_alanlari, kaynak_alanlari)
    if not any(x.sonuc != YOK for x in alanlar):
        return DOGRULANAMADI, alanlar
    return (ESLESTI if tam else KISMI if kismi else ESLESMEDI), alanlar


def alan_ozeti(alanlar) -> str:
    """"daire ✔, esas ✔, tarih ✘ (atıf: 01.02.2099; kaynak: 02.02.2099)" — atıfta olmayan alan yazılmaz."""
    parcalar = []
    for x in alanlar:
        if x.sonuc == YOK:
            continue
        if x.sonuc == AYNI:
            parcalar.append(f"{x.ad} ✔")
        elif x.sonuc == BICIM:
            parcalar.append(f"{x.ad} ≈ (biçim farkı; atıf: {x.atif}; kaynak: {x.kaynak})")
        else:
            parcalar.append(f"{x.ad} ✘ (atıf: {x.atif}; kaynak: {x.kaynak or 'yok'})")
    return ", ".join(parcalar) or "karşılaştırılacak alan yok"
