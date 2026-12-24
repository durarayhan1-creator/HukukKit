"""Resmî kaynak istemcileri için ortak erişim çekirdeği. Yalnız standart kütüphane.

Kurallar (her kaynak için aynı):
- Dürüst User-Agent; çerez, Referer, Origin gönderilmez; yönlendirme izlenmez. Tarayıcı ya da başlık taklidi yok.
- İstekler arasında en az `VARSAYILAN_BEKLEME` (1 sn; ayar, `EN_AZ_BEKLEME` altına inmez) beklenir; paralel istek yok.
  Kaynak başına daha uzun taban aralık `KAYNAK_ARALIGI`'ndadır (Bedesten sunucusu: "karar" ve "emsal" 4 sn; daha
  sık istekte sunucu 429 veriyor). Öteki kaynaklar 1 sn kalır. Ayar bu tabanın altına inmez.
  Süre süreçler arası da tutulur (durum dosyası + dosya kilidi).
- Zaman aşımında ve kopan bağlantıda (RemoteDisconnected, sıfırlanan/kesilen bağlantı, yarım yanıt) aynı istek bir kez
  (1) yeniden denenir (hız sınırı geçerli). DNS, TLS, reddedilen bağlantı, izinli olmayan adres ve HTTP hataları
  (429 dışında) yinelenmez.
- 429: Retry-After (yoksa 2 dk, en çok 5 dk) beklenir ve istek bir kez yinelenir; yine 429 ise kaynak ERİŞİLEMEDİ.
  Bekleme hakkı KAYNAK başına `PENCERE_429` (10 dk) içinde birdir: pencere bekleme başlarken açılır, diske yazılır
  (`durum/<önek>bekleme_hakki.json`; ayrı süreçler ve yeni nesneler paylaşır) ve içindeki ikinci 429'da beklenmez,
  kaynak ERİŞİLEMEDİ olur. Pencere dolunca hak yeniden doğar. `bekle_429=False` hiç beklemez.
  Çağrının süre sınırı (`son_an`) verilmişse ve bekleme sınırı aşacaksa beklenmez: engel Retry-After süresince kaydedilir,
  hata "süre bütçesini aşıyor; ... N sn sonra devam=true" der (hak kullanılmaz, pencere açılmaz).
  429 engel kaydı süreyi ve sunucunun Retry-After bildirip bildirmediğini (`retry_after`, `retry_after_sunucu`) taşır.
  429 yanıtı CAPTCHA/doğrulama sayfasıysa beklenmez, yinelenmez.
- Kaynak = `Erisim` adı. Bedesten'in bütün mahkeme türleri (searchDocuments, getDocumentContent) ve Büyük Genel Kurul
  araması aynı nesneyi ("karar") kullanır. UYAP Emsal ve Danıştay Karar Arama görünümlerinin uçları (getEmsalKarar,
  getDocContent) aynı sunucuda ama AYRI nesnededir ("emsal"): ayrı hız sınırı, ayrı engel kaydı, ayrı 429 penceresi
  (sunucu iki ucu ayrı sayaçla sınırlıyor).
- Uyarlamalı yavaşlama: bir kaynakta 429 alındıktan sonra `YAVAS_SURE` (30 dk) boyunca o kaynakta istek aralığı
  max(taban, yavaş değer) olur. Taban = max(`EN_AZ_BEKLEME`, `KAYNAK_ARALIGI`, ayar); yavaş değer kaynağa özeldir
  (`YAVAS_ARALIGI`: Bedesten "karar" ve "emsal" 8 sn), öteki kaynaklarda `YAVAS_BEKLEME` (2 sn). Aralık hiçbir durumda
  tabanın altına inmez. `YAVAS_SURE` 429'suz geçince tabana dönülür. Son 429 zamanı durum dosyasında tutulur.
- `son_an` verilmişse istek zaman aşımı kalan süreyle sınırlanır (en az `EN_AZ_ZAMAN_ASIMI`); yeniden deneme kuralı aynıdır.
- Erişim sınırı belirtisinde kaynak bir süre kapatılır; engel süresince çağrılar ağa gitmeden `ErisimSiniriHatasi`
  verir. Süreler: 5xx `KISA_ENGEL_SURESI` (60 sn); 401/403 `ENGEL_RET` (5 dk); 429 sitenin `Retry-After` süresi (yoksa
  `ENGEL_429` = 2 dk); yönlendirme, CAPTCHA/doğrulama sayfası ve beklenmeyen durum `ENGEL_BEKLENMEYEN` (5 dk).
- CAPTCHA, bot doğrulaması ya da giriş/oturum duvarı çözülmez, aşılmaz; çerez/oturum alınmaz. Neden "doğrulama
  gerekiyor" olur, kart ERİŞİLEMEDİ döner.
- Zaman aşımı ya da bağlantı hatası kaynağı kapatmaz. İstek (varsa yeniden denemesiyle) yanıt almazsa aynı istek
  (yöntem + adres + gövde) `KISA_ENGEL_SURESI` boyunca yeniden atılmaz (ağa gitmeden `AgHatasi`); sonraki BAĞIMSIZ
  isteğe hemen izin verilir. Bu "yanıtsız istek" kaydı BİLİNÇLİ olarak yalnız süreç içidir (diske yazılmaz). Kayıt en çok
  `EN_COK_YANITSIZ` girdi tutar (en eskisi düşer); süresi geçen girdiler her yeni kayıtta silinir.

Ağa çıkılabilecek alanlar tek ayardadır: `IZINLI_ALANLAR` (yalnız resmî alan adı, yalnız https). Karar
(hukukkit.karar.*) ve mevzuat (hukukkit.mevzuat.istemci) istemcileri bu modülü kullanır; ağa giden tek yol
`Erisim.istek`'tir. Hata sınıfları hukukkit.hatalar'dadır.
"""
from __future__ import annotations

