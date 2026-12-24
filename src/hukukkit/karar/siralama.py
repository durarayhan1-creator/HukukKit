"""Arama sonuçlarını sıralar ve her öğeye "neden bu sonuç" açıklaması yazar. Ağ erişimi yoktur.

Kademe: öğelere kademe atanmışsa (kol verilen arama; karar.kademe) her modda önce kademe sırası (genel kurul, daire,
istinaf, yerel, tür belirsiz, AYM), kademe içinde aşağıdaki mod uygulanır.
Modlar:
  alaka_tarih (varsayılan): kademe -> alaka sınıfı (ALAKALI, KISMEN, ALAKA DOĞRULANMADI) -> ALAKALI katmanında karar
                            tarihi (yeniden eskiye; tarihsiz katmanın sonuna) -> kaynağın sunucu sırası (`alaka_sirasi`:
                            kaynak listeleri sıra sırasıyla dönüşümlü birleşir; aynı tarihte sıra korunur). KISMEN ve
                            ALAKA DOĞRULANMADI katmanlarında tarih anahtar değildir (sunucu sırası). Yalnız en yeni
                            bloğuna aday öğe katmanında ana öğelerin ardındadır. "En yeni" ayrı bloktur (karar.arama),
                            kademe bloklarından sonra gösterilir. Sınıfı atanmamış öğe ALAKALI katmanındadır.
                            Anahtar: alaka_tarih_anahtari.
  alaka                   : kademe -> sunucu sırası (sınıf katmanı yok).
  tarih                   : sunucu tarih sırasıyla çekilen küme yerelde de tarihe göre dizilir (kademe -> tarih).
Makul olmayan tarih (çözülemeyen, gelecekte, 1900'den önce ya da künye uyarısı taşıyan) "bilinmiyor" sayılır; tarih
modunda sona alınır.

Alaka sınıfı (alaka_olc): ifade sözcükleri sırayla, her sözcük kökünden
sonra ek serbest, sözcükler arasında en çok ARALIK_SOZCUK (4; HUKUKKIT_ALAKA_ARALIK) sözcük. Katlanmış metnin ilk 2000
karakterinde ya da gövdede yan atıf dışında en az bir geçiş = ALAKALI; geçiş var ama sayılmadıysa (yalnız yan atıf,
grupların bir kısmı, hariç terim metinde) KISMEN (kart gösterilmez, yalnız sayılır); aksi ya da metin okunmadıysa ALAKA
DOĞRULANMADI. "En yeni ALAKALI karar" hesabına yalnız ALAKALI girer. Eski "aynı cümle / 30 sözcük penceresi" ve "2/3
sözcük" kuralları kaldırıldı. Çekim eki yardımcıları (kok, _govdeler, terim_gecisleri) kol sınıflaması ve kök üretimi
için kalır.
"""
from __future__ import annotations

import dataclasses
import re
import unicodedata
from typing import Iterable, Mapping

from hukukkit.karar import kart as _kart
from hukukkit.karar.kart import EN_ESKI_YIL, tarih_coz
from hukukkit.karar.tipler import AramaOgesi
from hukukkit.harf import tr_kucuk

MODLAR = ("alaka_tarih", "alaka", "tarih")
VARSAYILAN_MOD = "alaka_tarih"

_KURUL_IFADELERI = ("genel kurul", "içtihadı birleştirme", "içtihatları birleştirme", "dava daireleri kurulu")
_TUR_DUZEYI = {"yargitay": (2, "daire"), "danistay": (2, "daire"), "danistay_ka": (2, "daire"), "kyb": (2, "daire"),
               "istinaf": (1, "istinaf"), "yerel": (0, "yerel")}
_ATILAN = {"ve", "veya", "ile", "and", "or"}
_R_TIRNAK = re.compile(r'"([^"]*)"|“([^”]*)”')
_KENAR = "\"'.,;:!?()[]{}“”‘’"


def _katla(s: str) -> str:
    return " ".join(tr_kucuk(unicodedata.normalize("NFC", s)).split())


def mahkeme_duzeyi(oge: AramaOgesi) -> tuple[int, str]:
    """(puan, ad): kurul (3) > daire (2) > istinaf (1) > yerel (0)."""
    ad = _katla(oge.mahkeme or "")
    if any(ifade in ad for ifade in _KURUL_IFADELERI):
        return 3, "kurul"
    if oge.mahkeme_turu in _TUR_DUZEYI:
        return _TUR_DUZEYI[oge.mahkeme_turu]
    if "bölge adliye" in ad:
        return 1, "istinaf"
    if "dairesi" in ad:
        return 2, "daire"
    return 0, "bilinmiyor"


def terimler(sorgu: str) -> list[str]:
    """Sorgunun terimleri: tırnaklı ifade tek terim, kalan sözcükler ayrı; katlanmış, yinelenmesiz."""
    sonuc: list[str] = []

    def ekle(t: str) -> None:
        if t and t not in sonuc:
            sonuc.append(t)

    sorgu = sorgu or ""
    for m in _R_TIRNAK.finditer(sorgu):
        ekle(_katla(m.group(1) or m.group(2) or ""))
    for sozcuk in _R_TIRNAK.sub(" ", sorgu).split():
        t = _katla(sozcuk.strip(_KENAR))
        if len(t) >= 2 and t not in _ATILAN:
            ekle(t)
    return sonuc


