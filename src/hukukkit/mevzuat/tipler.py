"""Mevzuat istemcisinin veri tipleri. Yalnız veri ve küçük biçim yardımcıları; ağ erişimi yoktur.

Kimlik üçlüsü (tür, tertip, numara) mevzuat.gov.tr adreslerinden gelir; `kimlik` dizesi "<tur>.<tertip>.<no>" biçimindedir.
Madde numarası, süre ya da parasal sınır bu modülde SABİT OLARAK TUTULMAZ.
"""
from __future__ import annotations

import datetime as _dt
import re
from dataclasses import dataclass, field
from enum import Enum

KAYNAK_ADI = "mevzuat.gov.tr"
TABAN = "https://www.mevzuat.gov.tr"
SAYFA = TABAN + "/mevzuat?MevzuatNo={no}&MevzuatTur={tur}&MevzuatTertip={tertip}"
METIN = TABAN + "/anasayfa/MevzuatFihristDetayIframe?MevzuatTur={tur}&MevzuatNo={no}&MevzuatTertip={tertip}"
PDF = TABAN + "/MevzuatMetin/{tur}.{tertip}.{no}.pdf"
# Resmî arama: ana sayfadaki arama kutusu (ayrı bir arama sayfası adresi gözlenmedi).
ARAMA_SAYFASI = TABAN + "/"
YEREL_KAYNAK = "kullanıcı kaydı, yerel dosya"
YONERGE = ("Kaynak bu istemciye yanıt vermedi. Mevzuatı tarayıcıda açın (resmî arama: " + TABAN + "/), sayfayı kaydedin "
           "(tam metin çerçevesini ayrı açıp 'Yalnız HTML' olarak ya da tek dosya HTML/MHTML/webarchive) ve "
           "'hukukkit mevzuat kart KANUN MADDE --dosya YOL.html' ile okutun.")

# Yalnız canlı gözlemde görülen tür kodları. Başka türler sayı koduyla verilir.
TUR_KODLARI = {"kanun": 1, "yonetmelik": 7, "teblig": 9, "cb_karari": 20}

KIMLIK_DESENI = re.compile(r"(\d{1,3})\.(\d{1,2})\.(\d{1,6})")
# Tür -> atıf öneki. "MÜKERRER MADDE 80" ile "MADDE 80" ayrı maddelerdir.
MADDE_ONEKLERI = {"MADDE": "", "GEÇİCİ MADDE": "geçici ", "EK MADDE": "ek ", "MÜKERRER MADDE": "mükerrer ",
                  "EK GEÇİCİ MADDE": "ek geçici "}
MADDE_TURLERI = tuple(MADDE_ONEKLERI)
_ONEK_TURU = {o.strip().replace("ı", "i"): t for t, o in MADDE_ONEKLERI.items()}


def madde_turu(onek: str | None) -> str:
    """"Geçici", "GEÇİCİ", "mükerrer", "Ek  Geçici" ya da boş -> MADDE_ONEKLERI anahtarı."""
    sade = " ".join((onek or "").replace("İ", "i").replace("I", "i").lower().split()).replace("gecici", "geçici")
    return _ONEK_TURU.get(sade, "MADDE")
YOL_HTML, YOL_PDF, YOL_YEREL = "HTML", "PDF", "yerel dosya"
PDF_NOTU = ("PDF yolunda dipnotlar HTML'deki gibi ayrıştırılamadı (yürürlük tablosu ve dipnot bağları sezgisel ya da yok); "
            "PDF'ten çıkarılan metinde kelime içinde fazladan boşluk ya da sayfa sonu bölünmesi olabilir")
RG_ANA_SAYFA = "https://www.resmigazete.gov.tr/"
# Resmî Gazete adres biçimleri (canlı gözlem): 2011 tarihli sayı için günlük sayfa
# eskiler/2011/02/20110204.htm 200 (aynı adın .pdf'i 404); 1959 ve 1964 tarihli sayılar için arsiv/<sayı>.pdf 200.
RG_GUNLUK = "https://www.resmigazete.gov.tr/eskiler/{yil:04d}/{ay:02d}/{yil:04d}{ay:02d}{gun:02d}.htm"
RG_ARSIV = "https://www.resmigazete.gov.tr/arsiv/{sayi}.pdf"
RG_ARSIV_SON_YIL = 1999         # bu yıl ve öncesi: arsiv/<sayı>.pdf; sonrası: eskiler/…htm (ara yıllar gözlenmedi)
RG_BULUNAMADI = "RG tarih/sayı sayfada bulunamadı; ana sayfa bağlantısı"


