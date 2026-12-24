"""Karar istemcisinin ortak veri tipleri. Yalnız veri: ağ erişimi ve iş mantığı burada yoktur.

Kart, JSON'a çevrilebilir (`Kart.sozluk()` / `Kart.sozlukten()`).
"""
from __future__ import annotations

import base64
import re
import time
import urllib.parse
from dataclasses import dataclass
from enum import Enum

KAYNAK_ADI = "bedesten.adalet.gov.tr/emsal-karar"
KAYNAK_AYM = "kararlarbilgibankasi.anayasa.gov.tr"
# Site görünümleri: istekler yalnız bedesten.adalet.gov.tr/emsal-karar ucuna gider (sitelerin arka ucu); kaynak adı bunu yazar.
KAYNAK_EMSAL = "bedesten.adalet.gov.tr/emsal-karar (UYAP Emsal)"
KAYNAK_DANISTAY = "bedesten.adalet.gov.tr/emsal-karar (Danıştay Karar Arama)"
# Yargıtay Karar Arama: sitenin kendi arka ucu (karararama-services.yargitay.gov.tr; karar.yargitay_site).
KAYNAK_YARGITAY_SITE = "karararama.yargitay.gov.tr (Yargıtay Karar Arama)"
YARGITAY_SITE_SAYFASI = "https://karararama.yargitay.gov.tr/kararlar/{kimlik}"
# Karar sayfası (insan okuması için; sayfa bir tek sayfa uygulamasıdır, metin oradan otomatik okunmaz).
KARAR_SAYFASI = "https://mevzuat.adalet.gov.tr/ictihat/{kimlik}"
# AYM Kararlar Bilgi Bankası karar sayfası: id = base64url("kbb:" + uuid), dolgusuz (sitenin kendi bağlantı biçimi).
AYM_SAYFASI = "https://kararlarbilgibankasi.anayasa.gov.tr/kbb/pages/search/{tip}?id={kod}&type={tip}"
AYM_BB_KISA = "https://kararlarbilgibankasi.anayasa.gov.tr/kbb/BB/{yil}/{sira}"

_BEDESTEN_KIMLIK = r"[0-9A-Za-z_-]{1,64}"
_UUID = r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}"
_SITE_KIMLIK = _BEDESTEN_KIMLIK
# Bedesten documentId, önekli AYM kimliği ("aym-bb:<uuid>", "aym-nd:<uuid>") ya da önekli site kimliği
# ("emsal:<id>": UYAP Emsal, "danistay-ka:<id>": Danıştay Karar Arama).
KIMLIK_DESENI = re.compile(rf"aym-(?:bb|nd):{_UUID}|(?:emsal|danistay-ka|yargitay-site):{_SITE_KIMLIK}|{_BEDESTEN_KIMLIK}")
AYM_KIMLIK_DESENI = re.compile(rf"(aym-(?:bb|nd)):({_UUID})")
AYM_ONEKLERI = {"aym-bb": "BireyselBasvuru", "aym-nd": "NormDenetimi"}
SITE_KIMLIK_DESENI = re.compile(rf"(emsal|danistay-ka|yargitay-site):({_SITE_KIMLIK})")

# kısa ad -> Bedesten'deki tür adı (itemType.name).
MAHKEME_TURLERI = {
    "yargitay": "YARGITAYKARARI",
    "danistay": "DANISTAYKARAR",
    "istinaf": "ISTINAFHUKUK",
    "yerel": "YERELHUKUK",
    "kyb": "KYB",
}
TUR_KISA = {v: k for k, v in MAHKEME_TURLERI.items()}
# Anayasa Mahkemesi Kararlar Bilgi Bankası: kısa ad -> kararTipi.
AYM_TURLERI = {"aym_bb": "BireyselBasvuru", "aym_norm": "NormDenetimi"}
AYM_TUR_ONEK = {"aym_bb": "aym-bb", "aym_norm": "aym-nd"}
# Resmî karar arama sitelerinin görünümleri: kısa ad -> (kimlik öneki, kaynak adı). İkisinin de istekleri yalnız
# bedesten.adalet.gov.tr/emsal-karar ucuna gider (sitelerin kendi arka ucu; karar.emsal). Sitelerin kendisine istek atılmaz.
#   uyap_emsal : UYAP Emsal görünümü (ilk derece, istinaf, KYB, Uyuşmazlık Mahkemesi)
#   danistay_ka: Danıştay Karar Arama görünümü (Danıştay kararları)
#   yargitay_site: Yargıtay Karar Arama (kendi arka ucu; Bedesten'den ayrı seçilir)
SITE_TURLERI = {"uyap_emsal": ("emsal", KAYNAK_EMSAL), "danistay_ka": ("danistay-ka", KAYNAK_DANISTAY),
                "yargitay_site": ("yargitay-site", KAYNAK_YARGITAY_SITE)}
