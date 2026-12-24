"""Kullanıcının tarayıcıdan kaydettiği Yargıtay Karar Arama (karararama.yargitay.gov.tr) sayfalarını AĞSIZ okur.

Bu modül ağ erişimi yapmaz ve `hukukkit.ag`'yi içe aktarmaz. Desteklenen kayıt biçimleri: HTML (.html/.htm, "Yalnız HTML"
ya da "tam sayfa"), MHTML (.mhtml/.mht) ve Safari .webarchive (ikili plist). Dosya yolu ve adı sonuca yazılmaz; yalnız
içerik özeti (sha256 ilk 16 hane) yazılır. İzinli klasörden okuma `hukukkit.mevzuat.yerel.KokluYol` ile yapılır.

Sitenin yapısı (tek sayfa uygulaması; kaydedilen, tarayıcının çizdiği DOM'dur):
  arama listesi : <article id="result-<UUID>" class="yargi-result"> … <a class="yargi-result-link" href="/kararlar/<UUID>?…">
                  "Yargıtay <daire>, YYYY/N Esas, YYYY/N Karar, GG/AA/YYYY tarihli karar" … <span class="yargi-result-rank">#N
                  toplam: <p class="yargi-stats"><strong>68.422</strong> sonuç
  karar sayfası : <dl class="yargi-detail-meta-list"><dt>Yargıtay Dairesi</dt><dd>…</dd> … ; metin <div id="karar-kvt-content">
Karar sayfası kaydında karar kimliği (UUID) çoğu zaman bulunmaz (Safari ana kaynak adresi site köküdür); kimlik yalnız
kaydın kaynak adresinden (webarchive WebResourceURL, MHTML Content-Location, "saved from url", canonical) alınır.

Doğrulama (CAPTCHA) ya da hata sayfası kaydedilmişse sonuç `dogrulama_sayfasi=True` ya da `hata_sayfasi=True` ile ve
nedeniyle döner; hukuk metni uydurulmaz, künye tahmin edilmez.
"""
from __future__ import annotations

import dataclasses
import datetime as _dt
import email
import email.policy
import hashlib
import html as _html
import plistlib
import re
from dataclasses import dataclass
from html.parser import HTMLParser
from pathlib import Path

from hukukkit.karar.captcha import captcha_izi_var
from hukukkit.karar.kart import kart_kunyeden, kart_metinden
from hukukkit.karar.metin import html_metne
from hukukkit.karar.tipler import AramaOgesi, Durum, KararMetni, Kart, Kunye, zaman_iso
from hukukkit.mevzuat.ayristir import html_coz
from hukukkit.mevzuat.yerel import EN_BUYUK_DOSYA as _YEREL_EN_BUYUK
from hukukkit.mevzuat.yerel import KokluYol, YerelDosyaHatasi, guvenli_oku

SITE = "https://karararama.yargitay.gov.tr"
KARAR_ADRESI = SITE + "/kararlar/{kimlik}"
KAYNAK_KAYIT = "karararama.yargitay.gov.tr (kullanıcı kaydı, yerel dosya)"
KIMLIK_ONEKI = "yargitay-site"          # kart kimliği: "yargitay-site:<UUID>"
EN_BUYUK_DOSYA = _YEREL_EN_BUYUK         # yol ve bayt girdisi için; KokluYol okumasında yerel.py sınırı geçerlidir
LINK_YOK_NOTU = ("bağlantı doğrulanamadı: kayıtta karar adresi yok; site ana adresi verildi "
                 f"({SITE}); kararı sitede künyeyle arayın")

_UUID = r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}"
_R_UUID = re.compile(rf"^{_UUID}$")
_R_KARAR_ADRESI = re.compile(rf"^https://karararama\.yargitay\.gov\.tr/kararlar/({_UUID})(?:[?#][^\s]*)?$")
_R_MADDE = re.compile(rf'<article\b[^>]*?\bid\s*=\s*["\']result-({_UUID})["\'][^>]*>(.*?)</article\s*>', re.I | re.S)
_R_SONUC_LINKI = re.compile(
    rf'<a\b[^>]*?\bhref\s*=\s*["\'](?:https://karararama\.yargitay\.gov\.tr)?/kararlar/({_UUID})[^"\']*["\'][^>]*>(.*?)</a\s*>',
    re.I | re.S)
