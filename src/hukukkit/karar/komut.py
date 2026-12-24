"""Yargı kararı arama, karar metni getirme ve atıf listesi üretme.

  ara            SORGU [--sorgu EK_SORGU ...] [--mahkeme TÜR,...] [--adet N] [--sirala alaka_tarih|alaka|tarih] [--oku N]
                 [--tarih-bas GG.AA.YYYY] [--tarih-bit GG.AA.YYYY] [--daire AD] [--esas YYYY/N] [--karar YYYY/N]
  ara            --dosya KAYIT   (kaydedilmiş karararama.yargitay.gov.tr sonuç listesi -> künye kartları; AĞSIZ)
  getir          KARAR_KİMLİĞİ [--esas YYYY/N] [--karar YYYY/N] [--tarih GG.AA.YYYY] [--mahkeme-adi AD] [--metin]
  getir          --dosya KAYIT [--metin]   (kaydedilmiş karar sayfası -> metin ve künye; AĞSIZ)
  atif-listesi   [KARTLAR.json ...]   (dosya verilmezse ya da "-" ise standart girdiden okur; karar ve mevzuat kartları)
  onbellek temizle [--suresi-dolan]   (saklanan arama sonuçlarını, karar metinlerini, künyeleri ve mevzuat girdilerini siler)

Kaynaklar: bedesten.adalet.gov.tr (Adalet Bakanlığı UYAP Mevzuat ve İçtihat arka ucu; UYAP Emsal ve Danıştay Karar
Arama görünümleri de yalnız bedesten.adalet.gov.tr/emsal-karar ucuna istek atar) ve kararlarbilgibankasi.anayasa.gov.tr
(Anayasa Mahkemesi: bireysel başvuru, norm denetimi). Hepsi BELGELENMEMİŞ uçlardır; kullanım koşulları teyit edilmemiştir. İstekler arasında en az 1 sn
beklenir. Zaman aşımında ve kopan bağlantıda bir yeniden deneme yapılır. 429'da kaynak başına 10 dakikada bir kez
Retry-After (yoksa 2 dk, en çok 5 dk) beklenip devam edilir; ikinci 429'da kaynak ERİŞİLEMEDİ. Öteki erişim sınırı ya da
engel belirtisinde (403, CAPTCHA, HTML ya da bozuk yanıt) İSTEK YİNELENMEZ, kaynak bir süre kapatılır; doğrulama (CAPTCHA) istenirse kart "doğrulama gerekiyor" der. CAPTCHA isteyen belge indirme uçları çağrılmaz; sitelerin CAPTCHA korumalı arama sayfası adımı da çağrılmaz.
Mahkeme türleri: yargitay, danistay, istinaf, yerel, kyb (Bedesten), uyap_emsal (UYAP Emsal görünümü), danistay_ka
(Danıştay Karar Arama görünümü), yargitay_site (Yargıtay Karar Arama sitesi, kendi arka ucu
karararama-services.yargitay.gov.tr; Bedesten'den ayrı seçilir), aym_bb (Anayasa Mahkemesi bireysel başvuru), aym_norm (norm denetimi).
Takma adlar: emsal (istinaf + yerel), uyap (uyap_emsal), karararama (danistay_ka), aym ve bireysel (aym_bb), norm (aym_norm),
hepsi. Verilmezse Bedesten türleri.

Arama: her kaynakta önce tırnaklı ifade (tırnak yazılmasa da bütün sözcük dizisi); kaynak başına 10'dan az sonuçta VE
(bütün sözcükler zorunlu) ek sorgusu; VEYA yok. AND/OR/NOT yazılırsa sorgu olduğu gibi gönderilir. Kaynak listesi
başına en çok --adet sonuç (varsayılan 50). Varsayılan sıralama alaka_tarih: kademe, alaka sınıfı, ALAKALI içinde karar tarihi (yeni→eski; aynı tarihte
kaynağın sunucu sırası). "En yeni" ayrı bloktur, kademe bloklarından sonra (yalnız tırnaklı ifade, tarih azalan, en
çok 5). Alaka kaynak başına en çok 10 (AYM'de toplam 30) adayın tam metninde yerel
ölçütle ölçülür.
Kol (--kol hukuk|ceza|idare|vergi|otomatik) kaynağı seçer; kararın dairesi künyeden okunur, kol dışı daire elenir,
yerel mahkeme kararı yalnız --yerel ile. Çıktı kademelere bölünür (İçtihadı Birleştirme, genel kurullar, daireler,
BAM/BİM, AYM ayrı blok sonda); kartta karar sonucu (hüküm bölümünden), --karsi-gorus ile karşı görüş bloğu, içtihat izi.
AYM'de tarih sıralı arama yok; en yeni karar garanti edilmez.
Liste: yalnız ALAKALI kartlar; KISMEN ve ALAKA DOĞRULANMADI "özet:" satırında sayılır.
Metin çıktısı 30.000 karakteri aşarsa kartlar kısalır ve --sayfa N ile sayfalanır. Her kartta bulma kademesi, gönderilen
sorgu ve alaka sınıfı yazılır.

Durumlar: OKUNDU (tam metin alındı ve künye metinle uyuşuyor), YALNIZ_KÜNYE (metin okunmadı ya da künye metinde
doğrulanamadı), ERİŞİLEMEDİ. OKUNDU dahil hiçbir durum resmî kaynaktan elle doğrulamanın yerini tutmaz.

Çıkış kodu: 0 başarılı, 1 erişilemedi (en az bir kayıt), 2 kullanım ya da sorgu hatası.
"""
from __future__ import annotations

import argparse
import dataclasses
import json
import os
import sys
import time
from pathlib import Path

