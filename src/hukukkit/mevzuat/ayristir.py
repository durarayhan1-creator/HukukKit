"""mevzuat.gov.tr tam metin HTML'inin ayrıştırıcısı (Word'den dışa aktarılmış HTML). Yalnız standart kütüphane; ağ yok.

Yapı (canlı gözlem):
- Künye bloğu belgenin başında: `Kanun Numarası : N`, `Kabul Tarihi : g/a/yyyy`, `Yayımlandığı Resmî Gazete : Tarih : … Sayı : …`,
  `Yayımlandığı Düstur : Tertip : … Cilt : …`. İlk dolu paragraf mevzuatın adıdır. Tebliğlerde blok yoktur.
- Madde başı paragrafın başında `MADDE N-` (`GEÇİCİ MADDE N-`, `EK MADDE N-`, `MÜKERRER MADDE N-`, harfli `MADDE N/A-`; tire `-`, `–` ya da `—`).
  Kenar başlığı madde başından hemen önceki, yalnız kalın paragraftır. Fıkra `(N)` ile başlar; bentler ayrı paragraftır.
- Madde içi not: `(Değişik: …)`, `(Ek: …)`, `(Mülga: …)`, `(İptal: Anayasa Mahkemesi'nin … Kararı ile.)`.
- Dipnot işareti `<a href="#_ftnN">[N]</a>`; dipnot metni belge sonunda `<div id=ftnN>`.
- Gövdeden sonra `… İŞLENEMEYEN HÜKÜMLER` bölümü (başka kanunların `MADDE N –` başlarını içerir: gövdeye KARIŞMAZ) ve
  `… YÜRÜRLÜĞE GİRİŞ TARİHLERİNİ GÖSTERİR TABLO` başlığından sonra gerçek bir `<table>`.
"""
from __future__ import annotations

import re
from html.parser import HTMLParser

from ..harf import tr_buyuk, tr_kucuk
from .tipler import (MADDE_ONEKLERI, Belge, BelgeKunyesi, Fikra, Madde, MaddeAnahtari, Not, NotSinifi, TabloSatiri,
                     madde_turu)

# "pre": kaydedilmiş gerçek sayfada bazı madde grupları <p> yerine <pre> paragraflarıyla geliyor.
_BLOK = {"p", "h1", "h2", "h3", "h4", "h5", "h6", "li", "div", "body", "blockquote", "center", "pre", "section", "article",
         "dd", "dt", "address"}
_ATLA = {"script", "style", "head", "title", "xml"}
_R_DIPNOT_REF = re.compile(r"#_?ftn(\d{1,4})$")
_R_DIPNOT_DIV = re.compile(r"_?ftn(\d{1,4})$")
_R_KALIN_STIL = re.compile(r"font-weight\s*:\s*(bold|[6-9]00)", re.I)
_R_NORMAL_STIL = re.compile(r"font-weight\s*:\s*(normal|[1-4]00)\b", re.I)
_R_DIPNOT_AD = re.compile(r"_ftnref(\d{1,4})$")
_R_CSS_KURAL = re.compile(r"(?<![^{}])([^{}]+)\{([^{}]*)\}")     # geriye bakış: süslü parantezsiz uzun metinde karesel süre olmasın
_R_CSS_SINIF = re.compile(r"\.([A-Za-z0-9_-]+)\s*$")
_R_ORTALI_STIL = re.compile(r"text-align\s*:\s*center", re.I)

_R_MADDE_BASI = re.compile(
    r"(?:(?P<tur>(?:(?:EK|Ek)\s+)?(?:GEÇİCİ|Geçici|GEÇICI)|EK|Ek|MÜKERRER|Mükerrer)\s+)?(?:MADDE|Madde)\s+(?P<no>\d{1,4})"
    r"(?:\s*/\s*(?P<harf>[A-ZÇĞİÖŞÜa-zçğıöşü]))?\s*[-–—]\s*")
_R_FIKRA = re.compile(r"\((\d{1,3})\)")
_R_NOT_BASI = re.compile(r"\((?:Başlığı(?:yla|\s+ile)\s+[Bb]irlikte\s+)?(?:Değişik|Ek|Mülga|İptal|Yeniden\s+düzenleme)\b"
                         r"[^():]{0,60}:")
