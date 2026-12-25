"""Taslak metinden karar ve kanun maddesi atıflarını ayıklar. Ağ erişimi yoktur; hukuki değerlendirme yapmaz.

Karar atıfı: esas / karar / başvuru numarası çapa alınır; çevresinden mahkeme, daire ve tarih okunur.
  "Yargıtay 3. HD, E. 2099/1 K. 2099/2, 01.02.2099", "2099/1 E., 2099/2 K.", "Esas No: 2099/1 Karar No: 2099/2",
  "HGK 2099/3-10 E.", "Danıştay 6. Dairesi", "İstanbul Bölge Adliye Mahkemesi 5. Hukuk Dairesi", "AYM, B. No: 2099/5".
Madde atıfı: kısaltma, "N sayılı Kanun" ya da "... Kanunu" + madde numarası.
  "HMK m.1", "TBK md. 49", "TBK 49", "TBK m. 49/1", "HMK m.119/1-ğ", "HMK geçici m.3", "TBK'nın 49. maddesi",
  "6100 sayılı Kanun'un 1. maddesi", "Tebligat Kanunu m.21", "geçici madde 3" (önündeki kanunla), "HMK m.119/1-(ğ)",
  "TBK'nın 49 uncu maddesi", "Anayasa m.36", "T.C. Anayasası m.10". Madde numarası 1-9999'dur ("m.0", "m.99999" yok).
  Liste ("TBK m. 49, 50 ve 51") her madde ayrı atıftır; aralıkta ("TBK m.49-50") yalnız iki uç alınır, uyarı eklenir.
Karar atfında mahkeme önce çapanın solunda, solda yoksa aynı cümlede sağdaki 80 karakterde aranır.
Ayıklanan değerler metindeki yazımdan gelir; numara üretilmez, eksik alan boş kalır.
"""
from __future__ import annotations

import dataclasses
import re
import unicodedata
from dataclasses import dataclass, field

from ..mevzuat.kayit import KISALTMALAR as _KAYITLI
from ..mevzuat.tipler import MADDE_ONEKLERI, madde_turu

# Madde atfında kanun kısaltması sayılan sözcükler (yalnız metindeki kısaltmayı tanımak için; kimlik çözümü mevzuat
# katmanındadır). Büyük harfle yazılmış 2-6 harfli başka sözcükler kısaltma sayılmaz (yanlış pozitif olmasın).
KISALTMALAR = frozenset({
    "HMK", "TBK", "TMK", "TTK", "TCK", "CMK", "İİK", "IIK", "İŞK", "IŞK", "SGK", "İSG", "TKHK", "KMK", "SMK", "FSEK",
    "SPK", "KVKK", "İYUK", "IYUK", "VUK", "GVK", "KVK", "KDV", "KDVK", "KİK", "ETK", "YUKK", "DMK", "HUAK", "AY",
    "HK", "TK", "BK", "MK", "HUMK", "AAÜT", "İK", "AVK", "HKK", "TapuK", "KAK", "İmarK", "ÇevreK", "TebK", "HarçK",
    "HarçlarK", "TebligatK", "SYK", "KHK", "CBK", "AATUHK", "ÖHK", "İhaleK",
}) | frozenset(_KAYITLI)

_AYLAR = ("ocak", "şubat", "mart", "nisan", "mayıs", "haziran", "temmuz", "ağustos", "eylül", "ekim", "kasım", "aralık")
_HARF = "A-Za-zÇĞİÖŞÜçğıöşüÂÎÛâîû"

# ---- karar çapaları ----
_NO = r"(?<!\d)(\d{4})\s*/\s*((?:\d{1,3}\s*[-–]\s*)?\d{1,7})(?!\d)"
# Yalın sözcükten ("karar", "esas") sonra yalnız boşluk ya da ":" gelir: "tarihli karar.\n2099/3 E." K sayılmaz.
# (?i:…) i/ı/I/İ ayrımı yapmaz: "ESAS NO", "Esas No :", "KARAR NO." aynı sayılır.
_ETIKET_NO = r"(?i:no|numarası|sayılı)\s*[:.]?\s*"
_R_ESAS_ON = re.compile(r"(?<![\w])(?:E\s*(?:\.\s*:?|:)\s*|E\s+(?=\d{4}\s*/)|(?i:esas)\s+" + _ETIKET_NO + r"|(?i:esas)[ \t]*:?[ \t]*)"
                        r"(?:(?i:no)\s*[:.]?\s*)?" + _NO)
_R_ESAS_SON = re.compile(_NO + r"\s*(?:E\.|E(?=[\s,;)\]]|$)|(?i:esas)\b)")
_R_KARAR_ON = re.compile(r"(?<![\w])(?:K\s*(?:\.\s*:?|:)\s*|K\s+(?=\d{4}\s*/)|(?i:karar)\s+" + _ETIKET_NO + r"|(?i:karar)[ \t]*:?[ \t]*)"
                         r"(?:(?i:no)\s*[:.]?\s*)?" + _NO)
_R_KARAR_SON = re.compile(_NO + r"\s*(?:K\.|K(?=[\s,;)\]]|$)|(?i:karar)\b|(?i:sayılı|numaralı|no['’]?lu)\s+(?i:karar))")
# Esas mı karar mı olduğu yazımdan anlaşılmayan numara ("E. 2099/1 - 2099/2"); tarih ve yıl aralığı değildir.
_R_CIPLAK_NO = re.compile(r"(?<![\d./-])\d{4}\s*/\s*(?:\d{1,3}\s*[-–]\s*)?\d{1,7}(?![\d/.]*\d)")
_R_BASVURU = re.compile(r"(?:B\.\s*No|Başvuru\s+(?:No|Numarası|numarası))\s*[:.]?\s*" + _NO)
_R_TARIH = re.compile(r"(?<!\d)(\d{1,2})\s*[./]\s*(\d{1,2})\s*[./]\s*(\d{4})(?!\d)"
                      r"|(?<![\d/-])(\d{1,2})-(\d{1,2})-(\d{4})(?![\d/-])")
_R_TARIH_YAZI = re.compile(r"(?<!\d)(\d{1,2})\s+(" + "|".join(_AYLAR) + r")\s+(\d{4})(?!\d)", re.IGNORECASE)

_R_KARAR_TARIHI = re.compile(r"(?i:karar\s+tarihi)\s*[:.]?\s*(?=\d)")
# Dilekçenin kendi künyesi ("DOSYA NO: 2099/1 E.", tek satırda "ESAS NO: 2099/1"): karar atfı değildir.
_R_DOSYA_ETIKETI = re.compile(r"[ \t]*(?i:dosya)(?:[ \t]+(?i:no|numarası))?[ \t]*[:.]?[ \t]*")
_R_ESAS_ETIKETI = re.compile(r"(?i:esas)[ \t]+(?i:no|numarası)")
_R_SATIR_KALANI = re.compile(r"[ \t]*(?:E\.?|(?i:esas))?[ \t]*(?:\r?\n|$)")
TARIH_COZULEMEDI = "tarih çözülemedi"
NO_COZULEMEDI = "atıftaki numaralardan biri okunamadı (esas mı karar mı belli değil)"

# ---- mahkeme / daire ----
_R_BAM = re.compile(r"([" + _HARF + r"]+)\s+(?:Bölge\s+Adliye\s+Mahkemesi|BAM|B\.A\.M\.)\s*,?\s*(\d{1,2})\s*\.\s*"
                    r"(Hukuk|Ceza|H\.?|C\.?)\s*(?:Dairesi|D\.?)?", re.IGNORECASE)
