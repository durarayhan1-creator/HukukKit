"""Yargı kararı istemcisi (kaynaklar: Bedesten, UYAP Emsal, Danıştay Karar Arama, Anayasa Mahkemesi Kararlar Bilgi Bankası).

Kısa kullanım:
    from hukukkit.karar import istemci_kur, Onbellek, onbellek_klasoru, kartlar_uret, atif_listesi
    istemci = istemci_kur(Onbellek(onbellek_klasoru()))
    sonuc = istemci.ara("kira tespit davası", mahkeme=["yargitay"])
    kartlar = kartlar_uret(istemci, sonuc, "kira tespit davası", oku=1)
    print(atif_listesi(kartlar).metin())

Kaynak belgelenmemiş bir uçtur; kullanım koşulları teyit edilmemiştir. İstemci hız sınırına uyar ve erişim
sınırında durur (429'da kaynak başına 10 dakikada bir kez beklenir; bkz. hukukkit.ag). Çıktılar resmî kaynaktan elle doğrulamanın yerini tutmaz.
"""
from .anayasa import AnayasaIstemcisi
from .arama import KararIstemcisi, istemci_kur, rrf_birlestir
from .emsal import DanistayIstemcisi, EmsalIstemcisi
from .atif import AtifListesi, atif_listesi
from .hatalar import AgHatasi, ErisimSiniriHatasi, KararHatasi, KaynakHatasi, SorguReddedildi
from .hizmet import kart_getir, kartlar_uret
from .istemci import BedestenIstemcisi, kaynaklari_coz, mahkeme_coz
from .kart import kart_hatadan, kart_kunyeden, kart_metinden, kunye_makullugu, kunye_metinle_uyum, kunye_metni
from .onbellek import Onbellek, onbellek_klasoru
from .siralama import sirala
from .tipler import (AYM_TURLERI, KAYNAK_ADI, KAYNAK_AYM, MAHKEME_KODLARI, MAHKEME_TURLERI, SITE_TURLERI, AramaOgesi, AramaSonucu,
                     Durum, KararMetni, Kart, Kunye)

__all__ = [
    "AYM_TURLERI", "AnayasaIstemcisi", "DanistayIstemcisi", "EmsalIstemcisi", "SITE_TURLERI", "kaynaklari_coz", "KAYNAK_AYM", "KararIstemcisi", "MAHKEME_KODLARI", "istemci_kur",
    "kunye_makullugu", "mahkeme_coz", "rrf_birlestir",
    "AgHatasi", "AramaOgesi", "AramaSonucu", "AtifListesi", "BedestenIstemcisi", "Durum", "ErisimSiniriHatasi",
    "KAYNAK_ADI", "KararHatasi", "KararMetni", "Kart", "KaynakHatasi", "Kunye", "MAHKEME_TURLERI", "Onbellek",
    "SorguReddedildi", "atif_listesi", "kart_getir", "kart_hatadan", "kart_kunyeden", "kart_metinden", "kartlar_uret",
    "kunye_metinle_uyum", "kunye_metni", "onbellek_klasoru", "sirala",
]
