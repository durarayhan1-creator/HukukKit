"""mevzuat.gov.tr istemcisi: arama, ad/numara çözümü, tam metin (HTML, olmazsa PDF) ve Resmî Gazete bağlantısı.

- Ağa tek yol `hukukkit.ag.Erisim`'dir. Hız sınırı, zaman aşımında yeniden deneme, 429 beklemesi ve engel kaydı oradadır;
  bu modül yineleme yapmaz. mevzuat.gov.tr ile resmigazete.gov.tr ayrı erişimlerdir: birinin engeli öbürünü kapatmaz.
- CAPTCHA, doğrulama sayfası ve beklenmeyen yönlendirme aşılmaz; engel olarak bildirilir.
- Ad tek kayda çözülmezse seçim yapılmaz; numara, sayfadaki "Kanun Numarası" ile doğrulanır.
- Önbellek en çok `ONBELLEK_UST_SINIR` eski kayıt verir.
"""
from __future__ import annotations

import dataclasses
import html as _html
import json
import re
import time
import unicodedata
from urllib.parse import urljoin, urlsplit

from .. import ag
from ..hatalar import AgHatasi, CozumHatasi, ErisimSiniriHatasi, KararHatasi, KaynakHatasi, SorguReddedildi
from ..karar.onbellek import (OMUR_MEVZUAT_AD, OMUR_MEVZUAT_ARAMA, OMUR_MEVZUAT_METIN, OMUR_MEVZUAT_PDF, Onbellek,
                              ozet)
from ..karar.tipler import zaman_iso
from ..harf import tr_kucuk
from . import pdf
from .ayristir import ayristir, bolum_raporu, html_coz, madde_notlari
from .kayit import EN_COK_TERTIP_ISTEGI, KANUN_TURU, kisaltma_coz, tertip_adaylari
from .tipler import (RG_ANA_SAYFA, TABAN, TUR_KODLARI, YOL_PDF, AramaKaydi, AramaSonucu, Belge, Kimlik, MaddeAnahtari,
                     MaddeSonucu, rg_linki_kur)

__all__ = ["MevzuatIstemcisi", "RgYok", "TertipteYok", "sade", "tur_kodu", "ErisimSiniriHatasi"]

ARAMA_UCU = TABAN + "/anasayfa/MevzuatDatatable"
USER_AGENT = ag.kullanici_araci("mevzuat istemcisi")
VARSAYILAN_ADET = 10
EN_COK_ADET = 50
EN_COK_SORGU = 300
ONBELLEK_UST_SINIR = 6 * 3600       # hiçbir mevzuat kaydı önbellekten bundan eski verilmez

_EN_COK_ADAY = 10
_EN_COK_NUMARA_HANESI = 6
_KISA_SAYFA = 20_000                # doğrulama (CAPTCHA) sayfası yalnız bundan kısa gövdede aranır
_ISTEK_PAYI = 2                     # bir istek, yeniden denemesiyle en çok 2 istek harcar
_HATA_SAYFASI = "/anasayfa/error"

_R_SATIR_SONU_ETIKETI = re.compile(r"<\s*br\b[^<>]*>", re.I)
_R_ETIKET = re.compile(r"</?[A-Za-z!][^<>]*>")
_R_DIPNOT_IMI = re.compile(r"\[\s*\d{1,4}\s*\]")
_R_SESSIZ_NOKTALAMA = re.compile(r"[.'’‘`]")
_R_NOKTALAMA = re.compile(r"[^\w\s]|_")


class TertipteYok(CozumHatasi):
    """Kimlik sitede yok (hata sayfası ya da 404). Erişim engeli değildir. `html_yanitsiz`: yokluk yalnız PDF adresinden
    anlaşıldı, HTML adresi yanıt vermedi (kesin değildir)."""

    def __init__(self, kimlik: Kimlik, neden: str, *, html_yanitsiz: bool = False):
        self.kimlik, self.neden, self.html_yanitsiz = kimlik, neden, html_yanitsiz
        super().__init__(f"Bilinmeyen kimlik {kimlik.dize}: sitede yok ({neden}); kimliği ya da tam adı denetleyin")


class RgYok(KaynakHatasi):
    """Resmî Gazete adresi 404 döndü. Erişim engeli değildir."""


# ------------------------------------------------------------------ yardımcılar
def _ad_temizle(ad: str) -> str:
    """Vurgu etiketleri atılmış, HTML varlıkları çözülmüş, boşlukları sade ad."""
    return " ".join(_html.unescape(_R_ETIKET.sub("", _R_SATIR_SONU_ETIKETI.sub(" ", ad))).split())