def terim_eslesmesi(sorgu: str, metin: str | None, *, gecis: bool = False):
    """(metinde geçen terim sayısı, toplam terim). Alt dize eşleşmesi; ifadede boşluklar esnek.
    gecis=True ise üçüncü öğe olarak toplam geçiş sayısı da döner: (geçen, toplam, geçiş)."""
    liste = terimler(sorgu)
    if metin is None:
        return (0, len(liste), 0) if gecis else (0, len(liste))
    katli = tr_kucuk(unicodedata.normalize("NFC", metin))
    sayilar = [len(re.findall(r"\s+".join(re.escape(p) for p in t.split()), katli)) for t in liste]
    gecen = sum(1 for n in sayilar if n)
    return (gecen, len(liste), sum(sayilar)) if gecis else (gecen, len(liste))


# ------------------------------------------------------------------ alaka sınıfı
ALAKALI = "ALAKALI"
KISMEN = "KISMEN"
DOGRULANMADI = "ALAKA DOĞRULANMADI"
SINIFLAR = (ALAKALI, KISMEN, DOGRULANMADI)
_SINIF_KATMANI = {ALAKALI: 0, None: 0, KISMEN: 1, DOGRULANMADI: 2}
_EKLER = ("ları", "leri", "sı", "si", "su", "sü", "lar", "ler", "ı", "i", "u", "ü")

# --- Türkçe ek yaklaşımı (yalnız çekim ekleri; türetme ekleri -cı, -lı, -sız, -lık … kabul edilmez) ---
_I_YER = "ǐ"                   # ASCII büyük "I" yer tutucusu: Türkçe metinde ı da i de olabilir ("KIRA", "ISTANBUL")
_UNLU = "aeıioöuüâîûǐ"
_DAR = "ıiuüǐ"
_V4 = "[ıiuüǐ]"
_V2 = "[ae]"
_IYELIK = rf"(?:s?{_V4}|{_V4}?m(?:{_V4}z)?|{_V4}?n{_V4}z)"           # -ı/-sı, -ım/-ımız, -ınız
_HAL = rf"(?:n?{_V4}n|[yn]?{_V4}|[yn]?{_V2}|n?[dt]{_V2}n?|y?l{_V2})"   # -ın/-nın, -ı/-yı, -a/-ya, -da/-dan, -la/-yla
_EK = rf"(?:l{_V2}r)?{_IYELIK}?{_HAL}?(?:ki)?(?:[dt]{_V4}r)?"           # çoğul + iyelik + hâl (+ki) (+ek-fiil -dır)
_KESME_EK = r"['’]\w+"
_YUMUSAK = {"p": "b", "ç": "c", "t": "d", "k": "ğ"}
_SERT = {"b": "p", "c": "ç", "d": "t", "ğ": "k", "g": "k"}
_UYUM = {"a": "ı", "ı": "ı", "e": "i", "i": "i", "o": "u", "u": "u", "ö": "ü", "ü": "ü", "â": "ı", "î": "i", "û": "u"}
_R_NUMARA = re.compile(r"\d+(?:/\d+)+")
_R_KISALTMA = re.compile(r"[A-ZÇĞİÖŞÜ]{2,6}")
_R_SAYI = re.compile(r"\d+(?:/\d+)*\.?")


def _q_katla(s: str) -> str:
    """Sorgu ve metin katlaması: NFC, ASCII "I" -> yer tutucu (ı/i), Türkçe küçük harf, boşluk tekleşir."""
    return " ".join(tr_kucuk(unicodedata.normalize("NFC", s).replace("I", _I_YER)).split())


def _metin_katla(metin: str) -> str:
    return tr_kucuk(unicodedata.normalize("NFC", metin).replace("I", _I_YER))


def kok(sozcuk: str) -> str:
    """Kaba kök: yaygın iyelik/çoğul eki atılır (kalan en az 4 harf olmalı). "davası" -> "dava", "planı" -> "plan"."""
    karsi = sozcuk.replace(_I_YER, "ı")
    for ek in _EKLER:
        if (karsi.endswith(ek) or karsi.endswith(ek.replace("i", "ı"))) and len(sozcuk) - len(ek) >= 4 \
                and not sozcuk.isdigit():
            return sozcuk[:-len(ek)]
    return sozcuk


def _harf(c: str) -> str:
    if c in "iı" or c == _I_YER:
        return f"[{c}{_I_YER}]" if c != _I_YER else "[ıi" + _I_YER + "]"
    return re.escape(c)