_R_SIRA = re.compile(r'yargi-result-rank\b[^>]*>\s*#?\s*(\d{1,4})\s*<', re.I)
_R_ESLESME = re.compile(r"yargi-match-badge--(phrase|exact|fuzzy_only)\b", re.I)
_ESLESME = {"phrase": "tam ifade", "exact": "tam eşleşme", "fuzzy_only": "benzer eşleşme"}
_R_TOPLAM = re.compile(r'yargi-stats\b[^>]*>\s*<strong[^>]*>\s*([\d.\s]{1,15})\s*</strong>\s*sonuç', re.I)
_R_SORGU = re.compile(r'yargi-filter-chip\b[^>]*>\s*Arama:\s*(?:&quot;|")(.*?)(?:&quot;|")\s*<', re.I | re.S)
_R_SIRALAMA = re.compile(r'yargi-sort-switch__label\s+is-active\b[^>]*\bid\s*=\s*["\']yargi-sort-switch-(relevance|date)', re.I)
_R_BASLIK = re.compile(
    r"(?:Yargıtay\s+)?(?P<daire>[^,\n|#…]{2,120}?)\s*,\s*(?P<esas>\d{4}\s*/\s*\d{1,3}\s*-\s*\d+|\d{4}\s*/\s*\d+)\s*Esas\s*,\s*"
    r"(?P<karar>\d{4}\s*/\s*\d+)\s*Karar\s*,\s*(?P<tarih>\d{1,2}[./-]\d{1,2}[./-]\d{4}|\d{4}-\d{2}-\d{2})\s*tarihli\s+karar",
    re.I)
_R_META = re.compile(r"<dt\b[^>]*>(.*?)</dt\s*>\s*<dd\b[^>]*>(.*?)</dd\s*>", re.I | re.S)
_R_KUNYE_BASLIGI = re.compile(r'yargi-detail-kunye-title\b[^>]*>(.*?)</p\s*>', re.I | re.S)
_R_KAYDEDILEN_ADRES = re.compile(r"<!--\s*saved from url=\(\d+\)\s*(\S+?)\s*-->", re.I)
_R_KANONIK = re.compile(
    r'<(?:link\b[^>]*\brel\s*=\s*["\']canonical["\'][^>]*\bhref|meta\b[^>]*\bproperty\s*=\s*["\']og:url["\'][^>]*\bcontent)'
    r'\s*=\s*["\']([^"\']+)["\']', re.I)
_R_SITE_IZI = re.compile(r'class\s*=\s*["\'][^"\']*\byargi-(?:app|result|detail|results|header)\b', re.I)
_R_BOS_KABUK = re.compile(r'<div\b[^>]*\bid\s*=\s*["\']root["\'][^>]*>\s*</div\s*>', re.I)
_DOGRULAMA_ALANLARI = ("google.com/recaptcha", "gstatic.com/recaptcha", "recaptcha.net", "hcaptcha.com",
                       "challenges.cloudflare.com")
# Sitenin arayüzünün (axios hata eşlemesi) ve olağan güvenlik katmanlarının hata iletileri. Sonuç/karar yoksa hata sayfası.
_HATA_ILETILERI = (
    "çok fazla istek gönderildi", "istek reddedildi", "servis şu an kullanılamıyor", "sunucu hatası oluştu",
    "sunucuya ulaşılamıyor", "aranan kayıt bulunamadı", "karar detayı yüklenemedi", "kararlar yüklenirken hata oluştu",
    "istek zaman aşımına uğradı", "the requested url was rejected", "request rejected", "access denied",
    "erişim engellendi", "403 forbidden", "429 too many requests", "502 bad gateway", "503 service unavailable",
)
_SONUC_YOK = ("sonuç bulunamadı", "kayıt bulunamadı", "0 sonuç")
_ETIKETLER = {
    "yargıtay dairesi": "daire", "yargıtay esas no": "esas_no", "yargıtay karar no": "karar_no",
    "karar tarihi": "karar_tarihi", "karar türü": "karar_turu", "dava/suç türü": "dava_turu",
}
_BUYUK = f"dosya çok büyük (en çok {EN_BUYUK_DOSYA // (1024 * 1024)} MB)"


# ------------------------------------------------------------------ sonuç tipleri
@dataclass(frozen=True)
class KayitOgesi:
    """Kaydedilmiş arama listesindeki bir karar (yalnız künye)."""
    sira: int | None                 # sayfadaki alaka/tarih sırası (#N); yoksa None
    daire: str | None                # sayfadaki yazımıyla, "Yargıtay " öneki atılmış (ör. "(Kapatılan) 20. Hukuk Dairesi")
    esas_no: str | None              # "YYYY/N"
    karar_no: str | None             # "YYYY/N"
    karar_tarihi: str | None         # "GG.AA.YYYY"
    kimlik: str | None               # sitenin karar UUID'si (küçük harf); yoksa None
    link: str | None                 # https://karararama.yargitay.gov.tr/kararlar/<UUID>; yoksa None
    eslesme: str | None = None       # "tam ifade" | "tam eşleşme" | "benzer eşleşme"
    kunye_uyarisi: str | None = None