import contextlib
import email.utils
import hashlib
import http.client
import math
import ssl
import time
import urllib.error
import urllib.request
from functools import lru_cache
from pathlib import Path

from . import __version__
from .hatalar import AgHatasi, BaglantiKoptuHatasi, ErisimSiniriHatasi, ZamanAsimiHatasi

EN_AZ_BEKLEME = 1.0
VARSAYILAN_BEKLEME = 1.0         # kaynak başına istekler arası en az 1 sn (insan hızı); ayarla artırılabilir
# Kaynak başına taban aralık (sn): ayarlanan bekleme bunun altına inmez. Yalnız Bedesten sunucusu (bedesten.adalet.gov.tr):
# "karar" (searchDocuments, getDocumentContent) ve "emsal" (getEmsalKarar, getDocContent). Öteki kaynaklar EN_AZ_BEKLEME.
KAYNAK_ARALIGI = {"karar": 4.0, "emsal": 4.0}
KISA_ENGEL_SURESI = 60          # 5xx: geçici sunucu hatası
ENGEL_RET = 300                 # 401/403: erişim reddedildi
ENGEL_429 = 120                 # 429: site Retry-After vermezse
EN_COK_429_BEKLEME = 300        # 429'da yinelemeden önce en çok bu kadar beklenir
PENCERE_429 = 600               # kaynak başına: bu pencerede 429 beklemesi en çok bir kez
ENGEL_BEKLENMEYEN = 300         # yönlendirme, CAPTCHA/doğrulama, HTML/bozuk yanıt, beklenmeyen durum
YENIDEN_DENEME = 1              # yalnız zaman aşımı ve kopan bağlantıda
EN_COK_ENGEL = 86400
ZAMAN_ASIMI = 30.0
EN_COK_YANIT = 32 * 1024 * 1024
YONTEMLER = ("GET", "POST", "HEAD")
# Yeniden denenen bağlantı hataları (RemoteDisconnected bir ConnectionResetError'dır); ConnectionRefusedError hariçtir.
_KOPMA = (ConnectionError, http.client.IncompleteRead)
YAVAS_BEKLEME = 2.0             # 429'dan sonra o kaynakta istekler arası (YAVAS_ARALIGI'nda olmayan kaynaklar)
# Kaynağa özel 429 sonrası aralık (sn); geçerli aralık her zaman max(taban, bu değer). Bedesten: taban 4, 429 sonrası 8 sn.
YAVAS_ARALIGI = {"karar": 8.0, "emsal": 8.0}
YAVAS_SURE = 1800               # 429'suz bu kadar geçince ayarlı aralığa dönülür
EN_AZ_ZAMAN_ASIMI = 5.0         # süre sınırı yakınken bile istek zaman aşımı bundan kısa olmaz
TASMA_ZAMAN_ASIMI = 2       # süre bütçesi dolduktan sonra (hız sınırı beklemesiyle) giden isteğin zaman aşımı
EN_COK_YANITSIZ = 256           # süreç içi "yanıtsız istek" kaydının üst sınırı