def _govdeler(sozcuk: str) -> tuple[set[str], set[str]]:
    """(serbest gövdeler, yalnız ünlüyle başlayan ek alan gövdeler). Ünsüz yumuşaması (p/ç/t/k -> b/c/d/ğ), son hecede
    dar ünlü düşmesi (fesih/feshi, hüküm/hükmü), tek heceli sözcükte ünsüz ikizleşmesi (hak/hakkı) ve bunların tersi."""
    g = kok(sozcuk)
    serbest, unlulu = {g}, set()
    if g != sozcuk:                                # sorgu ekli yazılmış: yalın biçim de serbest gövde
        if g[-1] in _SERT:
            serbest.add(g[:-1] + _SERT[g[-1]])
            unlulu.add(g)
        if len(g) >= 3 and g[-1] == g[-2] and g[-1] not in _UNLU:
            serbest.add(g[:-1])
        if len(g) >= 3 and g[-1] not in _UNLU and g[-2] not in _UNLU:
            onceki = [c for c in g[:-2] if c in _UNLU]
            if onceki:
                serbest.add(g[:-1] + _UYUM.get(onceki[-1].replace(_I_YER, "ı"), "ı") + g[-1])
    for h in list(serbest):
        if len(h) < 2 or h[-1] in _UNLU:
            continue
        yumusak = []
        if h[-1] in _YUMUSAK:
            yumusak.append(h[:-1] + _YUMUSAK[h[-1]])
            if h[-1] == "k" and h[-2] == "n":
                yumusak.append(h[:-1] + "g")
        unlulu.update(yumusak)
        if len(h) >= 4 and h[-2] in _DAR and h[-3] not in _UNLU:
            unlulu.add(h[:-2] + h[-1])
        if sum(1 for c in h if c in _UNLU) == 1 and len(h) <= 4:
            unlulu.update(x + x[-1] for x in [h] + yumusak)
    return serbest, unlulu - serbest


def _parca_govdesi(parca: str) -> str:
    """Tek parçanın (sözcük ya da numara) deseni; sözcük başı/sonu sınırı dışarıda kurulur."""
    if parca.isdigit() or _R_NUMARA.fullmatch(parca):
        return r"\s*/\s*".join(parca.split("/")) + rf"(?!\d)(?:{_KESME_EK})?"
    serbest, unlulu = _govdeler(parca)
    sonek = rf"(?:{_KESME_EK}|{_EK})"
    alt = ["".join(_harf(c) for c in g) + sonek for g in sorted(serbest, key=len, reverse=True)]
    alt += ["".join(_harf(c) for c in g) + f"(?=[{_UNLU}])" + sonek for g in sorted(unlulu, key=len, reverse=True)]
    return "(?:" + "|".join(alt) + ")"


@dataclasses.dataclass(frozen=True)
class _Terim:
    ic: str                    # katlanmış iç biçim (ASCII I yer tutucusuyla)
    tur: str = "sozcuk"        # sozcuk | ifade | bitisik (kısaltma + sayı: "TBK 49")

    @property
    def metin(self) -> str:
        return self.ic.replace(_I_YER, "ı")

    def desen(self) -> re.Pattern:
        if self.tur == "bitisik":
            kisaltma, sayi = self.ic.split(" ", 1)
            govde = (_parca_govdesi(kisaltma) + r"\s*(?:(?:m|md|madde)\.?\s*)?" + _parca_govdesi(sayi))
        else:
            govde = r"\s+".join(_parca_govdesi(p) + r"(?!\w)" for p in self.ic.split())
        return re.compile(r"(?<!\w)" + govde + r"(?!\w)")


def _terim_kur(t: str) -> _Terim:
    ic = _q_katla(t)
    return _Terim(ic, "ifade" if " " in ic else "sozcuk")


def terim_gecisleri(terimler_: Iterable, metin: str) -> dict[str, int]:
    """Her terimin (sözcük ya da ifade) metindeki geçiş sayısı (çekim eki yaklaşımı, büyük/küçük harf duyarsız)."""
    katli = _metin_katla(metin)
    sonuc: dict[str, int] = {}
    for t in terimler_:
        terim = t if isinstance(t, _Terim) else _terim_kur(t)
        sonuc[terim.metin] = len(terim.desen().findall(katli))
    return sonuc


@dataclasses.dataclass(frozen=True)
class AlakaOlcumu:
    sinif: str
    gecis: int | None          # ifade sınıfında ifadenin, öteki durumlarda sözcüklerin toplam geçişi; metin yoksa None
    not_: str                  # gerekçe ("ifade doğrulandı; ...")
    sayilar: dict              # terim -> geçiş


@dataclasses.dataclass
class _AlakaSorgusu:
    gruplar: list              # zorunlu gruplar: her grup seçenek terimler listesi (OR); gruptan biri yeter
    haric: list                # NOT ya da "-" ile hariç tutulan terimler (zorunlu sayılmaz)
    ifadeler: list             # tırnaklı ifadeler (işleçsiz kipte ALAKALI için metinde ifade olarak geçmeli)
    ortuk: _Terim | None       # tırnaksız çok terimli sorguda terim dizisi (yalnız "ifade doğrulandı" notu için)