@dataclass(frozen=True)
class KayitListesi:
    ogeler: tuple[KayitOgesi, ...]
    toplam_bildirilen: int | None    # sayfanın yazdığı toplam (DOĞRULANMAMIŞ)
    sorgu: str | None                # sayfadaki "Arama:" etiketi
    siralama: str | None             # "alaka" | "tarih" | None
    bicim: str                       # "HTML" | "MHTML" | "webarchive"
    ozet: str                        # içerik sha256 ilk 16 hane (yol/ad değil)
    notlar: tuple[str, ...] = ()
    dogrulama_sayfasi: bool = False
    hata_sayfasi: bool = False
    neden: str = ""


@dataclass(frozen=True)
class KayitKarari:
    daire: str | None
    esas_no: str | None
    karar_no: str | None
    karar_tarihi: str | None         # "GG.AA.YYYY"
    metin: str | None                # temiz düz metin; yoksa None
    kimlik: str | None               # UUID; kayıtta yoksa None
    link: str | None
    bicim: str
    ozet: str
    notlar: tuple[str, ...] = ()
    karar_turu: str | None = None
    dava_turu: str | None = None
    kunye_uyarisi: str | None = None
    dogrulama_sayfasi: bool = False
    hata_sayfasi: bool = False
    neden: str = ""

    @property
    def kunye(self) -> Kunye:
        return Kunye(_kart_dairesi(self.daire), self.esas_no, self.karar_no, self.karar_tarihi, "yargitay")


# ------------------------------------------------------------------ yardımcılar
def tarih_normal(deger: str | None) -> str | None:
    """"GG/AA/YYYY", "GG.AA.YYYY", "GG-AA-YYYY" ya da "YYYY-AA-GG" -> "GG.AA.YYYY"; geçersizse None."""
    s = " ".join(str(deger or "").split())
    m = re.fullmatch(r"(\d{1,2})[./-](\d{1,2})[./-](\d{4})", s)
    if m:
        g, a, y = int(m.group(1)), int(m.group(2)), int(m.group(3))
    else:
        m = re.fullmatch(r"(\d{4})-(\d{2})-(\d{2})(?:T[\d:.]+(?:Z|[+-]\d{2}:?\d{2})?)?", s)
        if not m:
            return None
        y, a, g = int(m.group(1)), int(m.group(2)), int(m.group(3))
    try:
        _dt.date(y, a, g)
    except ValueError:
        return None
    return f"{g:02d}.{a:02d}.{y:04d}"


def _numara(s: str | None) -> str | None:
    s = re.sub(r"\s+", "", str(s or ""))
    return s if re.fullmatch(r"\d{4}/(?:\d{1,3}-)?\d+", s) else None


def _daire(s: str | None) -> str | None:
    s = " ".join(_html.unescape(str(s or "")).split())
    s = re.split(r"(?:^|\s)Yargıtay\s+", s, flags=re.I)[-1]   # önündeki metin (ör. "#1", düz metin kaydı) atılır
    s = re.sub(r"\)(?=\S)", ") ", s)                     # "(Kapatılan)20. Hukuk" -> "(Kapatılan) 20. Hukuk"
    return s.strip(" ,") or None


def _kart_dairesi(daire: str | None) -> str | None:
    """Kart künyesi için daire adı: "(Kapatılan)" etiketi atılır (Bedesten birimAdi yazımıyla aynı; künye-metin uyumu)."""
    if not daire:
        return None
    return re.sub(r"^\(\s*Kapatılan\s*\)\s*", "", daire, flags=re.I).strip() or None


def _metin(parca: str) -> str:
    return " ".join(html_metne(parca).split())


def karar_linki(kimlik: str | None) -> str | None:
    """Sitenin karar sayfası adresi (yalnız bağlantı; istek atılmaz). Kimlik UUID değilse None."""
    if not isinstance(kimlik, str) or not _R_UUID.fullmatch(kimlik):
        return None
    return KARAR_ADRESI.format(kimlik=kimlik.lower())


def _adresten_kimlik(adres: str | None) -> str | None:
    m = _R_KARAR_ADRESI.fullmatch(_html.unescape(str(adres or "")).strip())
    return m.group(1).lower() if m else None


@dataclass(frozen=True)
class _Parca:
    ad: str
    html: str
    adres: str | None


@dataclass(frozen=True)
class _Kayit:
    bicim: str
    ozet: str
    parcalar: tuple[_Parca, ...]
    alt_adresler: tuple[str, ...]    # alt kaynak adresleri (yalnız doğrulama izi için)