SITE_ONEK_TUR = {onek: tur for tur, (onek, _) in SITE_TURLERI.items()}
# Takma adlar. "emsal": Bedesten'deki istinaf + yerel türleri (UYAP Emsal sitesinin kendisi: uyap_emsal).
# "hepsi": bütün türler ve siteler.
TAKMA_ADLAR = {
    "emsal": ("istinaf", "yerel"),
    "uyap": ("uyap_emsal",),
    "karararama": ("danistay_ka",),
    "yargitaysite": ("yargitay_site",),
    "aym": ("aym_bb",),
    "bireysel": ("aym_bb",),
    "norm": ("aym_norm",),
    "hepsi": (*MAHKEME_TURLERI, *SITE_TURLERI, *AYM_TURLERI),
}
# Araç şemalarında ve yardım metninde gösterilen bütün kodlar.
MAHKEME_KODLARI = (*MAHKEME_TURLERI, *SITE_TURLERI, *AYM_TURLERI, *TAKMA_ADLAR)


class Durum(str, Enum):
    """OKUNDU: tam metin alındı ve künye metinle uyuşuyor. YALNIZ_KÜNYE: metin okunmadı ya da künye metinde
    doğrulanamadı. ERİŞİLEMEDİ: kaynağa erişilemedi (erişim sınırı, ağ, bozuk yanıt)."""
    OKUNDU = "OKUNDU"
    YALNIZ_KUNYE = "YALNIZ_KÜNYE"
    ERISILEMEDI = "ERİŞİLEMEDİ"


def zaman_iso(epoch: float | None = None) -> str:
    """UTC ISO 8601 (saniye duyarlıklı, 'Z' sonekli)."""
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() if epoch is None else epoch))


def aym_kimlik_coz(kimlik) -> tuple[str, str] | None:
    """"aym-bb:<uuid>" -> ("BireyselBasvuru", uuid); AYM kimliği değilse None."""
    m = AYM_KIMLIK_DESENI.fullmatch(kimlik) if isinstance(kimlik, str) else None
    return (AYM_ONEKLERI[m.group(1)], m.group(2).lower()) if m else None


def aym_linki(tip: str, uuid: str) -> str:
    """AYM karar sayfası: id = base64url("kbb:" + uuid), dolgusuz, + yerine -, / yerine _."""
    kod = base64.urlsafe_b64encode(f"kbb:{uuid}".encode("ascii")).decode("ascii").rstrip("=")
    return AYM_SAYFASI.format(tip=tip, kod=kod)


def site_kimlik_coz(kimlik) -> tuple[str, str] | None:
    """"emsal:<id>" -> ("uyap_emsal", id); "danistay-ka:<id>" -> ("danistay_ka", id); site kimliği değilse None."""
    m = SITE_KIMLIK_DESENI.fullmatch(kimlik) if isinstance(kimlik, str) else None
    return (SITE_ONEK_TUR[m.group(1)], m.group(2)) if m else None


def kaynak_adi(kimlik) -> str:
    """Kimliğin geldiği kaynağın adı (önekten)."""
    if aym_kimlik_coz(kimlik):
        return KAYNAK_AYM
    site = site_kimlik_coz(kimlik)
    if site:
        return SITE_TURLERI[site[0]][1]
    return KAYNAK_ADI