_R_TARIH = re.compile(r"(?<!\d)(\d{1,2})[./](\d{1,2})[./](\d{4})(?!\d)")
_R_SIRA_EKI = r"\s*['’]?\s*(?:[ıiuü]?nc[ıiuü]|[ıiuü]nc[ıiuü])\s+madde"


# ------------------------------------------------------------------ HTML -> paragraf akışı
class _Paragraf:
    __slots__ = ("metin", "kalin", "ortali", "dipnotlar")

    def __init__(self, metin: str, kalin: bool, ortali: bool, dipnotlar: tuple[int, ...]):
        self.metin, self.kalin, self.ortali, self.dipnotlar = metin, kalin, ortali, dipnotlar

    def __repr__(self):  # pragma: no cover - hata ayıklama
        return f"_Paragraf({self.metin[:40]!r}, kalin={self.kalin}, ortali={self.ortali})"


class _Toplayici(HTMLParser):
    """Paragrafları (metin, yalnız kalın mı, ortalı mı, dipnot işaretleri), tabloları ve dipnot metinlerini sırayla toplar."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.akis: list = []                     # _Paragraf ya da ("tablo", [[hücre, ...], ...])
        self.dipnotlar: dict[int, str] = {}
        self._atla = 0
        self._satir_ici: list[tuple[str, bool | None]] = []     # (tag, kalın mı: True/False/None = belirtilmemiş)
        self._parcalar: list[tuple[str, bool, bool]] = []     # (metin, kalın mı, dipnot işareti mi)
        self._p_kalin: bool | None = None
        self._kalin_siniflar: set[str] = set()      # <style> içindeki font-weight:bold sınıfları (Word dışa aktarımı)
        self._normal_siniflar: set[str] = set()
        self._stil_metni: list[str] | None = None
        self.dipnot_basliklari: dict[int, str] = {}   # <a name="_ftnrefN" title="[N] …"> (kaydedilmiş sayfalarda)
        self._p_ortali = False
        self._p_dipnot: list[int] = []
        self._dn_ref_derinlik: int | None = None   # açık bağlantısız MsoFootnoteReference span'ı (satır içi derinlik)
        self._isaret: int | None = None          # açık dipnot işareti bağlantısı
        self._isaret_derinlik = 0
        self._dipnot_div: int | None = None
        self._div_derinlik = 0
        self._dipnot_div_derinlik = 0
        self._dipnot_parca: list[str] = []
        self._tablolar: list[list[list[str]]] = []      # iç içe tablo yığını
        self._hucre: list[str] | None = None

    # --- yardımcılar ---
    def _kalin_mi(self) -> bool:
        """En içteki açık belirtim geçerlidir (ör. kalın paragraf içinde font-weight:normal span normaldir)."""
        for _, k in reversed(self._satir_ici):
            if k is not None:
                return k
        return bool(self._p_kalin)

    def _kalinlik(self, tag: str, a: dict) -> bool | None:
        if tag in ("b", "strong") or (tag.startswith("h") and len(tag) == 2 and tag[1].isdigit()):
            return True
        stil = a.get("style", "")
        if _R_KALIN_STIL.search(stil):
            return True
        if _R_NORMAL_STIL.search(stil):
            return False
        siniflar = set(a.get("class", "").split())
        if siniflar & self._kalin_siniflar:
            return True
        if siniflar & self._normal_siniflar:
            return False
        return None

    def _stil_isle(self, css: str) -> None:
        for m in _R_CSS_KURAL.finditer(re.sub(r"/\*.*?\*/", " ", css, flags=re.S)):
            govde = m.group(2)
            hedef = (self._kalin_siniflar if _R_KALIN_STIL.search(govde)
                     else self._normal_siniflar if _R_NORMAL_STIL.search(govde) else None)
            if hedef is None:
                continue
            for secici in m.group(1).split(","):
                sm = _R_CSS_SINIF.search(secici.strip())
                if sm:
                    hedef.add(sm.group(1))

    def _bosalt(self) -> None:
        """Açık paragrafı akışa ekler. Yalnız-kalın hesabına dipnot işareti metni katılmaz."""
        if not self._parcalar:
            self._p_dipnot = []
            return
        metin = " ".join("".join(m for m, _, _ in self._parcalar).split())
        harf = [(len("".join(m.split())), k) for m, k, isaret in self._parcalar if not isaret]
        tum = sum(n for n, _ in harf)
        kalin = tum > 0 and sum(n for n, k in harf if k) == tum
        if metin:
            self.akis.append(_Paragraf(metin, kalin, self._p_ortali, tuple(self._p_dipnot)))
        self._parcalar, self._p_dipnot = [], []

    def _metin_ekle(self, metin: str, isaret: bool) -> None:
        if self._dipnot_div is not None:
            self._dipnot_parca.append(metin)
        elif self._hucre is not None:
            self._hucre.append(metin)
        elif (self._dn_ref_derinlik is not None and not isaret
              and (num := re.fullmatch(r"\[?\s*(\d{1,4})\s*\]?", metin.strip()))):
            # Word'ün bağlantısız dipnot numarası, "2" ya da "[2]" (class=MsoFootnoteReference, font-weight:normal):
            # başlığı 'kalın değil' yapıp metne yapışmasın; numara dipnot işareti olarak tutulur
            self._p_dipnot.append(int(num.group(1)))
        else:
            self._parcalar.append((metin, self._kalin_mi(), isaret))

    # --- HTMLParser ---
    def handle_starttag(self, tag, attrs):
        a = {k: (v or "") for k, v in attrs}
        if tag in _ATLA:
            self._atla += 1
            if tag == "style":
                self._stil_metni = []
            return
        if self._atla:
            return
        stil = a.get("style", "")
        if tag == "div":
            self._div_derinlik += 1
            m = _R_DIPNOT_DIV.fullmatch(a.get("id", ""))
            if m and self._dipnot_div is None:
                self._bosalt()
                self._dipnot_div = int(m.group(1))
                self._dipnot_div_derinlik = self._div_derinlik
                self._dipnot_parca = []
                return
        if tag == "table":
            if self._dipnot_div is None and not self._tablolar:
                self._bosalt()
            self._tablolar.append([])
            return
        if tag == "tr" and self._tablolar:
            self._tablolar[-1].append([])
            return
        if tag in ("td", "th") and self._tablolar:
            if not self._tablolar[-1]:
                self._tablolar[-1].append([])
            self._hucre = []
            return
        if tag == "br":
            if self._hucre is not None or self._dipnot_div is not None:
                self._metin_ekle(" ", False)
            else:
                ortali, kalin = self._p_ortali, self._p_kalin
                self._bosalt()
                self._p_ortali, self._p_kalin = ortali, kalin
            return
        if tag in _BLOK:
            if self._hucre is not None or self._dipnot_div is not None:
                self._metin_ekle(" ", False)
                return
            self._bosalt()
            if tag != "div":
                self._p_ortali = a.get("align", "").lower() == "center" or bool(_R_ORTALI_STIL.search(stil)) or tag == "center"
                self._p_kalin = self._kalinlik(tag, a)
            return
        if tag == "a":
            # Dipnot işareti: canlı yanıtta href="#_ftnN"; tarayıcıdan kaydedilen sayfada yalnız name="_ftnrefN" (+ title).
            m = _R_DIPNOT_REF.search(a.get("href", "")) or _R_DIPNOT_AD.fullmatch(a.get("name", ""))
            if m and self._dipnot_div is None and self._hucre is None:
                self._isaret = int(m.group(1))
                self._isaret_derinlik = len(self._satir_ici) + 1
                baslik = " ".join(a.get("title", "").split())
                if baslik:
                    self.dipnot_basliklari.setdefault(self._isaret, re.sub(r"^\[\s*\d{1,4}\s*\]\s*", "", baslik))
        if (tag == "span" and self._dn_ref_derinlik is None and self._isaret is None
                and "MsoFootnoteReference" in a.get("class", "").split()):
            self._dn_ref_derinlik = len(self._satir_ici) + 1
        self._satir_ici.append((tag, self._kalinlik(tag, a)))

    def handle_startendtag(self, tag, attrs):
        if tag == "br":
            self.handle_starttag(tag, attrs)

    def handle_endtag(self, tag):
        if tag in _ATLA:
            self._atla = max(0, self._atla - 1)
            if tag == "style" and self._stil_metni is not None:
                self._stil_isle("".join(self._stil_metni))
                self._stil_metni = None
            return
        if self._atla:
            return
        if tag == "div":
            if self._dipnot_div is not None and self._div_derinlik == self._dipnot_div_derinlik:
                metin = " ".join("".join(self._dipnot_parca).split())
                metin = re.sub(r"^\[\s*\d{1,4}\s*\]\s*", "", metin)
                self.dipnotlar.setdefault(self._dipnot_div, metin)
                self._dipnot_div = None
            self._div_derinlik = max(0, self._div_derinlik - 1)
            if self._dipnot_div is None and self._hucre is None:
                self._bosalt()
            return
        if tag in ("td", "th") and self._tablolar:
            if self._hucre is not None and self._tablolar[-1]:
                self._tablolar[-1][-1].append(" ".join("".join(self._hucre).split()))
            self._hucre = None
            return
        if tag == "table" and self._tablolar:
            tablo = [s for s in self._tablolar.pop() if any(h for h in s)]
            if self._tablolar:                  # iç tablo: satırlarını dış tablonun hücresine metin olarak ekle
                if self._hucre is not None:
                    self._hucre.append(" ".join(" | ".join(s) for s in tablo))
            elif self._dipnot_div is None:
                self.akis.append(("tablo", tablo))
            return
        if tag in _BLOK:
            if self._hucre is None and self._dipnot_div is None:
                self._bosalt()
                self._p_ortali = self._p_kalin = False
            return
        for i in range(len(self._satir_ici) - 1, -1, -1):
            if self._satir_ici[i][0] == tag:
                if tag == "a" and self._isaret is not None and i + 1 == self._isaret_derinlik:
                    self._p_dipnot.append(self._isaret)
                    self._isaret = None
                if self._dn_ref_derinlik is not None and i + 1 <= self._dn_ref_derinlik:
                    self._dn_ref_derinlik = None
                del self._satir_ici[i:]
                break

    def handle_data(self, data):
        if self._stil_metni is not None:
            self._stil_metni.append(data)
            return
        if self._atla or not data:
            return
        self._metin_ekle(data.replace("\xa0", " "), self._isaret is not None)

    def bitir(self):
        self.close()
        self._bosalt()
        while self._tablolar:
            tablo = [s for s in self._tablolar.pop() if any(h for h in s)]
            if not self._tablolar:
                self.akis.append(("tablo", tablo))
        return self


def html_coz(icerik: bytes | str) -> str:
    """Gövdeyi metne çevirir: UTF-8 (gözlenen; gövdedeki meta windows-1254 dese de), olmazsa windows-1254."""
    if isinstance(icerik, str):
        return icerik
    if icerik.startswith(b"\xef\xbb\xbf"):
        icerik = icerik[3:]
    try:
        return icerik.decode("utf-8")
    except UnicodeDecodeError:
        return icerik.decode("cp1254", errors="replace")


def _topla(html: str) -> _Toplayici:
    t = _Toplayici()
    t.feed(html)
    return t.bitir()


# ------------------------------------------------------------------ belge yapısı
def madde_basi(metin: str) -> tuple[MaddeAnahtari, int] | None:
    """Paragraf bir madde başıysa (anahtar, etiketten sonraki konum)."""
    m = _R_MADDE_BASI.match(metin)
    if not m:
        return None
    harf = (m.group("harf") or "").replace("i", "İ").upper()
    return MaddeAnahtari(madde_turu(m.group("tur")), int(m.group("no")), harf), m.end()


def _buyuk(s: str) -> str:
    return tr_buyuk(s)


def _govde_sonu_mu(metin: str) -> str | None:
    """Bölüm başlığı mı? Büyük harfle yazılmış asıl metinde aranır (gövde içindeki küçük harfli anılma başlık sayılmaz).
    `metin` başlık paragrafı ve ardındaki iki paragrafın birleşimi olabilir (başlık birden çok paragrafa bölünebilir)."""
    b = " ".join(metin.split())
    if "İŞLENEMEYEN HÜKÜMLER" in b:
        return "islenemeyen"
    if ("YÜRÜRLÜĞE GİRİŞ TARİHLERİNİ GÖSTERİR" in b or "EK VE DEĞİŞİKLİK GETİREN" in b
            or ("YÜRÜRLÜĞE GİRİŞ" in b and "TABLO" in b)):
        return "tablo"
    return None


def _baslik_penceresi(akis: list, i: int) -> str:
    """i'deki paragraf ve ardından gelen en çok iki kalın/ortalı paragrafın metni (bölünmüş başlıklar için)."""
    parcalar = [akis[i].metin]
    for p in akis[i + 1:i + 3]:
        if not isinstance(p, _Paragraf) or not (p.kalin or p.ortali) or madde_basi(p.metin):
            break
        parcalar.append(p.metin)
    return " ".join(parcalar)