# TEK AYAR: ağa çıkılabilecek resmî alan adları (yalnız https). Kaynak eklemek için yalnız bu küme değişir;
# tests/test_ag_statik.py listeyi buradan okur ve her alanın resmî (.gov.tr) olduğunu denetler. Küme dışındaki adrese
# gerçek taşıyıcı istek atmaz.
IZINLI_ALANLAR = frozenset({
    "bedesten.adalet.gov.tr",                  # Yargıtay, Danıştay, istinaf, yerel hukuk, KYB; UYAP Emsal ve Danıştay KA arka ucu
    "karararama.yargitay.gov.tr",              # Yargıtay Karar Arama (site)
    "karararama-services.yargitay.gov.tr",     # Yargıtay Karar Arama arka ucu (sitenin kendi API alanı)
    "emsal.uyap.gov.tr",                       # UYAP Emsal (site kendi alanına dönerse)
    "karararama.danistay.gov.tr",              # Danıştay Karar Arama (site kendi alanına dönerse)
    "kararlarbilgibankasi.anayasa.gov.tr",     # Anayasa Mahkemesi: bireysel başvuru ve norm denetimi
    "www.mevzuat.gov.tr",                      # mevzuat metni, arama, PDF
    "www.resmigazete.gov.tr",                  # Resmî Gazete
})


def kullanici_araci(ad: str) -> str:
    """Dürüst User-Agent: araç adı, sürüm ve istemci türü.

    Not: Kütüphane belirteci ("python-urllib") bilerek yazılmaz. mevzuat.gov.tr bu belirteci taşıyan isteklere yanıt vermiyor
    (bağlantı açık kalıyor ve zaman aşımına düşüyor; aynı istek belirteçsiz hemen yanıtlanıyor).
    Araç kendini yine adı ve sürümüyle tanıtır; tarayıcı taklidi yapılmaz."""
    return f"hukukkit/{__version__} ({ad}; resmi kaynak istemcisi)"


def alan_izinli(url: str) -> bool:
    """Adres https ve alan adı `IZINLI_ALANLAR` içinde mi? (kullanıcı bilgisi, port ve ters eğik çizgi kabul edilmez)"""
    if not isinstance(url, str) or not url.startswith("https://"):
        return False
    kalan = url[len("https://"):]
    host = kalan.split("/", 1)[0].split("?", 1)[0].split("#", 1)[0]
    if not host or "@" in host or ":" in host or "\\" in host:
        return False
    return host.lower() in IZINLI_ALANLAR