def _veri_al(kaynak) -> bytes:
    if isinstance(kaynak, (bytes, bytearray, memoryview)):
        veri = bytes(kaynak)
        if len(veri) > EN_BUYUK_DOSYA:
            raise YerelDosyaHatasi(_BUYUK)
        return veri
    if isinstance(kaynak, KokluYol):
        return guvenli_oku(kaynak)
    if not isinstance(kaynak, (str, Path)):
        raise YerelDosyaHatasi("dosya yolu, KokluYol ya da bayt bekleniyordu")
    p = Path(kaynak).expanduser()
    try:
        if not p.is_file():
            raise YerelDosyaHatasi("dosya bulunamadı ya da sıradan dosya değil")
        if p.stat().st_size > EN_BUYUK_DOSYA:
            raise YerelDosyaHatasi(_BUYUK)
        with p.open("rb") as f:
            veri = f.read(EN_BUYUK_DOSYA + 1)
    except OSError as hata:
        raise YerelDosyaHatasi(f"dosya okunamadı ({type(hata).__name__})") from None
    if len(veri) > EN_BUYUK_DOSYA:
        raise YerelDosyaHatasi(_BUYUK)
    return veri


def _coz(veri: bytes, kodlama: str | None) -> str:
    if kodlama:
        try:
            return veri.decode(kodlama)
        except (LookupError, UnicodeDecodeError):
            pass
    return html_coz(veri)


def _webarchive(veri: bytes) -> tuple[list[_Parca], list[str]]:
    try:
        kok = plistlib.loads(veri)
    except Exception as hata:  # noqa: BLE001  — bozuk plist: türüyle bildirilir
        raise YerelDosyaHatasi(f"webarchive okunamadı ({type(hata).__name__})") from None
    parcalar: list[_Parca] = []
    alt: list[str] = []

    def gez(arsiv, ad, derinlik=0):
        if not isinstance(arsiv, dict) or derinlik > 8:
            return
        ana = arsiv.get("WebMainResource")
        if isinstance(ana, dict) and isinstance(ana.get("WebResourceData"), (bytes, bytearray)):
            tur = str(ana.get("WebResourceMIMEType") or "text/html").lower()
            if "html" in tur or "xml" in tur:
                adres = ana.get("WebResourceURL")
                parcalar.append(_Parca(ad, _coz(bytes(ana["WebResourceData"]), ana.get("WebResourceTextEncodingName")),
                                       adres if isinstance(adres, str) else None))
        kaynaklar, cerceveler = arsiv.get("WebSubresources"), arsiv.get("WebSubframeArchives")
        for s in kaynaklar if isinstance(kaynaklar, list) else []:
            if isinstance(s, dict) and isinstance(s.get("WebResourceURL"), str):
                alt.append(s["WebResourceURL"])
        for j, a in enumerate(cerceveler if isinstance(cerceveler, list) else []):
            gez(a, f"webarchive alt çerçeve {j + 1}", derinlik + 1)

    if not isinstance(kok, dict):
        raise YerelDosyaHatasi("webarchive beklenen yapıda değil")
    gez(kok, "webarchive ana sayfa")
    return parcalar, alt


def _mhtml(veri: bytes) -> tuple[list[_Parca], list[str], str | None]:
    ileti = email.message_from_bytes(veri, policy=email.policy.default)
    ust_adres = ileti.get("Snapshot-Content-Location")
    parcalar: list[_Parca] = []
    alt: list[str] = []
    for i, parca in enumerate(ileti.walk()):
        if parca.is_multipart():
            continue
        konum = str(parca.get("Content-Location", "") or "") or None
        if parca.get_content_type() == "text/html":
            try:
                icerik = parca.get_content()
            except (LookupError, ValueError):
                icerik = html_coz(parca.get_payload(decode=True) or b"")
            parcalar.append(_Parca(f"MHTML parçası {i}", icerik if isinstance(icerik, str) else html_coz(icerik), konum))
        elif konum:
            alt.append(konum)
    return parcalar, alt, (str(ust_adres) if ust_adres else None)


def _kayit_oku(kaynak) -> _Kayit:
    veri = _veri_al(kaynak)
    if not veri.strip():
        raise YerelDosyaHatasi("dosya boş")
    ozet = hashlib.sha256(veri).hexdigest()[:16]
    bas = veri[:4096]
    if veri.startswith(b"bplist00"):
        parcalar, alt = _webarchive(veri)
        bicim = "webarchive"
    elif b"MIME-Version" in bas and b"multipart/related" in bas.lower():
        parcalar, alt, ust = _mhtml(veri)
        bicim = "MHTML"
        if ust and parcalar and not parcalar[0].adres:
            parcalar[0] = dataclasses.replace(parcalar[0], adres=ust)
    else:
        metin = html_coz(veri)
        if "<" not in metin[:4096]:
            raise YerelDosyaHatasi("dosya HTML, MHTML ya da webarchive değil")
        m = _R_KAYDEDILEN_ADRES.search(metin[:4096])
        parcalar, alt, bicim = [_Parca("dosyanın kendisi", metin, m.group(1) if m else None)], [], "HTML"
    if not parcalar:
        raise YerelDosyaHatasi(f"{bicim}: dosyada HTML parçası bulunamadı")
    return _Kayit(bicim, ozet, tuple(parcalar), tuple(alt))