_R_DAIRE_Y = re.compile(r"(?<!\d)(\d{1,2})\s*\.\s*(HD|CD|H\.D\.|C\.D\.|Hukuk\s+Dairesi|Ceza\s+Dairesi|Hukuk\s+D\.|Ceza\s+D\.)",
                        re.IGNORECASE)
_R_DAIRE_D = re.compile(r"(?<!\d)(\d{1,2})\s*\.\s*(?:Daire(?:si(?:nin|nce|nde|nden)?|nin|ce)?|D\.)(?![" + _HARF + r"])", re.IGNORECASE)
_KURULLAR = (
    (re.compile(r"\b(?:Y?HGK|Hukuk\s+Genel\s+Kurulu)", re.IGNORECASE), "yargitay", "Hukuk Genel Kurulu"),
    (re.compile(r"\b(?:Y?CGK|Ceza\s+Genel\s+Kurulu)", re.IGNORECASE), "yargitay", "Ceza Genel Kurulu"),
    (re.compile(r"\b(?:Y?İBK|YİBGK|İçtihadı\s+Birleştirme\s+(?:Büyük\s+Genel\s+)?Kurulu)", re.IGNORECASE), None,
     "İçtihadı Birleştirme Kurulu"),
    (re.compile(r"\b(?:İDDK|İdar[ie]\s+Dava\s+Daireleri\s+Kurulu)", re.IGNORECASE), "danistay", "İdari Dava Daireleri Kurulu"),
    (re.compile(r"\b(?:VDDK|Vergi\s+Dava\s+Daireleri\s+Kurulu)", re.IGNORECASE), "danistay", "Vergi Dava Daireleri Kurulu"),
)
_R_YARGITAY = re.compile(r"\bYargıtay|\bYARGITAY|(?<![" + _HARF + r"])Y\.\s*\d", re.UNICODE)
_R_DANISTAY = re.compile(r"\bDanıştay|\bDANIŞTAY|\bDanistay", re.UNICODE)
_R_AYM = re.compile(r"\bAYM\b|\bAnayasa\s+Mahkemesi|\bANAYASA\s+MAHKEMESİ", re.UNICODE)
# Araçta resmî arama ucu bulunmayan merciler: numara bulunsa da aranmaz, "aranamadı" denir (künye üretilmez).
_R_KAYNAK_YOK = re.compile(r"\bSayıştay|\bSAYIŞTAY|\bAİHM\b|\bAvrupa\s+İnsan\s+Hakları\s+Mahkemesi", re.UNICODE)
# Bedesten türü olmayan ama UYAP Emsal / Danıştay Karar Arama sitelerinde aranabilecek merciler: numara metin sorgusuyla
# o iki kaynakta aranır (süzgeç yok); bulunamazsa "doğrulanamadı".
_R_EMSAL_SITE = re.compile(r"\bUyuşmazlık\s+Mahkemesi|\b(?:Bölge\s+)?İdare\s+Mahkemesi|\bBİM\b|\bVergi\s+Mahkemesi",
                           re.UNICODE)
# İlk derece (yerel) hukuk mahkemesi: "İstanbul 3. Asliye Hukuk Mahkemesi", "Ankara 5. İş Mahkemesi".
_R_YEREL = re.compile(r"(?:([A-ZÇĞİÖŞÜ][" + _HARF + r"]+)\s+)?(\d{1,3})\s*\.\s*((?:(?i:Asliye|Sulh|İş|Aile|Tüketici|İcra|"
                      r"Fikri|Kadastro|Ağır))(?:\s+[A-ZÇĞİÖŞÜ][" + _HARF + r"]*){0,4}?\s+(?i:Mahkemesi))", re.UNICODE)

SAG_PENCERE = 80            # solda mahkeme yoksa çapadan sonra aranan pencere
# Satır sonunda biten cümle ("yöndedir.\nYargıtay ..."): sol pencere burada kesilir.
# Son çapadan sonraki pencerede cümle sonu: rakamla başlayan yeni cümle de sayılır ("kararı. 12.03.2099 tarihinde").
_R_SAG_CUMLE_SONU = re.compile(r"\n|(?<![\d\s.])(?<!\b[A-ZÇĞİÖŞÜ])\.\s+(?=[\dA-ZÇĞİÖŞÜ])")
_R_SATIR_SONU_CUMLE = re.compile(r"[.!?;:]\s*\n")
_R_CUMLE_SONU = re.compile(r"\n|(?<![\d\s.])(?<!\b[A-ZÇĞİÖŞÜ])\.\s+(?=[A-ZÇĞİÖŞÜ])")

# ---- madde ----
_MADDE_SOZ = r"(?:[mM]\.|[mM][dD](?:\.|(?=\s*\d))|[mM]ad\.|(?i:madde(?:si|sinin|sine|de)?)(?![" + _HARF + r"]))"
_TUR = r"(?:((?i:ek\s+geçici|geçici|ek|mükerrer))\s+)?"
_SAYI = r"([1-9]\d{0,3})(?!\d)"     # madde numarası: 1-9999; "m.0" ve 5+ haneli sayı madde değildir
# sıra eki: "49.", "49 uncu", "1 inci", "2 nci", "3 üncü", "6 ncı", "49'uncu"
_SIRA_EK = r"(?:\s*\.|\s*['’]?\s*(?:uncu|üncü|ıncı|inci|ncı|nci|ncu|ncü)(?![" + _HARF + r"]))"
_MNO = _SAYI + r"(?:\s*/\s*([A-ZÇĞİÖŞÜ])(?![" + _HARF + r"]))?"
# "49. maddesi", "49 uncu maddesi"; sıra eki yoksa "73/1 maddesi", "73/A maddesi"
_MADDE_SONU = r"(?:" + _SIRA_EK + r"\s*(?i:madde)(?:si|sinin|sine|de)?|\s+(?i:maddesi)(?:nin|ne|nde|ni)?(?![" + _HARF + r"]))"
_FIKRA = r"(?:\s*/\s*(\d{1,3}))?(?:\s*[-–]\s*\(?([a-zçğıöşü])(?:\)|(?![" + _HARF + r"])))?"
_KANUN_AD = r"((?:[A-ZÇĞİÖŞÜ][" + _HARF + r"]*\s+){1,8}Kanun(?:unun|un|u)?)(?![" + _HARF + r"])"
# "N sayılı ... Kanunu" adında bağlaç ve virgül olabilir: "5846 sayılı Fikir ve Sanat Eserleri Kanunu". Bağlaçtan önceki
# sözcük kısaltma ya da başka bir kaynağın adıysa ("5237 sayılı TCK ve Tebligat Kanunu") ad orada biter.
_BAGLI_SOZCUK = (r"(?!Kanun|Yasa|Yönetmeli|Tebliğ|Tüzü|Kararname)[A-ZÇĞİÖŞÜ][a-zçğıöşüâîû][" + _HARF + r"]*")
_SAYILI_AD = (r"((?:" + _BAGLI_SOZCUK + r"(?:,\s+|\s+(?:ve|ile|veya)\s+)|[A-ZÇĞİÖŞÜ][" + _HARF + r"]*\s+){0,20})")
# Numarasız adın solundaki bağlı bölüm: "İcra ve " + "İflas Kanunu"
_R_AD_SOLU = re.compile(r"(?<![" + _HARF + r"'’])((?:" + _BAGLI_SOZCUK + r"[^\S\n]+){1,8})(?:ve|ile|veya)\s+$")
_R_SAYILI = re.compile(r"(\d{1,5})\s+sayılı(?:\s+(?:[A-ZÇĞİÖŞÜ][" + _HARF + r"]*\s+){0,8}(?:Kanunu|Kanun|K\.))?")


