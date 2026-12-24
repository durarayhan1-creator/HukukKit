"""Üst düzey işlevler: arama sonucunu karta çevirme ve tek kararı kartıyla getirme.

Ağ yalnız verilen istemci üzerinden kullanılır; istemcinin hız sınırı ve engel kuralları aynen geçerlidir.
Hiçbir hata yinelenmez: erişilemeyen karar için durumu ERİŞİLEMEDİ olan kart üretilir.
"""
from __future__ import annotations

import contextlib
import dataclasses

from .hatalar import KararHatasi, SorguReddedildi
from .kart import kart_hatadan, kart_kunyeden, kart_metinden, kunye_al
from .siralama import ALAKALI, MODLAR, SINIFLAR, en_yeni_tarih, sirala
from .tipler import AramaSonucu, Durum, Kart, KararMetni, Kunye, zaman_iso

ALAKA_METNI = "alaka denetiminde çekilen metinden"
EN_COK_OKU = 5      # bir aramada tam metni alınacak en çok karar (her biri ayrı istektir)


def kartlar_uret(istemci, sonuc: AramaSonucu, sorgu: str = "", oku: int = 0) -> list[Kart]:
    """Arama sonucunu sıralar (sonuc.siralama: alaka_tarih | alaka | tarih) ve her öğe için bir kart üretir.

    oku > 0 ise önce en yeni bloğunun metni alınmamış kararları, kalan hakla sıralamada ilk kararlar (toplam en çok
    `oku`, en çok EN_COK_OKU; okuma_sirasi) tam metni istemciyle alınır:
    künye metinle uyuşuyor ve künye makulse OKUNDU, değilse YALNIZ_KÜNYE, alınamadıysa ERİŞİLEMEDİ.
    Metni istenmeyen kararlar YALNIZ_KÜNYE olur; alaka denetiminde metni zaten çekilmiş karar (istemci.metin_bellek)
    ek istek atılmadan metinle karşılaştırılır (oku istenmese de); böyle kartın durum nedeni "alaka denetiminde çekilen
    metinden" diye başlar, alınma zamanı o metnin alınma zamanıdır. Kartlar alaka sırası, bulma kademesi ve gönderilen sorguyu taşır."""
    if isinstance(oku, bool) or not isinstance(oku, int) or oku < 0:
        raise ValueError("oku, sıfır ya da pozitif tamsayı olmalı")
    oku = min(oku, EN_COK_OKU)
    mod = sonuc.siralama if sonuc.siralama in MODLAR else "alaka_tarih"
    ogeler = sirala(sonuc.ogeler, mod, sorgu)
    kararlar: dict[str, KararMetni] = dict(getattr(istemci, "metin_bellek", None) or {})   # alaka denetiminde çekilenler
    alakadan = set(kararlar)
    hatalar: dict[str, KararHatasi] = {}
    sinir = getattr(istemci, "sure_siniri", None)
    for oge in okuma_sirasi(ogeler, sonuc, kararlar, oku):
        if oge.kimlik in kararlar:
            continue
        sure_doldu = getattr(istemci, "sure_doldu", None)
        if sure_doldu is not None and sure_doldu() and not istemci.metin_onbellekte(oge.kimlik):
            continue                    # süre bütçesi doldu: yeni metin istenmez, kart YALNIZ_KÜNYE kalır
        try:
            with sinir() if sinir is not None else contextlib.nullcontext():
                kararlar[oge.kimlik] = istemci.getir(oge.kimlik)
        except KararHatasi as hata:
            hatalar[oge.kimlik] = hata
    kartlar: list[Kart] = []
    from ..daire import AYM
    from .kademe import IB_ATIF_NOTU, KUNYE_DOGRULANAMADI, SONUC_YOK, aym_kayit_turu, ib_atif_var, sonuc_coz
    for oge in ogeler:
        if oge.kimlik in hatalar:
            kartlar.append(kart_hatadan(kunye_al(oge), oge.kimlik, hatalar[oge.kimlik], zaman_iso(istemci.saat()), oge.neden,
                                        oge=oge))
        elif oge.kimlik in kararlar:
            kart = kart_metinden(kunye_al(oge), kararlar[oge.kimlik], oge.neden, oge=oge)
            if oge.kimlik in alakadan:          # dayanak aynı (metin + künye uyumu); kaynağı ve alınma zamanı belirtilir
                kart = dataclasses.replace(kart, durum_nedeni=f"{ALAKA_METNI}: {kart.durum_nedeni}")
            kartlar.append(kart)
        else:
            kartlar.append(kart_kunyeden(oge, sonuc.alinma_zamani))
        if oge.kimlik in kararlar and ib_atif_var(kararlar[oge.kimlik].metin):   # yalnız okunmuş metin; ek istek yok
            kartlar[-1] = dataclasses.replace(kartlar[-1], ib_atif=IB_ATIF_NOTU)
        if oge.kademe_no is not None:           # kol verilen arama: ana sonuç + ayrıntı (yalnız metinde görülen)
            metin = kararlar[oge.kimlik].metin if oge.kimlik in kararlar else None
            aym = aym_kayit_turu(kunye_al(oge)) if oge.kademe_no == AYM else None   # B. No ↔ E./K.
            sonuc_, ayrinti = (sonuc_coz(metin, aym=aym) if metin
                               else (SONUC_YOK + " (metin okunmadı)", None))
            if metin and kartlar[-1].durum is not Durum.OKUNDU:     # künye metinle doğrulanmadı: sonuç kesin değil
                sonuc_ = f"{sonuc_} ({KUNYE_DOGRULANAMADI})"
            kartlar[-1] = dataclasses.replace(kartlar[-1], karar_sonucu=sonuc_, karar_sonucu_ayrinti=ayrinti)
    return kartlar