def _parca_terimleri(govde: str) -> list[_Terim]:
    """Bir sorgu parçasının terimleri: tırnaklı ifade tek terim, "2099/10" tek terim, öteki sözcükler ayrı."""
    from hukukkit.karar.sorgu import _anlamli, _kesme_eki_at, _temizle
    if govde.startswith('"'):
        ic = " ".join(_temizle(govde.strip('"')))
        if not ic:
            return []
        t = _terim_kur(ic)
        return [t] if t.tur == "ifade" or _anlamli(ic) else []
    yalin = _kesme_eki_at(govde).strip(".,;:!?")
    if _R_NUMARA.fullmatch(yalin):
        return [_Terim(yalin)]
    return [_terim_kur(s) for s in _temizle(govde) if _anlamli(s)]


def _alaka_sorgusu(sorgu: str) -> _AlakaSorgusu:
    from hukukkit.karar.sorgu import _R_ISLEC_PARCA, _islec_sozcugu, _on_isle, islec_kipi
    s = _on_isle(sorgu or "").replace("(", " ( ").replace(")", " ) ")
    islec = islec_kipi(s)
    parcalar = [(i, g) for i, g in _R_ISLEC_PARCA.findall(s) if g not in ("(", ")")]
    birlesik: list[tuple[str, str, bool]] = []          # (işaret, gövde, kısaltma+sayı mı)
    i = 0
    while i < len(parcalar):
        isaret, govde = parcalar[i]
        if (i + 1 < len(parcalar) and _R_KISALTMA.fullmatch(govde) and not parcalar[i + 1][0]
                and _R_SAYI.fullmatch(parcalar[i + 1][1]) and not (islec and _islec_sozcugu("", govde))):
            birlesik.append((isaret, f"{govde} {parcalar[i + 1][1].rstrip('.')}", True))
            i += 2
            continue
        birlesik.append((isaret, govde, False))
        i += 1
    gruplar: list[list[_Terim]] = []
    haric: list[_Terim] = []
    ifadeler: list[_Terim] = []
    gorulen: set[str] = set()
    bekleyen_not = bekleyen_or = False
    for isaret, govde, bitisik in birlesik:
        if islec:
            op = _islec_sozcugu(isaret, govde)
            if op == "NOT":
                bekleyen_not = True
                continue
            if op == "OR":
                bekleyen_or = bool(gruplar)
                continue
            if op:
                continue
        terimler_ = [_Terim(_q_katla(govde), "bitisik")] if bitisik else _parca_terimleri(govde)
        if not terimler_:
            continue
        if isaret == "-" or bekleyen_not:
            haric.extend(t for t in terimler_ if t not in haric)
            bekleyen_not = bekleyen_or = False
            continue
        for k, t in enumerate(terimler_):
            if t.tur == "ifade" and not islec:
                if t not in ifadeler:
                    ifadeler.append(t)
                alt = [_Terim(p) for p in t.ic.split() if _anlamli_ic(p)]
            else:
                alt = [t]
            for a in alt:
                if k == 0 and bekleyen_or and gruplar and a is alt[0]:
                    if a not in gruplar[-1]:
                        gruplar[-1].append(a)
                    gorulen.add(a.ic)
                    continue
                if a.ic not in gorulen:
                    gorulen.add(a.ic)
                    gruplar.append([a])
        bekleyen_or = False
    ortuk = None
    if not islec and not ifadeler and len(gruplar) > 1:
        ortuk = _Terim(" ".join(g[0].ic for g in gruplar), "ifade")
    return _AlakaSorgusu(gruplar, haric, ifadeler, ortuk)


def _anlamli_ic(p: str) -> bool:
    from hukukkit.karar.sorgu import _anlamli
    return _anlamli(p.replace(_I_YER, "ı"))


def _ayrinti(sayilar: dict) -> str:
    return ", ".join(f"{('“' + t + '”') if ' ' in t else t} {n}" for t, n in sayilar.items())


# ------------------------------------------------------------------ yerel alaka ölçütü
# Metin Türkçe küçük harfe katlanır (İ -> i, I -> ı ya da i), şapka atılır,
# noktalama boşluk olur. İfade sözcükleri sırayla aranır; her sözcük kökünden sonra ek serbesttir ([\w-]*); ardışık iki
# sözcük arasında en çok ARALIK_SOZCUK sözcük bulunabilir. Bir geçiş, katlanmış metnin ilk 2000 karakterinde başlıyorsa
# her zaman, gövdede ise yalnız yan atıf değilse sayılır. Yan atıf: eşleşmenin 60 karakter ardında "başlıklı" ya da 150
# karakter önünde hem "tarife" hem "madde" geçer (AAÜT madde başlığı alıntısı türü).
ARALIK_SOZCUK = 4                # varsayılan; HUKUKKIT_ALAKA_ARALIK ortam değişkeni ya da işlev argümanı `aralik`
EN_COK_ARALIK = 20
BAS_KARAKTER = 2000
YAN_ARDI, YAN_ONU = 60, 150
_R_BASLIKLI = re.compile(r"ba[sş]l[ıiǐ]kl[ıiǐ]")
_R_TARIFE = re.compile(r"tar[ıiǐ]fe")
_GENITIF = ("nın", "nin", "nun", "nün", "ın", "in", "un", "ün")


