"""Karar araması ayarları (metin kotası, istek ve süre bütçesi, en yeni bloğu anahtarı). Ağ erişimi yoktur.

Ana liste kaynakların sunucu sırasıdır, kaynak başına tek sayfa (karar.arama.KAYNAK_SONUC). `pencere_sayisi`, `pencere_k` ve `kaynak_sayfa_sayisi` yalnız geriye uyum için
denetlenir (ayar_coz, sayfa_sayisi_coz), aramaya etkisi yoktur. Ayar sırası: argüman > HUKUKKIT_* ortam değişkeni >
ayar dosyası > varsayılan.
"""
from __future__ import annotations

from ..ayar import AyarHatasi, tam_sayi
from .hatalar import SorguReddedildi

# Geriye uyum (kullanılmaz): pencere sayısı ve pencere başına karar.
VARSAYILAN_SAYI = 5
VARSAYILAN_K = 15
EN_COK_SAYI = 8
EN_COK_K = 100


def ayar_coz(sayi=None, k=None) -> tuple[int, int]:
    """(pencere sayısı, K). Geçersiz değerde istek atılmadan `SorguReddedildi`."""
    sonuc = []
    for ad, deger, varsayilan, ust in (("pencere_sayisi", sayi, VARSAYILAN_SAYI, EN_COK_SAYI),
                                       ("pencere_k", k, VARSAYILAN_K, EN_COK_K)):
        if deger is None:
            try:
                deger = tam_sayi(ad)
            except AyarHatasi as hata:
                raise SorguReddedildi(f"{hata}; istek atılmadı") from None
        if deger is None:
            deger = varsayilan
        if isinstance(deger, bool) or not isinstance(deger, int) or not 1 <= deger <= ust:
            raise SorguReddedildi(f"{ad} 1 ile {ust} arasında tamsayı olmalı; istek atılmadı")
        sonuc.append(deger)
    return sonuc[0], sonuc[1]


# Geriye uyum (kullanılmaz): kaynak başına sayfa sayısı; arama kaynak başına tek sayfa çeker.
VARSAYILAN_SAYFA_SAYISI = 1
EN_COK_SAYFA_SAYISI = 5


def sayfa_sayisi_coz(deger=None) -> int:
    """Geriye uyum: kaynak başına sayfa sayısı (argüman > HUKUKKIT_KAYNAK_SAYFA_SAYISI > ayar dosyası > 1) denetlenir;
    arama kullanmaz. Geçersizse istek atılmadan ret."""
    if deger is None:
        try:
            deger = tam_sayi("kaynak_sayfa_sayisi")
        except AyarHatasi as hata:
            raise SorguReddedildi(f"{hata}; istek atılmadı") from None
    if deger is None:
        deger = VARSAYILAN_SAYFA_SAYISI
    if isinstance(deger, bool) or not isinstance(deger, int) or not 1 <= deger <= EN_COK_SAYFA_SAYISI:
        raise SorguReddedildi(f"kaynak_sayfa_sayisi 1 ile {EN_COK_SAYFA_SAYISI} arasında tamsayı olmalı; istek atılmadı")
    return deger


# Alaka denetimi (karar.arama): Bedesten (mahkeme türü başına), UYAP Emsal, Danıştay KA, AYM ve Yargıtay KA'da adayların
# tam metni grup başına çağrı başına en çok N tane çekilir. AYM için ayrı toplam kota (aym_metin_sayisi).
VARSAYILAN_ALAKA_METIN = 10          # çağrı başına (kaynak/grup başına) en çok YENİ metin; kota devam çağrılarıyla dolar
EN_COK_ALAKA_METIN = 30
VARSAYILAN_BUTCE = 80                # çağrı başına istek bütçesi
EN_COK_BUTCE = 500
# Grup başına toplam metin kotası (bir arama ve devam çağrıları boyunca): Yargıtay ve BAM kademeleri (Bedesten Yargıtay,
# Yargıtay KA, Bedesten istinaf, UYAP Emsal) `metin_kotasi` (25); AYM `aym_metin_sayisi` (30); öteki gruplar 15.
VARSAYILAN_METIN_KOTASI = 25
EN_COK_METIN_KOTASI = 50
DIGER_METIN_KOTASI = 15
# Süre bütçesi: karar_ara çağrısının toplam çalışma süresi (MCP istemcisinin ~60 sn sınırına karşı); dolunca alınan
# sonuçlarla dönülür, kısmî notu yazılır, devam=true sürdürür. 0: sınır yok (komut satırında).
VARSAYILAN_SURE_BUTCESI = 45
EN_COK_SURE_BUTCESI = 600
# MCP karar_ara: istemci (Claude Desktop) yaklaşık 60 sn'de zaman aşımına uğradığı için üst sınır; büyük değer ve 0
# (sınırsız) buraya indirilir. Karşı görüş çağrısında ana arama kaydı yoksa süre ana : karşı = 25 : 20 bölüşülür.
MCP_EN_COK_SURE = 50
KARSI_ANA_SURE = 25
KARSI_SURE = 20