def en_yeni_kimlikleri(sonuc: AramaSonucu) -> list[str]:
    """Aramanın en yeni bloğundaki kimlikler (blok sırasıyla; `alaka["en_yeni"]["blok"]`), yoksa boş liste."""
    en_yeni = (sonuc.alaka or {}).get("en_yeni")
    if not isinstance(en_yeni, dict):
        return []
    return [k for k in (en_yeni.get("blok") or []) if isinstance(k, str)]


def okuma_sirasi(ogeler: list, sonuc: AramaSonucu, kararlar: dict, oku: int) -> list:
    """Kart üretiminde tam metni istenecek öğeler (en çok `oku`). Önce en yeni bloğunun metni henüz alınmamış kararları
    (blok sırasıyla), kalan hakla sıralamadaki ilk öğeler. Metni alaka denetiminde zaten çekilmiş blok kararı hak
    harcamaz (ek istek yoktur)."""
    if oku <= 0:
        return []
    kimlikle = {o.kimlik: o for o in ogeler}
    blok = [kimlikle[k] for k in en_yeni_kimlikleri(sonuc) if k in kimlikle and k not in kararlar][:oku]
    secilen = {o.kimlik for o in blok}
    return blok + [o for o in ogeler[:oku - len(blok)] if o.kimlik not in secilen]


def kart_getir(istemci, karar_kimligi: str, kunye: Kunye | None = None) -> tuple[Kart, KararMetni | None]:
    """Tek kararın metnini alır ve kartını üretir; (kart, karar metni ya da None) döner.

    Künye verilmezse istemcinin daha önce aramada gördüğü künye kullanılır; o da yoksa kart YALNIZ_KÜNYE olur
    (bağımsız künye olmadan metin doğrulanamaz). Geçersiz kimlikte `SorguReddedildi` yükselir (istek atılmaz);
    başka her hata ERİŞİLEMEDİ kartına dönüşür."""
    if kunye is None:
        kunye = istemci.kunye(karar_kimligi)
    try:
        karar = istemci.getir(karar_kimligi)
    except SorguReddedildi:
        raise
    except KararHatasi as hata:
        return kart_hatadan(kunye, karar_kimligi, hata, zaman_iso(istemci.saat())), None
    if kunye is None:
        kunye = istemci.kunye(karar_kimligi)   # AYM: künye kaynağın yapısal alanlarından (tam metin isteğinde gelir)
    return kart_metinden(kunye, karar), karar


EN_COK_IZ = 10       # içtihat izinde gösterilen en çok seri
KARSI_LISTE_PAYI = 0.5   # karşı görüş: liste aşaması kalan sürenin en çok yarısı; kalanı metin okumaya (kartlar ilk sayfada)


