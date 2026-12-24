"""Kanun kısaltmaları ve mevzuat.gov.tr tertip bilgisi. Yalnız sabit tablo; ağ yok.

Tablo yalnız "hangi kanun" sorusuna numarayla cevap verir; madde, süre ya da tutar içermez. Buradaki numara bir
varsayımdır: istemci sayfadaki "Kanun Numarası" alanını yine denetler.
"""
from __future__ import annotations

import re
import unicodedata

from ..harf import tr_buyuk

KANUN_TURU = 1                      # mevzuat.gov.tr tür kodu: kanun
TERTIP_SIRASI = (5, 3, 4)           # numarayla aramada denenecek tertipler, sırayla
EN_COK_TERTIP_DENEMESI = 3
EN_COK_TERTIP_ISTEGI = 6            # bir numara çözümünün toplam istek bütçesi (yeniden denemeler dahil)

# Asıl kısaltmalar, hukuk alanına göre; her numara mevzuat.gov.tr aramasındaki resmî adla karşılaştırıldı (24.12.2026),
# karşılaştırılmayan kayıt eklenmez. kopru.py bir numaranın ilk, tamamı büyük harfli ve en çok 5 karakterlik
# anahtarını kanunun kısaltması olarak gösterir; başka yazımlar ES_ANLAMLILAR'a yazılır.
KISALTMALAR: dict[str, int] = {
    # anayasa
    "AY": 2709,
    # medeni hukuk, borçlar, ticaret
    "TMK": 4721, "TBK": 6098, "TTK": 6102, "KMK": 634, "MÖHUK": 5718, "KADASTRO": 3402,
    # ceza hukuku
    "TCK": 5237, "CMK": 5271, "CGTİK": 5275, "KABAHATLER": 5326, "ÇKK": 5395,
    # yargılama, icra, avukatlık
    "HMK": 6100, "İYUK": 2577, "İİK": 2004, "HUAK": 6325, "AVUKATLIK": 1136, "TEBLİGAT": 7201, "HARÇLAR": 492,
    # iş ve sosyal güvenlik
    "İŞK": 4857, "İMK": 7036, "STİSK": 6356, "İSGK": 6331, "SSGSSK": 5510,
    # tüketici, elektronik ticaret
    "TKHK": 6502, "ETK": 6563,
    # fikri haklar, rekabet, sermaye piyasası
    "SMK": 6769, "FSEK": 5846, "RKHK": 4054, "SPK": 6362,
    # bankacılık, kişisel veri
    "BANKACILIK": 5411, "KVKK": 6698,
    # vergi, gümrük, kamu alacağı
    "VUK": 213, "GVK": 193, "KVK": 5520, "KDVK": 3065, "ÖTVK": 4760, "DVK": 488, "AATUHK": 6183, "GÜMRÜK": 4458,
    # idare, yabancılar, trafik, taşınmaz, çevre
    "KİK": 4734, "DMK": 657, "YUKK": 6458, "KTK": 2918, "KAMULAŞTIRMA": 2942, "ÇEVRE": 2872, "İMAR": 3194,
}

# Aynı kanunun bilerek tanınan öbür yazımları (tam kanun adları genel olarak tanınmaz; onları resmî arama çözer).
ES_ANLAMLILAR: dict[str, int] = {
    "ANAYASA": 2709, "ANAYASASI": 2709, "TC ANAYASASI": 2709, "TÜRKİYE CUMHURİYETİ ANAYASASI": 2709,
    "MEDENİ KANUN": 4721, "BORÇLAR": 6098, "BORÇLAR KANUNU": 6098, "KAT MÜLKİYETİ": 634,
    "CGTİHK": 5275, "TEBLİGAT KANUNU": 7201, "HARÇLAR KANUNU": 492, "AVK": 1136, "AVUKATLIK KANUNU": 1136,
    "KDV": 3065, "ÖTV": 4760, "İMAR KANUNU": 3194, "ÇEVRE KANUNU": 2872,
    "İŞ KANUNU": 4857, "İSG": 6331, "SSGSS": 5510, "TÜKETİCİ": 6502,
}

# Kanun numarası -> mevzuat.gov.tr tertibi (5'ten farklı olanlar ve bilerek açık yazılanlar).
OZEL_TERTIP: dict[int, int] = {
    2004: 3,
    5846: 3,
    7201: 3,
    6183: 3,
    193: 4,
    213: 4,
    492: 5,
}

_R_TEK_HARF_ARASI = re.compile(r"(?<=\b\w) (?=\w\b)")


def _yalin(yazim: str) -> str:
    """Karşılaştırma anahtarı: Türkçe büyük harf, aksansız (İ/I, Ş/S, Â/A …), noktasız; tek tek yazılmış harfler bitişik."""
    ayrik = unicodedata.normalize("NFKD", tr_buyuk(unicodedata.normalize("NFC", yazim)))
    sade = "".join(h for h in ayrik if not unicodedata.combining(h) and h != ".")
    return _R_TEK_HARF_ARASI.sub("", " ".join(sade.split()))


# Asıl kısaltma sonra yazılır: çakışmada o kalır.
_ARAMA_TABLOSU = {_yalin(ad): no for tablo in (ES_ANLAMLILAR, KISALTMALAR) for ad, no in tablo.items()}


def kisaltma_coz(girdi) -> int | None:
    """Kısaltma ya da bilinen kısa ad -> kanun numarası ("iik", "İ.İ.K.", "Tebligat"); tanınmıyorsa None."""
    if not isinstance(girdi, str):
        return None
    return _ARAMA_TABLOSU.get(_yalin(girdi))


def tertip_adaylari(no: int) -> tuple[int, ...]:
    """Numara için denenecek tertipler: biliniyorsa kendi tertibi başta, ardından genel sıra."""
    ozel = OZEL_TERTIP.get(no)
    kalan = tuple(t for t in TERTIP_SIRASI if t != ozel)
    return (kalan if ozel is None else (ozel, *kalan))[:EN_COK_TERTIP_DENEMESI]