def _baslik_adayi(p) -> bool:
    return (isinstance(p, _Paragraf) and p.kalin and not p.metin.startswith("(") and len(p.metin) <= 200
            and madde_basi(p.metin) is None)


def _ust_basliklar(akis: list, bas: int, alt_sinir: int) -> int:
    """`bas` konumundaki madde başından önceki başlık bloğunun ilk konumu (blok yoksa `bas`)."""
    i = bas
    while i - 1 >= alt_sinir and _baslik_adayi(akis[i - 1]):
        i -= 1
    return i


_R_ISARET = re.compile(r"\s*\[\d{1,4}\]")


def _kenar_basligi(akis: list, blok_bas: int, bas: int) -> tuple[str, tuple[int, ...]]:
    """Bloktaki son, ortalı olmayan ve tümü büyük harf olmayan paragraf: (dipnot işaretsiz metin, dipnot işaretleri)."""
    for p in reversed(akis[blok_bas:bas]):
        if p.ortali:
            continue
        harfler = [c for c in p.metin if c.isalpha()]
        if harfler and p.metin == _buyuk(p.metin):
            continue
        return " ".join(_R_ISARET.sub("", p.metin).split()), p.dipnotlar
    return "", ()


def _parantez_sonu(metin: str, bas: int) -> int | None:
    """`bas`taki "("nun kapandığı konumdan bir sonrası; kapanmıyorsa None."""
    derinlik = 0
    for i in range(bas, len(metin)):
        c = metin[i]
        if c == "(":
            derinlik += 1
        elif c == ")":
            derinlik -= 1
            if derinlik == 0:
                return i + 1
    return None