@dataclass(frozen=True, order=True)
class Kimlik:
    tur: int
    tertip: int
    no: int

    @classmethod
    def coz(cls, metin: str) -> "Kimlik | None":
        m = KIMLIK_DESENI.fullmatch(metin.strip()) if isinstance(metin, str) else None
        return cls(*(int(g) for g in m.groups())) if m else None

    @property
    def dize(self) -> str:
        return f"{self.tur}.{self.tertip}.{self.no}"

    @property
    def sayfa_linki(self) -> str:
        return SAYFA.format(tur=self.tur, tertip=self.tertip, no=self.no)

    @property
    def metin_linki(self) -> str:
        return METIN.format(tur=self.tur, tertip=self.tertip, no=self.no)

    @property
    def pdf_linki(self) -> str:
        return PDF.format(tur=self.tur, tertip=self.tertip, no=self.no)


# ------------------------------------------------------------------ madde anahtarı
_R_MADDE_GIRDI = re.compile(
    r"\s*(?:(?P<tur>ek\s+(?:geçici|gecici)|geçici|gecici|ek|mükerrer)\s*)?(?:madde\s*|m\.?\s*)?(?P<no>\d{1,4})\s*(?:/\s*(?P<harf>[A-Za-zÇĞİÖŞÜçğıöşü]))?\s*",
    re.IGNORECASE)


@dataclass(frozen=True)
class MaddeAnahtari:
    """Madde kimliği: tür (MADDE_TURLERI), numara ve isteğe bağlı harf (183/A)."""
    tur: str
    no: int
    harf: str = ""

    @classmethod
    def coz(cls, girdi) -> "MaddeAnahtari | None":
        """"136", "183/A", "geçici 3", "Geçici Madde 3", "ek 2", "m.136" -> anahtar; çözülemezse None."""
        if isinstance(girdi, MaddeAnahtari):
            return girdi
        if isinstance(girdi, int) and not isinstance(girdi, bool):
            return cls("MADDE", girdi) if girdi > 0 else None
        if not isinstance(girdi, str):
            return None
        m = _R_MADDE_GIRDI.fullmatch(girdi)
        if not m or int(m.group("no")) <= 0:
            return None
        tur = madde_turu(m.group("tur"))
        harf = (m.group("harf") or "").replace("i", "İ").upper()
        return cls(tur, int(m.group("no")), harf)

    @property
    def etiket(self) -> str:
        """Metindeki yazım: "MADDE 136", "MADDE 183/A", "GEÇİCİ MADDE 3"."""
        return f"{self.tur} {self.no}" + (f"/{self.harf}" if self.harf else "")

    @property
    def atif(self) -> str:
        """Atıf biçimi: "m.136", "m.183/A", "geçici m.3", "ek m.2", "mükerrer m.80"."""
        return f"{MADDE_ONEKLERI[self.tur]}m.{self.no}" + (f"/{self.harf}" if self.harf else "")


# ------------------------------------------------------------------ ayrıştırılmış belge
class NotSinifi(str, Enum):
    AYM_IPTAL = "AYM_İPTAL"
    YURURLUK_DURDURMA = "YÜRÜRLÜĞÜ_DURDURMA"
    BILGI = "BİLGİ"


@dataclass(frozen=True)
class Not:
    """Maddeye düşen not; yalnız AYM iptali, yürürlüğü durdurma ve işlenemeyen hükümler uyarıları için kullanılır, metni
    çıktıya yazılmaz. kaynak: "madde_ici" (parantezli not), "dipnot", "tablo" (resmî sayfadaki tablo satırı),
    "islenemeyen" (işlenemeyen hükümler bölümünde anılma; sezgisel)."""
    sinif: NotSinifi
    kaynak: str
    metin: str


@dataclass(frozen=True)
class Fikra:
    no: int | None              # "(N)" numarası; numarasız maddede None
    metin: str                  # bentler dahil, satırlar "\n" ile


@dataclass(frozen=True)
class Madde:
    anahtar: MaddeAnahtari
    baslik: str                 # kenar başlığı; yoksa ""
    fikralar: tuple[Fikra, ...]
    dipnotlar: tuple[int, ...] = ()     # maddede geçen dipnot işaretleri
    bitis_belirsiz: bool = False        # PDF yolunda: bitiş (sonraki madde başı ya da ek bölüm başlığı) bulunamadı

    @property
    def metin(self) -> str:
        """Madde metni (madde başı etiketi dahil, dipnot işaretleri "[N]" olarak korunur)."""
        return "\n".join(f.metin for f in self.fikralar)


@dataclass(frozen=True)
class TabloSatiri:
    degistiren: str             # değiştiren kanun/KHK numarası ya da AYM kararı, metinden aynen
    maddeler: str               # değişen maddeler sütunu, metinden aynen
    yururluk: str               # yürürlüğe giriş tarihi sütunu, metinden aynen