def _dogrulama_mi(kayit: _Kayit) -> bool:
    if any(captcha_izi_var(p.html) for p in kayit.parcalar):
        return True
    return any(any(a in adres.lower() for a in _DOGRULAMA_ALANLARI) for adres in kayit.alt_adresler)


def _hata_iletisi(html: str) -> str | None:
    duz = " ".join(html_metne(html).split()).lower()
    for ileti in _HATA_ILETILERI:
        if ileti in duz:
            return ileti
    return None


def _kimlik_bul(parca: _Parca) -> str | None:
    adaylar = [parca.adres]
    adaylar += _R_KANONIK.findall(parca.html[:200000])
    m = _R_KAYDEDILEN_ADRES.search(parca.html[:4096])
    if m:
        adaylar.append(m.group(1))
    for a in adaylar:
        k = _adresten_kimlik(a)
        if k:
            return k
    return None


def _kunye_coz(baslik: str) -> dict | None:
    m = _R_BASLIK.search(baslik)
    if not m:
        return None
    return {"daire": _daire(m.group("daire")), "esas_no": _numara(m.group("esas")), "karar_no": _numara(m.group("karar")),
            "karar_tarihi_ham": m.group("tarih"), "karar_tarihi": tarih_normal(m.group("tarih"))}


def _tarih_uyarisi(ham: str | None, normal: str | None) -> str | None:
    if ham and normal is None:
        return f"karar tarihi çözülemedi ({ham[:20]})"
    return None


# ------------------------------------------------------------------ arama listesi
def _listeyi_ayristir(html: str) -> list[KayitOgesi]:
    ogeler: list[KayitOgesi] = []
    gorulen: set = set()

    def ekle(kimlik, baslik_html, blok, sira_yedek):
        kunye = _kunye_coz(_metin(baslik_html))
        if kunye is None:
            return
        anahtar = kimlik or (kunye["daire"], kunye["esas_no"], kunye["karar_no"])
        if anahtar in gorulen:
            return
        gorulen.add(anahtar)
        ms = _R_SIRA.search(blok or "")
        me = _R_ESLESME.search(blok or "")
        kimlik = kimlik.lower() if kimlik else None
        ogeler.append(KayitOgesi(
            sira=int(ms.group(1)) if ms else sira_yedek, daire=kunye["daire"], esas_no=kunye["esas_no"],
            karar_no=kunye["karar_no"], karar_tarihi=kunye["karar_tarihi"], kimlik=kimlik, link=karar_linki(kimlik),
            eslesme=_ESLESME.get(me.group(1).lower()) if me else None,
            kunye_uyarisi=_tarih_uyarisi(kunye["karar_tarihi_ham"], kunye["karar_tarihi"])))

    for m in _R_MADDE.finditer(html):
        blok = m.group(2)
        bag = _R_SONUC_LINKI.search(blok)
        ekle(m.group(1), bag.group(2) if bag else blok, blok, None)
    if not ogeler:                                       # sınıf adları değişmiş ya da başka biçimde kaydedilmiş
        for m in _R_SONUC_LINKI.finditer(html):
            ekle(m.group(1), m.group(2), "", None)
    if not ogeler:                                       # bağlantısız kayıt (ör. okuma kipi): yalnız künye satırları
        duz = html_metne(html)
        for m in _R_BASLIK.finditer(duz):
            ekle(None, m.group(0), "", None)
    return [o if o.sira is not None else dataclasses.replace(o, sira=i) for i, o in enumerate(ogeler, 1)]