def parantez_notlari(metin: str) -> list[str]:
    """Metindeki `(Değişik|Ek|Mülga|İptal|Yeniden düzenleme …: …)` notları, metinden aynen."""
    notlar, i = [], 0
    while True:
        m = _R_NOT_BASI.search(metin, i)
        if not m:
            return notlar
        son = _parantez_sonu(metin, m.start())
        if son is None:             # kapanmayan not sonrakileri yutmasın
            i = m.end()
            continue
        notlar.append(metin[m.start():son])
        i = son


def _fikra_no(metin: str) -> int | None:
    """Metin (baştaki parantezli notlar atlanarak) "(N)" ile başlıyorsa N."""
    i = 0
    while True:
        while i < len(metin) and metin[i] == " ":
            i += 1
        m = _R_NOT_BASI.match(metin, i)
        if m:
            son = _parantez_sonu(metin, i)
            if son is None:
                return None
            i = son
            continue
        f = _R_FIKRA.match(metin, i)
        return int(f.group(1)) if f else None


def _tablo_satirlari(tablo: list[list[str]]) -> list[str]:
    return [" | ".join(h for h in satir if h) for satir in tablo if any(satir)]


def _yalniz_not(metin: str) -> bool:
    """Metin yalnız parantezli notlardan ve dipnot işaretlerinden mi oluşuyor?"""
    metin = _R_ISARET.sub("", metin).strip()
    for n in parantez_notlari(metin):
        metin = metin.replace(n, "", 1)
    return not metin.strip(" .;")