@dataclass(frozen=True)
class BelgeKunyesi:
    ad: str | None = None
    numara: str | None = None
    kabul_tarihi: str | None = None
    rg_tarihi: str | None = None
    rg_sayisi: str | None = None
    dustur_tertip: str | None = None
    dustur_cilt: str | None = None


@dataclass(frozen=True)
class Belge:
    kunye: BelgeKunyesi
    maddeler: tuple[Madde, ...]
    dipnotlar: dict = field(default_factory=dict)       # no -> metin
    tablo: tuple[TabloSatiri, ...] = ()
    tablo_var: bool = False                             # yürürlük tablosu başlığı bulundu mu
    islenemeyen: tuple[str, ...] = ()                   # işlenemeyen hükümler bölümünün paragrafları
    yol: str = YOL_HTML                                 # "HTML" | "PDF" | "yerel dosya"
    uyarilar: tuple[str, ...] = ()                      # yol notları (ör. PDF yolunda dipnot uyarısı)

    def madde(self, anahtar) -> Madde | None:
        a = MaddeAnahtari.coz(anahtar)
        if a is None:
            return None
        return next((m for m in self.maddeler if m.anahtar == a), None)


# ------------------------------------------------------------------ istemci çıktıları
@dataclass(frozen=True)
class AramaKaydi:
    kimlik: str                 # "<tur>.<tertip>.<no>"
    ad: str
    no: str | None
    tur_adi: str | None
    kabul_tarihi: str | None
    rg_tarihi: str | None
    rg_sayisi: str | None
    url: str | None


@dataclass(frozen=True)
class AramaSonucu:
    kayitlar: tuple[AramaKaydi, ...]
    toplam_bildirilen: int | None
    alinma_zamani: str
    onbellekten: bool
    kaynak: str = KAYNAK_ADI


# ------------------------------------------------------------------ kart metni yardımcıları
# Dipnot imi: köşeli parantez içinde 1-3 haneli salt sayı ("[1]", "[12]"). Kart metninden yalnız şu konumlarda sıyrılır:
# (a) harf/rakama ya da kapanış noktalamasına BİTİŞİK ("KANUNU[1][2]", "ödenir.[3]", "(Değişik …)[4]");
# (b) boşlukla ayrılıp satır sonunda ya da noktalamadan önce duran ("KANUNU [1]", "fıkra [2].").
# Satır başındaki ya da ardından sözcük gelen boşluklu im ("[1] numaralı", "bu [2] sayılı") ve "m.[5]" gibi kısaltma
# ardındaki köşeli sayı korunur; "(1)" fıkra numarası, "1.000" ve dört haneli "[1234]" dokunulmaz.
_IM = r"\[\d{1,3}\](?!\d)"
_ONCE = r"(?<!\[\d\])(?<!\[\d\d\])(?<!\[\d\d\d\])(?:(?<=[^\W_])|(?<=[.,;:!?)\]”’\"'»]))"
_R_IM_BITISIK = re.compile(_ONCE + r"(?:" + _IM + r")+(?![^\W_])(?!\[\d)")   # ardışık imler bölünmez
# Noktalamayla ayrılmış im dizisi ("[1],[2]") birlikte işlenir: öndeki im korunduysa ardındaki de korunur.
_R_ONCEKI_IM = re.compile(r"(\[\d{1,3}\])[.,;:][ \t\xa0]*$")
_R_IM_BOSLUKLU = re.compile(_ONCE + r"[ \t\xa0]+(?:" + _IM + r")+(?=[ \t\xa0]*(?:$|[.,;:!?)]))", re.MULTILINE)
_R_KISALTMA_SONU = re.compile(r"(?:^|[^\w])(?:m|md|f|b|s|bkz|bk)\.$", re.IGNORECASE)


def _im_sil(desen: re.Pattern, metin: str) -> str:
    silinen: set[int] = set()                  # sıyrılan imlerin bitiş konumu (bu geçişte)

    def degistir(m: re.Match) -> str:
        if _R_KISALTMA_SONU.search(metin[max(0, m.start() - 5):m.start()]):
            return m.group(0)
        p = max(0, m.start() - 10)
        once = _R_ONCEKI_IM.search(metin, p, m.start())
        if once and once.end(1) not in silinen:
            return m.group(0)
        silinen.add(m.end())
        return ""
    return desen.sub(degistir, metin)


def dipnot_imlerini_sil(metin: str | None) -> str | None:
    """Kart metni için: dipnot imlerini ("[1]", "[12]") sıyırır; metnin geri kalanına dokunmaz. None -> None."""
    if not metin:
        return metin
    return _im_sil(_R_IM_BITISIK, _im_sil(_R_IM_BOSLUKLU, metin))


TR_SAAT_FARKI = _dt.timedelta(hours=3)      # Türkiye saati (UTC+3; yaz saati uygulaması yok)