from ..arg import Ayristirici
from ..ayar import AyarHatasi
from .atif import atif_listesi, kart_sozlukten
from .hatalar import KararHatasi, SorguReddedildi
from .hizmet import EN_COK_OKU, ictihat_izi_ozeti, kart_getir, kartlar_uret, karsi_gorus_ara
from .arama import KararIstemcisi, istemci_kur
from .istemci import EN_AZ_BEKLEME, EN_COK_SAYFA_BOYU, SIRALAMALAR, VARSAYILAN_BEKLEME, VARSAYILAN_SAYFA_BOYU, VARSAYILAN_SIRALAMA
from .kart import kunye_metni
from .onbellek import Onbellek, onbellek_klasoru
from .cikti import CIKTI_SINIRI, devam_notu, kunye_kisalt, sayfa_denetle, sayfalara_bol
from .pencere import EN_COK_ALAKA_METIN, EN_COK_BUTCE, VARSAYILAN_ALAKA_METIN, VARSAYILAN_BUTCE
from . import kayit
from .kol import KOLLAR
from .tipler import KAYNAK_ADI, MAHKEME_KODLARI, Durum, Kart, Kunye, zaman_iso

BEKLEME_ORTAM = "HUKUKKIT_KARAR_BEKLEME"
_SIRALAMA_ADI = {"alaka_tarih": "alaka_tarih (kademe, alaka sınıfı, ALAKALI içinde tarih yeni→eski, kaynağın sunucu sırası)",
                 "alaka": "alaka (sunucu sırası; birden çok listede birleşik sıra)",
                 "tarih": "tarih (sunucuda tarih sırası, yeni→eski)"}


class _KullanimHatasi(Exception):
    pass


# ------------------------------------------------------------------ argümanlar
def _ag_secenekleri() -> argparse.ArgumentParser:
    ortak = argparse.ArgumentParser(add_help=False)
    ortak.add_argument("--bekleme", metavar="SN", help=f"istekler arası bekleme, saniye (varsayılan {VARSAYILAN_BEKLEME:g}; "
                       f"{EN_AZ_BEKLEME:g} sn'nin altına inmez; ya da {BEKLEME_ORTAM})")
    ortak.add_argument("--onbellek", metavar="KLASÖR", type=Path,
                       help="önbellek klasörü (ya da HUKUKKIT_ONBELLEK / ayar dosyası; verilmezse kullanıcı önbellek klasörü)")
    ortak.add_argument("--onbellek-yok", action="store_true",
                       help="yanıt önbelleğini okuma ve yazma (hız sınırı ve engel durumu yine tutulur)")
    return ortak