def _fikralar(paragraflar: list, etiket_sonu: int) -> tuple[tuple[Fikra, ...], tuple[int, ...]]:
    fikralar: list[list] = []        # [no, [satırlar]]
    dipnot: list[int] = []
    for sira, p in enumerate(paragraflar):
        if isinstance(p, tuple):     # gövde içindeki tablo
            satirlar = _tablo_satirlari(p[1])
            if not fikralar:
                fikralar.append([None, []])
            fikralar[-1][1].extend(satirlar)
            continue
        dipnot.extend(n for n in p.dipnotlar if n not in dipnot)
        no = _fikra_no(p.metin[etiket_sonu:] if sira == 0 else p.metin)
        if sira == 0 or (no is not None and fikralar):
            fikralar.append([no, [p.metin]])
        else:
            fikralar[-1][1].append(p.metin)
    if len(fikralar) == 1 and fikralar[0][0] is None:
        return (Fikra(None, "\n".join(fikralar[0][1])),), tuple(dipnot)
    # "MADDE N- (Değişik: …)" satırı tek başınaysa ve ardından "(1)" geliyorsa: madde başı ilk numaralı fıkraya katılır.
    if (len(fikralar) > 1 and fikralar[0][0] is None and fikralar[1][0] is not None and len(fikralar[0][1]) == 1
            and _yalniz_not(paragraflar[0].metin[etiket_sonu:])):
        fikralar[1][1].insert(0, fikralar[0][1][0])
        del fikralar[0]
    return tuple(Fikra(no, "\n".join(s)) for no, s in fikralar), tuple(dipnot)