@dataclass(frozen=True)
class KararAtfi:
    metin: str                      # atfın metindeki yazımı (tek satır)
    bas: int
    son: int
    mahkeme_turu: str | None        # yargitay | danistay | istinaf | yerel | aym_bb | aym_norm | None
    daire: str | None               # "3. Hukuk Dairesi", "Hukuk Genel Kurulu", "İstanbul Bölge Adliye Mahkemesi 5. Hukuk Dairesi"
    esas: str | None                # "YYYY/N" (HGK "YYYY/3-N" yazımı korunur)
    karar: str | None
    basvuru_no: str | None = None   # AYM bireysel başvuru
    tarih: str | None = None        # "GG.AA.YYYY"
    uyarilar: tuple[str, ...] = ()
    tur: str = field(default="karar", init=False)


@dataclass(frozen=True)
class MaddeAtfi:
    metin: str
    bas: int
    son: int
    kanun: str                      # kısaltma ("HMK"), numara ("6100") ya da ad ("Tebligat Kanunu")
    madde: str                      # mevzuat katmanının anladığı biçim: "49", "183/A", "geçici 3", "ek 2"
    fikra: str | None = None
    bent: str | None = None
    uyarilar: tuple[str, ...] = ()
    kisa_adlar: tuple[str, ...] = ()    # `kanun` çözülemezse denenecek kısa adlar ("Tebliğ ve Harçlar Kanunu" -> "Harçlar Kanunu")
    yazili_ad: str | None = None        # numarayla birlikte yazılmış bağlaçlı ad; resmî adla karşılaştırılır
    tur: str = field(default="madde", init=False)

    @property
    def atif(self) -> str:
        onek, bosluk, m = self.madde.rpartition(" ")
        s = f"{self.kanun} {onek}{bosluk}m.{m}"
        if self.fikra:
            s += f"/{self.fikra}"
        if self.bent:
            s += f"-{self.bent}"
        return s


def _tek(s: str) -> str:
    return " ".join(s.split())


def _no(yil: str, sira: str) -> str:
    sira = re.sub(r"\s+", "", sira).replace("–", "-")
    return f"{yil}/{sira}"


def _gay(m: re.Match) -> tuple[int, int, str]:
    """_R_TARIH eşleşmesi -> (gün, ay, yıl)."""
    g, a, y = m.group(1, 2, 3) if m.group(1) else m.group(4, 5, 6)
    return int(g), int(a), y


def _duzle(metin: str) -> str:
    """NFC; art arda boşluk tek boşluğa, boş satır dizisi tek boş satıra iner (desenler uzun boşlukta yavaşlamasın)."""
    metin = unicodedata.normalize("NFC", metin).replace("\r\n", "\n")
    return re.sub(r"\n(?: ?\n){2,}", "\n\n", re.sub(r"[^\S\n]{2,}", " ", metin))


def _tarih_bul(pencere: str) -> str | None:
    m = _R_TARIH.search(pencere)
    if m:
        g, a, y = _gay(m)
        if 1 <= g <= 31 and 1 <= a <= 12:
            return f"{g:02d}.{a:02d}.{y}"
    m = _R_TARIH_YAZI.search(pencere)
    if m:
        # IGNORECASE i/ı/I/İ'yi ayırmaz ("NISAN", "Aralik"): karşılaştırma noktasız harfsiz yapılır
        ad = m.group(2).replace("İ", "i").replace("I", "i").lower().replace("ı", "i")
        ay = [a.replace("ı", "i") for a in _AYLAR].index(ad) + 1
        return f"{int(m.group(1)):02d}.{ay:02d}.{m.group(3)}"
    return None


def _tarih_oku(pencere: str) -> tuple[str | None, bool]:
    """(tarih, bozuk mu). Pencerede tarih yazımı var ama gün/ay geçersizse (45.01.2024) bozuk."""
    m = _R_TARIH.search(pencere)
    if m and not (1 <= _gay(m)[0] <= 31 and 1 <= _gay(m)[1] <= 12):
        return None, True
    return _tarih_bul(pencere), False


def _dosya_kunyesi_mi(metin: str, bas: int, son: int) -> bool:
    """[bas, son) yalnız esas numaralı çapası dilekçenin kendi dosya künyesi satırında mı?"""
    onek = metin[metin.rfind("\n", 0, bas) + 1:bas]
    if _R_DOSYA_ETIKETI.fullmatch(onek):
        return True
    return not onek.strip() and bool(_R_ESAS_ETIKETI.match(metin, bas)) and bool(_R_SATIR_KALANI.match(metin, son))


def _mahkeme_bul(onceki: str) -> tuple[str | None, str | None]:
    """Çapadan önceki pencereden (tür, daire). En yakın (sondaki) eşleşme seçilir."""
    adaylar: list[tuple[int, str | None, str | None]] = []
    for m in _R_BAM.finditer(onceki):
        tur = "Hukuk" if m.group(3).lower().startswith("h") else "Ceza"
        adaylar.append((m.end(), "istinaf", f"{m.group(1)} Bölge Adliye Mahkemesi {int(m.group(2))}. {tur} Dairesi"))
    for desen, tur, ad in _KURULLAR:
        for m in desen.finditer(onceki):
            adaylar.append((m.end(), tur, ad))
    for m in _R_YEREL.finditer(onceki):
        ad = _tek(m.group(0))
        adaylar.append((m.end(), "yerel", ad))
    for m in _R_DAIRE_Y.finditer(onceki):
        tur = "Hukuk" if m.group(2).lower().startswith("h") else "Ceza"
        adaylar.append((m.end(), "yargitay?", f"{int(m.group(1))}. {tur} Dairesi"))
    for m in _R_DAIRE_D.finditer(onceki):
        adaylar.append((m.end(), "danistay?", f"{int(m.group(1))}. Daire"))
    if _R_AYM.search(onceki):
        adaylar.append((max(m.end() for m in _R_AYM.finditer(onceki)), "aym", None))
    kurum = None
    sonlar = {k: max((m.end() for m in r.finditer(onceki)), default=-1)
              for k, r in (("yargitay", _R_YARGITAY), ("danistay", _R_DANISTAY), ("aym", _R_AYM),
                           ("kaynak_yok", _R_KAYNAK_YOK), ("emsal_site", _R_EMSAL_SITE))}
    if max(sonlar.values()) >= 0:
        kurum = max(sonlar, key=sonlar.get)
    if kurum in ("kaynak_yok", "emsal_site"):
        r = _R_KAYNAK_YOK if kurum == "kaynak_yok" else _R_EMSAL_SITE
        m = max(r.finditer(onceki), key=lambda x: x.end())
        if not adaylar or max(a[0] for a in adaylar) <= m.end() + 40:
            return kurum, _tek(m.group(0))
    if not adaylar:
        return kurum, None
    _, tur, daire = max(adaylar, key=lambda a: a[0])
    if tur == "yargitay?":
        tur = "yargitay" if kurum in (None, "yargitay") else kurum
    elif tur == "danistay?":
        tur = "danistay" if kurum in (None, "danistay") else kurum
        if tur == "danistay" and daire:
            daire = daire + "si"            # Bedesten yazımı: "6. Dairesi"
    elif tur is None:
        tur = kurum
    if tur in ("istinaf", "yerel") or (kurum == "aym" and tur == "aym"):
        return tur, daire
    if tur == "yargitay" and kurum == "danistay":
        tur = "danistay"
    return tur, daire