def sonuc_listesi_oku(kaynak) -> KayitListesi:
    """Kaydedilmiş arama sonuç sayfasını okur. `kaynak`: dosya yolu (str/Path), `KokluYol` ya da bayt. Ağa çıkmaz.
    Bozuk/tanınmayan dosyada `YerelDosyaHatasi`; doğrulama ya da hata sayfasında boş liste ve nedeni döner."""
    kayit = _kayit_oku(kaynak)
    notlar: list[str] = []
    if _dogrulama_mi(kayit):
        return KayitListesi((), None, None, None, kayit.bicim, kayit.ozet, (), dogrulama_sayfasi=True,
                            neden="doğrulama sayfası kaydedilmiş")
    adaylar = [(p, _listeyi_ayristir(p.html)) for p in kayit.parcalar]
    parca, ogeler = max(adaylar, key=lambda a: len(a[1]))
    if len(kayit.parcalar) > 1:
        notlar.append(f"{len(kayit.parcalar)} HTML parçası denendi; kullanılan: {parca.ad}")
    html = parca.html
    mt = _R_TOPLAM.search(html)
    toplam = int(re.sub(r"\D", "", mt.group(1))) if mt and re.sub(r"\D", "", mt.group(1)) else None
    ms = _R_SORGU.search(html)
    sorgu = " ".join(_html.unescape(ms.group(1)).split()) if ms else None
    mr = _R_SIRALAMA.search(html)
    siralama = {"relevance": "alaka", "date": "tarih"}[mr.group(1).lower()] if mr else None
    if not ogeler:
        hata = _hata_iletisi(html)
        if hata:
            return KayitListesi((), toplam, sorgu, siralama, kayit.bicim, kayit.ozet, tuple(notlar), hata_sayfasi=True,
                                neden=f"hata sayfası kaydedilmiş ({hata})")
        site = any(_R_SITE_IZI.search(p.html) for p in kayit.parcalar)
        if not site and any(_R_BOS_KABUK.search(p.html) for p in kayit.parcalar):
            return KayitListesi((), None, sorgu, siralama, kayit.bicim, kayit.ozet, tuple(notlar), hata_sayfasi=True,
                                neden="sayfa içeriği kaydedilmemiş (yalnız uygulama kabuğu); sonuçlar görünürken "
                                      "webarchive ya da MHTML olarak kaydedin")
        if not site:
            raise YerelDosyaHatasi("dosyada Yargıtay Karar Arama sayfası yapısı bulunamadı")
        duz = html_metne(html).lower()
        notlar.append("sayfada sonuç yok" if toplam == 0 or any(s in duz for s in _SONUC_YOK)
                      else "sayfada karar künyesi bulunamadı")
    else:
        if any(o.link is None for o in ogeler):
            notlar.append(LINK_YOK_NOTU)
        if toplam is not None and toplam > len(ogeler):
            notlar.append(f"sayfa {toplam} sonuç bildiriyor; kayıtta {len(ogeler)} karar var (yalnız kaydedilen sayfa)")
    return KayitListesi(tuple(ogeler), toplam, sorgu, siralama, kayit.bicim, kayit.ozet, tuple(notlar))


# ------------------------------------------------------------------ karar sayfası
class _OgeMetni(HTMLParser):
    """id'si ya da sınıfı verilen İLK öğenin iç HTML'ini toplar (iç içe aynı etiket sayılır)."""
    _BOS = {"br", "img", "hr", "input", "meta", "link", "wbr", "area", "base", "col", "source"}

    def __init__(self, kimlik: str | None = None, sinif: str | None = None):
        super().__init__(convert_charrefs=False)
        self.kimlik, self.sinif = kimlik, sinif
        self.parcalar: list[str] = []
        self.etiket: str | None = None
        self.derinlik = 0
        self.bitti = False

    def _eslesir(self, attrs) -> bool:
        d = dict(attrs)
        if self.kimlik and d.get("id") == self.kimlik:
            return True
        return bool(self.sinif and self.sinif in (d.get("class") or "").split())

    def handle_starttag(self, tag, attrs):
        if self.bitti:
            return
        if self.etiket is None:
            if self._eslesir(attrs):
                self.etiket, self.derinlik = tag, 1
            return
        if tag == self.etiket and tag not in self._BOS:
            self.derinlik += 1
        self.parcalar.append(self.get_starttag_text() or "")

    def handle_startendtag(self, tag, attrs):
        if self.etiket is not None and not self.bitti:
            self.parcalar.append(self.get_starttag_text() or "")

    def handle_endtag(self, tag):
        if self.etiket is None or self.bitti:
            return
        if tag == self.etiket:
            self.derinlik -= 1
            if self.derinlik == 0:
                self.bitti = True
                return
        self.parcalar.append(f"</{tag}>")

    def handle_data(self, data):
        if self.etiket is not None and not self.bitti:
            self.parcalar.append(data)

    def handle_entityref(self, name):
        self.handle_data(f"&{name};")

    def handle_charref(self, name):
        self.handle_data(f"&#{name};")


def _oge_ic_html(html: str, *, kimlik: str | None = None, sinif: str | None = None) -> str | None:
    p = _OgeMetni(kimlik, sinif)
    try:
        p.feed(html)
        p.close()
    except Exception:  # noqa: BLE001  — bozuk HTML: o ana dek toplanan yeter
        pass
    return "".join(p.parcalar) if p.etiket is not None else None