def _kunye(akis: list, son: int) -> BelgeKunyesi:
    parcalar: list[str] = []
    ad = None
    for p in akis[:son][:60]:
        if isinstance(p, tuple):
            parcalar.extend(h for satir in p[1] for h in satir)
            if ad is None:
                ilk = next((h for satir in p[1] for h in satir if h), None)
                ad = ilk
        else:
            parcalar.append(p.metin)
            if ad is None:
                ad = p.metin
    metin = " ".join(parcalar)

    def bul(desen: str, grup: int = 1) -> str | None:
        m = re.search(desen, metin)
        return m.group(grup) if m else None

    rg = re.search(r"Resm[îi]\s+Gazete\s*:?\s*Tarih\s*:\s*([\d./]+)\s*Say[ıi]\s*:\s*(\d+)", metin)
    dustur = re.search(r"Düstur\s*:?\s*Tertip\s*:\s*(\d+)\s*Cilt\s*:\s*(\d+)", metin)
    numara = bul(r"Kanun\s+Numaras[ıi]\s*:\s*([0-9A-Za-z/]+)")
    if ad and re.match(r"(Kanun\s+Numaras|Kabul\s+Tarihi)", ad):
        ad = None
    if ad:                      # uzun ad birkaç satıra bölünür; "Kanun Numarası" satırına kadar hepsi addır (en çok 6 satır)
        satirlar: list[str] = []
        for p in akis[:min(son, 7)]:
            if isinstance(p, tuple):
                break
            if re.match(r"Kanun\s+Numaras", p.metin):
                ad = " ".join(satirlar) or ad
                break
            satirlar.append(p.metin)
    return BelgeKunyesi(
        ad=ad,
        numara=numara,
        kabul_tarihi=bul(r"Kabul\s+Tarihi\s*:\s*([\d./]+)"),
        rg_tarihi=rg.group(1) if rg else None,
        rg_sayisi=rg.group(2) if rg else None,
        dustur_tertip=dustur.group(1) if dustur else None,
        dustur_cilt=dustur.group(2) if dustur else None,
    )


def _yururluk_tablosu(tablo: list[list[str]]) -> tuple[TabloSatiri, ...]:
    satirlar: list[TabloSatiri] = []
    onceki = ""
    for hucreler in tablo:
        h = [x for x in hucreler]
        if len(h) >= 3:
            degistiren, maddeler, yururluk = h[0], h[1], h[-1]
        elif len(h) == 2:                       # birleştirilmiş (rowspan) ilk sütun
            degistiren, maddeler, yururluk = onceki, h[0], h[1]
        else:
            continue
        if not _R_TARIH.search(yururluk):       # başlık satırı ya da tarihsiz satır
            continue
        onceki = degistiren or onceki
        satirlar.append(TabloSatiri(degistiren or onceki, maddeler, yururluk))
    return tuple(satirlar)