def aralik_coz(deger=None) -> int:
    """Ölçütte sözcükler arası en çok serbest sözcük: argüman > HUKUKKIT_ALAKA_ARALIK ortam değişkeni > ARALIK_SOZCUK.
    Geçersiz ortam değeri yok sayılır (varsayılan); geçersiz argüman ValueError."""
    if deger is None:
        import os
        ham = (os.environ.get("HUKUKKIT_ALAKA_ARALIK") or "").strip()
        if ham.isascii() and ham.isdigit() and int(ham) <= EN_COK_ARALIK:
            deger = int(ham)
    if deger is None:
        deger = ARALIK_SOZCUK
    if isinstance(deger, bool) or not isinstance(deger, int) or not 0 <= deger <= EN_COK_ARALIK:
        raise ValueError(f"alaka_aralik 0 ile {EN_COK_ARALIK} arasında tamsayı olmalı")
    return deger


def olcut_katla(metin: str) -> str:
    """Ölçüt katlaması: NFC, ASCII "I" -> yer tutucu (ı/i), Türkçe küçük harf, şapka atılır, noktalama boşluk, tek boşluk."""
    k = _metin_katla(metin).replace("â", "a").replace("î", "i").replace("û", "u")
    return " ".join(re.sub(r"[^\w\s-]", " ", k).split())


def olcut_kokleri(sozcuk: str) -> tuple[set[str], set[str]]:
    """Katlanmış sözcüğün kökleri: (serbest kökler, yalnız ünlüyle süren kökler). Kaba kök (iyelik/çoğul atılır;
    tamlayan eki -ın/-nın de atılır), ünsüz yumuşaması (alacak/alacağ, ortaklık/ortaklığ), dar ünlü düşmesi
    (hüküm/hükm) ve ikizleşme (hak/hakk) biçimleri. Kökten sonra ek serbesttir."""
    adaylar = {sozcuk}
    for ek in _GENITIF:
        karsi = sozcuk.replace(_I_YER, "ı")
        if (karsi.endswith(ek) or karsi.endswith(ek.replace("i", "ı"))) and len(sozcuk) - len(ek) >= 4:
            adaylar.add(sozcuk[:-len(ek)])
            break
    serbest: set[str] = set()
    unlulu: set[str] = set()
    for a in adaylar:
        s_, u_ = _govdeler(a)
        serbest |= s_
        unlulu |= u_
        g = kok(a)
        if g and g[-1] in _SERT:                        # ortaklığ -> ortaklık, alacağ -> alacak
            serbest.add(g[:-1] + _SERT[g[-1]])
            unlulu.add(g)
    return serbest, unlulu - serbest


def _sozcuk_deseni(sozcuk: str) -> str:
    if sozcuk.isdigit():
        return re.escape(sozcuk) + r"(?!\d)"
    serbest, unlulu = olcut_kokleri(sozcuk)
    alt = ["".join(_harf(c) for c in k) for k in sorted(serbest, key=len, reverse=True)]
    alt += ["".join(_harf(c) for c in k) + f"(?=[{_UNLU}])" for k in sorted(unlulu, key=len, reverse=True)]
    return "(?:" + "|".join(alt) + r")[\w-]*"


def olcut_deseni(sozcukler: list[str], aralik: int | None = None) -> re.Pattern:
    """Sözcükler sırayla; her sözcük kökten sonra ek alabilir; aralarında en çok `aralik` sözcük serbest."""
    n = aralik_coz(aralik)
    ara = r"(?:\s+\S+){0," + str(n) + r"}?\s+"           # tembel: ardışık geçişler tek eşleşmeye yutulmaz
    govde = _sozcuk_deseni(sozcukler[0]) if sozcukler else ""
    for onceki, s in zip(sozcukler, sozcukler[1:]):
        if s.isdigit():
            # numara ("2099/10") ve kısaltma + sayı ("TBK 49") bitişiktir: arada yalnız "m", "md", "madde" olabilir
            govde += r"(?:\s+(?:m|md|madde))?\s+" + _sozcuk_deseni(s)
        else:
            govde += ara + _sozcuk_deseni(s)
    return re.compile(r"(?<!\w)" + govde)


def yan_atif_mi(katli: str, bas: int, son: int) -> bool:
    """Katlanmış metinde [bas, son) geçişi yan atıf mı (60 karakter ardında "başlıklı" ya da 150 karakter önünde hem
    "tarife" hem "madde")."""
    if _R_BASLIKLI.search(katli[son:son + YAN_ARDI]):
        return True
    once = katli[max(0, bas - YAN_ONU):bas]
    return bool(_R_TARIFE.search(once)) and "madde" in once


@dataclasses.dataclass(frozen=True)
class _OlcutGrubu:
    ad: str                    # gösterim (katlanmış, ı ile)
    desenler: tuple            # seçenek desenleri (OR grubu); biri yeter