def _sayi_coz(ad: str, deger, varsayilan: int, en_az: int, en_cok: int) -> int:
    if deger is None:
        try:
            deger = tam_sayi(ad)
        except AyarHatasi as hata:
            raise SorguReddedildi(f"{hata}; istek atılmadı") from None
    if deger is None:
        deger = varsayilan
    if isinstance(deger, bool) or not isinstance(deger, int) or not en_az <= deger <= en_cok:
        raise SorguReddedildi(f"{ad} {en_az} ile {en_cok} arasında tamsayı olmalı; istek atılmadı")
    return deger


def alaka_metin_coz(deger=None) -> int:
    """Kaynak başına alaka denetimi metni: argüman > HUKUKKIT_ALAKA_METIN_SAYISI > ayar dosyası > 10 (0 kapatır)."""
    return _sayi_coz("alaka_metin_sayisi", deger, VARSAYILAN_ALAKA_METIN, 0, EN_COK_ALAKA_METIN)


def metin_kotasi_coz(deger=None) -> int:
    """Yargıtay ve BAM gruplarında arama başına toplam metin kotası (devam çağrıları dahil): argüman >
    HUKUKKIT_METIN_KOTASI > ayar dosyası > 25."""
    return _sayi_coz("metin_kotasi", deger, VARSAYILAN_METIN_KOTASI, 0, EN_COK_METIN_KOTASI)


def sure_butcesi_coz(deger=None, varsayilan: int = VARSAYILAN_SURE_BUTCESI) -> int:
    """Çağrı süre bütçesi (sn): argüman > HUKUKKIT_SURE_BUTCESI > ayar dosyası > `varsayilan` (MCP 45; kütüphane ve
    komut satırı 0); 0 sınırı kapatır."""
    return _sayi_coz("sure_butcesi", deger, varsayilan, 0, EN_COK_SURE_BUTCESI)


VARSAYILAN_AYM_METIN = 30


def aym_metin_coz(deger=None, genel: int | None = None) -> int:
    """AYM (bireysel başvuru, norm denetimi) için liste başına alaka metni: argüman > HUKUKKIT_AYM_METIN_SAYISI >
    ayar dosyası > 30: AYM listesinin arama başına TOPLAM metin kotası (devam çağrılarıyla dolar; çağrı başına en çok
    alaka_metin_sayisi yeni metin; 0 kapatır). AYM'de tarih sıralı arama yok; en yeni
    karar garanti edilmez. `genel` geriye uyum için kabul edilir, kullanılmaz."""
    return _sayi_coz("aym_metin_sayisi", deger, VARSAYILAN_AYM_METIN, 0, EN_COK_ALAKA_METIN)


def istek_butcesi_coz(deger=None) -> int:
    """Arama başına istek bütçesi: argüman > HUKUKKIT_ISTEK_BUTCESI > ayar dosyası > 80 (en çok 500; çağrı başına). Bütçe yalnız
    alaka denetiminin metin isteklerini sınırlar: sayaca aramanın bütün istekleri (arama, VE, en yeni, metin) girer;
    arama istekleri bütçeyle kesilmez, ayrıca sayılır (AramaSonucu.istek_sayisi). Sayaç bütçeye ulaşınca metin istenmez."""
    return _sayi_coz("istek_butcesi", deger, VARSAYILAN_BUTCE, 1, EN_COK_BUTCE)


def yenilik_coz(deger=None) -> bool:
    """En yeni bloğu açık mı (eski adı yenilik geçişi): argüman > HUKUKKIT_YENILIK_GECISI (0/1) > ayar dosyası > açık."""
    if deger is None:
        deger = _sayi_coz("yenilik_gecisi", None, 1, 0, 1)
    if not isinstance(deger, (bool, int)):
        raise SorguReddedildi("yenilik_gecisi true/false olmalı; istek atılmadı")
    return bool(deger)