def ayristir(icerik: bytes | str) -> Belge:
    """Tam metin HTML'ini `Belge`ye çevirir. Madde bulunamazsa `maddeler` boş döner (hata yükseltmez)."""
    t = _topla(html_coz(icerik))
    akis = t.akis
    baslar: list[tuple[int, MaddeAnahtari, int]] = []
    govde_sonu = len(akis)
    bolumler: dict[str, int] = {}
    for i, p in enumerate(akis):
        if isinstance(p, tuple):
            continue
        tur = _govde_sonu_mu(_baslik_penceresi(akis, i)) if p.kalin or p.ortali else None
        if tur and baslar:
            bolumler.setdefault(tur, i)
            govde_sonu = min(govde_sonu, i)
            continue
        if i < govde_sonu and not bolumler:
            mb = madde_basi(p.metin)
            if mb:
                baslar.append((i, mb[0], mb[1]))
    ilk = baslar[0][0] if baslar else govde_sonu
    kunye = _kunye(akis, ilk if baslar else min(len(akis), 60))

    maddeler: list[Madde] = []
    gorulen: set[MaddeAnahtari] = set()
    onceki_son = 0
    for k, (bas, anahtar, etiket_sonu) in enumerate(baslar):
        blok_bas = _ust_basliklar(akis, bas, onceki_son)
        sonraki = baslar[k + 1][0] if k + 1 < len(baslar) else govde_sonu
        son = _ust_basliklar(akis, sonraki, bas + 1)
        onceki_son = son
        if anahtar in gorulen:
            continue
        gorulen.add(anahtar)
        fikralar, dipnot = _fikralar(akis[bas:son], etiket_sonu)
        baslik, baslik_dipnot = _kenar_basligi(akis, blok_bas, bas)
        dipnot = tuple(dict.fromkeys(baslik_dipnot + dipnot))      # kenar başlığındaki dipnot da maddeye aittir
        maddeler.append(Madde(anahtar, baslik, fikralar, dipnot))

    islenemeyen: tuple[str, ...] = ()
    if "islenemeyen" in bolumler:
        bitis = bolumler.get("tablo", len(akis))
        if bitis < bolumler["islenemeyen"]:
            bitis = len(akis)
        islenemeyen = tuple(p.metin for p in akis[bolumler["islenemeyen"] + 1:bitis] if isinstance(p, _Paragraf))
    tablo: tuple[TabloSatiri, ...] = ()
    if "tablo" in bolumler:
        ilk_tablo = next((p for p in akis[bolumler["tablo"] + 1:] if isinstance(p, tuple)), None)
        if ilk_tablo is not None:
            tablo = _yururluk_tablosu(ilk_tablo[1])
    dipnotlar = dict(t.dipnot_basliklari)       # yedek: işaretin title özniteliği
    dipnotlar.update(t.dipnotlar)              # asıl: belge sonundaki dipnot bölümü
    return Belge(kunye, tuple(maddeler), dipnotlar, tablo, "tablo" in bolumler, islenemeyen)


# ------------------------------------------------------------------ teşhis
def bolum_raporu(belge: Belge) -> tuple[str, ...]:
    """Ayrıştırıcının bulamadığı bölümler, okunur iletiler olarak. Boşsa beklenen bütün bölümler bulundu."""
    eksik: list[str] = []
    if not belge.maddeler:
        eksik.append("madde başı ('MADDE N-') bulunamadı: dosya mevzuat metnini taşımıyor ya da biçimi farklı")
    if not belge.kunye.ad:
        eksik.append("mevzuat adı (ilk paragraf) bulunamadı")
    if not belge.kunye.numara:
        eksik.append("künye bloğu ('Kanun Numarası') bulunamadı (tebliğ ve yönetmelikte olağandır)")
    if not belge.tablo_var:
        eksik.append("yürürlük tablosu başlığı ('… YÜRÜRLÜĞE GİRİŞ TARİHLERİNİ GÖSTERİR TABLO') bulunamadı")
    elif not belge.tablo:
        eksik.append("yürürlük tablosu başlığı var ama tablo satırı okunamadı")
    isaretler = {n for m in belge.maddeler for n in m.dipnotlar}
    if isaretler - set(belge.dipnotlar):
        eksik.append(f"{len(isaretler - set(belge.dipnotlar))} dipnot işaretinin metni bulunamadı (dipnot bölümü kayıtta yok olabilir)")
    if len(belge.maddeler) > 3 and not any(m.baslik for m in belge.maddeler):
        eksik.append("hiçbir maddede kenar başlığı bulunamadı (kalın yazı bilgisi kayıtta kaybolmuş olabilir)")
    return tuple(eksik)