def sade(ad: str | None) -> str:
    """Ad karşılaştırma biçimi: etiketsiz, dipnot imsiz, noktalamasız, Türkçe küçük harf, tek boşluklu."""
    if not ad:
        return ""
    s = _R_DIPNOT_IMI.sub(" ", unicodedata.normalize("NFC", _ad_temizle(ad)))
    return " ".join(tr_kucuk(_R_NOKTALAMA.sub(" ", _R_SESSIZ_NOKTALAMA.sub("", s))).split())


def tur_kodu(tur) -> int:
    """Mevzuat türü -> site kodu. None: 0 (tümü). Kısa ad (`TUR_KODLARI`) ya da 0-999 arası sayı kabul edilir."""
    if tur is None:
        return 0
    if isinstance(tur, int) and not isinstance(tur, bool) and 0 <= tur <= 999:
        return tur
    if isinstance(tur, str):
        ad = tur.strip()
        if re.fullmatch(r"[0-9]{1,3}", ad):
            return int(ad)
        kod = TUR_KODLARI.get(tr_kucuk(ad), TUR_KODLARI.get(ad.lower()))
        if kod is not None:
            return kod
    raise SorguReddedildi(f"mevzuat türü tanınmadı: {str(tur)[:40]!r} (kısa adlar: {', '.join(TUR_KODLARI)}; ya da 0-999 "
                          "arası tür kodu); istek atılmadı")


def _sayi(deger) -> int | None:
    """Tamsayı ya da rakam dizesi -> sayı; başka her şey None."""
    if isinstance(deger, int) and not isinstance(deger, bool):
        return deger if deger >= 0 else None
    if isinstance(deger, str) and re.fullmatch(r"[0-9]{1,9}", deger.strip()):
        return int(deger)
    return None


def _alan(deger) -> str | None:
    if isinstance(deger, bool) or not isinstance(deger, (str, int, float)):
        return None
    return " ".join(str(deger).split()) or None


def _kayit_coz(oge) -> AramaKaydi | None:
    """Arama yanıtındaki satır -> kayıt; kimliği eksik satır None."""
    if not isinstance(oge, dict):
        return None
    uclu = [_sayi(oge.get(a)) for a in ("mevzuatTur", "mevzuatTertip", "mevzuatNo")]
    if None in uclu:
        return None
    return AramaKaydi(kimlik=Kimlik(*uclu).dize, ad=_ad_temizle(str(oge.get("mevAdi") or "")), no=str(uclu[2]),
                      tur_adi=_alan(oge.get("mevzuatTurEnumString")), kabul_tarihi=_alan(oge.get("kabulTarih")),
                      rg_tarihi=_alan(oge.get("resmiGazeteTarihi")), rg_sayisi=_alan(oge.get("resmiGazeteSayisi")),
                      url=_alan(oge.get("url")))


def _kayit_ac(d) -> AramaKaydi:
    """Önbellekteki sözlük -> kayıt; biçimi bozuksa ValueError ya da TypeError."""
    k = AramaKaydi(**d)
    if not isinstance(k.kimlik, str) or Kimlik.coz(k.kimlik) is None or not isinstance(k.ad, str):
        raise ValueError("bozuk arama kaydı")
    return k


def _html_mi(basliklar: dict, govde: bytes) -> bool:
    return ("html" in basliklar.get("content-type", "").lower()
            or govde.removeprefix(b"\xef\xbb\xbf").lstrip().startswith(b"<"))


def _kesik_mi(basliklar: dict, govde: bytes) -> bool:
    """Gövde boyut sınırına dayandı mı ya da bildirilen uzunluktan kısa mı?"""
    bildirilen = basliklar.get("content-length", "").strip()
    return (len(govde) >= ag.EN_COK_YANIT
            or (bildirilen.isascii() and bildirilen.isdigit()
                and (len(bildirilen) > 15 or int(bildirilen) > len(govde))))


def _captcha_mi(govde: bytes, metin: str) -> bool:
    return len(govde) < _KISA_SAYFA and "captcha" in metin.lower()


def _hata_sayfasi_mi(konum: str) -> bool:
    try:
        adres = urlsplit(urljoin(TABAN + "/", konum.strip()))
    except ValueError:
        return False
    return (adres.scheme in ("http", "https") and adres.netloc.lower() == urlsplit(TABAN).netloc
            and adres.path.lower().startswith(_HATA_SAYFASI))