def _karari_ayristir(parca: _Parca) -> dict:
    html = parca.html
    alanlar: dict = {}
    for dt, dd in _R_META.findall(html):
        ad = _ETIKETLER.get(_metin(dt).lower())
        if ad and ad not in alanlar:
            alanlar[ad] = _metin(dd) or None
    baslik = None
    mb = _R_KUNYE_BASLIGI.search(html)
    if mb:
        baslik = _kunye_coz(_metin(mb.group(1)))
    ic = _oge_ic_html(html, kimlik="karar-kvt-content")
    if ic is None:
        ic = _oge_ic_html(html, sinif="karar-content") or _oge_ic_html(html, sinif="yargi-print-content")
    metin = html_metne(ic).strip() if ic else None
    return {"alanlar": alanlar, "baslik": baslik, "metin": metin or None}


def karar_sayfasi_oku(kaynak) -> KayitKarari:
    """Kaydedilmiş karar sayfasını okur: künye (daire, esas, karar, tarih), karar metni, varsa kimlik/bağlantı.
    `kaynak`: dosya yolu (str/Path), `KokluYol` ya da bayt. Ağa çıkmaz. Bozuk/tanınmayan dosyada `YerelDosyaHatasi`."""
    kayit = _kayit_oku(kaynak)
    if _dogrulama_mi(kayit):
        return KayitKarari(None, None, None, None, None, None, None, kayit.bicim, kayit.ozet, dogrulama_sayfasi=True,
                           neden="doğrulama sayfası kaydedilmiş")
    adaylar = [(p, _karari_ayristir(p)) for p in kayit.parcalar]
    parca, a = max(adaylar, key=lambda x: (len(x[1]["metin"] or ""), len(x[1]["alanlar"])))
    notlar: list[str] = []
    if len(kayit.parcalar) > 1:
        notlar.append(f"{len(kayit.parcalar)} HTML parçası denendi; kullanılan: {parca.ad}")
    alanlar, baslik, metin = a["alanlar"], a["baslik"], a["metin"]
    if not alanlar and not baslik and not metin:
        hata = _hata_iletisi(parca.html)
        if hata:
            return KayitKarari(None, None, None, None, None, None, None, kayit.bicim, kayit.ozet, tuple(notlar),
                               hata_sayfasi=True, neden=f"hata sayfası kaydedilmiş ({hata})")
        if any(_R_BOS_KABUK.search(p.html) for p in kayit.parcalar):
            return KayitKarari(None, None, None, None, None, None, None, kayit.bicim, kayit.ozet, tuple(notlar),
                               hata_sayfasi=True, neden="sayfa içeriği kaydedilmemiş (yalnız uygulama kabuğu); karar "
                                                        "görünürken webarchive ya da MHTML olarak kaydedin")
        raise YerelDosyaHatasi("dosyada Yargıtay Karar Arama karar sayfası yapısı bulunamadı")
    uyarilar: list[str] = []
    ham_tarih = alanlar.get("karar_tarihi")
    daire = _daire(alanlar.get("daire")) or (baslik or {}).get("daire")
    esas = _numara(alanlar.get("esas_no")) or (baslik or {}).get("esas_no")
    karar = _numara(alanlar.get("karar_no")) or (baslik or {}).get("karar_no")
    tarih = tarih_normal(ham_tarih) if ham_tarih else (baslik or {}).get("karar_tarihi")
    if u := _tarih_uyarisi(ham_tarih, tarih_normal(ham_tarih) if ham_tarih else None):
        uyarilar.append(u)
    if baslik:
        for ad, anahtar, deger in (("daire", "daire", daire), ("esas no", "esas_no", esas),
                                   ("karar no", "karar_no", karar), ("karar tarihi", "karar_tarihi", tarih)):
            b = baslik.get(anahtar)
            if anahtar == "daire":
                deger, b = _kart_dairesi(deger), _kart_dairesi(b)
            if deger and b and deger != b:
                uyarilar.append(f"sayfadaki künye alanları uyuşmuyor ({ad})")
    if metin is None:
        notlar.append("karar metni kayıtta bulunamadı")
    kimlik = next((k for k in (_kimlik_bul(p) for p in [parca, *kayit.parcalar]) if k), None)
    if kimlik is None:
        notlar.append(LINK_YOK_NOTU)
    return KayitKarari(daire, esas, karar, tarih, metin, kimlik, karar_linki(kimlik), kayit.bicim, kayit.ozet,
                       tuple(notlar), karar_turu=alanlar.get("karar_turu"), dava_turu=alanlar.get("dava_turu"),
                       kunye_uyarisi="; ".join(uyarilar) or None)