def karsi_gorus_ara(istemci, ana, sorgu: str, kol: str = "otomatik", *, terim_sayisi: int = 2,
                    **ortak) -> tuple[AramaSonucu | None, dict]:
    """Karşı görüş sorgusu: terim başına İKİ TIRNAKLI İFADE birlikte zorunlu
    (VE): `+"<konu ifadesi>" +"<ret/bozma terimi>"` (ör. `+"kira tespit davası" +"davanın reddine"`). Konu ifadesi
    sorgu.ifade_sorgusu'dur (tırnaksız konu bütün olarak tırnaklanır). VE dolgusu, VEYA gevşetmesi ve en yeni taraması
    yoktur. Kart için konu ifadesi yerel ölçütle ALAKALI olmalı VE karşı terim metinde geçmelidir: alaka iki tırnaklı
    sorgunun kendisiyle ölçülür (iki grup da zorunlu). Kademe sırası ve blok altyapısı ana aramayla aynıdır. Ana
    aramada zaten bulunan kararlar karşı görüş bloğundan çıkarılır. (sonuç ya da None, özet) döner; özetteki sayılar
    blokta kalan kararlardan sayılır. Araç lehe/aleyhe hüküm vermez: blok yalnız "aynı konuda ters sonuç/ret terimi
    geçen kararlar"dır."""
    from .arama import tekil_anahtarlar
    from .kol import karsi_terimler, siniflandir
    if not sorgu or not sorgu.strip():
        return None, {"durum": "UYGULANMADI", "neden": "karşı görüş sorgusu konu sorgusu ister"}
    kol_ana = (ana.kol or {}).get("kol") if ana is not None else None
    karar = siniflandir([sorgu], kol)
    terimler = karsi_terimler(karar)[:max(1, terim_sayisi)]
    sorgular = karsi_sorgulari(sorgu, terimler)
    if not sorgular:
        return None, {"durum": "UYGULANMADI", "neden": "konu sorgusunda aranacak terim yok"}
    kol_k = kol_ana if (ortak.get("mahkeme") is None and kol_ana and kol_ana != "belirsiz") else kol
    ozet = {"terimler": terimler, "sorgular": sorgular, "kol": kol_k,
            "not": "aynı konuda ters sonuç/ret terimi geçen kararlar; değerlendirme değildir"}
    gorulen = frozenset(a for o in (ana.ogeler if ana is not None else ()) for a in tekil_anahtarlar(o))
    sonuc = istemci.ara(None, sorgular=sorgular, kol=kol_k, karsi_gorus=True, haric=gorulen,
                        liste_payi=KARSI_LISTE_PAYI, **ortak)
    kalan = [o for o in sonuc.ogeler if not any(a in gorulen for a in tekil_anahtarlar(o))]
    tekrar = (sonuc.alaka or {}).get("atlanan_tekrar", 0) + len(sonuc.ogeler) - len(kalan)
    siniflar = {c: sum(1 for o in kalan if o.alaka_sinifi == c) for c in SINIFLAR}
    ozet.update(durum="bulundu" if kalan else "sonuç yok", sonuc=len(kalan),
                tekrar_notu=f"{tekrar} karar ana listede de var, tekrar edilmedi",
                istek=sonuc.istek_sayisi, en_yeni_alakali_tarih=en_yeni_tarih(kalan, (ALAKALI,)),
                siniflar=siniflar, kismi=(sonuc.alaka or {}).get("kismi"))
    return dataclasses.replace(sonuc, ogeler=tuple(kalan)), ozet


def karsi_sorgulari(konu: str, terimler) -> list[str]:
    """Karşı görüş sorguları: konunun ifade kademesi + `+"terim"` (iki tırnaklı ifade birlikte zorunlu). İşleç kipindeki
    konuda `(konu) AND "terim"` yerine konu işleç sorgusu + ` AND "terim"` yazılır."""
    from .sorgu import KADEME_ISLEC, kademeler
    k = dict(kademeler(konu))
    sonuc = []
    for t in terimler:
        if "ifade" in k:
            sonuc.append(f'{k["ifade"]} +"{t}"')
        elif KADEME_ISLEC in k:
            sonuc.append(f'{k[KADEME_ISLEC]} AND "{t}"')
    return sonuc


def ictihat_izi_ozeti(kartlar: list[Kart]) -> dict:
    """İçtihat değişikliği izi (karar.kademe.ictihat_izi); en çok EN_COK_IZ seri."""
    from .kademe import ictihat_izi
    iz = ictihat_izi(kartlar)
    seriler = iz["seriler"]
    iz["seri_sayisi"] = len(seriler)
    iz["seriler"] = seriler[:EN_COK_IZ]
    iz["uyari_sayisi"] = sum(len(s["uyarilar"]) for s in seriler)
    return iz