def _ayristirici(prog: str) -> Ayristirici:
    ap = Ayristirici(prog=prog, description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    alt = ap.add_subparsers(dest="komut", required=True, title="komutlar", parser_class=Ayristirici)
    ortak = _ag_secenekleri()
    turler = ", ".join(MAHKEME_KODLARI)

    a = alt.add_parser("ara", parents=[ortak], help="karar ara (yalnız künye; --oku ile ilk N kararın metni de alınır)")
    a.add_argument("sorgu", nargs="?", default="", help='aranacak ifade (tam ifade için çift tırnak: \'"kira tespiti"\')')
    a.add_argument("--sorgu", dest="ek_sorgular", action="append", metavar="EK_SORGU",
                   help="ek sorgu (yinelenebilir); her sorgu ayrı aranır, listeler dönüşümlü birleşir (her listenin 1. sonucu, "
                   "sonra 2. sonucu …) ve tekilleşir")
    a.add_argument("--mahkeme", metavar="TÜR[,TÜR]", help=f"mahkeme türleri, virgülle ({turler}); verilirse kaynak "
                   "seçimini kol yerine bu belirler")
    a.add_argument("--kol", choices=list(KOLLAR), default="otomatik",
                   help="hukuk | ceza | idare | vergi | otomatik (varsayılan): kaynak seçimi, kol dışı daire elemesi ve "
                        "kademe sırası; otomatikte usul kanunu ve dava türü sözcüklerinden sınıflanır, emin değilse "
                        "bütün kollar aranır")
    a.add_argument("--yerel", action="store_true",
                   help="yerel (birinci derece) mahkeme kararlarını da ara ve listede tut (varsayılan: aranmaz)")
    a.add_argument("--karsi-gorus", action="store_true",
                   help="karşı görüş sorgusu: aynı konuda ters sonuç/ret terimleriyle ikinci arama; sonuçlar "
                        "\"karşı görüş\" etiketiyle ayrı blok (aynı kol, kademe ve alaka kuralları)")
    a.add_argument("--alaka-denetimi", action="store_true",
                   help="alaka ve tarih sıralamalarında da metin okuyup alaka sınıfı ver (varsayılan: bu modlarda "
                        "metin okunmaz, sonuçlar ALAKA DOĞRULANMADI)")
    a.add_argument("--zenginlestir", action="store_true",
                   help="sözlükteki ilgili/eş anlamlı terimleri ek sorgu olarak ekle (kaynak elemez)")
    a.add_argument("--tarih-bas", metavar="GG.AA.YYYY", help="karar tarihi alt sınırı (dahil)")
    a.add_argument("--tarih-bit", metavar="GG.AA.YYYY", help="karar tarihi üst sınırı (dahil)")
    a.add_argument("--sayfa", type=int, default=1, metavar="N",
                   help="sonuç (çıktı) sayfası, varsayılan 1: metin çıktısı 30.000 karakteri aşarsa kartlar kısalır ve "
                        "sayfalanır (\"devamı: --sayfa N\")")
    a.add_argument("--kaynak-baslangic", type=int, default=1, metavar="N",
                   help="kaynaklarda başlangıç sonuç sayfası (varsayılan 1; önceki --sayfa anlamı)")
    a.add_argument("--adet", "--sayfa-boyu", dest="adet", type=int, default=VARSAYILAN_SAYFA_BOYU, metavar="N",
                   help=f"kaynak listesi başına sonuç (1-{EN_COK_SAYFA_BOYU}, varsayılan {VARSAYILAN_SAYFA_BOYU})")
    a.add_argument("--sirala", choices=list(SIRALAMALAR), default=VARSAYILAN_SIRALAMA,
                   help="alaka_tarih (varsayılan): kademe, alaka sınıfı, ALAKALI içinde tarih yeni→eski; alaka: sunucu sırası; "
                        "tarih: sunucuda tarih sırası")
    # Geriye uyum: kabul edilip denetlenir, aramaya etkisi yoktur; yardımda gösterilmez.
    for ad, deger_adi in (("--pencere-sayisi", "N"), ("--pencere-k", "K"), ("--kaynak-sayfa-sayisi", "N")):
        a.add_argument(ad, type=int, metavar=deger_adi, help=argparse.SUPPRESS)
    a.add_argument("--alaka-metin-sayisi", type=int, metavar="N",
                   help=f"alaka denetimi: kaynak başına (Bedesten'de mahkeme türü başına) tam metni çekilen en çok aday "
                        f"(0-{EN_COK_ALAKA_METIN}, varsayılan {VARSAYILAN_ALAKA_METIN}; 0 kapatır)")
    a.add_argument("--aym-metin-sayisi", type=int, metavar="N",
                   help=f"alaka denetimi: AYM listesi başına tam metni çekilen en çok aday (0-{EN_COK_ALAKA_METIN}; "
                        "verilmezse --alaka-metin-sayisi)")
    a.add_argument("--sure-butcesi", type=int, metavar="SN",
                   help="toplam çalışma süresi sınırı, sn (varsayılan 0: sınırsız; MCP'de 45); dolunca kısmî sonuç")
    a.add_argument("--devam", action="store_true",
                   help="aynı aramayı önbellekteki aday listesiyle sürdür; sıradaki metin grubunu oku")
    a.add_argument("--metin-kotasi", type=int, metavar="N",
                   help="Yargıtay ve BAM gruplarında arama başına toplam metin kotası (varsayılan 25; devam ile dolar)")
    a.add_argument("--istek-butcesi", type=int, metavar="N",
                   help=f"alaka denetimi metin istekleri için bütçe (1-{EN_COK_BUTCE}, varsayılan {VARSAYILAN_BUTCE}): "
                        "istek sayacı (arama + yenilik + metin) buna ulaşınca metin istenmez; arama ve yenilik "
                        "istekleri bütçeyle kesilmez, ayrıca sayılır")
    a.add_argument("--oku", type=int, default=0, metavar="N",
                   help=f"ilk N kararın tam metnini de al ve künyeyi metinle karşılaştır (en çok {EN_COK_OKU}; her biri ayrı istek)")
    a.add_argument("--daire", metavar="AD", help='daire adı süzgeci, kaynaktaki yazımıyla (ör. "3. Hukuk Dairesi")')
    a.add_argument("--esas", metavar="YYYY/N", help="esas numarası süzgeci")
    a.add_argument("--karar", metavar="YYYY/N", help="karar numarası süzgeci")
    a.add_argument("--dosya", metavar="KAYIT", type=Path,
                   help="kaydedilmiş karararama.yargitay.gov.tr sonuç listesi (.html, .mhtml, .webarchive); ağa çıkılmaz")
    a.add_argument("--json", action="store_true", help="çıktıyı JSON olarak yaz")

    g = alt.add_parser("getir", parents=[ortak], help="kimliği bilinen kararın metnini al ve kartını üret")
    g.add_argument("kimlik", metavar="KARAR_KİMLİĞİ", nargs="?",
                   help="arama sonucundaki karar kimliği (Bedesten belge kimliği, emsal:/danistay-ka: önekli site kimliği ya da "
                        "aym-bb:/aym-nd: önekli AYM kimliği)")
    g.add_argument("--esas", metavar="YYYY/N", help="metinle karşılaştırılacak esas numarası")
    g.add_argument("--karar", metavar="YYYY/N", help="metinle karşılaştırılacak karar numarası")
    g.add_argument("--tarih", metavar="GG.AA.YYYY", help="metinle karşılaştırılacak karar tarihi")
    g.add_argument("--mahkeme-adi", metavar="AD", help="metinle karşılaştırılacak daire/mahkeme adı")
    g.add_argument("--metin", action="store_true", help="karar metnini de yaz")
    g.add_argument("--dosya", metavar="KAYIT", type=Path,
                   help="kaydedilmiş karararama.yargitay.gov.tr karar sayfası (.html, .mhtml, .webarchive); ağa çıkılmaz")
    g.add_argument("--json", action="store_true", help="çıktıyı JSON olarak yaz")

    o = alt.add_parser("onbellek", help="disk önbelleği bakımı (ağ kullanmaz)")
    o_alt = o.add_subparsers(dest="islem", required=True, title="işlemler", parser_class=Ayristirici)
    ot = o_alt.add_parser("temizle", help="saklanan arama sonuçlarını, karar metinlerini ve künyeleri sil")
    ot.add_argument("--suresi-dolan", action="store_true", help="yalnız süresi dolmuş (ya da bozuk) girdileri sil")
    ot.add_argument("--onbellek", metavar="KLASÖR", type=Path,
                    help="önbellek klasörü (ya da HUKUKKIT_ONBELLEK / ayar dosyası; verilmezse kullanıcı önbellek klasörü)")

    t = alt.add_parser("atif-listesi", help="kartlardan iki Markdown bloğu üret (ağ kullanmaz)")
    t.add_argument("dosyalar", nargs="*", metavar="KARTLAR.json",
                   help='"karar ara|getir --json" ya da "mevzuat kart --json" çıktısı; verilmezse ya da "-" ise standart girdi')
    t.add_argument("--json", action="store_true", help="çıktıyı JSON olarak yaz")
    return ap


# ------------------------------------------------------------------ yardımcılar
def _bekleme(deger: str | None) -> float:
    ham = deger if deger is not None else os.environ.get(BEKLEME_ORTAM)
    if ham is None or not str(ham).strip():
        return VARSAYILAN_BEKLEME
    try:
        sn = float(str(ham).strip().replace(",", "."))
    except ValueError:
        raise _KullanimHatasi("bekleme saniye cinsinden sayı olmalı") from None
    if not sn == sn or sn in (float("inf"), float("-inf")):
        raise _KullanimHatasi("bekleme saniye cinsinden sayı olmalı")
    if sn < EN_AZ_BEKLEME:
        print(f"NOT: bekleme {EN_AZ_BEKLEME:g} sn'nin altına inemez; {EN_AZ_BEKLEME:g} sn kullanılıyor.", file=sys.stderr)
    return sn


def _istemci(a, tasiyici, saat, uyu, aym_tasiyici=None) -> KararIstemcisi:
    try:
        kok = onbellek_klasoru(a.onbellek)
    except AyarHatasi as hata:
        raise _KullanimHatasi(str(hata)) from None
    saat = saat or time.time
    return istemci_kur(Onbellek(kok, saat=saat), bekleme=_bekleme(a.bekleme), tasiyici=tasiyici, aym_tasiyici=aym_tasiyici,
                       saat=saat, uyu=uyu or time.sleep, onbellek_kullan=not a.onbellek_yok)


def kart_satirlari(kart: Kart, sira: int | None = None) -> list[str]:
    """Kartın düz metin gösterimi (metin içermez)."""
    bas = f"{sira}. " if sira is not None else ""
    girinti = " " * len(bas) if bas else ""
    satirlar = [f"{bas}{kunye_metni(kart.kunye)}",
                f"{girinti}durum: {kart.durum.value} — {kart.durum_nedeni}"]
    if kart.kunye_uyarisi:
        satirlar.append(f"{girinti}KÜNYE UYARISI: {kart.kunye_uyarisi}")
    if kart.kunye.kesinlesme:
        satirlar.append(f"{girinti}kesinleşme (kaynağın bildirdiği): {kart.kunye.kesinlesme}")
    if kart.pencere:
        satirlar.append(f"{girinti}pencere: {kart.pencere} | pencere içi alaka sırası: {kart.pencere_alaka_sirasi}")
    if kart.kaynak_sayfa:
        satirlar.append(f"{girinti}kaynak sonuç sayfası: {kart.kaynak_sayfa}")
    if kart.kademe_no is not None:
        satirlar.append(f"{girinti}{_kademe_satiri(kart)}")
    if kart.alaka_sinifi:
        gecis = f" | metinde geçiş: {kart.alaka_gecis}" if kart.alaka_gecis is not None else ""
        yeni = " | en yeni bloğu adayı" if kart.yenilik_gecisi else ""
        satirlar.append(f"{girinti}alaka: {kart.alaka_sinifi} — {kart.alaka_notu or '-'}{gecis}{yeni}")
    if kart.neden_bu_sonuc:
        satirlar.append(f"{girinti}neden bu sonuç: {kart.neden_bu_sonuc}")
    satirlar.append(f"{girinti}link: {kart.resmi_link or 'doğrulanamadı'}")
    if kart.kimlik:
        satirlar.append(f"{girinti}kimlik: {kart.kimlik}")
    satirlar.append(f"{girinti}alınma zamanı: {kart.alinma_zamani} | kaynak: {kart.kaynak}")
    return satirlar


def _metin_okundu(kart: Kart) -> str:
    from .kademe import okunan_metin
    return okunan_metin(kart)


def _kademe_satiri(kart: Kart) -> str:
    karsi = " | KARŞI GÖRÜŞ" if kart.karsi_gorus else ""
    ayrinti = f" | ayrıntı: {kart.karar_sonucu_ayrinti}" if kart.karar_sonucu_ayrinti else ""
    if kart.ib_atif:
        karsi += f" | {kart.ib_atif}"
    return (f"kademe: {kart.kademe or '-'} | daire türü: {kart.daire_turu or 'tür belirsiz'} | ana sonuç: "
            f"{kart.karar_sonucu or '-'}{ayrinti} | metin: {_metin_okundu(kart)}{karsi}")


def kisa_kart_satirlari(kart: Kart, sira: int | None = None) -> list[str]:
    """Çıktı sınırında kısa kart: künye, link, alaka sınıfı (kademeli aramada karar sonucu da)."""
    bas = f"{sira}. " if sira is not None else ""
    girinti = " " * len(bas) if bas else ""
    sonuc = f" | ana sonuç: {kart.karar_sonucu}" if kart.karar_sonucu else ""
    karsi = " | KARŞI GÖRÜŞ" if kart.karsi_gorus else ""
    return [f"{bas}{kunye_metni(kart.kunye)}",
            f"{girinti}link: {kart.resmi_link or 'doğrulanamadı'} | alaka: {kart.alaka_sinifi or '-'} | "
            f"durum: {kart.durum.value}{sonuc}{karsi}"]


def _baslikli(bloklar: list[list[str]], kartlar: list[Kart], bas: int, son: int,
              en_yeni: frozenset = frozenset()) -> list[str]:
    """Kartlar [bas, son) dilimi; kademe değişen yerde ve dilimin başında kademe başlığı (sayfa ortasında başlayan
    kademede "(devam)") araya girer. Kademesiz kartlarda (kol verilmemiş arama) başlık yoktur."""
    from .kademe import EN_YENI_BASLIK, baslik_satiri
    satirlar: list[str] = []
    for i in range(bas, son):
        no, karsi = kartlar[i].kademe_no, kartlar[i].karsi_gorus
        onceki = kartlar[i - 1] if i > 0 else None
        if kartlar[i].kimlik in en_yeni:
            if i == bas or onceki.kimlik not in en_yeni:
                satirlar.append(f"=== {EN_YENI_BASLIK} ===")
            satirlar.extend(bloklar[i])
            continue
        if karsi and (i == bas or not onceki.karsi_gorus):
            devam = i == bas and onceki is not None and onceki.karsi_gorus
            satirlar.append(f"### KARŞI GÖRÜŞ{' (devam)' if devam else ''} — aynı konuda ters sonuç/ret terimiyle ayrı "
                            "arama; değerlendirme değildir ###")
        if no is not None and (i == bas or onceki.kademe_no != no or onceki.karsi_gorus != karsi):
            devam = i == bas and onceki is not None and onceki.kademe_no == no and onceki.karsi_gorus == karsi
            satirlar.append(baslik_satiri(no, devam))
        satirlar.extend(bloklar[i])
    return satirlar


def metin_sayfasi(ust: list[str], kartlar: list[Kart], sayfa: int, sinir: int = CIKTI_SINIRI,
                  en_yeni: frozenset = frozenset()) -> str:
    """Metin çıktısı en çok `sinir` karakter: aşarsa kısa kart, yine aşarsa sonuç sayfaları (--sayfa N)."""
    if not kartlar and sayfa > 1:
        raise _KullanimHatasi(sayfa_denetle(sayfa, 1, 0, "--sayfa"))
    tam_bloklar = [kart_satirlari(k, i) for i, k in enumerate(kartlar, 1)]
    tam = "\n".join(ust + (["sonuç yok"] if not kartlar else []) + _baslikli(tam_bloklar, kartlar, 0, len(kartlar), en_yeni))
    if sayfa == 1 and len(tam) <= sinir:
        return tam
    kisa = [kisa_kart_satirlari(kunye_kisalt(k), i) for i, k in enumerate(kartlar, 1)]

    def metin(bas: int, son: int, no: int, toplam: int) -> str:
        notlar = [f"çıktı: {sinir} karakter sınırı aşıldı; kartlar kısaltıldı (künye + link + alaka sınıfı); "
                  f"sonuç sayfası {no}/{toplam} (kart {bas + 1}-{son} / {len(kartlar)}); tam kart için --json"]
        devam = devam_notu(no, toplam, "--sayfa ")
        return "\n".join(ust + notlar + _baslikli(kisa, kartlar, bas, son, en_yeni) + ([devam] if devam else []))

    dilimler = sayfalara_bol(len(kartlar), lambda b, s_: len(metin(b, s_, 10 ** 6, 10 ** 6)), sinir)
    hata = sayfa_denetle(sayfa, len(dilimler), len(kartlar), "--sayfa")
    if hata:
        raise _KullanimHatasi(hata)
    bas, son = dilimler[sayfa - 1]
    return metin(bas, son, sayfa, len(dilimler))


def _json_yaz(nesne) -> None:
    print(json.dumps(nesne, ensure_ascii=False, indent=2))


def _erisilemedi(hata: KararHatasi, json_mi: bool) -> int:
    """Aramanın kendisi başarısız: künye yok, yalnız durum bildirilir."""
    if json_mi:
        _json_yaz({"kaynak": KAYNAK_ADI, "durum": Durum.ERISILEMEDI.value, "durum_nedeni": str(hata), "kartlar": []})
    print(f"{Durum.ERISILEMEDI.value}: {hata}", file=sys.stderr)
    return 1


# ------------------------------------------------------------------ komutlar
def liste_satiri(ozet: dict) -> str:
    """Bir kaynak listesinin kademe özeti (düz metin)."""
    denenen = " -> ".join(ozet.get("denenen") or []) or "-"
    toplam = ozet.get("toplam")
    return (f"{ozet.get('ad')}: {ozet.get('durum')} | denenen kademeler: {denenen} | bulma kademesi: "
            f"{ozet.get('kademe') or '-'} | gönderilen sorgu: {ozet.get('gonderilen_sorgu') or '-'} | "
            f"toplam: {'bilinmiyor' if toplam is None else toplam}")


def pencere_satirlari(ozet: dict) -> list[str]:
    """Pencereli listede pencere başına durum satırları."""
    satirlar = []
    for p in ozet.get("pencereler") or []:
        toplam = "bilinmiyor" if p.get("toplam") is None else p["toplam"]
        satirlar.append(f"  pencere {p['pencere']}: {p['durum']} | alınan: {p['sonuc']} (K={ozet.get('pencere_k')}) | "
                        f"toplam: {toplam}")
    return satirlar


def sayfa_satirlari(ozet: dict) -> list[str]:
    """Sayfalı listede (UYAP Emsal, Danıştay KA, AYM) sayfa başına durum satırları ve liste istek sayısı."""
    satirlar = []
    for p in ozet.get("sayfalar") or []:
        toplam = "bilinmiyor" if p.get("toplam") is None else p["toplam"]
        satirlar.append(f"  sayfa {p['sayfa']}: {p['durum']} | alınan: {p.get('sonuc', 0)} | toplam: {toplam}")
    if ozet.get("sayfalar"):
        satirlar.append(f"  tekil sonuç: {ozet.get('tekil_sonuc', 0)} | bu listenin istek sayısı: {ozet.get('istek_sayisi', 0)}")
    return satirlar


def kol_satirlari(kol: dict | None) -> list[str]:
    """Kol kararı ve eleme sayıları (düz metin)."""
    if not kol:
        return []
    return [f"{kol.get('not')} | kaynaklar: {', '.join(kol.get('kaynaklar') or [])} | kol dışı elenen: "
            f"{kol.get('elenen_kol_disi', 0)} | yerel elenen: {kol.get('elenen_yerel', 0)} | tür belirsiz: "
            f"{kol.get('tur_belirsiz', 0)} | eleme: {kol.get('eleme')}"]


def karsi_satirlari(karsi: dict | None) -> list[str]:
    if not karsi:
        return []
    if karsi.get("durum") in ("ERİŞİLEMEDİ", "UYGULANMADI"):
        return [f"karşı görüş sorgusu: {karsi['durum']} — {karsi.get('neden')}"]
    return [f"karşı görüş sorgusu: {karsi.get('durum')} | terimler: {', '.join(karsi.get('terimler') or [])} | "
            f"sonuç: {karsi.get('sonuc', 0)} ({karsi.get('tekrar_notu') or '-'}) | "
            f"en yeni ALAKALI: {karsi.get('en_yeni_alakali_tarih') or 'yok'} | istek: {karsi.get('istek', 0)}"]


def iz_satirlari(iz: dict | None) -> list[str]:
    if not iz:
        return []
    if not iz.get("seriler"):
        return ["içtihat izi: aynı daireden birden çok ALAKALI/KISMEN karar yok"]
    satirlar = [f"içtihat izi ({iz.get('not')}): {iz.get('seri_sayisi')} seri, {iz.get('uyari_sayisi')} uyarı"]
    for s in iz["seriler"]:
        satirlar.append(f"  {s['satir']}")
        satirlar.extend(f"    UYARI: {u}" for u in s["uyarilar"])
    return satirlar


def alaka_satirlari(alaka: dict) -> list[str]:
    """Alaka özeti: en yeni ALAKALI karar tarihi, sınıf sayıları, metin denetimi dökümü."""
    if not alaka:
        return []
    sayim = alaka.get("siniflar") or {}
    satirlar = [f"en yeni ALAKALI karar tarihi: {alaka.get('en_yeni_alakali_tarih') or 'yok'} | "
                + " | ".join(f"{k}: {v}" for k, v in sayim.items())
                + f" | okunan metin: {alaka.get('okunan_metin', 0)}, alakalı: {alaka.get('okunan_alakali', 0)}"]
    if alaka.get("kismi"):
        satirlar.insert(0, alaka["kismi"]["not"])
    if alaka.get("devam_notu"):
        satirlar.append(alaka["devam_notu"])
    for d in alaka.get("metin_denetimi") or []:
        satirlar.append(f"  alaka denetimi {d.get('ad')}: aday {d.get('aday')} | metni çekilen {d.get('cekilen')} "
                        f"(en çok {d.get('en_cok')}) | okunan {d.get('okunan')} | alakalı {d.get('alakali', 0)} | "
                        f"istek {d.get('istek')} | {d.get('durum')}")
    return satirlar


def _ara(a, tasiyici, saat, uyu, aym_tasiyici=None) -> int:
    if a.sayfa < 1:
        raise _KullanimHatasi("--sayfa 1 ya da daha büyük olmalı")
    if a.dosya is not None:
        if a.sorgu or a.ek_sorgular or a.mahkeme:
            raise _KullanimHatasi("--dosya ile sorgu ve --mahkeme birlikte verilmez (kayıt ağsız okunur)")
        return _ara_dosya(a, saat)
    if a.oku < 0 or a.oku > EN_COK_OKU:
        raise _KullanimHatasi(f"--oku 0 ile {EN_COK_OKU} arasında olmalı")
    turler = [t for t in a.mahkeme.split(",") if t.strip()] if a.mahkeme is not None else None
    istemci = _istemci(a, tasiyici, saat, uyu, aym_tasiyici)
    try:
        sonuc = istemci.ara(a.sorgu, sorgular=a.ek_sorgular, mahkeme=turler, adet=a.adet, siralama=a.sirala,
                            tarih_bas=a.tarih_bas, tarih_bit=a.tarih_bit, sayfa=a.kaynak_baslangic, daire=a.daire,
                            esas=a.esas, karar=a.karar, pencere_sayisi=a.pencere_sayisi, pencere_k=a.pencere_k,
                            kaynak_sayfa_sayisi=a.kaynak_sayfa_sayisi, alaka_metin_sayisi=a.alaka_metin_sayisi,
                            aym_metin_sayisi=a.aym_metin_sayisi,
                            istek_butcesi=a.istek_butcesi, kol=a.kol, yerel=a.yerel, zenginlestir=a.zenginlestir,
                            sure_butcesi=a.sure_butcesi, devam=a.devam, metin_kotasi=a.metin_kotasi,
                            alaka_denetimi=a.alaka_denetimi)
    except SorguReddedildi as hata:
        raise _KullanimHatasi(str(hata)) from None
    except KararHatasi as hata:
        return _erisilemedi(hata, a.json)
    kartlar = kartlar_uret(istemci, sonuc, a.sorgu, a.oku)
    karsi = None
    if a.karsi_gorus:
        try:
            karsi_sonuc, karsi = karsi_gorus_ara(
                istemci, sonuc, a.sorgu, a.kol, mahkeme=turler, adet=a.adet, siralama=a.sirala,
                tarih_bas=a.tarih_bas, tarih_bit=a.tarih_bit, sayfa=a.kaynak_baslangic,
                pencere_sayisi=a.pencere_sayisi, pencere_k=a.pencere_k, kaynak_sayfa_sayisi=a.kaynak_sayfa_sayisi,
                alaka_metin_sayisi=a.alaka_metin_sayisi, aym_metin_sayisi=a.aym_metin_sayisi,
                istek_butcesi=a.istek_butcesi, yerel=a.yerel, alaka_denetimi=a.alaka_denetimi,
                sure_butcesi=a.sure_butcesi, devam=a.devam, metin_kotasi=a.metin_kotasi)
        except SorguReddedildi as hata:
            raise _KullanimHatasi(str(hata)) from None
        except KararHatasi as hata:
            karsi_sonuc, karsi = None, {"durum": "ERİŞİLEMEDİ", "neden": " ".join(str(hata).split())}
        if karsi_sonuc is not None:
            kartlar = kartlar + kartlar_uret(istemci, karsi_sonuc, a.sorgu, 0)
            sonuc = dataclasses.replace(sonuc, uyarilar=sonuc.uyarilar + tuple(
                f"karşı görüş: {u}" for u in karsi_sonuc.uyarilar))
    iz = ictihat_izi_ozeti(kartlar) if sonuc.kol is not None else None
    alaka = sonuc.alaka or {}
    # Gösterim (MCP ile aynı süzgeç): KISMEN kartı gösterilmez, yalnız sayılır. Komut satırında ALAKA
    # DOĞRULANMADI kartlar eskisi gibi listelenir (MCP'deki dogrulanmadi=true karşılığı). En yeni bloğu sonda.
    from ..mcp.araclar import EN_COK_KADEME_ADET, kart_suz
    kartlar, gosterim = kart_suz(kartlar, True, EN_COK_KADEME_ADET, kol_aramasi=sonuc.kol is not None,
                                 en_yeni=alaka.get("en_yeni") if isinstance(alaka.get("en_yeni"), dict) else None,
                                 elenen=alaka.get("elenen_metinsiz"))
    en_yeni_ek = gosterim.pop("_ek_kimlik")
    gosterim.pop("_blok")
    if a.json:
        _json_yaz({"kaynak": sonuc.kaynak, "siralama": sonuc.siralama, "sayfa": sonuc.sayfa, "adet": sonuc.sayfa_boyu,
                   "toplam_bildirilen": sonuc.toplam_bildirilen, "onbellekten": sonuc.onbellekten,
                   "arama_istek_sayisi": sonuc.istek_sayisi, "toplam_istek_sayisi": istemci.istek_sayisi,
                   "alinma_zamani": sonuc.alinma_zamani, "en_yeni_alakali_tarih": alaka.get("en_yeni_alakali_tarih"),
                   "alaka": alaka, "kol": sonuc.kol, "karsi_gorus": karsi, "ictihat_izi": iz,
                   "listeler": list(sonuc.listeler), "ozet_satiri": gosterim["ozet_satiri"],
                   "en_yeni_blok": [k.kimlik for k in kartlar if k.kimlik in en_yeni_ek],
                   "uyarilar": list(sonuc.uyarilar), "kartlar": [k.sozluk() for k in kartlar]})
    else:
        toplam = "bilinmiyor" if sonuc.toplam_bildirilen is None else f"{sonuc.toplam_bildirilen} (doğrulanmamış)"
        ust = [f"kaynak: {sonuc.kaynak} | sıralama: {_SIRALAMA_ADI[sonuc.siralama]} | kaynak başlangıç sayfası "
               f"{sonuc.sayfa} | sonuç: {len(kartlar)} | sunucunun bildirdiği toplam: {toplam} | "
               f"önbellekten: {'evet' if sonuc.onbellekten else 'hayır'}"]
        for ozet in sonuc.listeler:
            ust.append(liste_satiri(ozet))
            if ozet.get("ek_kademe"):
                ust.append(f"  ek kademe: {ozet['ek_kademe']} ({ozet.get('ek_sorgu') or '-'}) | eklenen: "
                           f"{ozet.get('ek_eklenen', 0)}")
            if ozet.get("en_yeni"):
                y = ozet["en_yeni"]
                ust.append(f"  en yeni bloğu: {y.get('durum')} | {y.get('yontem') or '-'} | aday: {y.get('sonuc', 0)} | "
                           f"istek: {y.get('istek', 0)}" + (f" | neden: {y['neden']}" if y.get("neden") else ""))
        ust.append(f"istek sayısı: arama {sonuc.istek_sayisi}, toplam {istemci.istek_sayisi} (karar metni istekleri dahil)")
        ust.extend(kol_satirlari(sonuc.kol))
        ust.extend(karsi_satirlari(karsi) + iz_satirlari(iz))
        ust.extend(alaka_satirlari(alaka))
        ust.append(f"özet: {gosterim['ozet_satiri']}")
        print(metin_sayfasi(ust, kartlar, a.sayfa, en_yeni=en_yeni_ek))
    for uyari in sonuc.uyarilar:
        print(f"UYARI: {uyari}", file=sys.stderr)
    erisilemedi = any(k.durum is Durum.ERISILEMEDI for k in kartlar) or any("ERİŞİLEMEDİ" in u for u in sonuc.uyarilar)
    return 1 if erisilemedi else 0


def _kayit_oku(okuyucu, yol: Path):
    try:
        return okuyucu(Path(yol).expanduser())
    except kayit.YerelDosyaHatasi as hata:
        raise _KullanimHatasi(f"--dosya: {hata}") from None


def _ara_dosya(a, saat) -> int:
    """Kaydedilmiş Yargıtay Karar Arama sonuç listesi: ağ istemcisi kurulmaz."""
    liste = _kayit_oku(kayit.sonuc_listesi_oku, a.dosya)
    alinma = zaman_iso((saat or time.time)())
    if liste.dogrulama_sayfasi or liste.hata_sayfasi:
        if a.json:
            _json_yaz({"kaynak": kayit.KAYNAK_KAYIT, "durum": Durum.ERISILEMEDI.value, "durum_nedeni": liste.neden,
                       "kartlar": []})
        print(f"{Durum.ERISILEMEDI.value}: {liste.neden}", file=sys.stderr)
        return 1
    kartlar = kayit.liste_kartlari(liste, alinma)
    if a.json:
        _json_yaz({"kaynak": kayit.KAYNAK_KAYIT, "toplam_bildirilen": liste.toplam_bildirilen, "siralama": liste.siralama,
                   "arama_istek_sayisi": 0, "alinma_zamani": alinma, "dosya_ozeti": liste.ozet,
                   "notlar": list(liste.notlar), "kartlar": [k.sozluk() for k in kartlar]})
    else:
        toplam = "bilinmiyor" if liste.toplam_bildirilen is None else f"{liste.toplam_bildirilen} (doğrulanmamış)"
        ust = [f"kaynak: {kayit.KAYNAK_KAYIT} | sonuç: {len(kartlar)} | sitenin bildirdiği toplam: {toplam} | "
               f"dosya özeti (sha256, ilk 16): {liste.ozet} | istek sayısı: 0"]
        ust.extend(f"not: {n}" for n in liste.notlar)
        print(metin_sayfasi(ust, kartlar, a.sayfa))
    return 0


def _getir_dosya(a, saat) -> int:
    karar = _kayit_oku(kayit.karar_sayfasi_oku, a.dosya)
    kart = kayit.karardan_kart(karar, zaman_iso((saat or time.time)()))
    metin = karar.metin if a.metin else None
    if a.json:
        cikti = {"kart": kart.sozluk()}
        if a.metin:
            cikti["metin"] = metin
        _json_yaz(cikti)
    else:
        print("\n".join(kart_satirlari(kart)))
        if a.metin:
            print()
            print(metin if metin else "(karar metni yok)")
    return 1 if kart.durum is Durum.ERISILEMEDI else 0


def _getir(a, tasiyici, saat, uyu, aym_tasiyici=None) -> int:
    if a.dosya is not None:
        if a.kimlik or any(v for v in (a.esas, a.karar, a.tarih, a.mahkeme_adi)):
            raise _KullanimHatasi("--dosya ile KARAR_KİMLİĞİ ve künye seçenekleri birlikte verilmez")
        return _getir_dosya(a, saat)
    if not a.kimlik:
        raise _KullanimHatasi("KARAR_KİMLİĞİ ya da --dosya gerekli")
    kunye = None
    if any(v for v in (a.esas, a.karar, a.tarih, a.mahkeme_adi)):
        kunye = Kunye(a.mahkeme_adi, a.esas, a.karar, a.tarih)
    istemci = _istemci(a, tasiyici, saat, uyu, aym_tasiyici)
    try:
        kart, karar = kart_getir(istemci, a.kimlik, kunye)
    except SorguReddedildi as hata:
        raise _KullanimHatasi(str(hata)) from None
    metin = karar.metin if (a.metin and karar is not None) else None
    if a.json:
        cikti = {"kart": kart.sozluk()}
        if a.metin:
            cikti["metin"] = metin
        _json_yaz(cikti)
    else:
        print("\n".join(kart_satirlari(kart)))
        if a.metin:
            print()
            print(metin if metin else "(karar metni yok)")
    return 1 if kart.durum is Durum.ERISILEMEDI else 0


def _kart_sozlukleri(nesne, ad: str) -> list[dict]:
    """"ara --json" ({"kartlar": [...]}), "getir --json" ({"kart": {...}}), tek kart ya da kart listesi."""
    if isinstance(nesne, list):
        return nesne
    if isinstance(nesne, dict):
        if isinstance(nesne.get("kartlar"), list):
            return nesne["kartlar"]
        if isinstance(nesne.get("kart"), dict):
            return [nesne["kart"]]
        if isinstance(nesne.get("kunye"), dict) or nesne.get("tur") in ("karar", "mevzuat"):
            return [nesne]
    raise _KullanimHatasi(f"{ad}: kart bulunamadı (\"karar ara|getir --json\" ya da \"mevzuat kart --json\" çıktısı bekleniyor)")


def _atif(a) -> int:
    kartlar: list = []
    for ad in (a.dosyalar or ["-"]):
        gosterim = "standart girdi" if ad == "-" else Path(ad).name
        try:
            tampon = getattr(sys.stdin, "buffer", None)
            if ad != "-":
                ham = Path(ad).expanduser().read_text(encoding="utf-8-sig")
            else:
                ham = tampon.read().decode("utf-8-sig") if tampon is not None else sys.stdin.read()
            nesne = json.loads(ham)
        except OSError as hata:
            raise _KullanimHatasi(f"{gosterim}: okunamadı ({type(hata).__name__})") from None
        except ValueError:
            raise _KullanimHatasi(f"{gosterim}: geçerli JSON değil") from None
        for sozluk in _kart_sozlukleri(nesne, gosterim):
            try:
                kartlar.append(kart_sozlukten(sozluk))
            except ValueError as hata:
                raise _KullanimHatasi(f"{gosterim}: {hata}") from None
    liste = atif_listesi(kartlar)
    if a.json:
        _json_yaz({"kaynak_linkleri": liste.kaynak_linkleri, "ek": liste.ek})
    else:
        sys.stdout.write(liste.metin())
    return 0


def _onbellek(a, saat) -> int:
    try:
        kok = onbellek_klasoru(a.onbellek)
    except AyarHatasi as hata:
        raise _KullanimHatasi(str(hata)) from None
    depo = Onbellek(kok, saat=saat or time.time)
    try:
        silinen = depo.temizle() if a.suresi_dolan else depo.bosalt()
    except OSError as hata:
        raise _KullanimHatasi(f"önbellek temizlenemedi ({type(hata).__name__})") from None
    ne = "süresi dolmuş girdi" if a.suresi_dolan else "girdi"
    print(f"önbellek: {silinen} {ne} silindi. Hız sınırı ve engel kaydı korunur.")
    return 0


def main(argv: list[str] | None = None, prog: str = "hukukkit karar", *, tasiyici=None, aym_tasiyici=None, saat=None,
         uyu=None) -> int:
    """`tasiyici` (Bedesten), `aym_tasiyici`, `saat`, `uyu` yalnız test içindir (sahte ağ ve sahte saat)."""
    a = _ayristirici(prog).parse_args(argv)
    try:
        if a.komut == "ara":
            return _ara(a, tasiyici, saat, uyu, aym_tasiyici)
        if a.komut == "getir":
            return _getir(a, tasiyici, saat, uyu, aym_tasiyici)
        if a.komut == "onbellek":
            return _onbellek(a, saat)
        return _atif(a)
    except _KullanimHatasi as hata:
        print(f"HATA: {hata}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