_R_YALNIZ_BAGLAC = re.compile(r"[\s.,;:]*(?:ve[\s.,;:]*)?", re.IGNORECASE)


def _cumle_biter_mi(ara: str) -> bool:
    """İki çapa arasındaki metinde cümle sonu: satır sonunda biten cümle ("dosya.\nYargıtay") ya da ". Büyük harf"."""
    return bool(re.search(r"[.;]\s*\n", ara) or _R_CUMLE_SONU.search(ara.replace("\n", " ")))


def _yeni_atif_mi(ara: str, turler: set[str], yeni: str) -> bool:
    """Önceki gruptan `ara` metniyle ayrılan `yeni` türlü çapa yeni atıf mı açar? Ara yalnız noktalama/boşluk/"ve" ise
    aynı atıftır ("E. 2099/1;\nK. 2099/2", "Esas No: 2099/1.\nKarar No: 2099/2"). Öteki durumda gerçek cümle sonu ya da
    ikinci mahkeme adı yeni atıf açar ("B. No: …, 23.01.2099 tarihli karar.\nAnayasa Mahkemesi, E. …")."""
    if _R_YALNIZ_BAGLAC.fullmatch(ara):
        return False
    if _cumle_biter_mi(ara):
        return True
    karisik = ("B" in turler and yeni in "EK") or (yeni == "B" and bool(turler & {"E", "K"}))
    return karisik and _mahkeme_bul(ara) != (None, None)


def karar_atiflari(metin: str) -> list[KararAtfi]:
    """Metindeki karar atıflarını sırayla döndürür. Aynı esas+karar ikinci kez yazılırsa yalnız ilki döner; mahkeme,
    daire ya da tarihi öncekiyle çelişen yazım ayrı atıftır (yanlış künye denetimsiz kalmasın)."""
    if not isinstance(metin, str):
        raise TypeError("metin dize olmalı")
    metin = _duzle(metin)
    capalar: list[tuple[int, int, str, str]] = []           # (bas, son, tür, numara)
    for tur, desenler in (("E", (_R_ESAS_ON, _R_ESAS_SON)), ("K", (_R_KARAR_ON, _R_KARAR_SON)), ("B", (_R_BASVURU,))):
        for d in desenler:
            for m in d.finditer(metin):
                capalar.append((m.start(), m.end(), tur, _no(m.group(1), m.group(2))))
    capalar.sort()
    # çakışanları ayıkla (aynı numara iki desene uyabilir)
    temiz: list[tuple[int, int, str, str]] = []
    for c in capalar:
        if temiz and c[0] < temiz[-1][1]:
            continue
        temiz.append(c)
    # yakın çapaları tek atıfta topla: E ve K arası en çok 80 karakter, aynı tür tekrar edince yeni atıf
    gruplar: list[list[tuple[int, int, str, str]]] = []
    for c in temiz:
        turler = {x[2] for x in gruplar[-1]} if gruplar else set()
        ara = metin[gruplar[-1][-1][1]:c[0]] if gruplar else ""
        if gruplar and c[0] - gruplar[-1][-1][1] <= 80 and c[2] not in turler and "\n\n" not in ara \
                and not _yeni_atif_mi(ara, turler, c[2]):
            gruplar[-1].append(c)
        else:
            gruplar.append([c])
    sonuc: list[KararAtfi] = []
    gorulen: dict[tuple, list[tuple]] = {}
    onceki_son = 0
    onceki_mahkeme: tuple[str | None, str | None] = (None, None)
    for gi, g in enumerate(gruplar):
        bas, son = g[0][0], g[-1][1]
        if {c[2] for c in g} == {"E"} and _dosya_kunyesi_mi(metin, bas, son):
            onceki_son = son
            continue
        sol_sinir = max(onceki_son, bas - 220)
        onceki = metin[sol_sinir:bas]
        # cümle sınırı: son ". " + büyük harf / satır sonu çifti (kısaltma noktalarını korumak için kaba)
        kes = max(onceki.rfind("\n\n"), max((m.end() for m in _R_SATIR_SONU_CUMLE.finditer(onceki)), default=-1))
        if kes >= 0:
            onceki = onceki[kes:]
        sag = metin[son:son + 60]
        kes_sag = _R_SAG_CUMLE_SONU.search(sag)
        if kes_sag:                            # tarih ve mahkeme yalnız aynı cümleden alınır (komşu atfın tarihi yapışmasın)
            sag = sag[:kes_sag.start()]
        tur, daire = _mahkeme_bul(onceki)
        sag_mahkeme_son = None
        if tur is None and daire is None:
            # Soldaki öncelikli; solda mahkeme yoksa aynı cümlede sağdaki SAG_PENCERE karakter aranır
            # ("Esas No: 2099/1 Karar No: 2099/2 Yargıtay 9. Hukuk Dairesi"). Sonraki atfın çapasından önceki mahkeme
            # (o atfa ait olabilir) alınmaz.
            sonraki_bas = gruplar[gi + 1][0][0] if gi + 1 < len(gruplar) else len(metin)
            sag_m = metin[son:min(son + SAG_PENCERE, sonraki_bas)]
            kes = _R_CUMLE_SONU.search(sag_m)
            if kes:
                sag_m = sag_m[:kes.start()]
            s_tur, s_daire = _mahkeme_bul(sag_m)
            if s_tur is not None or s_daire is not None:
                son_konum = max((m.end() for r in (_R_BAM, _R_YARGITAY, _R_DANISTAY, _R_AYM, _R_DAIRE_Y, _R_DAIRE_D,
                                                   _R_YEREL, _R_KAYNAK_YOK, _R_EMSAL_SITE, *(k[0] for k in _KURULLAR))
                                 for m in r.finditer(sag_m)), default=0)
                if not (sonraki_bas < len(metin) and sonraki_bas - (son + son_konum) <= 40):
                    tur, daire, sag_mahkeme_son = s_tur, s_daire, son + son_konum
        ara = metin[onceki_son:bas]
        if tur is None and daire is None and gi > 0 and "\n\n" not in ara and not _cumle_biter_mi(ara):
            tur, daire = onceki_mahkeme            # aynı cümlede ayrı düşen atıf öncekinin mahkemesini taşır
        onceki_mahkeme = (tur, daire)
        numaralar = {c[2]: c[3] for c in g}
        uyarilar: list[str] = []
        if "B" in numaralar:
            tur = "aym_bb"
        elif tur == "aym":
            tur = "aym_norm"
        if tur is None:
            uyarilar.append("mahkeme metinden anlaşılamadı")
        elif tur == "kaynak_yok":
            uyarilar.append(f"{daire}: bu merci için araçta resmî arama ucu yok")
        # "KARAR TARİHİ: …" alt satırda da olabilir: aynı paragrafta, komşu atfa taşmadan aranır ve önceliklidir
        sonraki_bas = gruplar[gi + 1][0][0] if gi + 1 < len(gruplar) else len(metin)
        etiketli = ""
        for parca in (metin[son:min(son + 120, sonraki_bas)].split("\n\n")[0],
                      metin[max(sol_sinir, bas - 120):bas].split("\n\n")[-1]):
            me = _R_KARAR_TARIHI.search(parca)
            if me:
                etiketli = parca[me.end():me.end() + 20]
                break
        for pencere in (etiketli, sag, onceki[-90:]):
            tarih, bozuk = _tarih_oku(pencere)
            if tarih or bozuk:
                break
        if bozuk:
            uyarilar.append(TARIH_COZULEMEDI)
        if "B" not in numaralar and not {"E", "K"} <= set(numaralar):
            # öbür numara metinde var ama okunamadıysa söylenir: kalan alanla EŞLEŞTİ denmesin
            sag_no = metin[son:min(son + 80, sonraki_bas)]
            kes = _R_CUMLE_SONU.search(sag_no)
            sol_no = onceki[-60:]
            if _R_CIPLAK_NO.search(sag_no[:kes.start()] if kes else sag_no) or (
                    _R_CIPLAK_NO.search(sol_no) and not _cumle_biter_mi(sol_no[_R_CIPLAK_NO.search(sol_no).end():])):
                uyarilar.append(NO_COZULEMEDI)
        # atıf metni: mahkeme adının başladığı yerden son çapaya (tarih sağdaysa onu da kapsar)
        atif_bas = bas
        for r in (_R_BAM, _R_YARGITAY, _R_DANISTAY, _R_AYM, _R_DAIRE_Y, _R_DAIRE_D, _R_YEREL, _R_KAYNAK_YOK,
                  *(k[0] for k in _KURULLAR)):
            for m in r.finditer(onceki):
                atif_bas = min(atif_bas, bas - len(onceki) + m.start())
        atif_son = son
        mt = _R_TARIH.search(sag) or _R_TARIH_YAZI.search(sag)
        if mt and tarih and mt.start() < 25:
            atif_son = son + mt.end()
        if sag_mahkeme_son is not None:
            atif_son = max(atif_son, sag_mahkeme_son)
        anahtar = (numaralar.get("E"), numaralar.get("K"), numaralar.get("B"))
        onceki_son = son
        ayirici = (tur, daire, "?" if bozuk else tarih)
        if any(all(y is None or y == e for y, e in zip(ayirici, eski)) for eski in gorulen.get(anahtar, ())):
            continue
        gorulen.setdefault(anahtar, []).append(ayirici)
        sonuc.append(KararAtfi(metin=_tek(metin[atif_bas:atif_son]), bas=atif_bas, son=atif_son, mahkeme_turu=tur,
                               daire=daire, esas=numaralar.get("E"), karar=numaralar.get("K"),
                               basvuru_no=numaralar.get("B"), tarih=tarih, uyarilar=tuple(uyarilar)))
    return sonuc