def resmi_link(kimlik: str | None) -> str | None:
    """Karar sayfası adresi (yalnız bağlantı; bu işlev ağa istek atmaz); kimlik yoksa ya da biçimi beklenen gibi değilse
    None. Bedesten, UYAP Emsal ve Danıştay Karar Arama: mevzuat.adalet.gov.tr/ictihat/<id> (iki site de Bedesten
    emsal-karar hizmetini kullanır; kimlikler Bedesten belge kimliği uzayındadır); AYM: Kararlar Bilgi Bankası karar
    sayfası."""
    if not kimlik or not KIMLIK_DESENI.fullmatch(str(kimlik)):
        return None
    aym = aym_kimlik_coz(kimlik)
    if aym:
        return aym_linki(*aym)
    site = site_kimlik_coz(kimlik)
    if site and site[0] == "yargitay_site":
        return YARGITAY_SITE_SAYFASI.format(kimlik=urllib.parse.quote(site[1].lower(), safe="-"))
    if site:
        return KARAR_SAYFASI.format(kimlik=urllib.parse.quote(site[1], safe=""))
    return KARAR_SAYFASI.format(kimlik=kimlik)


@dataclass(frozen=True)
class AramaOgesi:
    """Arama sonucundaki bir karar (yalnız künye; kaynak arama yanıtında metin/özet vermez)."""
    kimlik: str
    mahkeme_turu: str | None        # kısa ad: yargitay|danistay|istinaf|yerel|kyb|uyap_emsal|danistay_ka|aym_bb|aym_norm
    mahkeme: str | None             # daire/mahkeme adı, kaynaktan aynen (birimAdi)
    esas_no: str | None             # "YYYY/N"
    karar_no: str | None            # "YYYY/N"
    karar_tarihi: str | None        # "GG.AA.YYYY"
    sunucu_sirasi: int              # 1 tabanlı; sunucunun döndürdüğü sıra (sayfa ofseti dahil)
    karar_turu: str | None = None
    kesinlesme: str | None = None
    neden: str = ""                 # "neden bu sonuç" (sıralama doldurur)
    kaynak: str = KAYNAK_ADI
    basvuru_no: str | None = None   # AYM bireysel başvuru numarası ("YYYY/N")
    kunye_uyarisi: str | None = None  # künye makullük denetiminin bulgusu; varsa kart OKUNDU olamaz
    kademe: str | None = None       # bulma kademesi: ifade | VE | VEYA | işleç | süzgeç
    gonderilen_sorgu: str | None = None
    alaka_sirasi: int | None = None  # birleştirilmiş alaka sırası (1 tabanlı; tek liste ise sunucu sırası)
    pencere: str | None = None      # dönem penceresi (pencereli aramada); sunucu_sirasi pencere içi alaka sırasıdır
    kaynak_sayfa: int | None = None  # sayfalı kaynakta (UYAP Emsal, Danıştay KA, AYM) öğenin geldiği sonuç sayfası
    yenilik: bool = False           # aday "yenilik geçişi"nden (tarih sıralı ilk adaylar) de geldi
    alaka_sinifi: str | None = None  # ALAKALI | KISMEN | ALAKA DOĞRULANMADI (karar.siralama.alaka_olc / kademe_sinifi)
    alaka_gecis: int | None = None  # metinde terim geçiş sayısı (metin denetlendiyse)
    alaka_notu: str | None = None   # sınıfın gerekçesi (ör. "ifade doğrulandı"; "metin çekilmedi")
    kademe_no: int | None = None    # karar.kademe: 1 genel kurul, 2 daire, 3 BAM/BİM, 4 belirsiz, 5 AYM, 0 yerel
    daire_turu: str | None = None   # künyeden okunan daire türü adı (hukukkit.daire.daire_turu)
    karsi_gorus: bool = False       # karşı görüş sorgusundan geldi
    eslesme_turu: str | None = None  # Yargıtay KA matchType (PHRASE | EXACT | FUZZY_ONLY); başka kaynakta None
    ozet_parca: str | None = None   # Yargıtay KA snippet: <em> etiketleri atılmış, HTML çözülmüş düz metin