def _olcut_gruplari(sorgu: str, aralik: int | None) -> tuple[list[_OlcutGrubu], list[_OlcutGrubu], bool]:
    """(zorunlu gruplar, hariç gruplar, işleç kipi mi). Tırnaksız sorguda bütün olumlu anlamlı sözcükler TEK sıralı
    ifadedir; tırnak yazılmışsa her tırnaklı ifade ve her ayrı sözcük ayrı gruptur; işleç kipinde OR seçenekleri."""
    from hukukkit.karar.sorgu import _anlamli, ayristir, islec_kipi, kullanici_tirnagi

    def grup(metin: str) -> _OlcutGrubu | None:
        sozcukler = [w for w in _q_katla(metin).split() if w.isdigit() or _anlamli_ic(w)]
        if not sozcukler:
            return None
        return _OlcutGrubu(" ".join(sozcukler).replace(_I_YER, "ı"), (olcut_deseni(sozcukler, aralik),))

    if islec_kipi(sorgu or ""):
        q = _alaka_sorgusu(sorgu)
        zorunlu = []
        for g in q.gruplar:
            alt = [x for x in (grup(t.ic) for t in g) if x]
            if alt:
                zorunlu.append(_OlcutGrubu(" | ".join(x.ad for x in alt), tuple(d for x in alt for d in x.desenler)))
        return zorunlu, [x for x in (grup(t.ic) for t in q.haric) if x], True
    parcalar = ayristir(sorgu or "")
    haric = [x for x in (grup(p.metin) for p in parcalar if p.isaret == "-") if x]
    olumlu = [p for p in parcalar if p.isaret != "-"]
    if kullanici_tirnagi(sorgu or ""):
        zorunlu = [x for x in (grup(p.metin) for p in olumlu if p.tur == "ifade" or _anlamli(p.metin)) if x]
    else:
        x = grup(" ".join(p.metin for p in olumlu))
        zorunlu = [x] if x else []
    tekil: list[_OlcutGrubu] = []
    for g in zorunlu:
        if g.ad not in (t.ad for t in tekil):
            tekil.append(g)
    return tekil, haric, False


def _gecisler(desenler, katli: str, sinir: int) -> tuple[int, int, int]:
    """(ilk 2000 karakterde, gövdede yan atıf dışı, gövdede yan atıf) geçiş sayıları."""
    bas = govde = yan = 0
    for d in desenler:
        for m in d.finditer(katli):
            if m.start() < sinir:
                bas += 1
            elif yan_atif_mi(katli, m.start(), m.end()):
                yan += 1
            else:
                govde += 1
    return bas, govde, yan


def alaka_olc(sorgu: str, metin: str | None, *, aralik: int | None = None) -> AlakaOlcumu:
    """Yerel alaka ölçütü (modül başındaki açıklama).

    ALAKALI: her zorunlu grup (tırnaksız sorguda bütün ifade) metnin ilk 2000 karakterinde ya da gövdede yan atıf
    dışında en az bir kez geçer ve hariç terim (NOT, "-") metinde geçmez. KISMEN (kart gösterilmez): geçiş var ama
    sayılmadı (yalnız yan atıf; grupların bir kısmı; hariç terim metinde). ALAKA DOĞRULANMADI: ölçütle geçiş yok ya da
    metin okunamadı. "Aynı cümle", 30 sözcük penceresi ve 2/3 sözcük kuralı yoktur."""
    if metin is None or not metin.strip():
        return AlakaOlcumu(DOGRULANMADI, None, "metin okunamadı", {})
    zorunlu, haric, islec = _olcut_gruplari(sorgu, aralik)
    if not zorunlu:
        return AlakaOlcumu(DOGRULANMADI, None, "sorguda ölçülecek terim yok", {})
    n = aralik_coz(aralik)
    katli = olcut_katla(metin)
    sinir = len(olcut_katla(metin[:BAS_KARAKTER]))
    olcumler = {g.ad: _gecisler(g.desenler, katli, sinir) for g in zorunlu}
    sayilar = {ad: b + gv for ad, (b, gv, _) in olcumler.items()}
    gecerli = [ad for ad, v in sayilar.items() if v]
    yan_toplam = sum(y for _, _, y in olcumler.values())
    ayrinti_ = "; ".join(f"{('“' + ad + '”') if ' ' in ad else ad} {b + gv} (ilk {BAS_KARAKTER} karakterde {b}, "
                         f"gövdede {gv}; yan atıf {y})" for ad, (b, gv, y) in olcumler.items())
    olcut = f"ölçüt: sözcükler sırayla, kök + ek, ara ≤ {n} sözcük"
    gecis = sum(sayilar.values())
    if len(gecerli) == len(zorunlu):
        ad = "sözcükler doğrulandı" if islec or len(zorunlu) > 1 else "ifade doğrulandı"
        olcum = AlakaOlcumu(ALAKALI, gecis, f"{ad} ({olcut}); {ayrinti_}", sayilar)
    elif all(sayilar[g.ad] or olcumler[g.ad][2] for g in zorunlu) and yan_toplam:
        olcum = AlakaOlcumu(KISMEN, gecis, f"yalnız yan atıfta geçiyor ({olcut}); {ayrinti_}", sayilar)
    elif gecerli:
        olcum = AlakaOlcumu(KISMEN, gecis, f"grupların {len(gecerli)}/{len(zorunlu)} tanesi metinde ({olcut}); "
                            f"{ayrinti_}", sayilar)
    else:
        olcum = AlakaOlcumu(DOGRULANMADI, 0, f"ölçütle geçiş yok ({olcut}); {ayrinti_}", sayilar)
    gecen_haric = {g.ad: sum(_gecisler(g.desenler, katli, sinir)[:2]) for g in haric}
    gecen_haric = {k: v for k, v in gecen_haric.items() if v}
    if gecen_haric:
        sinif_ = KISMEN if olcum.sinif == ALAKALI else olcum.sinif
        notu = (f"{olcum.not_}; hariç terim metinde geçiyor: {_ayrinti(gecen_haric)} (sınıf en çok KISMEN)")
        olcum = dataclasses.replace(olcum, sinif=sinif_, not_=notu)
    return olcum