_CAPTCHA_NEDENI = "doğrulama gerekiyor (CAPTCHA; çözülmez, aşılmaz)"
_HTML_NEDENI = "HTML yanıt (CAPTCHA ya da engel sayfası olabilir)"


# ------------------------------------------------------------------ istemci
class MevzuatIstemcisi:
    """`arama`, `coz`, `belge`, `madde_getir`, `kimlik_dogrula`, `rg_linki`, `rg_belgesi`. `tasiyici`, `saat`, `uyu` ve
    `pdf_cikarici` (bayt -> metin) test içindir."""

    def __init__(self, onbellek: Onbellek | None = None, *, bekleme: float = ag.VARSAYILAN_BEKLEME, tasiyici=None,
                 saat=time.time, uyu=time.sleep, zaman_asimi: float = ag.ZAMAN_ASIMI, onbellek_kullan: bool = True,
                 pdf_cikarici=None):
        ortak = {"bekleme": bekleme, "tasiyici": tasiyici, "saat": saat, "uyu": uyu, "zaman_asimi": zaman_asimi}
        self._mevzuat = ag.Erisim("mevzuat", onbellek, **ortak)
        self._gazete = ag.Erisim("resmigazete", onbellek, **ortak)
        self.onbellek, self.onbellek_kullan, self.saat = onbellek, onbellek_kullan, saat
        self._pdf_cikarici = pdf_cikarici or pdf.pdf_metni
        self._belgeler: dict[Kimlik, tuple[Belge, str, bool]] = {}
        self._yok: dict[Kimlik, str] = {}           # HTML adresi "yok" diyen kimlikler -> neden
        self._pdf_yok: dict[Kimlik, str] = {}       # PDF adresi "yok" diyen kimlikler -> neden
        self._rg_denetimi: dict[str, tuple[int, bool]] = {}     # adres -> (HTTP kodu, belge mi)

    @property
    def istek_sayisi(self) -> int:
        return self._mevzuat.istek_sayisi + self._gazete.istek_sayisi

    @property
    def bekleme(self) -> float:
        return self._mevzuat.bekleme

    def _simdi(self) -> str:
        return zaman_iso(self.saat())

    # --- önbellek ---
    def _oku(self, tur: str, anahtar: str, omur: float) -> dict | None:
        if self.onbellek is None or not self.onbellek_kullan:
            return None
        try:
            return self.onbellek.oku(tur, anahtar, min(omur, ONBELLEK_UST_SINIR))
        except OSError:
            return None

    def _yaz(self, tur: str, anahtar: str, veri: dict) -> None:
        if self.onbellek is None or not self.onbellek_kullan:
            return
        try:
            self.onbellek.yaz(tur, anahtar, veri)
        except OSError:
            pass

    def _metin_oku(self, anahtar: str) -> tuple[str, str] | None:
        """(metin, alınma zamanı) kaydı; alanları eksikse None."""
        d = self._oku("mevzuatmetin", anahtar, OMUR_MEVZUAT_METIN)
        if d and isinstance(d.get("metin"), str) and isinstance(d.get("zaman"), str):
            return d["metin"], d["zaman"]
        return None

    # --- HTTP ---
    @staticmethod
    def _basliklar(**ek: str) -> dict:
        b = {"User-Agent": USER_AGENT, "Accept-Encoding": "identity", "Accept-Language": "tr"}
        b.update({ad.replace("_", "-"): deger for ad, deger in ek.items()})
        return b

    def _belge_istegi(self, kimlik: Kimlik, url: str, kabul: str, izinli: tuple[int, ...]) -> tuple[int, dict, bytes]:
        """Metin/PDF isteği. Hata sayfasına yönlendirme `TertipteYok`, başka yönlendirme engeldir."""
        durum, b, govde = self._mevzuat.istek("GET", url, None, self._basliklar(Accept=kabul))
        self._mevzuat.durum_denetle(durum, b, izinli)
        if durum == 302:
            if _hata_sayfasi_mi(b.get("location", "")):
                raise TertipteYok(kimlik, "site hata sayfasına yönlendirdi")
            raise self._mevzuat.engelle("beklenmeyen yönlendirme", durum)
        return durum, b, govde

    def _pdf_metne(self, govde: bytes, kaynak: str) -> str:
        try:
            metin = self._pdf_cikarici(govde)
        except ImportError:
            raise KaynakHatasi(f"{kaynak} PDF'i okunamadı: pypdf kurulu değil") from None
        except Exception as h:                      # çıkarıcının her hatası aynı sonuçtur: PDF okunamadı
            raise KaynakHatasi(f"{kaynak} PDF'i metne çevrilemedi ({type(h).__name__})") from None
        if not isinstance(metin, str):
            raise KaynakHatasi(f"{kaynak} PDF'i metne çevrilemedi (çıkarıcı metin döndürmedi)")
        return metin

    # --- arama ---
    def arama(self, sozcuk, tur=None, adet: int = VARSAYILAN_ADET) -> AramaSonucu:
        """Resmî sitenin başlık araması; kayıtlar sunucunun sırasıyla."""
        if not isinstance(sozcuk, str) or not sozcuk.strip():
            raise SorguReddedildi("arama sözcüğü boş; istek atılmadı")
        sozcuk = " ".join(sozcuk.split())
        if len(sozcuk) > EN_COK_SORGU:
            raise SorguReddedildi(f"arama sözcüğü en çok {EN_COK_SORGU} karakter olabilir; istek atılmadı")
        if isinstance(adet, bool) or not isinstance(adet, int) or not 1 <= adet <= EN_COK_ADET:
            raise SorguReddedildi(f"adet 1-{EN_COK_ADET} arasında tamsayı olmalı; istek atılmadı")
        kod = tur_kodu(tur)

        anahtar = ozet("arama", sozcuk, kod, adet)
        saklanan = self._oku("mevzuatarama", anahtar, OMUR_MEVZUAT_ARAMA)
        if saklanan:
            try:
                return AramaSonucu(tuple(_kayit_ac(k) for k in saklanan["kayitlar"]), _sayi(saklanan.get("toplam")),
                                   str(saklanan["zaman"]), True)
            except (KeyError, TypeError, ValueError):
                pass                                # bozuk kayıt: ağdan alınır

        govde = json.dumps({"draw": 1, "start": 0, "length": adet, "parameters": {
            "AranacakIfade": sozcuk, "AranacakYer": "Baslik", "TamCumle": False, "MevzuatTur": kod,
            "GenelArama": False}}, ensure_ascii=False).encode("utf-8", "replace")
        durum, b, yanit = self._mevzuat.istek("POST", ARAMA_UCU, govde, self._basliklar(
            Accept="application/json", Content_Type="application/json; charset=utf-8"))
        self._mevzuat.durum_denetle(durum, b)
        kok = self._arama_yaniti(b, yanit)
        kayitlar = tuple(k for k in map(_kayit_coz, kok["data"]) if k is not None)
        toplam = _sayi(kok.get("recordsFiltered"))
        if toplam is None:
            toplam = _sayi(kok.get("recordsTotal"))
        zaman = self._simdi()
        self._yaz("mevzuatarama", anahtar, {"kayitlar": [dataclasses.asdict(k) for k in kayitlar], "toplam": toplam,
                                            "zaman": zaman})
        return AramaSonucu(kayitlar, toplam, zaman, False)

    def _arama_yaniti(self, basliklar: dict, yanit: bytes) -> dict:
        """Yanıtın JSON kökü (`data` listesi denetlenmiş). Engel sayfası ile sitenin kendi hatası ayrılır."""
        if _html_mi(basliklar, yanit):
            raise self._mevzuat.engelle(_HTML_NEDENI, None)
        metin = html_coz(yanit)
        try:
            kok = json.loads(metin)
        except (ValueError, RecursionError):
            if "sistemsel hata" in tr_kucuk(metin):
                raise KaynakHatasi("mevzuat.gov.tr araması başarısız: site \"sistemsel hata\" bildirdi") from None
            kok = None
        if not isinstance(kok, dict):
            raise self._mevzuat.engelle("JSON olmayan ya da bozuk yanıt", None)
        if kok.get("Success") is False or kok.get("success") is False:
            ileti = " ".join(str(kok.get("Message") or kok.get("message") or "neden bildirilmedi").split())
            raise KaynakHatasi(f"mevzuat.gov.tr araması başarısız: {ileti[:200]}")
        if not isinstance(kok.get("data"), list):
            raise KaynakHatasi("mevzuat.gov.tr araması başarısız: yanıtta sonuç listesi yok")
        return kok

    # --- çözüm ---
    def coz(self, kanun, tur=None) -> tuple[Kimlik, dict]:
        """Kimlik ("1.5.9999"), kanun numarası, kısaltma ya da tam ad -> (Kimlik, bilgi). `bilgi["yol"]`: "kimlik",
        "numara" ya da "ad". Tek kayda çözülemezse `CozumHatasi`."""
        if isinstance(kanun, Kimlik):
            return kanun, {"yol": "kimlik"}
        if not isinstance(kanun, str) or not kanun.strip():
            raise SorguReddedildi("kanun boş; kimlik, numara, kısaltma ya da tam ad verin; istek atılmadı")
        if any(h.isdigit() and not h.isascii() for h in kanun):
            raise SorguReddedildi("numarada yalnız ASCII rakam (0-9) kullanılabilir; istek atılmadı")
        metin = " ".join(kanun.split())
        kimlik = Kimlik.coz(metin)
        if kimlik is not None:
            return kimlik, {"yol": "kimlik"}
        kod = tur_kodu(tur)
        kanun_turunde = kod in (0, KANUN_TURU)
        if metin.isdigit():
            if not kanun_turunde:
                raise SorguReddedildi("numarayla çözüm yalnız kanun türündedir; öbür türlerde tam ad ya da kimlik verin; "
                                      "istek atılmadı")
            rakamlar = metin.lstrip("0")
            if not 1 <= len(rakamlar) <= _EN_COK_NUMARA_HANESI:
                raise SorguReddedildi("kanun numarası geçersiz; istek atılmadı")
            return self._numaradan(int(rakamlar))
        no = kisaltma_coz(metin) if kanun_turunde else None
        if no is not None:
            kimlik, bilgi = self._numaradan(no)
            return kimlik, {**bilgi, "kisaltma": metin}
        return self._addan(metin, kod)

    def _addan(self, ad: str, kod: int) -> tuple[Kimlik, dict]:
        hedef = sade(ad)
        anahtar = ozet("ad", hedef, kod)
        saklanan = self._oku("mevzuatad", anahtar, OMUR_MEVZUAT_AD)
        kayit = None
        if saklanan:
            try:
                kayit = _kayit_ac(saklanan["kayit"])
            except (KeyError, TypeError, ValueError):
                pass
        if kayit is None:
            kayitlar = self.arama(ad, kod, EN_COK_ADET).kayitlar
            esler = list({k.kimlik: k for k in kayitlar if hedef and sade(k.ad) == hedef}.values())
            if len(esler) != 1:
                ozetler = tuple((k.kimlik, k.ad, k.rg_tarihi) for k in (esler or kayitlar[:_EN_COK_ADAY]))
                if esler:
                    raise CozumHatasi(f"belirsiz ad \"{ad}\": aynı adlı {len(esler)} kayıt var; otomatik seçim yapılmaz, "
                                      "kimlik verin", ozetler)
                bulunan = f"{len(kayitlar)} benzer kayıt var" if kayitlar else "sonuç yok"
                raise CozumHatasi(f"Bilinmeyen kanun: \"{ad}\" adı resmî aramada tam eşleşmedi ({bulunan}); tam adı, "
                                  "numarayı ya da kimliği verin", ozetler)
            kayit = esler[0]
            self._yaz("mevzuatad", anahtar, {"kayit": dataclasses.asdict(kayit)})
        kimlik = Kimlik(*map(int, kayit.kimlik.split(".")))
        return kimlik, {"yol": "ad", "beklenen_ad": kayit.ad, "kayit": dataclasses.asdict(kayit)}

    def _numaradan(self, no: int) -> tuple[Kimlik, dict]:
        """Numarayı tertip adaylarında arar; yalnız sayfadaki kanun numarası tutan kimlik kabul edilir."""
        bilgi = {"yol": "numara", "beklenen_no": str(no)}
        anahtar = ozet("numara", no)
        saklanan = Kimlik.coz((self._oku("mevzuatad", anahtar, OMUR_MEVZUAT_AD) or {}).get("kimlik"))
        if saklanan is not None and (saklanan.tur, saklanan.no) == (KANUN_TURU, no):
            return saklanan, {**bilgi, "denemeler": ["önbellek"]}

        basta = self.istek_sayisi

        def kalan() -> int:
            return EN_COK_TERTIP_ISTEGI - (self.istek_sayisi - basta)

        denemeler: list[str] = []
        for tertip in tertip_adaylari(no):
            kimlik = Kimlik(KANUN_TURU, tertip, no)
            if kalan() < _ISTEK_PAYI:               # yeniden deneme de bütçeye sığmalı
                denemeler.append(f"{kimlik.dize}: istek bütçesi ({EN_COK_TERTIP_ISTEGI}) doldu, denenmedi")
                break
            try:
                belge, _, _ = self._belge_al(kimlik, kalan)
            except TertipteYok as h:
                denemeler.append(f"{kimlik.dize}: bu tertipte yok"
                                 + (" (yalnız PDF adresine göre; HTML yanıt vermedi)" if h.html_yanitsiz else ""))
                continue
            numara = (belge.kunye.numara or "").strip()
            if numara == str(no):
                denemeler.append(f"{kimlik.dize}: sayfadaki kanun numarası tutuyor")
                self._yaz("mevzuatad", anahtar, {"kimlik": kimlik.dize})
                return kimlik, {**bilgi, "denemeler": denemeler}
            denemeler.append(f"{kimlik.dize}: sayfadaki kanun numarası {numara or 'bulunamadı'}")
        raise CozumHatasi(f"Bilinmeyen kanun: {no} numarası doğrulanamadı (denemeler: {'; '.join(denemeler)}); kimlik "
                          "(tür.tertip.no) ya da tam ad verin")

    # --- tam metin ---
    def belge(self, kimlik: Kimlik) -> tuple[Belge, str, bool]:
        """(belge, alınma zamanı, önbellekten mi). Sıra: nesne belleği, disk, HTML, PDF yedeği."""
        return self._belge_al(kimlik, None)

    def _belge_al(self, kimlik: Kimlik, kalan_hak) -> tuple[Belge, str, bool]:
        """`kalan_hak`: verilirse kalan istek sayısını dönen işlev; yetmiyorsa PDF yedeğine gidilmez."""
        if not isinstance(kimlik, Kimlik):
            raise SorguReddedildi("belge için Kimlik (tür.tertip.no) gerekir; istek atılmadı")
        if kimlik in self._belgeler:
            return self._belgeler[kimlik]
        if kimlik in self._yok:
            raise TertipteYok(kimlik, self._yok[kimlik])
        sonuc = self._diskten(kimlik)
        if sonuc is None:
            belge, zaman, tamam = self._agdan(kimlik, kalan_hak)
            sonuc = (belge, zaman, False)
            if not tamam:
                return sonuc
        self._belgeler[kimlik] = sonuc
        return sonuc

    def _diskten(self, kimlik: Kimlik) -> tuple[Belge, str, bool] | None:
        for bicim, coz in (("html", ayristir), ("pdf", pdf.pdf_ayristir)):
            kayit = self._metin_oku(ozet(bicim, kimlik.dize))
            if kayit is not None:
                belge = coz(kayit[0])
                if belge.maddeler:
                    return belge, kayit[1], True
        return None

    def _agdan(self, kimlik: Kimlik, kalan_hak) -> tuple[Belge, str, bool]:
        """(belge, zaman, tamam mı). Tamam değilse PDF yedeği istek bütçesi yüzünden denenmemiştir."""
        html = html_hatasi = None
        try:
            html = self._html_getir(kimlik)
        except TertipteYok as h:
            self._yok[kimlik] = h.neden
            raise
        except AgHatasi as h:
            html_hatasi = h
        if html is not None and html[0].maddeler:
            return *html, True
        if kalan_hak is not None and kalan_hak() < _ISTEK_PAYI:
            if html is None:
                raise html_hatasi
            return *html, False
        try:
            yedek = self._pdf_getir(kimlik)
        except TertipteYok as h:
            if html is None:                        # HTML bilinmiyor: "yok" kalıcı belleğe alınmaz
                raise TertipteYok(kimlik, f"PDF adresi: {h.neden}; HTML metin adresi yanıt vermediği için kesin değil, "
                                          "sonra yeniden deneyin", html_yanitsiz=True) from None
            return *html, True
        except KararHatasi as h:
            if html is not None:
                uyarili = dataclasses.replace(html[0], uyarilar=(*html[0].uyarilar, f"PDF yedeği alınamadı ({h})"))
                return uyarili, html[1], True
            if isinstance(h, ErisimSiniriHatasi):
                raise
            raise AgHatasi(f"{html_hatasi}; PDF yedeği de alınamadı ({h})") from None
        return *(yedek if html is None or yedek[0].maddeler else html), True

    def _html_getir(self, kimlik: Kimlik) -> tuple[Belge, str]:
        _, b, govde = self._belge_istegi(kimlik, kimlik.metin_linki, "text/html", (200, 302))
        icerik_turu = b.get("content-type", "").lower()
        if icerik_turu and "html" not in icerik_turu:
            raise self._mevzuat.engelle("HTML olmayan yanıt", None)
        metin = html_coz(govde)
        if _captcha_mi(govde, metin) and "MADDE" not in metin:
            raise self._mevzuat.engelle(_CAPTCHA_NEDENI, None)
        if _kesik_mi(b, govde):                         # yarım sayfada olmayan madde "bulunamadı" sanılmasın
            raise AgHatasi("mevzuat.gov.tr sayfası eksik gelmiş olabilir; okunmadı")
        belge, zaman = ayristir(metin), self._simdi()
        if belge.maddeler:
            self._yaz("mevzuatmetin", ozet("html", kimlik.dize), {"metin": metin, "zaman": zaman})
        return belge, zaman

    def _pdf_getir(self, kimlik: Kimlik) -> tuple[Belge, str]:
        """Resmî PDF -> (belge, alınma zamanı)."""
        if kimlik in self._pdf_yok:
            raise TertipteYok(kimlik, self._pdf_yok[kimlik])
        try:
            durum, b, govde = self._belge_istegi(kimlik, kimlik.pdf_linki, "application/pdf", (200, 302, 404))
            if durum == 404:
                raise TertipteYok(kimlik, "PDF bulunamadı, HTTP 404")
        except TertipteYok as h:
            self._pdf_yok[kimlik] = h.neden
            raise
        if not govde.startswith(b"%PDF"):
            if _html_mi(b, govde):
                raise self._mevzuat.engelle(_HTML_NEDENI, None)
            raise KaynakHatasi("mevzuat.gov.tr PDF yerine başka bir içerik döndürdü")
        if _kesik_mi(b, govde):
            raise KaynakHatasi("mevzuat.gov.tr PDF'i eksik gelmiş olabilir; okunmadı")
        metin = self._pdf_metne(govde, "mevzuat.gov.tr")
        belge, zaman = pdf.pdf_ayristir(metin), self._simdi()
        if belge.maddeler:
            self._yaz("mevzuatmetin", ozet("pdf", kimlik.dize), {"metin": metin, "zaman": zaman})
        return belge, zaman

    # --- doğrulama ve madde ---
    def kimlik_dogrula(self, kimlik: Kimlik, bilgi: dict, belge: Belge) -> tuple[bool, str]:
        """Sayfa künyesi istenen mevzuatla tutuyor mu: (tutuyor mu, gerekçe). Ağ yok."""
        beklenen, sayfadaki = (bilgi or {}).get("beklenen_ad"), belge.kunye.ad
        ad_ayni = bool(beklenen and sayfadaki) and sade(beklenen) == sade(sayfadaki)
        if kimlik.tur != KANUN_TURU:
            if not beklenen:
                return False, "kanun dışı mevzuatta sayfada numara yoktur; kimlik doğrulanamadı, tam adıyla arayın"
            return ad_ayni, ("sayfadaki mevzuat adı aranan adla uyuşuyor" if ad_ayni else
                             "sayfadaki mevzuat adı aranan adla uyuşmuyor ya da bulunamadı")
        numara = (belge.kunye.numara or "").strip()
        if not numara:
            return False, "sayfada 'Kanun Numarası' bulunamadı"
        if numara != str(kimlik.no):
            return False, f"sayfadaki kanun numarası ({numara}) kimlikle ({kimlik.no}) uyuşmuyor"
        if beklenen and sayfadaki and not ad_ayni:
            return False, f"sayfadaki kanun adı (\"{sayfadaki}\") aranan adla uyuşmuyor"
        return True, f"sayfadaki kanun numarası ({numara}) kimlikle uyuşuyor"

    def madde_getir(self, kanun, madde, tur=None, *, cozum: tuple[Kimlik, dict] | None = None) -> MaddeSonucu:
        """Tek madde. Madde metinde yoksa sonuçtaki `madde` None'dır. `cozum`: önceden alınmış `coz` sonucu."""
        anahtar = MaddeAnahtari.coz(madde)
        if anahtar is None:
            raise SorguReddedildi("madde numarası geçersiz (ör. 136, 183/A, geçici 3, ek 2); istek atılmadı")
        kimlik, bilgi = cozum if cozum is not None else self.coz(kanun, tur)
        belge, zaman, onbellekten = self.belge(kimlik)
        if bilgi.get("yol") == "numara":
            istenen, numara = bilgi.get("beklenen_no"), (belge.kunye.numara or "").strip()
            if numara != istenen:
                raise CozumHatasi(f"Bilinmeyen kanun: {istenen} numarası doğrulanamadı ({kimlik.dize} sayfasındaki kanun "
                                  f"numarası {numara or 'bulunamadı'}); kimlik ya da tam ad verin")
        m = belge.madde(anahtar)
        return MaddeSonucu(kimlik=kimlik, anahtar=anahtar, madde=m, kunye=belge.kunye,
                           notlar=madde_notlari(belge, m) if m else (), islenemeyen_var=bool(belge.islenemeyen),
                           alinma_zamani=zaman, onbellekten=onbellekten, eksikler=bolum_raporu(belge), yol=belge.yol,
                           uyarilar=belge.uyarilar + (pdf.madde_uyarilari(m) if belge.yol == YOL_PDF else ()))

    # --- Resmî Gazete ---
    def rg_linki(self, tarih: str | None, sayi: str | None = None, *, denetle: bool = False) -> tuple[str, str]:
        """Künyedeki tarih/sayıdan (adres, not). `denetle`: adres tek HEAD isteğiyle yoklanır; belge değilse ana sayfa
        döner. Denetim yapılamazsa kurulan adres kalır, neden nota yazılır (hata yükselmez)."""
        adres, aciklama = rg_linki_kur(tarih, sayi)
        if not denetle or adres == RG_ANA_SAYFA:
            return adres, aciklama
        try:
            kod, belge_mi = self._rg_yokla(adres)
        except KararHatasi as h:
            return adres, f"{aciklama}; adres denetlenemedi ({h})"
        if belge_mi:
            return adres, f"{aciklama}; HEAD {kod}"
        return RG_ANA_SAYFA, f"{aciklama}; adres doğrulanamadı (HTTP {kod}), ana sayfa bağlantısı"

    def _rg_yokla(self, adres: str) -> tuple[int, bool]:
        if adres in self._rg_denetimi:
            return self._rg_denetimi[adres]
        anahtar = ozet("rgdenetim", adres)
        d = self._oku("mevzuatpdf", anahtar, OMUR_MEVZUAT_PDF) or {}
        if _sayi(d.get("kod")) is not None and isinstance(d.get("belge"), bool):
            sonuc = (_sayi(d["kod"]), d["belge"])
        else:
            durum, b, _ = self._gazete.istek("HEAD", adres, None,
                                             {"User-Agent": USER_AGENT, "Accept-Encoding": "identity"})
            self._gazete.durum_denetle(durum, b, (200, 301, 302, 404))
            icerik_turu = b.get("content-type", "").lower()
            sonuc = (durum, durum == 200 and ("pdf" in icerik_turu or "html" in icerik_turu))
            self._yaz("mevzuatpdf", anahtar, {"kod": sonuc[0], "belge": sonuc[1]})
        self._rg_denetimi[adres] = sonuc
        return sonuc

    def rg_belgesi(self, url: str) -> tuple[str, str, str, bool]:
        """Resmî Gazete sayfası ya da PDF'i: ("html" | "pdf", metin, alınma zamanı, önbellekten mi)."""
        if not isinstance(url, str) or not url.startswith(RG_ANA_SAYFA):
            raise SorguReddedildi("yalnız www.resmigazete.gov.tr adresi okunur; istek atılmadı")
        anahtar = ozet("rgbelgesi", url)
        saklanan = self._oku("mevzuatmetin", anahtar, OMUR_MEVZUAT_METIN) or {}
        if saklanan.get("bicim") in ("html", "pdf") and all(isinstance(saklanan.get(a), str) for a in ("metin", "zaman")):
            return saklanan["bicim"], saklanan["metin"], saklanan["zaman"], True

        durum, b, govde = self._gazete.istek("GET", url, None, self._basliklar())
        self._gazete.durum_denetle(durum, b, (200, 404))
        if durum == 404:
            raise RgYok("Resmî Gazete adresi bulunamadı (HTTP 404)")
        if _kesik_mi(b, govde):
            raise KaynakHatasi("Resmî Gazete belgesi eksik gelmiş olabilir; okunmadı")
        if govde.startswith(b"%PDF"):
            bicim, metin = "pdf", self._pdf_metne(govde, "Resmî Gazete")
        else:
            icerik_turu = b.get("content-type", "").lower()
            if icerik_turu and "html" not in icerik_turu:
                raise self._gazete.engelle("HTML ya da PDF olmayan yanıt", None)
            bicim, metin = "html", html_coz(govde)
            if _captcha_mi(govde, metin):
                raise self._gazete.engelle(_CAPTCHA_NEDENI, None)
        zaman = self._simdi()
        self._yaz("mevzuatmetin", anahtar, {"bicim": bicim, "metin": metin, "zaman": zaman})
        return bicim, metin, zaman, False
