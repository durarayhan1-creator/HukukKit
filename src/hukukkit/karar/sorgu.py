"""Sorgu çevirici: kullanıcının yazdığı sorgudan arama kademeleri üretir. Ağ yok.

Kademeler: önce "ifade" (sözcükler yan yana, tırnaklı), sonra "VE" (bütün sözcükler zorunlu). AND/OR/NOT yazılmış
sorguda tek kademe vardır ("işleç"). Tırnaksız düz sözcük kaynaklarda VEYA sayıldığı için terimler "+" ile yazılır."""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, replace

KADEME_IFADE = "ifade"
KADEME_VE = "VE"
KADEME_VEYA = "VEYA"             # artık üretilmez; eski kayıtlardaki etiket
KADEME_ISLEC = "işleç"
KADEMELER = (KADEME_IFADE, KADEME_VE)
ISLECLER = frozenset({"AND", "OR", "NOT"})
KUCUK_ISLECLER = frozenset({"and", "or"})
BAGLACLAR = frozenset({
    "ve", "veya", "ile", "ya", "yahut", "ya da", "da", "de", "ki", "bir", "bu", "şu", "o", "için", "gibi", "olan",
    "olarak", "and", "or", "not",
})

_KESMELER = "'’‘`´ʼ"
_TIRNAK_ESLE = str.maketrans(dict.fromkeys("“”„«»", '"'))
_ISARET_BOSLUK = str.maketrans("+-", "  ")
# (işaret, gövde): gövde kapalı tırnaklı dizi ya da boşluksuz, tırnaksız dizi.
_R_ISLEC_PARCA = re.compile(r"""
    ([+-]?)
    ( "[^"]*"
    | [^\s"]+ )
""", re.VERBOSE)


@dataclass(frozen=True)
class Parca:
    tur: str                     # "sozcuk" | "ifade"
    metin: str
    isaret: str = ""             # "+" zorunlu | "-" hariç | ""


# ------------------------------------------------------------------ sözcük düzeyi
def _kucult(s: str) -> str:
    """Türkçe küçük harf (I -> ı, İ -> i)."""
    return s.replace("I", "ı").replace("İ", "i").lower()


def _on_isle(s: str) -> str:
    """NFC; tırnak türleri düz tırnak olur; eşi olmayan tırnak varsa hiçbir tırnak sayılmaz."""
    s = unicodedata.normalize("NFC", s).translate(_TIRNAK_ESLE)
    return s if s.count('"') % 2 == 0 else s.replace('"', " ")


def _islec_sozcugu(isaret: str, govde: str) -> str | None:
    """Parça işleçse büyük harfli adı. Küçük "not" işleç değildir (Türkçe sözcük)."""
    if isaret:
        return None
    if govde in KUCUK_ISLECLER:
        return govde.upper()
    return govde if govde in ISLECLER else None


def _kesme_eki_at(sozcuk: str) -> str:
    """Kesmeyle ayrılan eki atar (Kanun'un -> Kanun). Önünde harf ya da rakam olmayan kesme ek ayırmaz, tırnaktır:
    'ihtar'ın -> ihtar."""
    sozcuk = sozcuk.lstrip(_KESMELER)
    govde_basladi = False
    for i, c in enumerate(sozcuk):
        if c in _KESMELER and govde_basladi:
            return sozcuk[:i]
        govde_basladi = govde_basladi or c.isalnum()
    return sozcuk


def _temizle(parca: str) -> list[str]:
    """Metni yalnız harf ve rakamdan oluşan sözcüklere böler; kesme ekleri düşer."""
    sozcukler: list[str] = []
    for ham in parca.split():
        sozcukler += "".join(c if c.isalnum() else " " for c in _kesme_eki_at(ham)).split()
    return sozcukler


def _anlamli(sozcuk: str) -> bool:
    """Sayı ya da bağlaç olmayan, en az iki harfli sözcük."""
    return sozcuk.isdigit() or (len(sozcuk) > 1 and _kucult(sozcuk) not in BAGLACLAR)


# ------------------------------------------------------------------ ayrıştırma
def ayristir(sorgu: str) -> list[Parca]:
    """Sorgunun parçaları, yazılış sırasıyla; yinelenen atılır. İşleç sözcükleri de sıradan parça olarak döner."""
    if not isinstance(sorgu, str):
        raise TypeError("sorgu metin olmalı")
    tekil: dict[tuple[bool, str], Parca] = {}
    for isaret, govde in _R_ISLEC_PARCA.findall(_on_isle(sorgu)):
        if govde.startswith('"'):
            sozcukler = _temizle(govde.strip('"'))
            adaylar = [Parca("ifade" if len(sozcukler) > 1 else "sozcuk", " ".join(sozcukler), isaret)] if sozcukler else []
        else:
            adaylar = [Parca("sozcuk", s, "" if sira else isaret)
                       for sira, s in enumerate(_temizle(govde.translate(_ISARET_BOSLUK)))]
        for p in adaylar:
            tekil.setdefault((p.isaret == "-", _kucult(p.metin)), p)
    return list(tekil.values())


def kullanici_tirnagi(sorgu) -> bool:
    """Kullanıcı kapalı tırnak yazmış mı (tek sözcüklü tırnak da sayılır)."""
    return isinstance(sorgu, str) and '"' in _on_isle(sorgu)