# ------------------------------------------------------------------ madde atıfları
def _kisaltma_mi(s: str) -> bool:
    return s in KISALTMALAR or s.replace("İ", "I") in KISALTMALAR


_R_MADDE_KISA = re.compile(
    r"(?<![" + _HARF + r"\d])([A-ZÇĞİÖŞÜ][A-Za-zÇĞİÖŞÜçğıöşü]{1,7})(?:['’][" + _HARF + r"]+)?\s*,?\s*"
    r"(?:" + _TUR + _MADDE_SOZ + r"\s*" + _TUR + "|" + _TUR + r"(?=\d))" + r"\s*" + _MNO + _FIKRA
    + r"(?:\s*\.\s*madde(?:si|sinin|sine|de)?)?")
_R_MADDE_SIRA = re.compile(   # "TBK'nın 49. maddesi", "TBK'nın geçici 3. maddesi", "HMK 119. madde"
    r"(?<![" + _HARF + r"\d])([A-ZÇĞİÖŞÜ][A-Za-zÇĞİÖŞÜçğıöşü]{1,7})(?:['’][" + _HARF + r"]+)?\s+" + _TUR
    + _MNO + _FIKRA + _MADDE_SONU +
    r"(?:nin\s+(\d{1,3})" + _SIRA_EK + r"\s*fıkrası(?:nın\s+\(?([a-zçğıöşü])\)?\s+bendi)?)?")
_R_MADDE_ADLI = re.compile(
    r"(?:" + _KANUN_AD + r"|(\d{1,5})\s+(?:sayılı(?:\s+" + _SAYILI_AD + r"Kanun(?:unun|un|u)?"
    r"(?![" + _HARF + r"]))?|[sS]\.\s*[Kk]\.))"
    r"(?:['’][" + _HARF + r"]+)?\s*,?\s*(?:" + _TUR + _MADDE_SOZ + r"\s*" + _TUR + r"\s*" + _MNO + _FIKRA
    + r"|" + _TUR + _MNO + _FIKRA + _MADDE_SONU + r")")
# Anayasa: "Anayasa m.36", "T.C. Anayasası m.10", "Türkiye Cumhuriyeti Anayasası'nın 10. maddesi", "Anayasa'nın 36 ncı maddesi".
# "Anayasa Mahkemesi" madde sözcüğü almadığı için eşleşmez.
_R_MADDE_ANAYASA = re.compile(
    r"(?<![" + _HARF + r"])(?:T\.\s*C\.\s*|Türkiye\s+Cumhuriyeti\s+)?Anayasa(?:sı(?:nın|na)?|nın)?(?![" + _HARF + r"])"
    r"(?:['’][" + _HARF + r"]+)?\s*,?\s*(?:" + _TUR + _MADDE_SOZ + r"\s*" + _TUR + r"\s*" + _MNO + _FIKRA
    + r"|" + _TUR + _MNO + _FIKRA + _MADDE_SONU + r")")
ANAYASA = "Anayasa"         # Anayasa atıflarında kanun alanı (mevzuat katmanında "ANAYASA" -> 2709)


EN_BUYUK_CIPLAK = 1200      # "TBK 49" gibi madde sözcüğü olmayan yazımda bundan büyük sayı madde sayılmaz
# Madde sözcüğü olmadan ("TBK 49") yalnız bu temel kanun kısaltmaları madde atfı sayılır ("KDV 18", "SGK 5" sayılmaz).
CIPLAK_IZINLI = frozenset({"HMK", "TBK", "TMK", "TTK", "TCK", "CMK", "İİK", "IIK", "İŞK", "IŞK", "İYUK", "IYUK", "KMK",
                           "TKHK", "FSEK", "SMK", "KVKK", "VUK", "GVK"})
# Çıplak sayıdan sonra bunlar gelirse sayı madde değildir: "TBK 1.000 TL", "HMK 2 hafta", "HMK 6 sayılı".
_R_CIPLAK_SONRASI = re.compile(r"\s*(?:[.,]\d|%|(?:gün|ay|yıl|hafta|saat|dakika|TL|lira|kuruş|adet|kez|defa|kat|sayılı|"
                               r"tarih|kişi)(?![" + _HARF + r"]))", re.IGNORECASE)
_R_MADDE_YALIN = re.compile(r"(?<![" + _HARF + r"\d])" + _TUR + r"(?:m\.|md\.|mad\.|madde(?:si|sinin)?)\s*" + _TUR
                            + r"\s*" + _MNO + _FIKRA)
YALIN_PENCERE = 150         # kanunsuz "m. 52" yalnız bu kadar önceki aynı paragraftaki kanuna bağlanır