class _YonlendirmeYok(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


ARA_SERTIFIKA = Path(__file__).resolve().parent / "sertifika" / "geotrust-tls-rsa-ca-g1.pem"
SISTEM_KOK_DOSYALARI = ("/etc/ssl/cert.pem", "/private/etc/ssl/cert.pem", "/etc/ssl/certs/ca-certificates.crt")


@lru_cache(maxsize=1)
def ssl_baglami() -> ssl.SSLContext:
    """Doğrulaması AÇIK TLS bağlamı. Kökler: certifi (kuruluysa), yoksa Python'un varsayılan deposu, o da boşsa sistem kök
    dosyası. Ayrıca mevzuat.gov.tr zincirindeki GeoTrust TLS RSA CA G1 ara sertifikası eklenir (sunucu bazı yanıtlarda ara
    halkayı göndermeyebiliyor). python.org Python'unda varsayılan depo boş olabilir (Install Certificates çalıştırılmamışsa)."""
    try:
        import certifi                                     # isteğe bağlı değil ama yoksa çalışmayı sürdür
        ctx = ssl.create_default_context(cafile=certifi.where())
    except (ImportError, OSError):
        ctx = ssl.create_default_context()
        if not ctx.cert_store_stats().get("x509_ca"):
            for yol in SISTEM_KOK_DOSYALARI:
                if Path(yol).is_file():
                    ctx.load_verify_locations(cafile=yol)
                    break
    try:
        pem = "".join(s for s in ARA_SERTIFIKA.read_text(encoding="utf-8").splitlines(True) if not s.startswith("#"))
        ctx.load_verify_locations(cadata=pem)
    except (OSError, ssl.SSLError, ValueError):
        pass
    ctx.check_hostname = True
    ctx.verify_mode = ssl.CERT_REQUIRED
    return ctx


def acici():
    """Çerez işleyicisi olmayan, yönlendirme izlemeyen, doğrulamalı TLS bağlamlı açıcı."""
    return urllib.request.build_opener(_YonlendirmeYok, urllib.request.HTTPSHandler(context=ssl_baglami()))


def _sinirli_oku(yanit) -> bytes:
    """Gövdeyi okur; `EN_COK_YANIT` aşılırsa hata verir (kesik metin tam sanılmasın)."""
    icerik = yanit.read(EN_COK_YANIT + 1)
    if len(icerik) > EN_COK_YANIT:
        raise AgHatasi(f"ağ hatası: yanıt çok büyük (en çok {EN_COK_YANIT // (1024 * 1024)} MB)")
    return icerik


def genel_tasiyici(yontem: str, url: str, govde: bytes | None, basliklar: dict, zaman_asimi: float, *,
                   acici_uret=None) -> tuple[int, dict, bytes]:
    """urllib ile tek bir istek atar; (durum kodu, başlıklar, gövde) döner. Yönlendirme izlenmez, çerez tutulmaz, yineleme yok.
    HTTP hata kodları da (kod, başlıklar, gövde) olarak döner; bağlantı hatası ve zaman aşımı `AgHatasi` olur
    (zaman aşımı `ZamanAsimiHatasi`, kopan bağlantı `BaglantiKoptuHatasi`; ikisini `Erisim` bir kez yeniden dener).
    `acici_uret` yalnız adres denetiminden sonra çağrılır (verilmezse `acici`)."""
    if yontem not in YONTEMLER:
        raise ValueError("desteklenmeyen HTTP yöntemi")
    if not url.startswith("https://"):
        raise AgHatasi("ağ hatası: yalnız https adresine istek atılır")
    if not alan_izinli(url):
        raise AgHatasi("ağ hatası: adres resmî kaynak listesinde değil; istek atılmadı")
    istek = urllib.request.Request(url, data=govde, headers=dict(basliklar), method=yontem)
    try:
        try:
            with (acici_uret or acici)().open(istek, timeout=zaman_asimi) as yanit:
                return yanit.status, dict(yanit.headers.items()), _sinirli_oku(yanit)
        except urllib.error.HTTPError as e:
            try:
                icerik = _sinirli_oku(e)
            finally:
                e.close()
            return e.code, dict(e.headers.items()) if e.headers else {}, icerik
    except (OSError, http.client.HTTPException) as e:
        neden = getattr(e, "reason", None)
        if isinstance(e, TimeoutError) or isinstance(neden, TimeoutError):
            raise ZamanAsimiHatasi(f"ağ hatası: zaman aşımı ({type(e).__name__})") from None
        for h in (e, neden):
            if isinstance(h, _KOPMA) and not isinstance(h, ConnectionRefusedError):
                raise BaglantiKoptuHatasi(f"ağ hatası: bağlantı koptu ({type(h).__name__})") from None
        raise AgHatasi(f"ağ hatası: bağlantı kurulamadı ({type(e).__name__})") from None


def _sayi_mi(v) -> bool:
    try:
        return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)
    except OverflowError:                   # bozuk disk kaydında aşırı büyük tamsayı
        return False


def _retry_after_metni(sure: float, sunucu: bool) -> str:
    return f"Retry-After {sure:.0f} sn ({'sunucu bildirdi' if sunucu else 'sunucu bildirmedi, varsayılan 2 dk'})"


def _beklenen_429_metni(sure: float, sonra: int | None) -> str:
    """Beklenecek 429'un ileti başı; üst sınır uygulandıysa sunucunun bildirdiği süre de yazılır."""
    if sonra is not None and sonra > sure:
        return (f"HTTP 429: Retry-After {sure:.0f} sn (sunucu bildirdi: {sonra} sn; en çok {EN_COK_429_BEKLEME} sn "
                "beklenir)")
    return "HTTP 429: " + _retry_after_metni(sure, sonra is not None)