def alindi_metni(alinma_zamani: str | None, onbellekten: bool = False) -> str:
    """"alındı: GG.AA.YYYY SS:DD" (Türkiye saati), önbellekten geldiyse sonuna " (önbellek)".
    Zaman ISO 8601 UTC değilse olduğu gibi yazılır; boşsa "bilinmiyor"."""
    ham = (alinma_zamani or "").strip()
    try:
        an = _dt.datetime.strptime(ham, "%Y-%m-%dT%H:%M:%SZ") + TR_SAAT_FARKI
        zaman = an.strftime("%d.%m.%Y %H:%M")
    except ValueError:
        zaman = ham or "bilinmiyor"
    return f"alındı: {zaman}" + (" (önbellek)" if onbellekten else "")


@dataclass(frozen=True)
class MaddeSonucu:
    kimlik: Kimlik | None       # yerel dosyada adres bilgisi yoksa None
    anahtar: MaddeAnahtari
    madde: Madde | None         # bulunamadıysa None
    kunye: BelgeKunyesi
    notlar: tuple[Not, ...]
    islenemeyen_var: bool
    alinma_zamani: str
    onbellekten: bool
    eksikler: tuple[str, ...] = ()      # ayrıştırıcının bulamadığı bölümler (ayristir.bolum_raporu)
    yol: str = YOL_HTML                 # "HTML" | "PDF" | "yerel dosya"
    uyarilar: tuple[str, ...] = ()      # yol notları ve madde uyarıları (ör. PDF'te bitiş bulunamadı)

    @property
    def metin(self) -> str | None:
        return self.madde.metin if self.madde else None

    @property
    def bulundu(self) -> bool:
        return self.madde is not None

    @property
    def ilk_satir(self) -> str | None:
        """Madde metninin ilk satırı (madde başı etiketi dahil, boşlukları sadeleştirilmiş); madde yoksa None."""
        return madde_ilk_satiri(self.madde)


def madde_ilk_satiri(madde: "Madde | None") -> str | None:
    """Doğrulama için: maddenin ilk boş olmayan satırı ("MADDE 1- (1) …"), dipnot imleri sıyrılmış ve boşlukları
    sadeleştirilmiş; yoksa None."""
    if madde is None:
        return None
    for satir in madde.metin.splitlines():
        if satir.strip():
            return " ".join(dipnot_imlerini_sil(satir).split())
    return None


def _rg_tarihi(tarih: str | None) -> "_dt.date | None":
    m = re.search(r"(?<!\d)(\d{1,2})[./](\d{1,2})[./](\d{4})(?!\d)", tarih or "")
    if not m:
        return None
    try:
        g = _dt.date(int(m.group(3)), int(m.group(2)), int(m.group(1)))
    except ValueError:
        return None
    return g if g.year >= 1920 else None


def rg_gunluk_linki(tarih: str | None) -> str | None:
    """Resmî Gazete tarihi ("4/2/2011", "04.02.2011") -> günlük sayı sayfası adresi (eskiler/…htm); tarih çözülemezse None.
    Ağ yok; adres denetlenmez."""
    g = _rg_tarihi(tarih)
    return RG_GUNLUK.format(yil=g.year, ay=g.month, gun=g.day) if g else None


def rg_linki_kur(tarih: str | None, sayi: str | None = None) -> tuple[str, str]:
    """Künyedeki RG tarih/sayısından bağlantı: (adres, not). Ağ yok. `RG_ARSIV_SON_YIL` ve öncesinde sayı yalnız
    rakamsa arsiv/<sayı>.pdf, sonrasında eskiler/<tarih>.htm; tarih yoksa ya da çözülemezse ana sayfa."""
    g = _rg_tarihi(tarih)
    if g is None:
        return RG_ANA_SAYFA, RG_BULUNAMADI
    s = " ".join(str(sayi or "").split())
    if g.year <= RG_ARSIV_SON_YIL:
        if s.isdigit():
            return RG_ARSIV.format(sayi=int(s)), f"RG {tarih} tarihli {s} sayılı nüsha (adres künyedeki sayıdan kuruldu)"
        return RG_ANA_SAYFA, f"RG {tarih} tarihli sayı{(' ' + s) if s else ''}: arşiv adresi kurulamadı; ana sayfa bağlantısı"
    ek = " (mükerrer sayı: günlük sayfada ayrı bağlantıdadır)" if "mükerrer" in s.lower() else ""
    return (RG_GUNLUK.format(yil=g.year, ay=g.month, gun=g.day),
            f"RG {tarih} tarihli günlük sayı sayfası{(' (sayı ' + s + ')') if s else ''} (adres künyedeki tarihten kuruldu){ek}")