def parca_yan_atif(sorgu: str, parca: str | None, *, aralik: int | None = None) -> bool:
    """Kaynağın verdiği metin parçasında (Yargıtay KA snippet) ölçütle geçiş var ve BÜTÜN geçişler yan atıf mı.
    Parça yoksa ya da geçiş yoksa False (öğe elenmez)."""
    if not parca or not parca.strip():
        return False
    zorunlu, _, _ = _olcut_gruplari(sorgu, aralik)
    katli = olcut_katla(parca)
    toplam = yan = 0
    for g in zorunlu:
        _, gv, y = _gecisler(g.desenler, katli, 0)
        toplam += gv + y
        yan += y
    return toplam > 0 and yan == toplam


def kademe_sinifi(kademe: str | None) -> tuple[str, str]:
    """Sunucunun sorguyu kendisi uyguladığı kaynakta (Bedesten) künye düzeyinde sınıf: (sınıf, not)."""
    if kademe == "ifade":
        return ALAKALI, "ifade doğrulandı — sunucu (ifade kademesi)"
    if kademe == "VE":
        return ALAKALI, "sözcükler doğrulandı — sunucu (VE kademesi)"
    if kademe == "işleç":
        return ALAKALI, "işleç sorgusu sunucuda uygulandı"
    if kademe == "süzgeç":
        return ALAKALI, "sorgusuz süzgeç araması (daire/esas/karar sunucuda uygulandı)"
    if kademe == "VEYA":
        return KISMEN, "sözcüklerden biri yeter — sunucu (VEYA kademesi)"
    return DOGRULANMADI, "bulma kademesi bilinmiyor"


def en_yeni_tarih(ogeler: Iterable[AramaOgesi], siniflar=(ALAKALI,)) -> str | None:
    """Verilen sınıflardaki öğelerin en yeni makul karar tarihi (GG.AA.YYYY) ya da None."""
    en = None
    for o in ogeler:
        if o.alaka_sinifi in siniflar:
            gun = makul_tarih(o)
            if gun is not None and (en is None or gun > en):
                en = gun
    return en.strftime("%d.%m.%Y") if en else None


def makul_tarih(oge: AramaOgesi):
    """Sıralamada kullanılacak tarih (date) ya da None (bilinmiyor)."""
    if oge.kunye_uyarisi:
        return None
    gun = tarih_coz((oge.karar_tarihi or "").strip())
    if gun is None or gun.year < EN_ESKI_YIL or gun > _kart.bugun():
        return None
    return gun


def _alaka(oge: AramaOgesi) -> int:
    """Sunucu (birleşik) sırası. Yalnız en yeni bloğuna aday öğe (alaka_sirasi None, yenilik) ana listenin ardındadır."""
    if oge.alaka_sirasi is not None:
        return oge.alaka_sirasi
    return oge.sunucu_sirasi + (10 ** 6 if oge.yenilik else 0)


def _kademe_notu(oge: AramaOgesi) -> str:
    if not oge.kademe:
        return ""
    sorgu = f" ({oge.gonderilen_sorgu})" if oge.gonderilen_sorgu else ""
    return f"bulma kademesi: {oge.kademe}{sorgu}; "


def _sira_notu(oge: AramaOgesi) -> str:
    if oge.alaka_sirasi is None and oge.yenilik:
        return f"en yeni bloğu adayı (ana listede değil; kendi listesinde sunucu sırası {oge.sunucu_sirasi})"
    if oge.alaka_sirasi is not None and oge.alaka_sirasi != oge.sunucu_sirasi:
        return f"alaka sırası {oge.alaka_sirasi} (kendi listesinde sunucu sırası {oge.sunucu_sirasi})"
    return f"alaka sırası {_alaka(oge)} (sunucu sırası)"


def _alaka_notu(oge: AramaOgesi) -> str:
    if not oge.alaka_sinifi:
        return ""
    gecis = f"; metinde {oge.alaka_gecis} geçiş" if oge.alaka_gecis is not None else ""
    yeni = "; en yeni bloğu adayı" if oge.yenilik else ""
    return f"alaka: {oge.alaka_sinifi} ({oge.alaka_notu or '-'}{gecis}){yeni}; "