def _kanun_adi(ad: str) -> str:
    """"Tebligat Kanununun" / "Kanunun" -> "Tebligat Kanunu" (ek atılır)."""
    ad = _tek(ad)
    if re.search(r"(?:Hakkında|Dair|İlişkin) Kanun(?:unun|un|u)?$", ad):       # "… Hakkında Kanunun" -> "… Hakkında Kanun"
        return re.sub(r"Kanun(?:unun|un|u)?$", "Kanun", ad)
    return re.sub(r"Kanun(?:unun|un)?$", "Kanunu", ad) if not ad.endswith("Kanunu") else ad


def _bagli_adlar(metin: str, bas: int, ad: str) -> tuple[int, tuple[str, ...]]:
    """"İcra ve İflas Kanunu"nda bağlacın solu da adın parçası olabilir: (en uzun adın başı, uzundan kısaya adlar).
    "Avukatlık Kanunu ve Tebligat Kanunu", "TBK ve Tebligat Kanunu" yazımında sol taraf ayrı kaynaktır, eklenmez."""
    adlar = [ad]
    for _ in range(3):
        m = _R_AD_SOLU.search(metin[max(0, bas - 200):bas])
        if not m or "\n\n" in m.group(0):
            break
        bas -= len(m.group(0))
        adlar.insert(0, _tek(m.group(0)) + " " + adlar[0])
    return bas, tuple(adlar)


def _madde_dize(tur1: str | None, tur2: str | None, no: str, harf: str | None) -> str:
    onek = " ".join(x for x in (tur1, tur2) if x)              # "ek" + "geçici" ayrı yakalanabilir
    return MADDE_ONEKLERI[madde_turu(onek)] + no + (f"/{harf}" if harf else "")


# Liste ve aralık sürdürmesi: "TBK m.49-50", "TBK m. 49, 50 ve 51", "HMK m.119/1 ile 120".
_R_DEVAM = re.compile(r"\s*(?:([-–])|,|;|(?<![" + _HARF + r"])(?:ve|ile|veya)(?![" + _HARF + r"]))\s*"
                      r"(?:(?:m\.|md\.|madde)\s*)?" + _SAYI + r"(?![.,]\d)" + _FIKRA)
# Liste öğesinden sonra bunlar gelirse sayı madde değildir: "TBK m.49, 50 TL", "m.1 ve 2 gün", "m.1, 2099/1 E.".
_R_DEVAM_SONRASI = re.compile(r"\s*(?:/|%|[.,]\d|(?:gün|yıl|hafta|saat|dakika|lira|kuruş|kişi|tarih|sayılı|esas|karar)"
                              r"|(?:ay|TL|adet|kez|defa|kat|E\.|K\.)(?![" + _HARF + r"]))", re.IGNORECASE)
ARALIK_UYARISI = "aralık: uçlar ayrı denetlendi (aradaki maddeler ayıklanmadı)"


def _devam_atiflari(metin: str, a: MaddeAtfi) -> list[MaddeAtfi]:
    """`a` ve hemen ardındaki liste/aralık öğeleri (aynı kanunla ayrı atıf). Aralıkta yalnız iki uç alınır, araya madde
    üretilmez; iki uca da `ARALIK_UYARISI` eklenir. Sıra ekli ("49. maddesi") yazımda sürdürme aranmaz."""
    if not (a.metin[-1:].isdigit() or a.metin.endswith(")") or (a.bent and a.metin.endswith(a.bent))):
        return [a]
    onek, bosluk, no = a.madde.rpartition(" ")
    onek += bosluk
    if not no.isdigit():
        return [a]
    zincir: list[MaddeAtfi] = [a]
    pos = a.son
    while True:
        m = _R_DEVAM.match(metin, pos)
        if not m or "\n\n" in m.group(0) or _R_DEVAM_SONRASI.match(metin, m.end()):
            break
        onceki = zincir[-1]
        yeni = int(m.group(2))
        aralik = bool(m.group(1))
        if aralik:
            if onceki.fikra or onceki.bent or m.group(3) or yeni <= int(onceki.madde.removeprefix(onek)):
                break                                  # "m.49/1-3" fıkra aralığı belirsiz; ters aralık madde değil
            zincir[-1] = dataclasses.replace(onceki, uyarilar=tuple(dict.fromkeys((*onceki.uyarilar, ARALIK_UYARISI))))
        bas = m.start(2)
        zincir.append(MaddeAtfi(_tek(metin[bas:m.end()]), bas, m.end(), a.kanun, f"{onek}{yeni}", m.group(3),
                                m.group(4), (ARALIK_UYARISI,) if aralik else (), a.kisa_adlar, a.yazili_ad))
        pos = m.end()
    return zincir


# Sıra ekli liste: "TMK'nın 166. ve 174. maddeleri", "HMK'nın 107., 109. ve 110. maddeleri", "117 ila 119 uncu maddeleri".
_LISTE_OGE = _SAYI + r"(?:\s*/\s*([A-ZÇĞİÖŞÜ])(?![" + _HARF + r"]))?" + _FIKRA + r"(?:" + _SIRA_EK + r")?"
_LISTE_AYRAC = r"\s*(?:,\s*(?:ve\s+)?|[-–]|(?<![" + _HARF + r"])(?:ve|ile|veya|ila)(?![" + _HARF + r"]))\s*"
_R_LISTE = re.compile(r"(?<![" + _HARF + r"\d./])" + _TUR + r"((?:" + re.sub(r"\((?!\?)", "(?:", _LISTE_OGE) + _LISTE_AYRAC + r"){1,15}"
                      + re.sub(r"\((?!\?)", "(?:", _LISTE_OGE) + r")\s*(?i:madde)[" + _HARF + r"]*")
_R_LISTE_OGE = re.compile(_LISTE_OGE)
# Sahibi yazılı atfın hemen ardından gelen "… ve 174. maddesi"
_R_BAGLI_MADDE = re.compile(r"(?:nin|n[ıi]n)?" + _LISTE_AYRAC + _TUR + _MNO + _FIKRA + _MADDE_SONU)


def _liste_atiflari(metin: str) -> list[MaddeAtfi]:
    """Sıra ekli listede her madde ayrı atıftır. Kanun, listenin hemen solunda yazılı olandır; yoksa liste alınmaz
    (`taninmayanlar` bildirir). Aralıkta yalnız iki uç alınır ve uyarı eklenir."""
    sonuc: list[MaddeAtfi] = []
    for m in _R_LISTE.finditer(metin):
        sol_bas = max(0, m.start() - 250)
        sol = metin[sol_bas:m.start()]
        paragraf = sol.rfind("\n\n")
        if paragraf >= 0:
            sol_bas, sol = sol_bas + paragraf + 2, sol[paragraf + 2:]
        deneme = sol + "1. maddesi"
        sahip = next((a for a in _tekil_maddeler(deneme) if a.son == len(deneme) and a.madde == "1"), None)
        if sahip is None:
            continue
        ogeler = list(_R_LISTE_OGE.finditer(metin, m.start(2), m.end(2)))
        for i, o in enumerate(ogeler):
            araliklar = [metin[x.end():y.start()].strip() in ("-", "–", "ila")
                         for x, y in ((ogeler[i - 1], o) if i else (o, o), (o, ogeler[i + 1]) if i + 1 < len(ogeler) else (o, o))]
            bas = sol_bas + sahip.bas if i == 0 else o.start()
            sonuc.append(MaddeAtfi(_tek(metin[bas:o.end()]), bas, o.end(), sahip.kanun,
                                   _madde_dize(m.group(1), None, o.group(1), o.group(2)), o.group(3), o.group(4),
                                   (ARALIK_UYARISI,) if any(araliklar) else (), sahip.kisa_adlar, sahip.yazili_ad))
    return sonuc