class Erisim:
    """Bir kaynağa hız sınırlı, engel duyarlı erişim. `ad` durum dosyalarının önekidir (ör. "mevzuat" ->
    `durum/mevzuat_son_istek.json`). `durum_oneki` verilirse önek odur (karar istemcisi eski dosya adlarını korumak için "" verir)."""

    def __init__(self, ad: str, onbellek=None, *, bekleme: float = VARSAYILAN_BEKLEME, tasiyici=None, saat=time.time,
                 uyu=time.sleep, zaman_asimi: float = ZAMAN_ASIMI, durum_oneki: str | None = None,
                 bekle_429: bool = True):
        if not ad.isascii() or not ad.isalpha() or not ad.islower():
            raise ValueError("kaynak adı küçük ASCII harflerden oluşmalı")
        if not _sayi_mi(bekleme):
            raise ValueError("bekleme saniye cinsinden sayı olmalı")
        if not _sayi_mi(zaman_asimi) or zaman_asimi <= 0:
            raise ValueError("zaman aşımı pozitif sayı olmalı")
        self.ad = ad
        self.onek = f"{ad}_" if durum_oneki is None else str(durum_oneki)
        self.onbellek = onbellek
        self.bekleme = max(self.taban_bekleme(), float(bekleme))
        self.tasiyici = tasiyici or genel_tasiyici
        self.saat, self.uyu = saat, uyu
        self.zaman_asimi = float(zaman_asimi)
        self.istek_sayisi = 0
        self._son_istek: float | None = None
        self._engel: dict | None = None
        self._yanitsiz: dict[str, tuple[float, str]] = {}   # istek özeti -> (zaman, ağ hatası nedeni)
        self.bekle_429 = bool(bekle_429)
        self._pencere_429: float | None = None  # son 429 beklemesinin zamanı (bellek; disk kaydı süreçler arasıdır)
        self.son_429_beklemesi: float | None = None
        self.uyari_429: str | None = None       # beklenip devam edilen 429'un tek iletisi (çağıran okur ve sıfırlar)
        self._son_yinelendi = False             # son yanıt 429 beklemesinden sonraki yinelemeden mi geldi
        self._son_deneme = 0                    # son istekte ağ hatası nedeniyle yeniden deneme sayısı
        self._son_ikinci_429 = False            # son 429 ikinci 429 mu (beklemeden sonra ya da pencere içinde)
        self.son_an: float | None = None        # çağrının süre sınırı (saat() değeri); None: sınır yok
        self.son_429_ertelendi: float | None = None   # süre sınırı nedeniyle beklenmeyen Retry-After
        self._son_429: float | None = None      # uyarlamalı yavaşlama: son 429 zamanı

    def taban_bekleme(self) -> float:
        """Kaynağın taban aralığı: max(`EN_AZ_BEKLEME`, `KAYNAK_ARALIGI[ad]`). Ayar ve yavaş kip bunun altına inmez."""
        return max(EN_AZ_BEKLEME, KAYNAK_ARALIGI.get(self.ad, EN_AZ_BEKLEME))

    def yavas_bekleme(self) -> float:
        """429 sonrası aralık: max(taban, ayar, `YAVAS_ARALIGI[ad]` ya da `YAVAS_BEKLEME`)."""
        return max(self.taban_bekleme(), self.bekleme, YAVAS_ARALIGI.get(self.ad, YAVAS_BEKLEME))

    def etkin_bekleme(self) -> float:
        """İstekler arası geçerli aralık: son `YAVAS_SURE` içinde 429 alındıysa `yavas_bekleme()`, yoksa ayarlı aralık.
        Her iki durumda da taban (`taban_bekleme`) altına inmez; `bekleme` sonradan düşürülse de."""
        kayit = self._durum_oku("yavas") or {}
        zamanlar = [z for z in (self._son_429, kayit.get("zaman")) if _sayi_mi(z)]
        if zamanlar and 0 <= self.saat() - max(zamanlar) < YAVAS_SURE:      # gelecek tarihli kayıt yok sayılır
            return self.yavas_bekleme()
        return max(self.taban_bekleme(), self.bekleme)

    def _yavas_kaydet(self) -> None:
        self._son_429 = self.saat()
        self._durum_yaz("yavas", {"zaman": self._son_429})

    # --- 429 bekleme hakkı (kaynak başına, PENCERE_429 içinde bir kez) ---
    def _pencere_acik(self) -> bool:
        kayit = self._durum_oku("bekleme_hakki") or {}
        simdi = self.saat()
        return any(_sayi_mi(z) and 0 <= simdi - z < PENCERE_429      # gelecek tarihli ya da bozuk kayıt yok sayılır
                   for z in (self._pencere_429, kayit.get("zaman")))

    def _hak_al(self, sure: float, sunucu: bool) -> bool:
        """Hak varsa pencereyi açıp (belleğe ve diske) True döner; dosya kilidi altında (süreçler arası tek bekleme)."""
        with self._kilit("bekleme_hakki"):
            if self._pencere_acik():
                return False
            self._pencere_429 = self.saat()
            self._durum_yaz("bekleme_hakki", {"zaman": self._pencere_429, "retry_after": sure,
                                              "retry_after_sunucu": sunucu})
            return True

    # --- süreçler arası durum (disk hatası erişimi durdurmaz; bellek durumu her zaman geçerlidir) ---
    def _durum_oku(self, ek: str) -> dict | None:
        if self.onbellek is None:
            return None
        try:
            return self.onbellek.durum_oku(f"{self.onek}{ek}")
        except OSError:
            return None

    def _durum_yaz(self, ek: str, veri: dict) -> None:
        if self.onbellek is None:
            return
        try:
            self.onbellek.durum_yaz(f"{self.onek}{ek}", veri)
        except OSError:
            pass

    def _kilit(self, ek: str = "son_istek"):
        if self.onbellek is None:
            return contextlib.nullcontext()
        try:
            return self.onbellek.kilit(f"{self.onek}{ek}")
        except OSError:
            return contextlib.nullcontext()

    # --- engel ---
    def engelle(self, neden: str, kod: int | None, bekle_sn: int = ENGEL_BEKLENMEYEN, *,
                en_az: int = 1, yineleme: str | None = None, bekle_yaz: bool = True,
                ek: dict | None = None) -> ErisimSiniriHatasi:
        """Engeli belleğe ve diske kaydeder (`ek`: kayda eklenecek alanlar); yükseltilecek hatayı döner. Süre `en_az` ile
        `EN_COK_ENGEL` arasındadır. `yineleme` verilmezse son istekte yapılan yineleme (varsa) yazılır."""
        bekle_sn = int(min(EN_COK_ENGEL, max(en_az, bekle_sn)))
        self._engel = {"bitis": self.saat() + bekle_sn, "neden": neden, "kod": kod, **(ek or {})}
        self._durum_yaz("engel", self._engel)
        return ErisimSiniriHatasi(neden, kod, bekle_sn, yineleme=yineleme or self._yineleme_notu(), bekle_yaz=bekle_yaz)

    def _yineleme_notu(self) -> str | None:
        """Son istek yinelendiyse bunu anlatan parça; yinelenmediyse None ("istek yinelenmedi" yazılır)."""
        notlar = []
        if self._son_deneme:
            notlar.append("istek ağ hatasından sonra bir kez yeniden denendi")
        if self._son_yinelendi:
            notlar.append("istek 429 beklemesinden sonra bir kez yinelendi")
        return "; ".join(notlar) or None

    def engel_denetle(self) -> None:
        """Geçerli bir engel varsa ağa gitmeden `ErisimSiniriHatasi` yükseltir."""
        adaylar = [e for e in (self._engel, self._durum_oku("engel")) if isinstance(e, dict) and _sayi_mi(e.get("bitis"))]
        if not adaylar:
            return
        engel = max(adaylar, key=lambda e: e["bitis"])
        kalan = min(float(EN_COK_ENGEL), engel["bitis"] - self.saat())
        if kalan > 0:
            neden = str(engel.get("neden") or "bilinmiyor")[:120]
            raise ErisimSiniriHatasi(f"kaynak geçici olarak kapalı (önceki engel: {neden})",
                                     bekle_sn=max(1, math.ceil(kalan)), yineleme="istek atılmadı")

    # --- istek ---
    def istek(self, yontem: str, url: str, govde: bytes | None = None, basliklar: dict | None = None) -> tuple[int, dict, bytes]:
        """Engel ve hız sınırı denetiminden sonra tek bir istek atar; (durum, küçük harfli başlıklar, gövde) döner.
        Durum kodunu YORUMLAMAZ: çağıran `durum_denetle` ile denetler (CAPTCHA'lı 429 dışında). Zaman aşımında ve kopan
        bağlantıda bir kez yeniden dener. 429'da kaynağın bekleme hakkı varsa Retry-After (yoksa `ENGEL_429`, en çok
        `EN_COK_429_BEKLEME`) bekler ve isteği bir kez yineler; ikinci yanıt (yine 429 olsa da) olduğu gibi döner."""
        self._son_yinelendi = self._son_ikinci_429 = False
        self._son_deneme = 0
        self.son_429_ertelendi = None
        self.engel_denetle()
        ozet = hashlib.sha256(b"\0".join((yontem.encode(), url.encode(), bytes(govde or b"")))).hexdigest()
        onceki = self._yanitsiz.get(ozet)
        if onceki is not None and self.saat() - onceki[0] < KISA_ENGEL_SURESI:
            raise AgHatasi(f"ağ hatası: bu istek az önce yanıt almadı ({onceki[1]}); aynı istek yeniden atılmadı, "
                           f"{KISA_ENGEL_SURESI} sn sonra yeniden deneyin")
        deneme = 0
        bas_429 = ""                            # beklenen 429'un ileti başı
        while True:
            self._hiz_siniri()
            self.istek_sayisi += 1
            zaman_asimi = self.zaman_asimi
            if _sayi_mi(self.son_an):
                kalan = self.son_an - self.saat()          # süre dolmuşsa taban kısalır (toplam süre taşmasın)
                zaman_asimi = min(zaman_asimi, max(EN_AZ_ZAMAN_ASIMI if kalan > 0 else TASMA_ZAMAN_ASIMI, kalan))
            try:
                durum, yanit_basliklari, icerik = self.tasiyici(yontem, url, govde, dict(basliklar or {}), zaman_asimi)
            except AgHatasi as hata:
                if _sayi_mi(self.son_an) and self.saat() >= self.son_an and gecici_ag_hatasi_mi(hata):
                    # süre bütçesi doldu: yeniden deneme yapılmaz, istek "yanıtsız" kaydedilmez (devam=true yeniden dener)
                    raise type(hata)(f"{hata}; süre bütçesi dolduğu için yeniden denenmedi") from None
                if deneme < YENIDEN_DENEME and gecici_ag_hatasi_mi(hata):
                    deneme += 1                         # zaman aşımı/kopma: bir kez yeniden dene (hız sınırı geçerli)
                    self._son_deneme = deneme
                    continue
                neden = str(hata).removeprefix("ağ hatası: ")[:120]
                self._yanitsiz_kaydet(ozet, neden)
                if deneme:
                    raise type(hata)(f"{hata}; bir kez yeniden denendi") from None
                raise
            b = {str(k).lower(): str(v) for k, v in dict(yanit_basliklari or {}).items()}
            if isinstance(durum, bool) or not isinstance(durum, int) or not isinstance(icerik, (bytes, bytearray)):
                raise self.engelle("bozuk yanıt", None)
            if durum == 429:
                self._yavas_kaydet()
            if durum == 429:
                self._captcha_429(bytes(icerik))
                if self.bekle_429:
                    sonra = retry_after(b.get("retry-after"), self.saat())
                    sure = float(min(EN_COK_429_BEKLEME, ENGEL_429 if sonra is None else sonra))
                    if self._son_yinelendi or self._pencere_acik():
                        self._son_ikinci_429 = True
                    elif _sayi_mi(self.son_an) and self.saat() + sure > self.son_an:
                        self.son_429_ertelendi = sure   # süre bütçesi içinde beklenemez: çağıran engeli kaydeder
                    elif not self._hak_al(sure, sonra is not None):
                        self._son_ikinci_429 = True     # hakkı bu arada başka süreç kullandı
                    else:
                        self.son_429_beklemesi = sure
                        bas_429 = _beklenen_429_metni(sure, sonra)
                        self.uyu(sure)
                        self._son_yinelendi = True
                        continue                        # aynı istek bir kez yeniden (hız sınırı yine geçerli)
            elif self._son_yinelendi:
                self.uyari_429 = f"{bas_429} bekleyip bir kez devam edildi"
            return durum, b, bytes(icerik)

    def _captcha_429(self, icerik: bytes) -> None:
        """429 gövdesi doğrulama (CAPTCHA) istiyorsa beklenmez, yinelenmez: kaynak kapatılır."""
        from .karar.captcha import bayt_metin, captcha_json_mi, captcha_izi_var      # geç içe aktarma (döngü)
        metin = bayt_metin(icerik)
        if captcha_izi_var(metin) or captcha_json_mi(metin):
            raise self.engelle("doğrulama gerekiyor (CAPTCHA; çözülmez, aşılmaz)", 429)

    def _hiz_siniri(self) -> None:
        with self._kilit():
            kayit = self._durum_oku("son_istek") or {}
            adaylar = [z for z in (self._son_istek, kayit.get("zaman")) if _sayi_mi(z)]
            if adaylar:
                gecen = self.saat() - max(adaylar)
                aralik = self.etkin_bekleme()
                if gecen < aralik:
                    self.uyu(min(aralik, aralik - gecen))
            self._son_istek = self.saat()
            self._durum_yaz("son_istek", {"zaman": self._son_istek})

    def _yanitsiz_kaydet(self, ozet: str, neden: str) -> None:
        """Yanıtsız isteği süreç içi kayda ekler: süresi geçenler silinir, kayıt `EN_COK_YANITSIZ`'ı aşarsa en eski düşer."""
        simdi = self.saat()
        for k in [k for k, (z, _) in self._yanitsiz.items() if simdi - z >= KISA_ENGEL_SURESI]:
            del self._yanitsiz[k]
        self._yanitsiz.pop(ozet, None)
        self._yanitsiz[ozet] = (simdi, neden)
        while len(self._yanitsiz) > EN_COK_YANITSIZ:
            del self._yanitsiz[min(self._yanitsiz, key=lambda k: self._yanitsiz[k][0])]

    def durum_denetle(self, durum: int, basliklar: dict, izinli: tuple[int, ...] = (200,)) -> None:
        """`izinli` dışındaki her durum kodunda engel kaydeder ve `ErisimSiniriHatasi` yükseltir. Süreler modül
        belgesindedir; 429'da sitenin Retry-After süresi aynen uygulanır, öteki kodlarda daha uzunsa o alınır.
        429 iletisi tektir: ikinci 429 (beklemeden sonra ya da pencere içinde), süre bütçesi nedeniyle beklenmeyen ya da
        hiç beklenmeyen. "istek yinelenmedi" yalnız yinelenmeyen istekte yazılır."""
        if durum in izinli:
            return
        sonra = retry_after(basliklar.get("retry-after"), self.saat())
        if 300 <= durum < 400:
            neden, sure = "beklenmeyen yönlendirme", ENGEL_BEKLENMEYEN
        elif durum in (401, 403):
            neden, sure = "erişim reddedildi", ENGEL_RET
        elif durum == 429:
            sure = int(min(EN_COK_ENGEL, max(1, ENGEL_429 if sonra is None else sonra)))
            if self._son_ikinci_429:
                ileti = f"ikinci 429: kaynak ERİŞİLEMEDİ, {sure} sn sonra deneyin"
                if not self._son_yinelendi:
                    ileti += "; istek yinelenmedi"
            else:
                ileti = "HTTP 429: " + _retry_after_metni(sure, sonra is not None)
                if self.son_429_ertelendi is not None:
                    ileti += (" süre bütçesini aşıyor, beklenmedi; istek yinelenmedi; "
                              f"{sure} sn sonra devam=true ile sürdürün")
                else:
                    ileti += f"; beklenmedi; istek yinelenmedi; {sure} sn sonra deneyin"
            raise self.engelle("çok fazla istek", durum, sure, yineleme=ileti, bekle_yaz=False,
                               ek={"retry_after": sure, "retry_after_sunucu": sonra is not None})
        elif durum >= 500:
            neden, sure = "sunucu hatası (geçici olabilir)", KISA_ENGEL_SURESI
        else:
            neden, sure = "beklenmeyen HTTP durumu", ENGEL_BEKLENMEYEN
        raise self.engelle(neden, durum, max(sure, sonra or 0))


def zaman_asimi_mi(hata: BaseException) -> bool:
    return isinstance(hata, ZamanAsimiHatasi) or "zaman aşımı" in str(hata)


def gecici_ag_hatasi_mi(hata: BaseException) -> bool:
    """Bir kez yeniden denenecek ağ hatası: zaman aşımı ya da kopan bağlantı."""
    return isinstance(hata, BaglantiKoptuHatasi) or zaman_asimi_mi(hata)


def retry_after(deger, simdi: float) -> int | None:
    """Retry-After başlığı: saniye ya da HTTP tarihi. Çözülemezse None; en az 1 sn."""
    if deger is None:
        return None
    d = str(deger).strip()
    if d.isascii() and d.isdigit():
        return max(1, int(d)) if len(d) <= 9 else EN_COK_ENGEL      # aşırı uzun değer: üst sınır (int() sınırı yok)
    try:
        zaman = email.utils.parsedate_to_datetime(d)
        if zaman is None or zaman.tzinfo is None:
            return None
        return max(1, math.ceil(zaman.timestamp() - simdi))
    except (TypeError, ValueError, IndexError, OverflowError):
        return None
