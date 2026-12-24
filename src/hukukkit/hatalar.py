"""Resmî kaynak istemcilerinin (karar, mevzuat) ortak hataları. İletiler Türkçedir; ağda yalnız zaman aşımı ve kopan bağlantı bir kez
yeniden denenir, 429'da kaynak başına 10 dakikada bir kez beklenip devam edilir (ag.Erisim).

Adlar tarihsel olarak karar istemcisinden gelir (`KararHatasi` taban sınıftır); `hukukkit.karar.hatalar` aynı sınıfları
yeniden dışa verir. ag.py bu modülü kullanır (karar paketini içe aktarmadan: döngüsel içe aktarma olmasın diye)."""
from __future__ import annotations


class KararHatasi(Exception):
    """Karar istemcisi hatalarının tabanı. Kartta durum ERİŞİLEMEDİ olur (SorguReddedildi hariç: istek hiç atılmaz)."""


class SorguReddedildi(KararHatasi, ValueError):
    """Sorgu ya da argüman kabul edilmedi (geçersiz tarih/kimlik, boş sorgu vb.). İSTEK ATILMAZ."""


class ErisimSiniriHatasi(KararHatasi):
    """Erişim sınırı ya da engel: HTTP 401/403/429/5xx, yönlendirme, CAPTCHA/doğrulama, HTML ya da JSON olmayan/bozuk
    yanıt. Bunlarda yineleme yoktur (429'da bekleyip yineleme ag.Erisim'dedir). Kaynak bir süre kapatılır; sonraki
    çağrılar ağa gitmeden aynı tür hatayı verir.

    `yineleme`: iletide ne yapıldığını anlatan parça (verilmezse "istek yinelenmedi"; bu söz yalnız gerçekten
    yinelenmeyen istek için kullanılır). `bekle_yaz=False`: bekleme süresi o parçada yazılıdır, ayrıca eklenmez."""

    def __init__(self, neden: str, durum_kodu: int | None = None, bekle_sn: int | None = None, *,
                 yineleme: str | None = None, bekle_yaz: bool = True):
        self.neden, self.durum_kodu, self.bekle_sn = neden, durum_kodu, bekle_sn
        kod = f" (HTTP {durum_kodu})" if durum_kodu else ""
        bekle = f"; en az {bekle_sn} sn sonra yeniden deneyin" if bekle_sn and bekle_yaz else ""
        super().__init__(f"erişim sınırı: {neden}{kod}; {yineleme or 'istek yinelenmedi'}{bekle}")


class KaynakHatasi(KararHatasi):
    """Kaynak, iyi biçimli bir hata zarfı döndürdü (işlem başarısız). Yineleme yok."""


class AgHatasi(KararHatasi):
    """Ağ hatası. Zaman aşımı ve kopan bağlantı bir kez yeniden denenir; DNS, TLS, reddedilen bağlantı ve izinli
    olmayan adres yinelenmez."""


class ZamanAsimiHatasi(AgHatasi):
    """Zaman aşımı (ag.Erisim bir kez yeniden dener)."""


class BaglantiKoptuHatasi(AgHatasi):
    """Bağlantı koptu: sunucu yanıtsız kapattı (RemoteDisconnected), bağlantı sıfırlandı/kesildi ya da yanıt yarım
    kaldı (ag.Erisim bir kez yeniden dener)."""


class CozumHatasi(KararHatasi):
    """Mevzuat adı ya da numarası tek bir kayda çözülemedi (bulunamadı ya da birden çok aday). Ağ hatası değildir;
    `adaylar` (kimlik, ad, Resmî Gazete tarihi) üçlülerini taşır. Otomatik seçim yapılmaz."""

    def __init__(self, ileti: str, adaylar: tuple = ()):
        self.adaylar = tuple(adaylar)
        super().__init__(ileti)