# ------------------------------------------------------------------ karar tiplerine dönüştürme
def site_kimligi(kimlik: str | None) -> str | None:
    """UUID -> "yargitay-site:<uuid>"; UUID değilse None."""
    return f"{KIMLIK_ONEKI}:{kimlik.lower()}" if isinstance(kimlik, str) and _R_UUID.fullmatch(kimlik) else None


def ogeyi_aramaogesine(oge: KayitOgesi, sira: int | None = None) -> AramaOgesi:
    """Kayıt öğesi -> AramaOgesi (kaynak KAYNAK_KAYIT). Kimlik "yargitay-site:<uuid>"; kayıtta yoksa "" (boş)."""
    return AramaOgesi(kimlik=site_kimligi(oge.kimlik) or "", mahkeme_turu="yargitay", mahkeme=_kart_dairesi(oge.daire),
                      esas_no=oge.esas_no, karar_no=oge.karar_no, karar_tarihi=oge.karar_tarihi,
                      sunucu_sirasi=sira if sira is not None else (oge.sira or 1), kaynak=KAYNAK_KAYIT,
                      kunye_uyarisi=oge.kunye_uyarisi, neden="kullanıcının kaydettiği arama sayfasından")


def _baglanti(kart: Kart, kimlik: str | None, link: str | None, alinma: str) -> Kart:
    neden = kart.durum_nedeni if link else f"{kart.durum_nedeni}; {LINK_YOK_NOTU}"
    return dataclasses.replace(kart, kimlik=site_kimligi(kimlik), resmi_link=link or SITE, kaynak=KAYNAK_KAYIT,
                               durum_nedeni=neden, alinma_zamani=alinma)


def ogeden_kart(oge: KayitOgesi, alinma_zamani: str | None = None) -> Kart:
    """Kayıt öğesinden kart (YALNIZ_KÜNYE). Bağlantı yoksa site ana adresi ve "doğrulanamadı" notu."""
    alinma = alinma_zamani or zaman_iso()
    kart = kart_kunyeden(ogeyi_aramaogesine(oge), alinma,
                         neden="kullanıcı kaydından (yerel dosya) yalnız künye; tam metin okunmadı")
    return _baglanti(kart, oge.kimlik, oge.link, alinma)


def liste_kartlari(liste: KayitListesi, alinma_zamani: str | None = None) -> list[Kart]:
    """Listedeki her öğe için kart. Doğrulama ya da hata sayfasında boş liste (nedeni `liste.neden`)."""
    if liste.dogrulama_sayfasi or liste.hata_sayfasi:
        return []
    alinma = alinma_zamani or zaman_iso()
    return [ogeden_kart(o, alinma) for o in liste.ogeler]


def karar_metni(karar: KayitKarari, alinma_zamani: str | None = None) -> KararMetni:
    """Kayıt kararı -> KararMetni (kaynak KAYNAK_KAYIT, önbellekten değil)."""
    return KararMetni(kimlik=site_kimligi(karar.kimlik) or "", metin=karar.metin,
                      mime="text/html" if karar.metin else None, alinma_zamani=alinma_zamani or zaman_iso(),
                      onbellekten=False, neden="" if karar.metin else (karar.neden or "karar metni kayıtta bulunamadı"),
                      kaynak=KAYNAK_KAYIT)


def karardan_kart(karar: KayitKarari, alinma_zamani: str | None = None) -> Kart:
    """Kayıt kararından kart. OKUNDU yalnız metin var ve künye metinle uyuşuyorsa (kart_metinden kuralı); doğrulama ya da
    hata sayfasında ERİŞİLEMEDİ ve nedeni."""
    alinma = alinma_zamani or zaman_iso()
    if karar.dogrulama_sayfasi or karar.hata_sayfasi:
        return Kart(kunye=Kunye(None, None, None, None, "yargitay"), durum=Durum.ERISILEMEDI, durum_nedeni=karar.neden,
                    alinma_zamani=alinma, kaynak=KAYNAK_KAYIT, kimlik=None, resmi_link=SITE)
    kart = kart_metinden(karar.kunye, karar_metni(karar, alinma), kunye_uyarisi=karar.kunye_uyarisi)
    return _baglanti(kart, karar.kimlik, karar.link, alinma)


__all__ = ["EN_BUYUK_DOSYA", "KAYNAK_KAYIT", "KIMLIK_ONEKI", "LINK_YOK_NOTU", "SITE", "KayitKarari", "KayitListesi",
           "KayitOgesi", "YerelDosyaHatasi", "karar_linki", "karar_metni", "karar_sayfasi_oku", "karardan_kart",
           "liste_kartlari", "ogeden_kart", "ogeyi_aramaogesine", "site_kimligi", "sonuc_listesi_oku", "tarih_normal"]