def _bagli_madde_atiflari(metin: str, a: MaddeAtfi) -> list[MaddeAtfi]:
    """"TMK'nın 166. maddesi ile 174. maddesi": ikinci madde de aynı kanunundur (araya başka söz girmemişse)."""
    sonuc, son = [], a.son
    if not re.search(r"(?i:madde)[" + _HARF + r"'’]*$", a.metin):      # "TBK'nın 117 ila 119. maddeleri": liste işidir
        return sonuc
    while (m := _R_BAGLI_MADDE.match(metin, son)) and "\n\n" not in m.group(0):
        bas = m.start(1) if m.group(1) else m.start(2)
        sonuc.append(MaddeAtfi(_tek(metin[bas:m.end()]), bas, m.end(), a.kanun,
                               _madde_dize(m.group(1), None, m.group(2), m.group(3)), m.group(4), m.group(5),
                               kisa_adlar=a.kisa_adlar, yazili_ad=a.yazili_ad))
        son = m.end()
    return sonuc


# Madde numarasından sonra yazılan fıkra/bent: "49. maddesinin 9. fıkrası", "m.49 f.9", "maddesinin birinci fıkrasının (a) bendi"
_SIRA_SAYILARI = ("birinci", "ikinci", "üçüncü", "dördüncü", "beşinci", "altıncı", "yedinci", "sekizinci", "dokuzuncu", "onuncu")
_R_FIKRA_SONRA = re.compile(
    r"(?:nin|n[ıi]n)?\s*,?\s*(?:(?:(\d{1,3})" + _SIRA_EK + r"|(" + "|".join(_SIRA_SAYILARI) + r"))\s*(?i:fıkra)(?:sı)?(?:nın|nda|na)?"
    r"|(?i:fıkra|fık\.|f\.)\s*(\d{1,3})(?!\d))(?:\s*,?\s*(?:\(?([a-zçğıöşü])\)?\s+bendi|(?:b\.|bent)\s*\(?([a-zçğıöşü])(?![" + _HARF + r"])\)?))?")
_R_FIKRA_ANILIYOR = re.compile(r"[^.;:\n]{0,25}?(?i:fıkra)")
FIKRA_COZULEMEDI = "atıftaki fıkra okunamadı; yalnız madde denetlendi"


def _fikra_oku(metin: str, a: MaddeAtfi) -> MaddeAtfi:
    """Atfın hemen ardında yazılı fıkra/bent alınır; fıkra anılıyor ama okunamıyorsa uyarı eklenir."""
    if a.fikra:
        return a
    m = _R_FIKRA_SONRA.match(metin, a.son)
    if m:
        no = m.group(1) or m.group(3) or str(_SIRA_SAYILARI.index(m.group(2)) + 1)
        return dataclasses.replace(a, metin=_tek(metin[a.bas:m.end()]), son=m.end(), fikra=no,
                                   bent=a.bent or m.group(4) or m.group(5))
    if _R_FIKRA_ANILIYOR.match(metin, a.son):
        return dataclasses.replace(a, uyarilar=(*a.uyarilar, FIKRA_COZULEMEDI))
    return a


_R_ONCEKI_AD = re.compile(r"([" + _HARF + r"]+)(?:['’][" + _HARF + r"]+)?[\s),]*$")
_R_KAYNAK_ADI = re.compile(r"(?i:yönetmeli|tebliğ|tüzü|sözleşme|kararname|genelge|protokol|yönerge|direktif|kanun|yasa)")


def _taninmayan_kaynak(metin: str, bas: int) -> str | None:
    """"m."den hemen önce, tanınmayan bir kaynağın adı ya da kısaltması varsa o sözcük ("Yönetmeliği", "AİHS")."""
    m = _R_ONCEKI_AD.search(metin[max(0, bas - 40):bas])
    if m and (_R_KAYNAK_ADI.match(m.group(1)) or sum(c.isupper() for c in m.group(1)) >= 2):
        return m.group(1)
    return None


_R_SAHIPSIZ_MADDE = re.compile(r"(?<![" + _HARF + r"\d./])(?:" + re.sub(r"\((?!\?)", "(?:", _LISTE_OGE) + _LISTE_AYRAC + r"){0,15}"
                               + re.sub(r"\((?!\?)", "(?:", _MNO + _FIKRA) + r"(?:" + _SIRA_EK + r"\s*(?i:madde)|\s+(?i:madde)(?=s|le))["
                               + _HARF + r"]*")
_R_OZEL_BELGE = re.compile(r"(?:sözleşme|protokol|şartname|dilekçe|rapor|tutanak|tutanağ|ihtarname|taahhütname|vekaletname|poliçe|"
                           r"ana\s?sözleşme|yönetim plan)[" + _HARF + r"'’]*\s+(?:\S+\s+)?$")
SAHIPSIZ_MADDE = "maddenin hangi kanuna ait olduğu anlaşılamadı; denetlenmedi. Kanunu yazıp yeniden denetleyin"


def taninmayanlar(metin: str, atiflar_: list) -> list[tuple[str, str, str]]:
    """Atıfa benzeyen ama ayıklanamayan yerler: (tür, metindeki yazım, neden). Sessizce atlanmasın diye raporlanır:
    kaynağı tanınmayan madde ("AİHS m.6") ve mahkeme adından sonra gelen, esas/karar olduğu yazılmamış numara."""
    metin = _duzle(metin)
    kapsanan = [(a.bas, a.son + (80 if a.tur == "karar" else 0)) for a in atiflar_]
    sonuc: dict[str, tuple[str, str, str]] = {}
    for m in _R_MADDE_YALIN.finditer(metin):
        ad = _taninmayan_kaynak(metin, m.start())
        if ad and not any(b <= m.start() < e for b, e in kapsanan):
            onek = re.search(r"(?:[A-ZÇĞİÖŞÜ][" + _HARF + r"'’]*\s+){0,5}[^\s]*$", metin[max(0, m.start() - 90):m.start()].rstrip())
            yazim = _tek((onek.group(0) if onek else ad) + " " + m.group(0))
            sonuc.setdefault(yazim, ("madde", yazim, f"kaynak tanınmadı ({ad}); araç yalnız kanun ve Anayasa maddelerini denetler"))
    for m in _R_SAHIPSIZ_MADDE.finditer(metin):         # "166. ve 174. maddeleri", "aynı Kanun'un 5. maddesi"
        if any(b < m.end() and m.start() < e for b, e in kapsanan):
            continue
        once = metin[max(0, m.start() - 60):m.start()]
        if _R_OZEL_BELGE.search(once[once.rfind("\n") + 1:]):
            continue                                   # "sözleşmenin 5. maddesi": mevzuat atfı değil
        yazim = _tek((re.search(r"(?:\S+\s+){0,3}$", once[once.rfind("\n") + 1:]) or [""])[0] + m.group(0))
        sonuc.setdefault(yazim, ("madde", yazim, SAHIPSIZ_MADDE))
    capa = [m.span() for r in (_R_ESAS_ON, _R_ESAS_SON, _R_KARAR_ON, _R_KARAR_SON, _R_BASVURU) for m in r.finditer(metin)]
    for m in _R_CIPLAK_NO.finditer(metin):
        if any(b <= m.start() < e for b, e in (*kapsanan, *capa)):
            continue
        once = metin[max(0, m.start() - 120):m.start()]
        once = once[max([0, once.rfind("\n") + 1, *(x.end() for x in _R_CUMLE_SONU.finditer(once))]):]
        if _mahkeme_bul(once) != (None, None):
            yazim = _tek(once[-80:] + m.group(0))
            sonuc.setdefault(yazim, ("karar", yazim, "numaranın esas mı karar mı olduğu yazılmamış; \"E. …, K. …\" biçiminde yazın"))
    return list(sonuc.values())