def islec_kipi(sorgu) -> bool:
    """Tırnak dışında AND/OR/NOT (ya da and/or) var mı."""
    return isinstance(sorgu, str) and any(_islec_sozcugu(i, g) for i, g in _R_ISLEC_PARCA.findall(_on_isle(sorgu)))


def terim_listesi(sorgu: str) -> list[str]:
    """Aranan (hariç olmayan) ifadeler ve anlamlı sözcükler, Türkçe küçük harfle."""
    return [_kucult(p.metin) for p in ayristir(sorgu) if p.isaret != "-" and (p.tur == "ifade" or _anlamli(p.metin))]


# ------------------------------------------------------------------ yazım
def islec_sorgusu(sorgu: str) -> str:
    """İşleçli sorgunun temiz yazımı. Baştaki AND/OR ve sondaki işleç düşer; art arda işleçlerden ilki kalır. Terim
    önündeki NOT her yerde korunur ("NOT a AND b", "a AND NOT b"): düşseydi hariç terim aranan terime dönerdi."""
    yazilan: list[str] = []
    bekleyen: list[str] = []                 # sonraki terim gelirse yazılacak işleçler
    for isaret, govde in _R_ISLEC_PARCA.findall(_on_isle(sorgu)):
        islec = _islec_sozcugu(isaret, govde)
        if islec:
            if "NOT" not in bekleyen if islec == "NOT" else yazilan and not bekleyen:
                bekleyen.append(islec)
            continue
        sozcukler = _temizle(govde.translate(_ISARET_BOSLUK))
        if not sozcukler:
            continue
        if govde.startswith('"') and len(sozcukler) > 1:
            sozcukler = ['"' + " ".join(sozcukler) + '"']
        yazilan += [*bekleyen, isaret + sozcukler[0], *sozcukler[1:]]
        bekleyen = []
    return " ".join(yazilan)


def _aranan_var(islecli: str) -> bool:
    """`islec_sorgusu` çıktısında NOT ile hariç tutulmamış terim var mı."""
    onceki = None
    for isaret, govde in _R_ISLEC_PARCA.findall(islecli):
        islec = _islec_sozcugu(isaret, govde)
        if islec is None and onceki != "NOT":
            return True
        onceki = islec
    return False


def _yaz(parcalar: list[Parca], varsayilan: str) -> str:
    """Parçaları sorgu metnine çevirir. `varsayilan`: işaretsiz terimin alacağı işaret ("+" ya da "")."""
    ogeler = []
    for p in parcalar:
        if varsayilan and not p.isaret and p.tur == "sozcuk" and not _anlamli(p.metin):
            continue                         # bağlaç ve tek harf zorunlu tutulmaz
        ogeler.append((p.isaret or varsayilan) + (f'"{p.metin}"' if p.tur == "ifade" else p.metin))
    return " ".join(ogeler)


def _ve_metni(parcalar: list[Parca]) -> str:
    acik: list[Parca] = []
    for p in parcalar:
        if p.tur == "ifade" and p.isaret != "-":
            acik += [replace(p, tur="sozcuk", metin=s) for s in p.metin.split()]
        else:
            acik.append(p)
    metin = _yaz(acik, "+")
    zorunlu_var = any(o.startswith("+") for o in metin.split())
    return metin if zorunlu_var else _yaz(acik, "")


def ortuk_ifade(sorgu) -> str | None:
    """Tırnaksız, işleçsiz çok sözcüklü sorgunun tek ifade olarak yazımı; kenardaki bağlaçlar atılır. Uygun değilse None."""
    if not isinstance(sorgu, str) or islec_kipi(sorgu):
        return None
    parcalar = ayristir(sorgu)
    if any(p.tur == "ifade" for p in parcalar):
        return None
    olumlu = [p.metin for p in parcalar if p.isaret != "-"]
    anlamli_yerler = [i for i, s in enumerate(olumlu) if _anlamli(s)]
    if len(anlamli_yerler) < 2:              # kırpılınca en çok bir sözcük kalır
        return None
    ifade = Parca("ifade", " ".join(olumlu[anlamli_yerler[0]:anlamli_yerler[-1] + 1]), "+")
    return _yaz([ifade, *(p for p in parcalar if p.isaret == "-")], "")


def kademeler(sorgu: str) -> list[tuple[str, str]]:
    """Sırayla denenecek (kademe adı, gönderilecek sorgu) ikilileri; aranacak terim yoksa boş liste."""
    if islec_kipi(sorgu):
        metin = islec_sorgusu(sorgu)
        return [(KADEME_ISLEC, metin)] if _aranan_var(metin) else []
    parcalar = ayristir(sorgu)
    if all(p.isaret == "-" for p in parcalar):
        return []
    ve = _ve_metni(parcalar)
    if kullanici_tirnagi(sorgu):
        ifade = _yaz(parcalar, "+")          # kullanıcının ayırdığı sözcükler tek ifadeye birleştirilmez
    else:
        ifade = ortuk_ifade(sorgu) or ve
    adaylar = [(KADEME_IFADE, ifade)] + ([(KADEME_VE, ve)] if ve != ifade else [])
    return [(ad, metin) for ad, metin in adaylar if metin]


def ifade_sorgusu(sorgu: str) -> str | None:
    """Yalnız "ifade" kademesinin metni; yoksa None."""
    return dict(kademeler(sorgu)).get(KADEME_IFADE)