# ------------------------------------------------------------------ notlar
def _sinifla(metin: str) -> NotSinifi:
    k = tr_kucuk(metin)
    if "anayasa mahkemesi" in k and "iptal" in k:
        return NotSinifi.AYM_IPTAL
    if "yürürlüğünün durdurul" in k or "yürürlüğünü durdur" in k:
        return NotSinifi.YURURLUK_DURDURMA
    return NotSinifi.BILGI


def _madde_parcalari(metin: str) -> list[MaddeAnahtari]:
    """Tablonun "değişen maddeler" sütununu anahtarlara çevirir ("369, 370, Geçici Madde 3", "10-12")."""
    sonuc: list[MaddeAnahtari] = []
    for parca in re.split(r"[,;]|\bve\b", metin):
        parca = parca.strip().rstrip(".")
        if not parca:
            continue
        aralik = re.fullmatch(r"(\D*?)(\d{1,4})\s*[-–]\s*(\d{1,4})", parca)
        if aralik:                              # "10-12", "Geçici Madde 1-3"
            a, b = int(aralik.group(2)), int(aralik.group(3))
            ilk = MaddeAnahtari.coz(aralik.group(1) + aralik.group(2))
            if ilk is not None and a <= b and b - a <= 400:
                sonuc.extend(MaddeAnahtari(ilk.tur, n) for n in range(a, b + 1))
            continue
        anahtar = MaddeAnahtari.coz(parca)
        if anahtar is not None:
            sonuc.append(anahtar)
    return sonuc


def _islenemeyen_aniliyor(anahtar: MaddeAnahtari, paragraf: str) -> bool:
    k = tr_kucuk(paragraf)
    no = str(anahtar.no) + (f"/{tr_kucuk(anahtar.harf)}" if anahtar.harf else "")
    onek = re.sub(" ", r"\\s+", MADDE_ONEKLERI[anahtar.tur]) or r"(?<!geçici )(?<!ek )(?<!mükerrer )"
    return re.search(rf"{onek}(?<![\d/]){re.escape(no)}{_R_SIRA_EKI}", k) is not None


def madde_notlari(belge: Belge, madde: Madde) -> tuple[Not, ...]:
    """Maddeye düşen notlar: madde içi parantezli notlar, bağlı dipnotlar, yürürlük tablosu satırları ve (sezgisel)
    işlenemeyen hükümler bölümünde anılma. Metinler kaynaktan aynen (boşlukları sadeleştirilmiş)."""
    notlar: list[Not] = []
    for n in parantez_notlari(madde.metin):
        notlar.append(Not(_sinifla(n), "madde_ici", n))
    for no in madde.dipnotlar:
        metin = belge.dipnotlar.get(no)
        if metin:
            notlar.append(Not(_sinifla(metin), "dipnot", f"[{no}] {metin}"))
    for s in belge.tablo:
        if madde.anahtar in _madde_parcalari(s.maddeler):
            sinif = NotSinifi.AYM_IPTAL if "anayasa mahkemesi" in tr_kucuk(s.degistiren) else NotSinifi.BILGI
            notlar.append(Not(sinif, "tablo", f"{s.degistiren} | {s.maddeler} | {s.yururluk}"))
    if any(_islenemeyen_aniliyor(madde.anahtar, p) for p in belge.islenemeyen):
        notlar.append(Not(NotSinifi.BILGI, "islenemeyen",
                          "işlenemeyen hükümler bölümünde bu madde numarası anılıyor olabilir (sezgisel); PDF'te okuyun"))
    return tuple(notlar)