@dataclass(frozen=True)
class AramaSonucu:
    ogeler: tuple[AramaOgesi, ...]
    toplam_bildirilen: int | None   # sunucunun bildirdiği sayı; DOĞRULANMAMIŞTIR (üst sınır olabilir)
    sayfa: int
    sayfa_boyu: int
    siralama: str                   # "alaka_tarih" | "alaka" | "tarih"
    alinma_zamani: str              # zaman_iso()
    onbellekten: bool
    kaynak: str = KAYNAK_ADI
    uyarilar: tuple[str, ...] = ()  # erişilemeyen kaynak ya da uygulanamayan süzgeç (EK'e yazılır)
    listeler: tuple[dict, ...] = ()  # her (sorgu, kaynak) listesi: kaynak, sorgu, kademe, gonderilen_sorgu, toplam, durum
    istek_sayisi: int = 0           # bu aramada ağa giden istek (önbellekten dönen istek sayılmaz)
    alaka: dict | None = None       # alaka denetimi özeti: en_yeni_alakali_tarih, sınıf sayıları, metin denetimi dökümü
    kol: dict | None = None         # kol kararı ve eleme sayıları (karar.kol); kol verilmediyse None
    haric_yerel: tuple[str, ...] = ()  # sunucuya gönderilmeyen hariç terimler (AYM; tırnaksız Yargıtay KA): yerelde uygulanır
    elenen: int = 0                 # metin okunmadan listeden elenen öğe sayısı (Yargıtay KA matchType FUZZY_ONLY)


@dataclass(frozen=True)
class KararMetni:
    kimlik: str
    metin: str | None               # temiz düz metin; okunamadıysa None
    mime: str | None
    alinma_zamani: str
    onbellekten: bool
    neden: str = ""                 # metin None ise nedeni
    kaynak: str = KAYNAK_ADI


@dataclass(frozen=True)
class Kunye:
    mahkeme: str | None
    esas_no: str | None
    karar_no: str | None
    karar_tarihi: str | None
    mahkeme_turu: str | None = None
    kesinlesme: str | None = None   # kaynağın bildirdiği kesinleşme durumu (ör. istinaf/yerel kararlarda); yoksa None
    basvuru_no: str | None = None   # AYM bireysel başvuru numarası


