"""Mevzuat istemcisi (kaynak: mevzuat.gov.tr; yalnız standart kütüphane).

Kısa kullanım:
    from hukukkit.mevzuat import MevzuatIstemcisi, kart_uret
    from hukukkit.karar import Onbellek, onbellek_klasoru, atif_listesi
    istemci = MevzuatIstemcisi(Onbellek(onbellek_klasoru()))
    sonuc = istemci.madde_getir("1.5.<no>", "<madde>")        # kimlik, numara, kısaltma ya da tam ad
    sonuc.bulundu, sonuc.ilk_satir                              # doğrulama için: madde var mı, ilk satırı
    kart = kart_uret(istemci, "<tam kanun adı>", "<madde>")
    print(atif_listesi([kart]).metin())

Kaynak belgelenmemiş iç uçlar kullanır; kullanım koşulu metni bulunamamıştır. İstemci hız sınırına uyar, erişim sınırında
durur (yineleme yok). Tam metin önce HTML'den, olmazsa resmî PDF'ten alınır (kartta `yol`). Kart, resmî metinle (PDF,
Resmî Gazete) elle karşılaştırmanın yerini tutmaz.
"""
from .ayristir import ayristir, madde_notlari
from .istemci import MevzuatIstemcisi, TertipteYok, sade, tur_kodu
from .kart import MevzuatKarti, kart_hatadan, kart_sonuctan, kart_uret
from .kayit import kisaltma_coz, tertip_adaylari
from .kopru import KopruKarti, kopru_uret
from .pdf import pdf_ayristir, pdf_metni
from .tipler import (KAYNAK_ADI, TUR_KODLARI, AramaKaydi, AramaSonucu, Belge, BelgeKunyesi, Fikra, Kimlik, Madde,
                     MaddeAnahtari, MaddeSonucu, Not, NotSinifi, TabloSatiri, madde_ilk_satiri)

__all__ = [
    "AramaKaydi", "AramaSonucu", "Belge", "BelgeKunyesi", "Fikra", "KAYNAK_ADI", "Kimlik", "KopruKarti", "Madde",
    "MaddeAnahtari", "MaddeSonucu", "MevzuatIstemcisi", "MevzuatKarti", "Not", "NotSinifi", "TUR_KODLARI",
    "TabloSatiri", "TertipteYok", "ayristir", "kart_hatadan", "kart_sonuctan", "kart_uret", "kisaltma_coz",
    "kopru_uret", "madde_ilk_satiri", "madde_notlari", "pdf_ayristir", "pdf_metni", "sade", "tertip_adaylari",
    "tur_kodu",
]