def _kademe_sirasi(oge: AramaOgesi) -> int:
    """Kademe sırası (karar.kademe.SIRA); kademe atanmamış öğe (kol verilmeyen arama) 0: sıralamaya etkisi yok."""
    if oge.kademe_no is None:
        return 0
    from hukukkit.karar.kademe import sira_anahtari
    return sira_anahtari(oge.kademe_no)


def _tarihe_gore(liste: list[AramaOgesi]) -> list[AramaOgesi]:
    """tarih modu: kademe -> tarih (yeniden eskiye) -> sunucu sırası."""
    def anahtar(oge: AramaOgesi):
        kademe = _kademe_sirasi(oge)
        gun = makul_tarih(oge)
        return (kademe, 1, 0, _alaka(oge)) if gun is None else (kademe, 0, -gun.toordinal(), _alaka(oge))

    sonuc = []
    for oge in sorted(liste, key=anahtar):
        if makul_tarih(oge) is None:
            neden = "tarih bilinmiyor ya da makul değil; sona alındı"
        else:
            neden = f"tarih sırası (yeni→eski): {oge.karar_tarihi.strip()}"
        sonuc.append(dataclasses.replace(oge, neden=f"{_alaka_notu(oge)}{_kademe_notu(oge)}{neden}; {_sira_notu(oge)}"))
    return sonuc


def _yalniz_aday(oge: AramaOgesi) -> bool:
    """Yalnız en yeni bloğuna aday öğe (ana listede değil): kendi kademesi ve katmanında ana öğelerin ardındadır."""
    return oge.alaka_sirasi is None and oge.yenilik


def alaka_tarih_anahtari(oge: AramaOgesi) -> tuple:
    """alaka_tarih sıralama anahtarı:
    (kademe sırası, sınıf katmanı, yalnız en yeni adayı mı, [ALAKALI katmanında: tarihsiz mi, -tarih], sunucu sırası).
    ALAKALI katmanı (ALAKALI ve sınıfı atanmamış öğe) kademe içinde karar tarihine göre yeniden eskiye dizilir; tarihi
    makul olmayan (makul_tarih None) katmanın sonuna; aynı tarihte kaynağın sunucu sırası (`_alaka`) korunur. KISMEN ve
    ALAKA DOĞRULANMADI katmanları sunucu sırasındadır (tarih anahtarı 0)."""
    katman = _SINIF_KATMANI.get(oge.alaka_sinifi, 2)
    if katman == 0:
        gun = makul_tarih(oge)
        tarih = (1, 0) if gun is None else (0, -gun.toordinal())
    else:
        tarih = (0, 0)
    return (_kademe_sirasi(oge), katman, _yalniz_aday(oge), *tarih, _alaka(oge))


def _sunucu_sirasina_gore(liste: list[AramaOgesi], katmanli: bool) -> list[AramaOgesi]:
    """alaka_tarih (katmanli=True): alaka_tarih_anahtari; alaka: kademe -> sunucu sırası."""
    if katmanli:
        def notu(oge: AramaOgesi) -> str:
            if _SINIF_KATMANI.get(oge.alaka_sinifi, 2) != 0:
                return "sıra: kademe → sınıf → kaynak sunucu sırası; "
            if makul_tarih(oge) is None:
                return "sıra: kademe → sınıf → tarih (bilinmiyor ya da makul değil; ALAKALI katmanının sonuna); "
            return f"sıra: kademe → sınıf → tarih (yeni→eski: {oge.karar_tarihi.strip()}) → kaynak sunucu sırası; "
        return [dataclasses.replace(oge, neden=f"{_alaka_notu(oge)}{_kademe_notu(oge)}{notu(oge)}{_sira_notu(oge)}")
                for oge in sorted(liste, key=alaka_tarih_anahtari)]

    def anahtar(oge: AramaOgesi):
        return (_kademe_sirasi(oge), _alaka(oge))

    return [dataclasses.replace(oge, neden=f"{_alaka_notu(oge)}{_kademe_notu(oge)}{_sira_notu(oge)}")
            for oge in sorted(liste, key=anahtar)]


def _alakaya_gore(liste: list[AramaOgesi]) -> list[AramaOgesi]:
    return _sunucu_sirasina_gore(liste, katmanli=False)


def sirala(ogeler: Iterable[AramaOgesi], mod: str = VARSAYILAN_MOD, sorgu: str = "",
           metinler: Mapping[str, str] | None = None) -> list[AramaOgesi]:
    """Yeni liste döndürür; her öğenin `neden` alanı doludur. Girdi değişmez.
    `sorgu` ve `metinler` geriye uyum için kabul edilir; sıralamaya katılmaz."""
    if mod not in MODLAR:
        raise ValueError(f"geçersiz sıralama modu: {mod!r} (geçerli: {', '.join(MODLAR)})")
    liste = list(ogeler)
    if mod == "tarih":
        return _tarihe_gore(liste)
    return _sunucu_sirasina_gore(liste, katmanli=(mod == "alaka_tarih"))