@dataclass(frozen=True)
class Kart:
    kunye: Kunye
    durum: Durum
    durum_nedeni: str
    alinma_zamani: str
    kaynak: str = KAYNAK_ADI
    kimlik: str | None = None
    resmi_link: str | None = None
    neden_bu_sonuc: str = ""
    alaka_sirasi: int | None = None
    bulma_kademesi: str | None = None
    gonderilen_sorgu: str | None = None
    kunye_uyarisi: str | None = None
    pencere: str | None = None                  # dönem penceresi (pencereli aramada)
    pencere_alaka_sirasi: int | None = None     # o penceredeki sunucu alaka sırası
    kaynak_sayfa: int | None = None             # sayfalı kaynakta öğenin geldiği sonuç sayfası
    alaka_sinifi: str | None = None             # ALAKALI | KISMEN | ALAKA DOĞRULANMADI
    alaka_gecis: int | None = None              # metinde terim geçiş sayısı (metin denetlendiyse)
    alaka_notu: str | None = None               # alaka sınıfının gerekçesi
    yenilik_gecisi: bool = False                # aday tarih sıralı yenilik geçişinden de geldi
    kademe_no: int | None = None                # karar.kademe sırası (kol verilen aramada)
    kademe: str | None = None                   # kademe başlığı
    daire_turu: str | None = None               # künyeden okunan daire türü
    karar_sonucu: str | None = None             # ana sonuç (hüküm bölümünde ilk görülen) ya da "ana sonuç ayıklanamadı"
    karar_sonucu_ayrinti: str | None = None     # öteki sonuç sözcükleri, görülme sırasıyla (" + " ile)
    karsi_gorus: bool = False                   # karşı görüş sorgusundan geldi
    ib_atif: str | None = None                  # okunmuş metinde içtihadı birleştirme kararına atıf notu (kademe.IB_ATIF_NOTU)

    def sozluk(self) -> dict:
        return {
            "tur": "karar",
            "kimlik": self.kimlik,
            "kunye": {"mahkeme": self.kunye.mahkeme, "esas_no": self.kunye.esas_no, "karar_no": self.kunye.karar_no,
                      "karar_tarihi": self.kunye.karar_tarihi, "mahkeme_turu": self.kunye.mahkeme_turu,
                      "kesinlesme": self.kunye.kesinlesme, "basvuru_no": self.kunye.basvuru_no},
            "karar_tarihi": self.kunye.karar_tarihi,
            "resmi_link": self.resmi_link,
            "durum": self.durum.value,
            "durum_nedeni": self.durum_nedeni,
            "kunye_uyarisi": self.kunye_uyarisi,
            "alinma_zamani": self.alinma_zamani,
            "kaynak": self.kaynak,
            "alaka_sirasi": self.alaka_sirasi,
            "bulma_kademesi": self.bulma_kademesi,
            "gonderilen_sorgu": self.gonderilen_sorgu,
            "neden_bu_sonuc": self.neden_bu_sonuc,
            "pencere": self.pencere,
            "pencere_alaka_sirasi": self.pencere_alaka_sirasi,
            "kaynak_sayfa": self.kaynak_sayfa,
            "alaka_sinifi": self.alaka_sinifi,
            "alaka_gecis": self.alaka_gecis,
            "alaka_notu": self.alaka_notu,
            "yenilik_gecisi": self.yenilik_gecisi,
            "kademe_no": self.kademe_no,
            "kademe": self.kademe,
            "daire_turu": self.daire_turu,
            "karar_sonucu": self.karar_sonucu,
            "karar_sonucu_ayrinti": self.karar_sonucu_ayrinti,
            "karsi_gorus": self.karsi_gorus,
        } | ({"ib_atif": self.ib_atif} if self.ib_atif else {})

    @classmethod
    def sozlukten(cls, d: dict) -> "Kart":
        if not isinstance(d, dict) or not isinstance(d.get("kunye"), dict):
            raise ValueError("kart sözlüğü beklenen biçimde değil ('kunye' nesnesi yok)")
        try:
            durum = Durum(d.get("durum"))
        except ValueError:
            raise ValueError(f"bilinmeyen durum: {d.get('durum')!r}") from None
        k = d["kunye"]
        return cls(
            kunye=Kunye(k.get("mahkeme"), k.get("esas_no"), k.get("karar_no"), k.get("karar_tarihi"), k.get("mahkeme_turu"),
                        k.get("kesinlesme"), k.get("basvuru_no")),
            durum=durum,
            durum_nedeni=str(d.get("durum_nedeni") or ""),
            alinma_zamani=str(d.get("alinma_zamani") or ""),
            kaynak=str(d.get("kaynak") or KAYNAK_ADI),
            kimlik=d.get("kimlik"),
            resmi_link=d.get("resmi_link"),
            neden_bu_sonuc=str(d.get("neden_bu_sonuc") or ""),
            alaka_sirasi=d.get("alaka_sirasi") if isinstance(d.get("alaka_sirasi"), int) else None,
            bulma_kademesi=d.get("bulma_kademesi"),
            gonderilen_sorgu=d.get("gonderilen_sorgu"),
            kunye_uyarisi=d.get("kunye_uyarisi"),
            pencere=d.get("pencere"),
            pencere_alaka_sirasi=(d.get("pencere_alaka_sirasi")
                                  if isinstance(d.get("pencere_alaka_sirasi"), int) else None),
            kaynak_sayfa=d.get("kaynak_sayfa") if isinstance(d.get("kaynak_sayfa"), int) else None,
            alaka_sinifi=d.get("alaka_sinifi") if isinstance(d.get("alaka_sinifi"), str) else None,
            alaka_gecis=(d.get("alaka_gecis") if isinstance(d.get("alaka_gecis"), int)
                         and not isinstance(d.get("alaka_gecis"), bool) else None),
            alaka_notu=d.get("alaka_notu") if isinstance(d.get("alaka_notu"), str) else None,
            yenilik_gecisi=d.get("yenilik_gecisi") is True,
            kademe_no=(d.get("kademe_no") if isinstance(d.get("kademe_no"), int)
                       and not isinstance(d.get("kademe_no"), bool) else None),
            kademe=d.get("kademe") if isinstance(d.get("kademe"), str) else None,
            daire_turu=d.get("daire_turu") if isinstance(d.get("daire_turu"), str) else None,
            karar_sonucu=d.get("karar_sonucu") if isinstance(d.get("karar_sonucu"), str) else None,
            karar_sonucu_ayrinti=(d.get("karar_sonucu_ayrinti")
                                  if isinstance(d.get("karar_sonucu_ayrinti"), str) else None),
            karsi_gorus=d.get("karsi_gorus") is True,
            ib_atif=d.get("ib_atif") if isinstance(d.get("ib_atif"), str) else None,
        )