def madde_atiflari(metin: str) -> list[MaddeAtfi]:
    """Metindeki kanun maddesi atıflarını sırayla döndürür (aynı kanun+madde+fıkra+bent bir kez)."""
    if not isinstance(metin, str):
        raise TypeError("metin dize olmalı")
    metin = _duzle(metin)
    return _tekil_maddeler(metin, _liste_atiflari(metin))


def _tekil_maddeler(metin: str, liste: list[MaddeAtfi] = ()) -> list[MaddeAtfi]:
    bulunan: list[MaddeAtfi] = []
    for m in _R_MADDE_ADLI.finditer(metin):
        kanun = _kanun_adi(m.group(1)) if m.group(1) else m.group(2)
        if m.group(1) and kanun.split()[0] in ("Kanun", "Kanunu"):
            continue
        bas, adlar = _bagli_adlar(metin, m.start(), kanun) if m.group(1) else (m.start(), (kanun,))
        yazili = _tek(m.group(3)) if m.group(3) and re.search(r",|\s(?:ve|ile|veya)\s", m.group(3)) else None
        if m.group(6):
            madde = _madde_dize(m.group(4), m.group(5), m.group(6), m.group(7))
            fikra, bent = m.group(8), m.group(9)
        else:
            madde = _madde_dize(m.group(10), None, m.group(11), m.group(12))
            fikra, bent = m.group(13), m.group(14)
        bulunan.append(MaddeAtfi(_tek(metin[bas:m.end()]), bas, m.end(), adlar[0], madde, fikra, bent,
                                 kisa_adlar=adlar[1:], yazili_ad=yazili))
    for m in _R_MADDE_KISA.finditer(metin):
        if not _kisaltma_mi(m.group(1)):
            continue
        if not re.search(_MADDE_SOZ, m.group(0)):
            if int(m.group(5)) >= EN_BUYUK_CIPLAK:
                continue                               # "HMK 2011 yılında": yıl, madde değil
            if m.group(1) not in CIPLAK_IZINLI and m.group(1).replace("İ", "I") not in CIPLAK_IZINLI:
                continue                               # "KDV 18": oran, madde değil
            if _R_CIPLAK_SONRASI.match(metin, m.end()):
                continue                               # "TBK 1.000 TL", "HMK 2 hafta"
        tur1 = " ".join(x for x in m.group(2, 3, 4) if x)
        bulunan.append(MaddeAtfi(_tek(m.group(0)), m.start(), m.end(), m.group(1),
                                 _madde_dize(tur1, None, m.group(5), m.group(6)), m.group(7), m.group(8)))
    for m in _R_MADDE_ANAYASA.finditer(metin):
        if m.group(3):
            madde = _madde_dize(m.group(1), m.group(2), m.group(3), m.group(4))
            fikra, bent = m.group(5), m.group(6)
        else:
            madde = _madde_dize(m.group(7), None, m.group(8), m.group(9))
            fikra, bent = m.group(10), m.group(11)
        bulunan.append(MaddeAtfi(_tek(m.group(0)), m.start(), m.end(), ANAYASA, madde, fikra, bent))
    for m in _R_MADDE_SIRA.finditer(metin):
        if not _kisaltma_mi(m.group(1)):
            continue
        bulunan.append(MaddeAtfi(_tek(m.group(0)), m.start(), m.end(), m.group(1),
                                 _madde_dize(m.group(2), None, m.group(3), m.group(4)),
                                 m.group(5) or m.group(7), m.group(6) or m.group(8)))
    bulunan += [y for x in list(bulunan) for y in _bagli_madde_atiflari(metin, x)]
    # kanunsuz "m. 52": hemen önceki (aynı paragraf, YALIN_PENCERE içinde) kanun atfına bağlanır; yoksa alınmaz
    kapsanan = [(x.bas, x.son) for x in bulunan]
    for m in _R_MADDE_YALIN.finditer(metin):
        if any(b <= m.start() < e for b, e in kapsanan):
            continue
        onceki = [x for x in bulunan if x.son <= m.start() and m.start() - x.son <= YALIN_PENCERE
                  and "\n\n" not in metin[x.son:m.start()]]
        if not onceki or _taninmayan_kaynak(metin, m.start()):
            continue                                   # "TKHK m.73 ve … Yönetmeliği m.9": 9, TKHK'nin maddesi değil
        ana = max(onceki, key=lambda x: x.son)
        bulunan.append(MaddeAtfi(_tek(m.group(0)), m.start(), m.end(), ana.kanun,
                                 _madde_dize(m.group(1) or m.group(2), None, m.group(3), m.group(4)), m.group(5), m.group(6),
                                 kisa_adlar=ana.kisa_adlar, yazili_ad=ana.yazili_ad))
    # liste öğesi önde: aynı yerdeki yarım eşleşmenin ("HMK'nın 107") yerine geçer
    bulunan = [*liste, *(_fikra_oku(metin, x) for a in bulunan for x in _devam_atiflari(metin, a))]
    bulunan.sort(key=lambda a: (a.bas, -(a.son - a.bas)))
    sonuc: list[MaddeAtfi] = []
    gorulen: set[tuple] = set()
    son = -1
    for a in bulunan:
        if a.bas < son:
            continue                                   # çakışan daha kısa eşleşme
        son = a.son
        anahtar = (a.kanun.upper(), a.madde, a.fikra, a.bent)
        if anahtar in gorulen:
            continue
        gorulen.add(anahtar)
        sonuc.append(a)
    return sonuc


def atiflar(metin: str) -> list:
    """Karar ve madde atıfları, metindeki sırayla."""
    return sorted([*karar_atiflari(metin), *madde_atiflari(metin)], key=lambda a: a.bas)


def mahkeme_coz(metin: str) -> tuple[str | None, str | None]:
    """Serbest mahkeme adı -> (tür, daire). "Yargıtay 3. HD" -> ("yargitay", "3. Hukuk Dairesi"); "AYM" -> ("aym", None);
    "Sayıştay" -> ("kaynak_yok", "Sayıştay"); tanınmazsa (None, None)."""
    if not isinstance(metin, str) or not metin.strip():
        return None, None
    return _mahkeme_bul(unicodedata.normalize("NFC", metin))


def tarih_coz(metin: str) -> str | None:
    """"12.03.2025", "12/03/2025", "12 Mart 2025", "2025-03-12" -> "12.03.2025"; çözülemezse None."""
    if not isinstance(metin, str):
        return None
    iso = re.match(r"\s*(\d{4})-(\d{2})-(\d{2})(?!\d)", metin)
    if iso:
        metin = f"{iso.group(3)}.{iso.group(2)}.{iso.group(1)}"
    return _tarih_bul(metin)
