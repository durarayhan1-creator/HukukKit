"""MCP araçları: şemalar ve işleyiciler. Her işleyici mevcut hizmet katmanını çağırır (karar.hizmet, karar.atif,
mevzuat.kart, mevzuat.istemci); burada yeni hukuki iş mantığı yoktur, yalnız argüman denetimi ve çıktı paketi vardır.

Çıktı (her araçta aynı iskelet, `structuredContent`):
  kartlar[]        : kart_no, tur, atif, durum, durum_nedeni, resmi_baglanti, kaynak, kart (tam sözlük); karar kartında
                     ayrıca karar_tarihi, alaka_sirasi, bulma_kademesi, gonderilen_sorgu, kunye_uyarisi, alaka_sinifi,
                     alaka_gecis, alaka_notu (karar_ara: 30.000 karakteri aşınca kısa kart ve `cikti` sayfası); mevzuat kartında
                     pdf_baglantisi, rg_baglantisi, alinma_zamani, onbellekten, kart_metni (sade düz metin kart: kanun
                     adı, madde, kenar başlığı, madde metni, bağlantılar, "alındı: GG.AA.YYYY SS:DD", önbellekten
                     geldiyse "(önbellek)"). Madde metni `kart` sözlüğünde yinelenmez; atif_listesi'nde metin yoktur
  kaynak_linkleri  : "## KAYNAK LİNKLERİ (doğrulama için)" bloğu (bu çağrının kartlarından)
  ek               : "## EK: OKUNAMAYAN VEYA DOĞRULANAMAYAN KAYITLAR" bloğu (OKUNDU olmayanlar; erişilemeyen kaynak listeleri)
  uyari            : sabit uyarı

`atif_listesi` dışarıdan kart ALMAZ: yalnız bu sunucu sürecinde üretilmiş kartları `kart_no` ile listeler (taklit kartla
OKUNDU dayanaksız geçmesin diye).

Günlük (stderr) yalnız araç adı, durum sayıları, süre ve istisna türünü yazar; sorgu, künye, metin ve dosya yolu yazılmaz.
"""
from __future__ import annotations

import dataclasses
import json
import os
import re
import sys
import time
from collections import OrderedDict
from pathlib import Path

from .. import ayar
from ..hatalar import CozumHatasi, KararHatasi, SorguReddedildi
from ..karar.atif import BASLIK_EK, KAYIT_YOK, atif_listesi
from ..karar.arama import EN_COK_SORGULAR, KAYNAK_SONUC, KararIstemcisi, ek_satirlari, istemci_kur
from ..karar.hizmet import EN_COK_OKU, ictihat_izi_ozeti, kart_getir, kartlar_uret, karsi_gorus_ara
from ..karar.istemci import EN_COK_SAYFA_BOYU, SIRALAMALAR, VARSAYILAN_SAYFA_BOYU, VARSAYILAN_SIRALAMA
from ..karar.cikti import CIKTI_SINIRI, devam_notu, kunye_kisalt, sayfa_denetle, sayfalara_bol
from ..karar.kart import kunye_metni
from ..karar.kol import KOLLAR
from ..karar.onbellek import Onbellek, onbellek_klasoru
from ..karar.pencere import (EN_COK_ALAKA_METIN, EN_COK_BUTCE, EN_COK_K, EN_COK_SAYFA_SAYISI, EN_COK_SAYI,
                             VARSAYILAN_ALAKA_METIN, VARSAYILAN_BUTCE, VARSAYILAN_K, VARSAYILAN_SAYFA_SAYISI,
                             VARSAYILAN_SAYI, EN_COK_METIN_KOTASI, EN_COK_SURE_BUTCESI, VARSAYILAN_METIN_KOTASI,
                             VARSAYILAN_SURE_BUTCESI, KARSI_ANA_SURE, KARSI_SURE, MCP_EN_COK_SURE)
from ..karar import kayit
from ..karar.tipler import MAHKEME_KODLARI, AramaSonucu, Durum, Kunye, zaman_iso
from ..mevzuat.istemci import MevzuatIstemcisi
from ..mevzuat.kart import MevzuatKarti, kart_dosyadan, kart_metni, kart_uret, madde_dosyadan
from ..mevzuat.kopru import kopru_uret
from ..mevzuat.tipler import ARAMA_SAYFASI, TUR_KODLARI, YONERGE as MEVZUAT_YONERGE, dipnot_imlerini_sil
from ..mevzuat.yerel import GUVENLI_ACMA, KokluYol, YerelDosyaHatasi
from ..dogrula.hizmet import dogrula_sozluk
from ..dogrula.kaynak import ResmiKaynak

UYARI = "Bu araç yalnız yardımcıdır; atıfları resmî kaynaktan siz doğrulayın."
# Mevzuat araçlarının (mevzuat_madde, mevzuat_kart) açıklamasında ve çıktısında UYARI yoktur; yalnız mevzuat kartı
# taşıyan atif_listesi çıktısında da yazılmaz. Karar araçlarında ve dogrula'da vardır.
MEVZUAT_ARACLARI = ("mevzuat_madde", "mevzuat_kart", "degisiklik_koprusu")
YINELEME = ("Aynı isteği hemen yinelemeyin (zaman aşımı ve kopan bağlantı bir kez yeniden denenir; 429'da kaynak başına "
            "10 dk'da bir kez beklenip devam edilir).")
EN_COK_METIN = 1000          # serbest metin parametresi için üst sınır (karakter)
EN_COK_MADDE = 20            # mevzuat_kart'ta tek çağrıdaki madde sayısı
EN_COK_KART = 500            # oturum kaydında tutulan en çok kart (eskisi düşer)
EN_COK_TASLAK = 200_000      # dogrula: taslak metni üst sınırı (karakter)
EN_COK_ATIF = 100            # dogrula: atıf listesi üst sınırı
# Ayrı MCP girişleri (hukukkit-karar, hukukkit-mevzuat, hukukkit-dogrula) için araç grupları; grup verilmezse hepsi.
GRUPLAR = {
    "karar": ("karar_ara", "karar_getir", "atif_listesi"),
    "mevzuat": ("mevzuat_madde", "mevzuat_kart", "degisiklik_koprusu", "atif_listesi"),
    "dogrula": ("dogrula",),
}
DOSYA_KAPALI = "dosya parametresi kapalı: HUKUKKIT_MEVZUAT_DIZIN ayarlanmamış"
KARAR_DOSYA_KAPALI = "dosya parametresi kapalı: HUKUKKIT_KARAR_DIZIN ayarlanmamış"
VARSAYILAN_KARAR_DIZIN: Path | None = None      # varsayılan klasör yok: `dosya` yalnız ayarla açılır
DOSYA_PLATFORM = "dosya parametresi kapalı: bu platformda bağ izlemeden açma (O_NOFOLLOW, dir_fd) yok"


_KISA_NOT = ("Yanıt 30.000 karakter sınırını aştığı için kartlar kısaltıldı (künye + link + alaka sınıfı); tam kart "
             "atif_listesi ile kart_no'dan alınır.")
_KISA_LISTE_ALANLARI = ("ad", "durum", "kademe", "gonderilen_sorgu", "toplam", "istek_sayisi", "tekil_sonuc", "neden")


def _kisa_arama(arama: dict) -> dict:
    """Çıktı sınırında arama özeti: liste dökümü (pencere/sayfa ayrıntısı) ve metin denetimi dökümü kısalır."""
    kisa = {k: v for k, v in arama.items() if k not in ("listeler", "alaka", "notlar")}
    if "listeler" in arama:
        kisa["listeler"] = [{k: o.get(k) for k in _KISA_LISTE_ALANLARI if o.get(k) is not None}
                            | ({"en_yeni": (o.get("en_yeni") or {}).get("durum")} if o.get("en_yeni") else {})
                            for o in arama["listeler"]]
    if arama.get("alaka"):
        al = arama["alaka"]
        kisa["alaka"] = {k: al.get(k) for k in ("ilke", "en_yeni_alakali_tarih", "siniflar", "okunan_metin",
                                                   "okunan_alakali", "elenen_metinsiz")}
        if al.get("genel_kurul") is not None:            # kademe 1 sorgusunun durumu (karar.arama adım 8)
            kisa["alaka"]["genel_kurul"] = al["genel_kurul"]
    if "notlar" in arama:
        kisa["notlar"] = list(arama["notlar"])[:5]
    return kisa


def _kademe_alanlari(kart) -> dict:
    """Kademeli (kol verilen) aramada kartın kademe, daire türü, karar sonucu, okunan metin ve karşı görüş alanları."""
    if getattr(kart, "kademe_no", None) is None:
        return {}
    from ..karar.kademe import NOT
    from ..karar.kademe import okunan_metin
    alanlar = {"kademe_no": kart.kademe_no, "kademe": kart.kademe, "daire_turu": kart.daire_turu,
               "karar_sonucu": kart.karar_sonucu, "karar_sonucu_ayrinti": kart.karar_sonucu_ayrinti,
               "okunan_metin": okunan_metin(kart),
               "karsi_gorus": kart.karsi_gorus}
    if kart.ib_atif:
        alanlar["ib_atif"] = kart.ib_atif
    if kart.kademe_no in NOT:
        alanlar["kademe_notu"] = NOT[kart.kademe_no]
    return alanlar


def _kademe_bloklari(nolu, en_yeni: frozenset = frozenset()) -> list[dict]:
    """Bu yanıttaki (sayfadaki) kartların kademe başlıkları, kart sırasıyla; her sayfada yinelenir. `en_yeni` kimlikli
    kartlar (yalnız en yeni bloğundakiler) kademe bloklarından sonra ayrı "en yeni" bloğudur."""
    from ..karar.kademe import EN_YENI_BASLIK, NOT, baslik
    bloklar: list[dict] = []
    for no, k in nolu:
        kn = getattr(k, "kademe_no", None)
        yeni = getattr(k, "kimlik", None) in en_yeni
        if kn is None and not yeni:
            continue
        anahtar = ("en_yeni",) if yeni else (kn, bool(getattr(k, "karsi_gorus", False)))
        if not bloklar or bloklar[-1]["_anahtar"] != anahtar:
            if yeni:
                bloklar.append({"_anahtar": anahtar, "en_yeni": True, "baslik": EN_YENI_BASLIK, "not": None,
                                "kart_no": []})
            else:
                bloklar.append({"_anahtar": anahtar, "kademe_no": kn, "baslik": baslik(kn),
                                "not": NOT.get(kn), "karsi_gorus": anahtar[1], "kart_no": []})
        bloklar[-1]["kart_no"].append(no)
    for b in bloklar:
        b.pop("_anahtar")
        if b["not"] is None:
            b.pop("not")
    return bloklar


VARSAYILAN_KADEME_ADET = 15
EN_COK_KADEME_ADET = 200
EN_COK_BEKLEYEN_KURUL = 10      # özette künyesi yazılan, metni okunmamış genel kurul kararı
_GOSTER = ("ALAKALI",)         # KISMEN kartı gösterilmez (yalnız sayılır)


def kart_suz(kartlar: list, dogrulanmadi: bool = False, kademe_adet: int = VARSAYILAN_KADEME_ADET,
             kol_aramasi: bool = False, karsi_cagrisi: bool = False, en_yeni: dict | None = None,
             elenen: dict | None = None) -> tuple[list, dict]:
    """Varsayılan çıktı: her kademede (ana ve karşı görüş ayrı) yalnız ALAKALI kartlar, kademe başına en çok
    `kademe_adet`. KISMEN kartı hiç listelenmez; ALAKA DOĞRULANMADI yalnız dogrulanmadi=True iken listelenir. İkisi de
    özet satırında ayrı ayrı sayılır. `en_yeni` (arama `alaka["en_yeni"]`): yalnız bloğa ait kartlar ana kademelere
    girmez; blok kartları (ana listede gösterilmeyenler) kademe kartlarından SONRA eklenir. (gösterilen kartlar, özet)
    döner; özetteki sayılar kartlardan sayılır. karsi_cagrisi=True: sınıf toplamı ("siniflar") ve en yeni ALAKALI karşı
    görüş kartlarından sayılır."""
    from ..daire import tarih_coz
    from ..karar.kademe import baslik
    from ..karar.siralama import DOGRULANMADI, KISMEN
    en_yeni = en_yeni or {}
    blok_kimlik = [k for k in (en_yeni.get("blok") or []) if isinstance(k, str)]
    yalniz = {k for k in (en_yeni.get("yalniz_blok") or []) if isinstance(k, str)}
    gruplar: dict[tuple, dict] = {}
    gosterilen = []

    def sinif_(k):
        return k.alaka_sinifi if k.alaka_sinifi in ("ALAKALI", KISMEN) else DOGRULANMADI
    ana_kartlar = [k for k in kartlar if getattr(k, "kimlik", None) not in yalniz]
    for k in ana_kartlar:
        kn = getattr(k, "kademe_no", None)
        anahtar = (kn, bool(getattr(k, "karsi_gorus", False)))
        g = gruplar.setdefault(anahtar, {"kademe_no": kn, "baslik": baslik(kn) if kn is not None else "kademesiz",
                                         "karsi_gorus": anahtar[1], "ALAKALI": 0, "KISMEN": 0, DOGRULANMADI: 0,
                                         "gosterilen": 0, "listelenmeyen": 0})
        sinif = sinif_(k)
        g[sinif] += 1
        if (sinif in _GOSTER or (dogrulanmadi and sinif == DOGRULANMADI)) and g["gosterilen"] < kademe_adet:
            g["gosterilen"] += 1
            gosterilen.append(k)
        else:
            g["listelenmeyen"] += 1
    n_ana_gosterilen = len(gosterilen)
    gosterilen_kimlik = {getattr(k, "kimlik", None) for k in gosterilen}
    blok_kartlari = []
    for kim in blok_kimlik:
        k = next((x for x in kartlar if getattr(x, "kimlik", None) == kim), None)
        if k is None:
            continue
        blok_kartlari.append(k)
        if kim not in gosterilen_kimlik:
            gosterilen.append(k)
    ana = [k for k in ana_kartlar if bool(getattr(k, "karsi_gorus", False)) == karsi_cagrisi]
    toplam = {c: sum(1 for k in ana if sinif_(k) == c) for c in ("ALAKALI", KISMEN, DOGRULANMADI)}
    en_yeni_k = None
    for k in ana + [x for x in blok_kartlari if x not in ana]:
        if k.alaka_sinifi != "ALAKALI":
            continue
        t = tarih_coz(k.kunye.karar_tarihi)
        if t is not None and (en_yeni_k is None or t > en_yeni_k[0]):
            en_yeni_k = (t, k)
    goster_ana = [k for k in gosterilen[:n_ana_gosterilen]]
    gizli = {c: toplam[c] - sum(1 for k in goster_ana if sinif_(k) == c
                                and bool(getattr(k, "karsi_gorus", False)) == karsi_cagrisi)
             for c in ("ALAKALI", KISMEN, DOGRULANMADI)}
    elenen = elenen or {}
    parcalar = [f"gösterilen: ALAKALI {sum(1 for k in goster_ana if sinif_(k) == 'ALAKALI')}"
                + (f", ALAKA DOĞRULANMADI {sum(1 for k in goster_ana if sinif_(k) == DOGRULANMADI)}" if dogrulanmadi
                   else "") + f" (kademe başına en çok {kademe_adet})",
                f"gösterilmeyen: KISMEN {gizli[KISMEN]}, ALAKA DOĞRULANMADI {gizli[DOGRULANMADI]}"
                + (f", ALAKALI {gizli['ALAKALI']} (kademe_adet aşıldı)" if gizli["ALAKALI"] else "")
                + ("" if dogrulanmadi else " (DOĞRULANMADI'yı listelemek için dogrulanmadi=true; KISMEN listelenmez)")]
    if elenen.get("yan_atif") or elenen.get("fuzzy_only"):
        parcalar.append(f"metin okunmadan elenen: yan atıf {elenen.get('yan_atif', 0)}, FUZZY_ONLY "
                        f"{elenen.get('fuzzy_only', 0)}")
    if en_yeni.get("durum") not in (None, "UYGULANMADI"):
        parcalar.append(f"en yeni bloğu: {len(blok_kartlari)} karar (yalnız blokta: "
                        f"{sum(1 for k in blok_kartlari if k.kimlik in yalniz)})")
    n_dogr = sum(g[DOGRULANMADI] for g in gruplar.values())
    ozet = {"ozet_satiri": "; ".join(parcalar), "kademeler": list(gruplar.values()),
            ("siniflar" if karsi_cagrisi else "ana_siniflar"): toplam, "gosterilmeyen": gizli,
            "gosterilen": len(gosterilen), "kart_sayisi": len(kartlar), "kademe_adet": kademe_adet,
            "en_yeni_blok_sayisi": len(blok_kartlari),
            "en_yeni_alakali": None if en_yeni_k is None else {
                "atif": kunye_metni(en_yeni_k[1].kunye), "karar_tarihi": en_yeni_k[1].kunye.karar_tarihi,
                "resmi_baglanti": en_yeni_k[1].resmi_link, "kademe_no": getattr(en_yeni_k[1], "kademe_no", None),
                "kimlik": en_yeni_k[1].kimlik, "listede": any(x is en_yeni_k[1] for x in gosterilen),
                "en_yeni_blogunda": en_yeni_k[1] in blok_kartlari,
                "durum": en_yeni_k[1].durum.value,
                "sinif_kaynagi": ("önbellekteki sınıf (metin bu çağrıda okunmadı)"
                                  if "önbellekteki sınıf" in (en_yeni_k[1].alaka_notu or "") else "metin")}}
    ozet["_ek_kimlik"] = frozenset(getattr(k, "kimlik", None) for k in gosterilen[n_ana_gosterilen:])
    ozet["_blok"] = blok_kartlari
    if not dogrulanmadi:
        ozet["dogrulanmadi_notu"] = f"DOĞRULANMADI: {n_dogr}; listelemek için dogrulanmadi=true"
        # Sorguya uyan ama süre ya da kota yüzünden metni okunamayan genel kurul kararı yalnız sayıyla geçilmez.
        bekleyen = [k for k in ana_kartlar if getattr(k, "kademe_no", None) == 1 and sinif_(k) == DOGRULANMADI
                    and (k.alaka_notu or "").startswith("metin ") and k.kimlik not in gosterilen_kimlik]
        if bekleyen:
            ozet["okunmayan_genel_kurul"] = {
                "not": f"sorguya uyan {len(bekleyen)} genel kurul kararının metni okunmadı, alakası bilinmiyor; "
                       "aramayı kapatmadan önce devam=true ile sürdürün ya da karar_getir ile okuyun",
                "kararlar": [{"atif": kunye_metni(k.kunye), "kimlik": k.kimlik, "resmi_baglanti": k.resmi_link}
                             for k in bekleyen[:EN_COK_BEKLEYEN_KURUL]]}
    ozet["kismen_notu"] = f"KISMEN: {gizli[KISMEN]}; KISMEN kartı listelenmez (yalnız sayılır)"
    return gosterilen, ozet


def _sona_al(d: dict) -> dict:
    """KAYNAK LİNKLERİ ve EK blokları (ve yönerge/uyarı) yanıtın sonunda, bir kez."""
    for anahtar in ("kaynak_linkleri", "ek", "yonerge", "uyari"):
        if anahtar in d:
            d[anahtar] = d.pop(anahtar)
    return d


_CAGRI_BAYRAKLARI = ("devam", "karsi_gorus", "yerel", "dogrulanmadi")
_CAGRI_SAYILARI = ("sayfa", "adet", "sure_butcesi", "kaynak_baslangic", "oku")
_R_ANAHTAR = re.compile(r"[A-Za-z_][A-Za-z0-9_:.-]{0,79}")


def _ic_hata_iletisi(ad: str, argumanlar, hata: Exception) -> str:
    """İç hata iletisi: istisna türü, KeyError'da anahtar adı, araç, güvenli çağrı bilgisi (sabit değerli seçenekler;
    sorgu ve öteki serbest metinler yazılmaz) ve paket içindeki konum. Yığın izi ve istisna iletisi yazılmaz."""
    tur = type(hata).__name__
    if isinstance(hata, KeyError) and hata.args:
        anahtar = str(hata.args[0])
        # yalnız alan adı ya da kimlik biçimindeki anahtar yazılır; başka içerik (serbest metin, sayı dizisi) yazılmaz
        tur += (f": {anahtar!r}" if _R_ANAHTAR.fullmatch(anahtar) else ": anahtar alan adı biçiminde değil, yazılmadı")
    parcalar = [f"araç: {ad}"]
    a = argumanlar if isinstance(argumanlar, dict) else {}
    kol = a.get("kol")
    if isinstance(kol, str) and kol.casefold() in KOLLAR:
        parcalar.append(f"kol={kol.casefold()}")
    parcalar += [f"{k}={str(a[k]).lower()}" for k in _CAGRI_BAYRAKLARI if isinstance(a.get(k), bool)]
    parcalar += [f"{k}={a[k]}" for k in _CAGRI_SAYILARI if type(a.get(k)) is int]
    paket = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    konum, iz = None, hata.__traceback__
    while iz is not None:                                   # en içteki çerçeve (paket içi; yoksa en içteki)
        dosya = iz.tb_frame.f_code.co_filename
        if konum is None or dosya.startswith(paket) or not konum[0].startswith(paket):
            konum = (dosya, iz.tb_lineno)
        iz = iz.tb_next
    if konum is not None:
        parcalar.append(f"konum: {os.path.basename(konum[0])}:{konum[1]}")
    return f"iç hata ({tur}); " + ", ".join(parcalar)


class AracHatasi(ValueError):
    """Argüman ya da kullanım hatası: araç sonucu isError olur, istek atılmaz."""


# ------------------------------------------------------------------ argüman yardımcıları
def _izinli(a: dict, adlar: set[str]) -> None:
    fazla = sorted(set(a) - adlar)
    if fazla:
        raise AracHatasi("bilinmeyen parametre: " + ", ".join(fazla))


def _metin(a: dict, ad: str, zorunlu: bool = False) -> str | None:
    v = a.get(ad)
    if v is None:
        if zorunlu:
            raise AracHatasi(f"'{ad}' gerekli")
        return None
    if not isinstance(v, str):
        raise AracHatasi(f"'{ad}' metin olmalı")
    if len(v) > EN_COK_METIN:
        raise AracHatasi(f"'{ad}' çok uzun (en çok {EN_COK_METIN} karakter)")
    if "\x00" in v:
        raise AracHatasi(f"'{ad}' geçersiz karakter içeriyor")
    v = v.strip()
    if zorunlu and not v:
        raise AracHatasi(f"'{ad}' boş olamaz")
    return v or None


def _tam(a: dict, ad: str, varsayilan: int, en_az: int, en_cok: int | None = None) -> int:
    v = a.get(ad, varsayilan)
    if isinstance(v, bool) or not isinstance(v, int) or v < en_az or (en_cok is not None and v > en_cok):
        sinir = f"{en_az} ile {en_cok} arasında" if en_cok is not None else f"{en_az} ya da daha büyük"
        raise AracHatasi(f"'{ad}' {sinir} tamsayı olmalı")
    return v


def _mantiksal(a: dict, ad: str, varsayilan: bool) -> bool:
    v = a.get(ad, varsayilan)
    if not isinstance(v, bool):
        raise AracHatasi(f"'{ad}' true ya da false olmalı")
    return v


def _metin_listesi(a: dict, ad: str, en_cok: int, zorunlu: bool = False) -> list[str] | None:
    v = a.get(ad)
    if v is None:
        if zorunlu:
            raise AracHatasi(f"'{ad}' gerekli")
        return None
    if not isinstance(v, list) or not v or len(v) > en_cok:
        raise AracHatasi(f"'{ad}' 1 ile {en_cok} arasında öğeli liste olmalı")
    sonuc = []
    for oge in v:
        if isinstance(oge, int) and not isinstance(oge, bool):
            oge = str(oge)
        sonuc.append(_metin({"x": oge}, "x", zorunlu=True))
    return sonuc


# ------------------------------------------------------------------ dosya yolu
def mevzuat_dizini(deger: str | os.PathLike | None = None) -> Path | None:
    """HUKUKKIT_MEVZUAT_DIZIN (ya da ayar dosyasındaki `mevzuat_dizin`): çözülmüş klasör yolu ya da None (ayar yok).
    Ayar var ama klasör değilse `ayar.AyarHatasi` (yol iletiye yazılmaz)."""
    ham = Path(deger) if deger is not None else ayar.coz("mevzuat_dizin", zorunlu=False)
    if ham is None:
        return None
    try:
        kok = Path(ham).expanduser().resolve(strict=True)
    except (OSError, RuntimeError):
        raise ayar.AyarHatasi("HUKUKKIT_MEVZUAT_DIZIN bulunamadı") from None
    if not kok.is_dir():
        raise ayar.AyarHatasi("HUKUKKIT_MEVZUAT_DIZIN bir klasör değil")
    return kok


def karar_dizini(deger: str | os.PathLike | None = None) -> Path | None:
    """HUKUKKIT_KARAR_DIZIN (ya da ayar dosyasında `karar_dizin`); verilmezse VARSAYILAN_KARAR_DIZIN (None:
    `dosya` kapalı). Ayar verilmiş ama klasör değilse `ayar.AyarHatasi` (yol iletiye yazılmaz)."""
    ham = Path(deger) if deger is not None else ayar.coz("karar_dizin", zorunlu=False)
    if ham is None:
        if VARSAYILAN_KARAR_DIZIN is None:
            return None
        try:
            return VARSAYILAN_KARAR_DIZIN.resolve(strict=True) if VARSAYILAN_KARAR_DIZIN.is_dir() else None
        except (OSError, RuntimeError):
            return None
    try:
        kok = Path(ham).expanduser().resolve(strict=True)
    except (OSError, RuntimeError):
        raise ayar.AyarHatasi("HUKUKKIT_KARAR_DIZIN bulunamadı") from None
    if not kok.is_dir():
        raise ayar.AyarHatasi("HUKUKKIT_KARAR_DIZIN bir klasör değil")
    return kok


def guvenli_dosya(kok: Path | None, goreli, *, ortam: str = "HUKUKKIT_MEVZUAT_DIZIN",
                  kapali: str = DOSYA_KAPALI) -> KokluYol:
    """`kok` altındaki göreli yolu SÖZDİZİMİ yönünden denetler ve `KokluYol` döner; dosya sisteminde denetim yapmaz.
    Ret: ayar yok, platformda güvenli açma yok, mutlak yol, `~`, `..` bileşeni, boş ya da çok uzun yol, NUL.
    Sembolik bağ, sert bağ, sıradan olmayan dosya ve klasör dışı hedef, dosya AÇILIRKEN `yerel.guvenli_oku` tarafından
    tanıtıcı üzerinden reddedilir (yol bir kez denetlenip sonra yeniden yolla açılmaz). İletilere yol yazılmaz."""
    if kok is None:
        raise AracHatasi(kapali)
    if not GUVENLI_ACMA:
        raise AracHatasi(DOSYA_PLATFORM)
    if not isinstance(goreli, str) or not goreli.strip() or "\x00" in goreli or len(goreli) > EN_COK_METIN:
        raise AracHatasi("'dosya' geçerli bir göreli yol olmalı")
    yol = Path(goreli)
    if yol.is_absolute() or goreli.startswith("~"):
        raise AracHatasi(f"'dosya' {ortam} altında göreli yol olmalı; mutlak yol kabul edilmez")
    if ".." in yol.parts:
        raise AracHatasi("'dosya' içinde '..' kabul edilmez")
    parcalar = [p for p in yol.parts if p not in ("", ".")]
    if not parcalar:
        raise AracHatasi("'dosya' bir dosya adı içermeli")
    try:
        return KokluYol(kok, tuple(parcalar))
    except YerelDosyaHatasi:
        raise AracHatasi("'dosya' geçerli bir göreli yol olmalı") from None


# ------------------------------------------------------------------ şemalar
def _ozellik(tur: str, aciklama: str, **ek) -> dict:
    d = {"type": tur, "description": aciklama}
    d.update(ek)
    return d


_DOSYA = _ozellik("string", "HUKUKKIT_MEVZUAT_DIZIN altında, tarayıcıdan kaydedilmiş mevzuat.gov.tr sayfasının GÖRELİ yolu; "
                  "verilirse ağa çıkılmaz.")
_KARAR_DOSYA = _ozellik("string", "HUKUKKIT_KARAR_DIZIN altında, tarayıcıdan kaydedilmiş karararama.yargitay.gov.tr "
                        "sayfasının (.html, .mhtml, .webarchive) GÖRELİ yolu; verilirse ağa çıkılmaz. karar_ara: sonuç "
                        "listesi -> künye kartları (YALNIZ_KÜNYE); karar_getir: karar sayfası -> metin ve künye.")
_KANUN = _ozellik("string", "Kimlik (<tür>.<tertip>.<numara>), kanun numarası ya da TAM ad (aynı adla birden çok kayıt varsa "
                  "otomatik seçim yapılmaz).")
_TUR = _ozellik("string", "Ad aramasında mevzuat türü: " + ", ".join(TUR_KODLARI) + " ya da sayı kodu.")
_CIKTI = "Çıktı: kartlar (durum OKUNDU/YALNIZ_KÜNYE/ERİŞİLEMEDİ, resmî bağlantı, kaynak adı), KAYNAK LİNKLERİ ve EK blokları."
_ORTAK = _CIKTI + " " + UYARI
_ORTAK_MEVZUAT = _CIKTI


def _sema(ozellikler: dict, gerekli: list[str]) -> dict:
    return {"type": "object", "properties": ozellikler, "required": gerekli, "additionalProperties": False}


def arac_tanimlari(dosya_acik: bool, karar_dosya_acik: bool = False) -> list[dict]:
    mevzuat_ek = {"dosya": _DOSYA} if dosya_acik else {}
    karar_ek = {"dosya": _KARAR_DOSYA} if karar_dosya_acik else {}
    return [
        {"name": "karar_ara",
         "description": "Yargı kararı arar: Yargıtay, Danıştay, istinaf, yerel mahkeme, kanun yararına bozma (Bedesten), UYAP "
                        "Emsal (uyap_emsal) ve Danıştay Karar Arama (danistay_ka) görünümleri (istekleri "
                        "bedesten.adalet.gov.tr/emsal-karar'a gider), Yargıtay Karar Arama sitesi (yargitay_site; ayrı "
                        "seçilir) ve Anayasa Mahkemesi bireysel başvuru ile norm denetimi "
                        "kararları (Kararlar Bilgi Bankası). Sorgu her kaynakta önce TIRNAKLI İFADE olarak gönderilir "
                        "(tırnak yazılmasa da bütün sözcük dizisi tırnaklanır); ifade kaynak başına 10'dan az sonuç "
                        "verirse bütün sözcükler zorunlu (VE) ek sorgusu eklenir; VEYA gevşetmesi yoktur. Kaynak "
                        "başına 10 sonuç; kartta bulma kademesi ve gönderilen sorgu yazılır. AND/OR/NOT yazılırsa sorgu "
                        "olduğu gibi gönderilir. Sıra: kademe, alaka sınıfı; ALAKALI içinde karar tarihi yeniden→eskiye (aynı "
                        "tarihte sunucu sırası), öteki sınıflarda kaynağın sunucu sırası (Bedesten, "
                        "Yargıtay KA, AYM: sunucu alaka sırası; UYAP Emsal, Danıştay KA: tarih azalan). Alaka yerel "
                        "ölçütle karar metninden ölçülür (ifade sözcükleri sırayla, kök + ek, aralarında en çok 4 "
                        "sözcük; yan atıf sayılmaz). Yalnız ALAKALI kartlar listelenir; KISMEN ve ALAKA DOĞRULANMADI "
                        "yalnız sayılır ('arama.ozet.ozet_satiri'; dogrulanmadi=true DOĞRULANMADI'yı listeler); "
                        "metni okunamayan genel kurul kararları 'arama.ozet.okunmayan_genel_kurul' altında künyeyle yazılır. "
                        "'En yeni' ayrı bloktur ('arama.en_yeni'; yalnız tırnaklı ifade, karar tarihi azalan, en çok 5; "
                        "kademe kartlarından sonra; ana sıraya karışmaz). Bir kaynak erişilemezse tamamlayıcı kaynak "
                        "aranır (Bedesten ↔ Yargıtay KA / Danıştay KA; istinaf: UYAP Emsal). Kol "
                        "(hukuk/ceza/idare/vergi/otomatik) kaynağı seçer; kararın "
                        "dairesi künyeden okunur, kol dışı daire elenir. Çıktı kademelere bölünür: 1 genel kurullar "
                        "(Yargıtay HGK/CGK, Danıştay İDDK/VDDK; içtihadı birleştirme kurulu künyeli karar da burada, "
                        "ayrıca aranmaz), 2 daireler (KYB dahil), 3 BAM/BİM, 4 tür belirsiz, 5 AYM (ayrı blok); "
                        "her kartta kademe, alaka sınıfı, "
                        "okunan metin ve karar sonucu. Karşı görüş ayrı çağrıdır (karsi_gorus=true: yalnız iki tırnaklı "
                        "ifade birlikte zorunlu arama, konu + ters sonuç/ret terimi; önce karsi_gorus=false ile ana "
                        "aramayı yapın); içtihat "
                        "izi aynı dairenin sonuç serisini ve sonuç değişimi uyarısını verir. Araç lehe/aleyhe hüküm "
                        "vermez. AYM'de tarih sıralı arama yok; en yeni karar garanti edilmez. Kademe başına en çok 15 "
                        "kart (kademe_adet). 'arama.ozet' en yeni ALAKALI kararın künyesini ve "
                        "linkini verir. Çağrı varsayılan 45, en çok 50 sn sürer (sure_butcesi); dolarsa 'arama.kismi' notu çıkar, aynı "
                        "argümanlarla devam=true sıradaki metin grubunu okur (yeni arama atılmaz). Yanıt 30.000 karakteri "
                        "aşarsa kartlar kısalır ve sayfalanır ('devami': sayfa=N). " + _ORTAK,
         "inputSchema": _sema({
             "sorgu": _ozellik("string", 'Aranacak ifade (tam ifade için çift tırnak: "kira tespiti").'),
             "sorgular": _ozellik("array", f"Ek sorgular (1-{EN_COK_SORGULAR}); her biri ayrı aranır, sonuçlar sunucu "
                                  "sırasıyla dönüşümlü birleşir ve tekilleşir.", items={"type": "string"},
                                  minItems=1, maxItems=EN_COK_SORGULAR),
             "mahkeme": _ozellik("array", "Mahkeme türleri: yargitay, danistay, istinaf, yerel, kyb (Bedesten), uyap_emsal "
                                 "(UYAP Emsal görünümü), danistay_ka (Danıştay Karar Arama görünümü), aym_bb (Anayasa "
                                 "Mahkemesi bireysel başvuru), aym_norm (norm denetimi); takma adlar: emsal (istinaf + "
                                 "yerel), uyap (uyap_emsal), karararama (danistay_ka), aym ve bireysel (aym_bb), norm "
                                 "(aym_norm), hepsi. Verilmezse Bedesten türleri.",
                                 items={"type": "string", "enum": list(MAHKEME_KODLARI)}),
             "kol": _ozellik("string", "hukuk | ceza | idare | vergi | otomatik (varsayılan). Kol kaynak seçimini "
                             "belirler (hukuk: Yargıtay hukuk daireleri/kurullar, BAM hukuk, UYAP Emsal, Yargıtay KA, AYM; "
                             "ceza: aynı biçimde ceza; idare/vergi: Danıştay, Danıştay KA, BİM/idare-vergi mahkemeleri, "
                             "AYM). Otomatikte usul kanunu ve dava türü sözcüklerinden sınıflanır; emin değilse bütün "
                             "kollar aranır ('kol belirsiz, tümü arandı'). Kol dışı daire kararı künyeden belirlenip "
                             "elenir; tür belirsiz künye elenmez. 'mahkeme' verilirse kaynakları o belirler.",
                             enum=list(KOLLAR)),
             "yerel": _ozellik("boolean", "Yerel (birinci derece) mahkeme kararlarını da ara ve listede tut "
                               "(varsayılan false: aranmaz, listede yer almaz)."),
             "karsi_gorus": _ozellik("boolean", "AYRI ÇAĞRI (varsayılan false): yalnız karşı görüş araması yapılır "
                                     "(aynı konuda ters sonuç/ret terimleri; aynı kol, kademe ve alaka kuralları) ve yalnız "
                                     "karşı görüş kartları döner. Ana aday listesi aynı argümanlarla yapılmış aramanın "
                                     "önbelleğinden alınır; yoksa önce kısa bir ana arama yapılır (süre 25:20 bölüşülür). "
                                     "devam=true ile sürer. Araç lehe/aleyhe hüküm vermez."),
             "alaka_denetimi": _ozellik("boolean", "alaka ve tarih sıralamalarında da metin okuyup alaka sınıfı ver "
                                        "(varsayılan false: bu modlarda metin okunmaz, sonuçlar ALAKA DOĞRULANMADI)."),
             "zenginlestir": _ozellik("boolean", "Sözlükteki ilgili/eş anlamlı terimleri ek sorgu yap (varsayılan "
                                      "false; kaynak elemez)."),
             "adet": _ozellik("integer", f"Kaynak listesi başına sonuç (1-{EN_COK_SAYFA_BOYU}, varsayılan "
                              f"{KAYNAK_SONUC}).", minimum=1, maximum=EN_COK_SAYFA_BOYU),
             "siralama": _ozellik("string", "alaka_tarih (varsayılan: kademe, alaka sınıfı, ALAKALI içinde karar tarihi "
                                  "yeniden→eskiye (aynı tarihte sunucu sırası), öteki sınıflarda kaynağın sunucu sırası; "
                                  "en yeni ayrı blok), alaka (kademe, sunucu sırası), tarih (sunucuda tarih sırası).",
                                  enum=list(SIRALAMALAR)),
             "oku": _ozellik("integer", f"Sıralamada ilk N kararın tam metnini al ve künyeyle karşılaştır (0-{EN_COK_OKU}).",
                             minimum=0, maximum=EN_COK_OKU),
             "daire": _ozellik("string", "Daire adı süzgeci, kaynaktaki yazımıyla (yalnız Bedesten)."),
             "esas": _ozellik("string", "Esas numarası süzgeci (YYYY/N; yalnız Bedesten)."),
             "karar": _ozellik("string", "Karar numarası süzgeci (YYYY/N; yalnız Bedesten)."),
             "tarih_bas": _ozellik("string", "Karar tarihi alt sınırı, GG.AA.YYYY (dahil)."),
             "tarih_bit": _ozellik("string", "Karar tarihi üst sınırı, GG.AA.YYYY (dahil)."),
             "sayfa": _ozellik("integer", "Sonuç (çıktı) sayfası, varsayılan 1. Yanıt 30.000 karakteri aşarsa kartlar kısalır "
                               "(künye + link + alaka sınıfı) ve sayfalanır; yanıttaki 'devami' (sayfa=N) ile aynı "
                               "argümanlarla sürdürülür (arama önbellekten yinelenir).", minimum=1),
             "kaynak_baslangic": _ozellik("integer", "Kaynaklarda başlangıç sonuç sayfası (varsayılan 1; önceki 'sayfa' "
                                          "anlamı).", minimum=1),
             "pencere_sayisi": _ozellik("integer", f"Kullanılmaz (geriye uyum; dönem pencereleri "
                                        f"kaldırıldı). 1-{EN_COK_SAYI}.", minimum=1, maximum=EN_COK_SAYI),
             "pencere_k": _ozellik("integer", f"Kullanılmaz (geriye uyum). 1-{EN_COK_K}.", minimum=1, maximum=EN_COK_K),
             "kaynak_sayfa_sayisi": _ozellik("integer", f"Kullanılmaz (geriye uyum; kaynak başına tek sayfa). "
                                             f"1-{EN_COK_SAYFA_SAYISI}.", minimum=1, maximum=EN_COK_SAYFA_SAYISI),
             "alaka_metin_sayisi": _ozellik("integer", f"Alaka denetimi: kaynak başına (Bedesten'de mahkeme türü başına) "
                                            f"tam metni çekilen en çok aday (0-{EN_COK_ALAKA_METIN}, varsayılan "
                                            f"{VARSAYILAN_ALAKA_METIN}; 0 kapatır, adaylar ALAKA DOĞRULANMADI kalır). "
                                            "Sunucu eşleşmesi tek başına ALAKALI sayılmaz.",
                                            minimum=0, maximum=EN_COK_ALAKA_METIN),
             "aym_metin_sayisi": _ozellik("integer", f"Alaka denetimi: AYM listesi başına tam metni çekilen en çok aday "
                                          f"(0-{EN_COK_ALAKA_METIN}; varsayılan 30, alaka_metin_sayisi'ndan bağımsız). "
                                          "AYM'de tarih sıralı arama yok; en yeni karar garanti edilmez.",
                                          minimum=0, maximum=EN_COK_ALAKA_METIN),
             "dogrulanmadi": _ozellik("boolean", "ALAKA DOĞRULANMADI kartları da listele (varsayılan false: yalnız sayısı "
                                      "yazılır, 'DOĞRULANMADI: N; listelemek için dogrulanmadi=true'). KISMEN kartı hiç "
                                      "listelenmez, yalnız sayılır. alaka/tarih sıralamasında metin okunmadığı için "
                                      "kartlar gizlenmez."),
             "kademe_adet": _ozellik("integer", f"Kademe başına listelenen en çok kart (1-{EN_COK_KADEME_ADET}, varsayılan "
                                     f"{VARSAYILAN_KADEME_ADET}; ana ve karşı görüş ayrı). 'adet' kaynak listesi "
                                     "başına sonuçtur.", minimum=1, maximum=EN_COK_KADEME_ADET),
             "sure_butcesi": _ozellik("integer", f"Çağrının toplam çalışma süresi, sn (varsayılan "
                                      f"{VARSAYILAN_SURE_BUTCESI}; üst sınır {MCP_EN_COK_SURE} sn: büyük değer ve 0 buraya "
                                      "indirilir). Dolunca alınan sonuçlarla dönülür; 'kismi' notu yazılır; devam=true "
                                      "sürdürür. Gerçek süre 'arama.sure_sn' alanındadır.", minimum=0),
             "devam": _ozellik("boolean", "Aynı aramayı sürdür (varsayılan false): önbellekteki aday listesi ve metinlerle, "
                               "yeni arama atmadan sıradaki metin grubunu okur; sınıflar güncellenir. Kısmî notu "
                               "'devam için devam=true' diyorsa aynı argümanlarla devam=true ekleyin."),
             "metin_kotasi": _ozellik("integer", f"Yargıtay ve BAM gruplarında arama başına toplam metin kotası "
                                      f"(0-{EN_COK_METIN_KOTASI}, varsayılan {VARSAYILAN_METIN_KOTASI}); devam "
                                      "çağrılarıyla kademeli dolar (çağrı başına alaka_metin_sayisi yeni metin).",
                                      minimum=0, maximum=EN_COK_METIN_KOTASI),
             "istek_butcesi": _ozellik("integer", f"Alaka denetimi metin istekleri için bütçe (1-{EN_COK_BUTCE}, "
                                       f"varsayılan {VARSAYILAN_BUTCE}): aramanın istek sayacı (arama + VE + en yeni + "
                                       "metin) buna ulaşınca metin istenmez; arama istekleri bütçeyle kesilmez, "
                                       "ayrıca sayılır.",
                                       minimum=1, maximum=EN_COK_BUTCE),
             **karar_ek,
         }, [])},
        {"name": "karar_getir",
         "description": "Kimliği bilinen kararın metnini alır ve kartını üretir; künye verilirse metinle karşılaştırılır. " + _ORTAK,
         "inputSchema": _sema({
             "kimlik": _ozellik("string", "Arama sonucundaki karar kimliği: Bedesten belge kimliği, emsal:<id> (UYAP "
                                "Emsal), danistay-ka:<id> (Danıştay Karar Arama), yargitay-site:<uuid> (Yargıtay Karar Arama) ya da "
                                "aym-bb:<uuid> / aym-nd:<uuid>."),
             "esas": _ozellik("string", "Karşılaştırılacak esas numarası (YYYY/N)."),
             "karar": _ozellik("string", "Karşılaştırılacak karar numarası (YYYY/N)."),
             "tarih": _ozellik("string", "Karşılaştırılacak karar tarihi (GG.AA.YYYY)."),
             "mahkeme_adi": _ozellik("string", "Karşılaştırılacak daire/mahkeme adı."),
             "metin": _ozellik("boolean", "Karar metnini de döndür (varsayılan false)."),
             **karar_ek,
         }, [] if karar_dosya_acik else ["kimlik"])},
        {"name": "mevzuat_madde",
         "description": "Mevzuat maddesinin metnini ve kenar başlığını, sade kartıyla birlikte döndürür (mevzuat.gov.tr). "
                        "Kart: kanun adı, madde, kenar başlığı, madde metni, resmî bağlantılar (sayfa, PDF, Resmî Gazete), "
                        "alınma saati; AYM iptal notu varsa en başta tek satır uyarı. " + _ORTAK_MEVZUAT,
         "inputSchema": _sema({
             "kanun": _KANUN,
             "madde": _ozellik("string", 'Madde: 136, 183/A, "geçici 3", "ek 2", "mükerrer 80".'),
             "tur": _TUR,
             **mevzuat_ek,
         }, ["kanun", "madde"])},
        {"name": "mevzuat_kart",
         "description": "Bir ya da daha çok madde için durum alanlı sade mevzuat kartı üretir. Kart: kanun adı, madde, "
                        "kenar başlığı, madde metni (yalnız OKUNDU), resmî bağlantılar (sayfa, PDF, Resmî Gazete), "
                        "'alındı: GG.AA.YYYY SS:DD' (önbellekten geldiyse '(önbellek)'; önbellek en çok 6 saat); AYM iptal "
                        "notu varsa en başta tek satır uyarı. " + _ORTAK_MEVZUAT,
         "inputSchema": _sema({
             "kanun": _KANUN,
             "maddeler": _ozellik("array", f"Maddeler (1-{EN_COK_MADDE}).", items={"type": "string"},
                                  minItems=1, maxItems=EN_COK_MADDE),
             "tur": _TUR,
             **mevzuat_ek,
         }, ["kanun", "maddeler"])},
        {"name": "degisiklik_koprusu",
         "description": "Değişiklik köprüsü, yalnız istenen madde için: maddenin bugünkü metni ve değişiklik etiketleri "
                        "(Mülga, Değişik, Ek, İptal, Yeniden düzenleme; madde, fıkra ve bent düzeyi, dipnot ve yürürlük "
                        "tablosu; etiket başına tek satır); en yeni değiştiren kanunun Resmî Gazete asıl metninden maddeyi "
                        "değiştiren hüküm, hemen öncesindeki ve sonrasındaki madde ana kanunu anıyorsa 'yerine gelen aday "
                        "(bitişik madde)', yalnız bunları anan geçiş fıkraları ve yalnız bunları kapsayan yürürlük bendi. "
                        "Değiştiren kanunun öbür maddeleri verilmez. Her kaynak OKUNDU / ERİŞİLEMEDİ / bulunamadı ve resmî "
                        "linkle yazılır; bulunamayan tahminle doldurulmaz. Mülga, değişik ya da iptal edilmiş bir hüküm "
                        "hakkında sonuç yazmadan önce çağrılır. " + _ORTAK_MEVZUAT,
         "inputSchema": _sema({
             "kanun": _KANUN,
             "madde": _ozellik("string", 'Madde: 107, "109/2" (fıkra), 183/A, "geçici 3".'),
             "fikra": _ozellik("integer", "Yalnız bu fıkranın etiketleri (madde düzeyindekiler her zaman)."),
         }, ["kanun", "madde"])},
        {"name": "dogrula",
         "description": "Taslak metindeki ya da verilen listedeki karar ve kanun maddesi atıflarını resmî kaynaklarda doğrular. "
                        "Karar: daire, esas ve karar numarası ile aranır; künye alan alan karşılaştırılır (✔/✘), resmî karar "
                        "linki verilir. Madde: resmî mevzuat sayfa linki, PDF linki ve maddenin ilk satırı. Bulunamayan atıf "
                        "için 'doğrulanamadı' yazılır, tahmini link ya da künye üretilmez. Tam metni okunamayan kararlar "
                        "'EK: OKUNAMAYANLAR' listesindedir. Çıktı sonunda 'KAYNAK LİNKLERİ (doğrulama için)' bloğu vardır. "
                        "Ağa yalnız ayıklanan atıf bilgisi (numara, daire, kanun, madde) gider; taslak metni gönderilmez. " + UYARI,
         "inputSchema": _sema({
             "metin": _ozellik("string", f"Taslak metni (en çok {EN_COK_TASLAK} karakter)."),
             "atiflar": _ozellik("array", f"Atıf listesi (1-{EN_COK_ATIF}); öğe dize ('HMK m.1', 'Yargıtay 3. HD E. 2024/1 "
                                 "K. 2024/2') ya da sözlük ({tur: karar, mahkeme, esas, karar, tarih, basvuru_no} / {tur: madde, "
                                 "kanun, madde, fikra, bent}). Verilirse 'metin' yerine kullanılır.",
                                 items={"type": ["string", "object"]}, minItems=1, maxItems=EN_COK_ATIF),
             "oku": _ozellik("boolean", "Bulunan kararların tam metnini okumayı dene (varsayılan true)."),
             "yargitay_site": _ozellik("boolean", "Yargıtay atıflarını ayrıca canlı Yargıtay Karar Arama sitesinde esas/karar "
                                       "numarasıyla ara (atıf başına bir istek; varsayılan false)."),
             **({"yargitay_kayit": _ozellik("boolean", "Yargıtay atıflarını ayrıca HUKUKKIT_KARAR_DIZIN altındaki kaydedilmiş "
                                            "karararama.yargitay.gov.tr sayfalarında ara (ağsız; varsayılan false).")}
                if karar_dosya_acik else {}),
         }, [])},
        {"name": "atif_listesi",
         "description": "Bu oturumda üretilmiş kartlardan KAYNAK LİNKLERİ ve EK bloklarını üretir; ağa çıkmaz. Dışarıdan kart "
                        "kabul etmez. Mevzuat kartları burada madde metni olmadan listelenir. " + UYARI,
         "inputSchema": _sema({
             "kart_nolari": _ozellik("array", "Listelenecek kartların kart_no değerleri; verilmezse oturumdaki bütün kartlar.",
                                     items={"type": "integer"}),
         }, [])},
    ]


# Bütün araçlar yalnız okur (resmî kaynaktan okuma + yerel önbellek). İşaret yoksa istemci aynı iletideki çağrıları tek
# tek yollar: her karar_getir araya giren yeni bir aramayı bekler. İşaretle küme
# birlikte gelir, sunucu yine tek tek işler (sunucu.oncelik); kaynağa paralel istek atılmaz.
SALT_OKUNUR = {"readOnlyHint": True, "openWorldHint": True}
LISTE_PAYI = 0.7        # karar_ara: sürenin en çok bu payı listelere, kalanı karar metinlerine (yoksa 0 metin okunuyordu)


# ------------------------------------------------------------------ araçlar
class Araclar:
    """Araç işleyicileri. Karar istemcisi süreç boyu tektir (aramada görülen künye `karar_getir`de kullanılır).
    Mevzuat istemcisi her çağrıda yeniden kurulur: yanıtsız istek kaydı bir çağrıyla sınırlı kalır.
    Hız sınırı ve engel kaydı diskteki önbellek klasöründe tutulduğu için çağrılar arasında korunur.

    `karar_tasiyici`, `mevzuat_tasiyici`, `saat`, `uyu` yalnız test içindir (sahte ağ ve sahte saat)."""

    def __init__(self, *, onbellek: Path | None = None, mevzuat_dizin: Path | None = None, dizin_ayardan: bool = True,
                 karar_tasiyici=None, aym_tasiyici=None, mevzuat_tasiyici=None, saat=None, uyu=None, gunluk=None,
                 bekleme: float | None = None, grup: str | None = None, karar_dizin: Path | None = None,
                 ysite_tasiyici=None):
        if grup is not None and grup not in GRUPLAR:
            raise ValueError(f"bilinmeyen araç grubu: {grup!r} ({', '.join(GRUPLAR)})")
        self.grup = grup
        self.sunucu_adi = "hukukkit" if grup is None else f"hukukkit-{grup}"
        self.onbellek_kok = onbellek_klasoru(onbellek)
        self.dizin = mevzuat_dizin if mevzuat_dizin is not None else (mevzuat_dizini() if dizin_ayardan else None)
        self._karar_tasiyici, self._mevzuat_tasiyici = karar_tasiyici, mevzuat_tasiyici
        self._aym_tasiyici = aym_tasiyici
        self._ysite_tasiyici = ysite_tasiyici
        try:
            self.karar_dizin = karar_dizin if karar_dizin is not None else (karar_dizini() if dizin_ayardan else None)
        except ayar.AyarHatasi as hata:
            self.karar_dizin = None
            print(f"UYARI: {hata}; karar araçlarında `dosya` parametresi kapalı", file=sys.stderr, flush=True)
        self.saat = saat or time.time
        self.uyu = uyu or time.sleep
        self.bekleme = bekleme
        self._gunluk = gunluk or (lambda s: print(s, file=sys.stderr, flush=True))
        self._karar_istemcisi: KararIstemcisi | None = None
        self._en_yeni_ek: frozenset = frozenset()       # paketlenen yanıtta yalnız en yeni bloğuna ait kart kimlikleri
        self._kartlar: OrderedDict[int, object] = OrderedDict()
        self._sayac = 0
        self.mevzuat_istek_sayisi = 0          # test ve günlük için (yalnız sayı)

    @property
    def dosya_acik(self) -> bool:
        """`dosya` parametresi yalnız klasör ayarlıysa ve platform bağ izlemeden açmayı destekliyorsa açıktır."""
        return self.dizin is not None and GUVENLI_ACMA

    @property
    def karar_dosya_acik(self) -> bool:
        return self.karar_dizin is not None and GUVENLI_ACMA

    # --- istemciler ---
    def _ek(self) -> dict:
        return {} if self.bekleme is None else {"bekleme": self.bekleme}

    def _karar(self) -> KararIstemcisi:
        if self._karar_istemcisi is None:
            self._karar_istemcisi = istemci_kur(Onbellek(self.onbellek_kok, saat=self.saat), tasiyici=self._karar_tasiyici,
                                                aym_tasiyici=self._aym_tasiyici, saat=self.saat, uyu=self.uyu,
                                                bekleme=self.bekleme, ysite_tasiyici=self._ysite_tasiyici)
        return self._karar_istemcisi

    def _mevzuat(self) -> MevzuatIstemcisi:
        return MevzuatIstemcisi(Onbellek(self.onbellek_kok, saat=self.saat), tasiyici=self._mevzuat_tasiyici, saat=self.saat,
                                uyu=self.uyu, **self._ek())

    # --- kart kaydı ve paket ---
    def _kaydet(self, kart) -> int:
        self._sayac += 1
        self._kartlar[self._sayac] = kart
        while len(self._kartlar) > EN_COK_KART:
            self._kartlar.popitem(last=False)
        return self._sayac

    @staticmethod
    def kart_ozeti(no: int, kart, *, metinli: bool = True) -> dict:
        if isinstance(kart, MevzuatKarti):
            if not metinli:
                kart = dataclasses.replace(kart, metin=None)
            return {"kart_no": no, "tur": "mevzuat", "atif": kart.atif, "durum": kart.durum.value,
                    "durum_nedeni": kart.durum_nedeni, "resmi_baglanti": getattr(kart, "sayfa_linki", None),
                    "pdf_baglantisi": getattr(kart, "pdf_linki", None), "rg_baglantisi": getattr(kart, "rg_linki", None),
                    "alinma_zamani": getattr(kart, "alinma_zamani", None), "onbellekten": kart.onbellekten,
                    "kaynak": getattr(kart, "kaynak", None), "kart_metni": kart_metni(kart),
                    "kart": {k: v for k, v in kart.sozluk().items() if k != "metin"}}     # metin kart_metni'ndedir
        return {"kart_no": no, "tur": "karar", "atif": kunye_metni(kart.kunye), "durum": kart.durum.value,
                "durum_nedeni": kart.durum_nedeni, "resmi_baglanti": kart.resmi_link, "kaynak": kart.kaynak,
                "karar_tarihi": kart.kunye.karar_tarihi, "alaka_sirasi": kart.alaka_sirasi,
                "bulma_kademesi": kart.bulma_kademesi, "gonderilen_sorgu": kart.gonderilen_sorgu,
                "kunye_uyarisi": kart.kunye_uyarisi, "alaka_sinifi": kart.alaka_sinifi, "alaka_gecis": kart.alaka_gecis,
                "alaka_notu": kart.alaka_notu, **_kademe_alanlari(kart), "kart": kart.sozluk()}

    @staticmethod
    def kisa_kart_ozeti(no: int, kart) -> dict:
        """Çıktı sınırı aşılınca: künye + link + alaka sınıfı (tam kart oturum kaydında, atif_listesi ile alınır)."""
        return {"kart_no": no, "tur": "karar", "atif": kunye_metni(kart.kunye), "durum": kart.durum.value,
                "resmi_baglanti": kart.resmi_link, "karar_tarihi": kart.kunye.karar_tarihi,
                "alaka_sinifi": kart.alaka_sinifi, "alaka_gecis": kart.alaka_gecis,
                **_kademe_alanlari(kart)}

    def _paket(self, nolu: list[tuple[int, object]], ek_satirlari: list[str] | None = None, *, kisa: bool = False, metinli: bool = True,
               **ek) -> dict:
        liste = atif_listesi([k for _, k in nolu])
        ek_blok = liste.ek
        if ek_satirlari:
            satirlar = [s for s in ek_blok.split("\n") if s != KAYIT_YOK]
            ek_blok = "\n".join(satirlar + ek_satirlari)
        ozetle = self.kisa_kart_ozeti if kisa else (lambda no, k: self.kart_ozeti(no, k, metinli=metinli))
        paket = {"kartlar": [ozetle(no, k) for no, k in nolu], "kaynak_linkleri": liste.kaynak_linkleri,
                 "ek": ek_blok}
        kademeler = _kademe_bloklari(nolu, getattr(self, "_en_yeni_ek", frozenset()))
        if kademeler:
            paket["kademeler"] = kademeler
        if any(k.durum is Durum.ERISILEMEDI for _, k in nolu) or any("ERİŞİLEMEDİ" in s for s in ek_satirlari or []):
            paket["yonerge"] = YINELEME
        paket.update(ek)
        if not (nolu and all(isinstance(k, MevzuatKarti) for _, k in nolu)):   # yalnız mevzuat kartı: uyarı yok
            paket["uyari"] = UYARI
        return _sona_al(paket)

    def _yeni(self, kartlar: list, ek_satirlari: list[str] | None = None, **ek) -> dict:
        return self._paket([(self._kaydet(k), k) for k in kartlar], ek_satirlari, **ek)

    @staticmethod
    def metin_uzunlugu(yapi: dict) -> int:
        """MCP içerik metninin (content[0].text) uzunluğu; `cagir` ile aynı biçim."""
        return len(json.dumps(yapi, ensure_ascii=False, indent=1))

    def _sinirli(self, kartlar: list, ek_satirlari: list[str] | None, sayfa: int, arama: dict,
                 sinir: int = CIKTI_SINIRI) -> dict:
        """karar_ara yanıtı: en çok `sinir` karakter. Aşarsa kısa kart (künye + link + alaka sınıfı) ve kısa arama
        özeti; yine aşarsa kartlar sonuç sayfalarına bölünür (cikti.sayfalara_bol), istenen `sayfa` verilir."""
        gecici = 10 ** 6                                     # ölçüm için kart_no yer tutucusu (en uzun basamak)
        if not kartlar and sayfa > 1:
            raise AracHatasi(sayfa_denetle(sayfa, 1, 0))
        tam = self._paket([(gecici, k) for k in kartlar], ek_satirlari, arama=arama)
        if sayfa == 1 and self.metin_uzunlugu(tam) <= sinir:
            sonuc = self._yeni(kartlar, ek_satirlari, arama=arama)
            sonuc["cikti"] = {"sayfa": 1, "toplam_sayfa": 1, "kart_sayisi": len(kartlar), "kisa_kart": False,
                              "sinir": sinir, "devami": None}
            return _sona_al(sonuc)
        kisa_arama = _kisa_arama(arama)
        gosterim = [kunye_kisalt(k) for k in kartlar]        # aşırı uzun künye alanı kısalır; kayda asıl kart girer

        def olc(bas: int, son: int) -> int:
            yapi = self._paket([(gecici, k) for k in gosterim[bas:son]], ek_satirlari, kisa=True, arama=kisa_arama)
            yapi["cikti"] = {"sayfa": gecici, "toplam_sayfa": gecici, "kart_sayisi": len(kartlar), "kisa_kart": True,
                             "sinir": sinir, "devami": f"devamı: sayfa={gecici}", "bu_sayfada": gecici,
                             "not": _KISA_NOT}
            return self.metin_uzunlugu(yapi)

        dilimler = sayfalara_bol(len(kartlar), olc, sinir)
        hata = sayfa_denetle(sayfa, len(dilimler), len(kartlar))
        if hata:
            raise AracHatasi(hata)
        bas, son = dilimler[sayfa - 1]
        nolu = [(self._kaydet(asil), g) for asil, g in zip(kartlar[bas:son], gosterim[bas:son])]
        sonuc = self._paket(nolu, ek_satirlari, kisa=True, arama=kisa_arama)
        sonuc["cikti"] = {"sayfa": sayfa, "toplam_sayfa": len(dilimler), "kart_sayisi": len(kartlar), "kisa_kart": True,
                          "sinir": sinir, "devami": devam_notu(sayfa, len(dilimler)), "bu_sayfada": son - bas,
                          "not": _KISA_NOT}
        return _sona_al(sonuc)

    @staticmethod
    def _erisilemedi(ne: str, hata: Exception, **ek) -> dict:
        """Aramanın kendisi başarısız (kart yok): durum ERİŞİLEMEDİ, EK'te bir satır."""
        neden = " ".join(str(hata).split()) or type(hata).__name__
        bos = atif_listesi([])
        paket = {"durum": Durum.ERISILEMEDI.value, "durum_nedeni": neden, "kartlar": [],
                 "kaynak_linkleri": bos.kaynak_linkleri,
                 "ek": f"{BASLIK_EK}\n- {ne} — durum: {Durum.ERISILEMEDI.value} — neden: {neden} — bağlantı yok",
                 "yonerge": YINELEME}
        paket.update(ek)
        paket["uyari"] = UYARI
        return paket

    # --- işleyiciler ---
    def _karar_dosyasi(self, a: dict):
        if not self.karar_dosya_acik:
            raise AracHatasi(KARAR_DOSYA_KAPALI if self.karar_dizin is None else DOSYA_PLATFORM)
        return guvenli_dosya(self.karar_dizin, a["dosya"], ortam="HUKUKKIT_KARAR_DIZIN", kapali=KARAR_DOSYA_KAPALI)

    def _karar_ara_dosya(self, a: dict) -> dict:
        _izinli(a, {"dosya", "sayfa"})
        cikti_sayfasi = _tam(a, "sayfa", 1, 1)
        yol = self._karar_dosyasi(a)
        try:
            liste = kayit.sonuc_listesi_oku(yol)
        except kayit.YerelDosyaHatasi as hata:
            raise AracHatasi(f"'dosya' okunamadı: {hata}") from None
        alinma = zaman_iso(self.saat())
        if liste.dogrulama_sayfasi or liste.hata_sayfasi:
            return self._erisilemedi("kaydedilmiş Yargıtay arama sayfası", Exception(liste.neden or "kaydedilmiş sayfa okunamadı"))
        kartlar = kayit.liste_kartlari(liste, alinma)
        return self._sinirli(kartlar, None, cikti_sayfasi, {
            "kaynak": kayit.KAYNAK_KAYIT, "toplam_bildirilen": liste.toplam_bildirilen, "siralama": liste.siralama,
            "alinma_zamani": alinma, "notlar": list(liste.notlar), "dosya_ozeti": liste.ozet, "arama_istek_sayisi": 0})

    def _karar_getir_dosya(self, a: dict) -> dict:
        _izinli(a, {"dosya", "metin"})
        yol = self._karar_dosyasi(a)
        metin_iste = _mantiksal(a, "metin", False)
        try:
            karar = kayit.karar_sayfasi_oku(yol)
        except kayit.YerelDosyaHatasi as hata:
            raise AracHatasi(f"'dosya' okunamadı: {hata}") from None
        kart = kayit.karardan_kart(karar, zaman_iso(self.saat()))
        ek = {"metin": karar.metin} if metin_iste else {}
        return self._yeni([kart], **ek)

    def karar_ara(self, a: dict) -> dict:
        if "dosya" in a:
            return self._karar_ara_dosya(a)
        _izinli(a, {"sorgu", "sorgular", "mahkeme", "adet", "siralama", "oku", "daire", "esas", "karar", "tarih_bas",
                    "tarih_bit", "sayfa", "kaynak_baslangic", "pencere_sayisi", "pencere_k", "kaynak_sayfa_sayisi",
                    "alaka_metin_sayisi", "aym_metin_sayisi", "istek_butcesi", "kol", "yerel", "zenginlestir",
                    "karsi_gorus", "alaka_denetimi", "sure_butcesi", "devam", "metin_kotasi", "dogrulanmadi",
                    "kademe_adet"})
        sorgu = _metin(a, "sorgu")
        sorgular = _metin_listesi(a, "sorgular", EN_COK_SORGULAR)
        mahkeme = a.get("mahkeme")
        if isinstance(mahkeme, str):
            mahkeme = [mahkeme]
        if mahkeme is not None and (not isinstance(mahkeme, list) or not all(isinstance(m, str) for m in mahkeme)):
            raise AracHatasi("'mahkeme' metin listesi olmalı")
        siralama = a.get("siralama", VARSAYILAN_SIRALAMA)
        if siralama not in SIRALAMALAR:
            raise AracHatasi("'siralama' " + " | ".join(SIRALAMALAR) + " olmalı")
        oku = _tam(a, "oku", 0, 0, EN_COK_OKU)
        adet = _tam(a, "adet", KAYNAK_SONUC, 1, EN_COK_SAYFA_BOYU)
        cikti_sayfasi = _tam(a, "sayfa", 1, 1)
        sayfa = _tam(a, "kaynak_baslangic", 1, 1)
        n_metin = (None if a.get("alaka_metin_sayisi") is None
                   else _tam(a, "alaka_metin_sayisi", VARSAYILAN_ALAKA_METIN, 0, EN_COK_ALAKA_METIN))
        n_aym = (None if a.get("aym_metin_sayisi") is None
                 else _tam(a, "aym_metin_sayisi", VARSAYILAN_ALAKA_METIN, 0, EN_COK_ALAKA_METIN))
        butce = None if a.get("istek_butcesi") is None else _tam(a, "istek_butcesi", VARSAYILAN_BUTCE, 1, EN_COK_BUTCE)
        sayi = None if a.get("pencere_sayisi") is None else _tam(a, "pencere_sayisi", VARSAYILAN_SAYI, 1, EN_COK_SAYI)
        k_adet = None if a.get("pencere_k") is None else _tam(a, "pencere_k", VARSAYILAN_K, 1, EN_COK_K)
        n_sayfa = (None if a.get("kaynak_sayfa_sayisi") is None
                   else _tam(a, "kaynak_sayfa_sayisi", VARSAYILAN_SAYFA_SAYISI, 1, EN_COK_SAYFA_SAYISI))
        esas, karar, daire = _metin(a, "esas"), _metin(a, "karar"), _metin(a, "daire")
        kol = a.get("kol", "otomatik")
        from ..daire import sade
        if not isinstance(kol, str) or sade(kol) not in KOLLAR:
            raise AracHatasi("'kol' " + " | ".join(KOLLAR) + " olmalı")
        kol = sade(kol)
        yerel = _mantiksal(a, "yerel", False)
        zengin = _mantiksal(a, "zenginlestir", False)
        karsi_iste = _mantiksal(a, "karsi_gorus", False)
        alaka_denetimi = _mantiksal(a, "alaka_denetimi", False)
        devam = _mantiksal(a, "devam", False)
        from ..karar.pencere import sure_butcesi_coz
        istenen = (None if a.get("sure_butcesi") is None
                   else _tam(a, "sure_butcesi", VARSAYILAN_SURE_BUTCESI, 0))
        try:
            sure = sure_butcesi_coz(None if istenen is None else min(istenen, EN_COK_SURE_BUTCESI))
        except SorguReddedildi as hata:
            raise AracHatasi(str(hata)) from None
        sure_notu = f"üst sınır {MCP_EN_COK_SURE} sn"
        if not 0 < sure <= MCP_EN_COK_SURE:
            sure_notu += f" (istenen {sure if istenen is None else istenen} sn, {MCP_EN_COK_SURE} sn'ye indirildi)"
            sure = MCP_EN_COK_SURE
        kota = (None if a.get("metin_kotasi") is None
                else _tam(a, "metin_kotasi", VARSAYILAN_METIN_KOTASI, 0, EN_COK_METIN_KOTASI))
        yeni_metin = cikti_sayfasi == 1         # çıktı sayfası çağrısında yeni metin okunmaz: sayfalar kararlı kalır
        dogr = _mantiksal(a, "dogrulanmadi", False)
        k_adet_kademe = _tam(a, "kademe_adet", VARSAYILAN_KADEME_ADET, 1, EN_COK_KADEME_ADET)
        if siralama != "alaka_tarih" and not alaka_denetimi:
            dogr = True                         # bu modda metin okunmaz: bütün kartlar DOĞRULANMADI, gizlenmez
        if not sorgu and not sorgular and not (esas or karar or daire):
            raise AracHatasi("'sorgu' ya da 'sorgular' gerekli (ya da esas/karar/daire süzgeci)")
        istemci = self._karar()
        bas = istemci.saat()
        istemci._bitis = bas + sure                      # çağrının tek süre sınırı
        istemci._sure = sure

        def sure_bilgisi() -> dict:
            gecen = round(istemci.saat() - bas, 1)
            return {"sure_sn": gecen, "sure_satiri": f"sure_sn: {gecen} (bütçe {sure} sn; {sure_notu})"}
        try:
            return self._karar_ara_ic(a, istemci, sorgu, sorgular, mahkeme, adet, siralama, sayfa, daire, esas, karar,
                                      sayi, k_adet, n_sayfa, n_metin, butce, n_aym, kol, yerel, zengin, alaka_denetimi,
                                      karsi_iste, oku, cikti_sayfasi, sure, devam, kota, yeni_metin, dogr, k_adet_kademe,
                                      sure_bilgisi)
        finally:
            istemci._bitis = None

    def _karar_ara_ic(self, a, istemci, sorgu, sorgular, mahkeme, adet, siralama, sayfa, daire, esas, karar, sayi,
                      k_adet, n_sayfa, n_metin, butce, n_aym, kol, yerel, zengin, alaka_denetimi, karsi_iste, oku,
                      cikti_sayfasi, sure, devam, kota, yeni_metin, dogr, kademe_adet, sure_bilgisi) -> dict:
        ortak = dict(mahkeme=mahkeme, adet=adet, siralama=siralama, tarih_bas=_metin(a, "tarih_bas"),
                     tarih_bit=_metin(a, "tarih_bit"), sayfa=sayfa, pencere_sayisi=sayi, pencere_k=k_adet,
                     kaynak_sayfa_sayisi=n_sayfa, alaka_metin_sayisi=n_metin, istek_butcesi=butce,
                     aym_metin_sayisi=n_aym, yerel=yerel, alaka_denetimi=alaka_denetimi, metin_kotasi=kota)
        ana_ortak = dict(ortak, sorgular=sorgular, daire=daire, esas=esas, karar=karar, kol=kol, zenginlestir=zengin)
        if not karsi_iste:
            try:
                sonuc = istemci.ara(sorgu, sure_butcesi=sure, liste_payi=LISTE_PAYI, devam=devam,
                                    yeni_metin=yeni_metin, **ana_ortak)
            except SorguReddedildi:
                raise
            except KararHatasi as hata:
                return self._erisilemedi("karar araması", hata, **sure_bilgisi())
            kartlar = kartlar_uret(istemci, sonuc, sorgu or "", oku)
            iz = ictihat_izi_ozeti(kartlar) if sonuc.kol is not None else None
            kismi = (sonuc.alaka or {}).get("kismi")
            return self._arama_paketi(istemci, sonuc, kartlar, ek_satirlari(sonuc), None, iz, kismi, cikti_sayfasi,
                                      dogr, kademe_adet, sure_bilgisi)

        # karsi_gorus=true: yalnız karşı görüş araması. Ana aday listesi ve sınıfları önbellekten; kayıt yoksa önce
        # kısa bir ana arama (süre ana : karşı bölüşülür).
        konu = sorgu or (sorgular[0] if sorgular else "")
        ana, ana_kaynak, ana_hatasi = None, None, None
        if konu:
            try:
                ana = istemci.ara(sorgu, yalniz_onbellek=True, yeni_metin=False, **ana_ortak)
                ana_kaynak = "önbellek"
                if ana is None:
                    pay = min(KARSI_ANA_SURE, max(1, sure * KARSI_ANA_SURE // (KARSI_ANA_SURE + KARSI_SURE)))
                    ana = istemci.ara(sorgu, sure_butcesi=pay, yeni_metin=yeni_metin, **ana_ortak)
                    ana_kaynak = f"bu çağrıda kısa ana arama (en çok {pay} sn)"
            except SorguReddedildi:
                raise
            except KararHatasi as hata:
                ana_kaynak, ana_hatasi = "ERİŞİLEMEDİ", " ".join(str(hata).split())
        ek: list[str] = []
        try:
            karsi_sonuc, karsi = karsi_gorus_ara(istemci, ana, konu, kol, sure_butcesi=sure, devam=devam,
                                                 yeni_metin=yeni_metin, **ortak)
        except SorguReddedildi:
            raise
        except KararHatasi as hata:
            karsi_sonuc, karsi = None, {"durum": "ERİŞİLEMEDİ", "neden": " ".join(str(hata).split())}
            ek = [f"- karşı görüş araması — durum: ERİŞİLEMEDİ — neden: {karsi['neden']} — bağlantı yok"]
        ana_kartlari = kartlar_uret(istemci, ana, konu, 0) if ana is not None else []
        if ana_kaynak is not None:
            alaka = (ana.alaka if ana is not None else None) or {}
            karsi["ana_arama"] = {"kaynak": ana_kaynak, "aday": len(ana_kartlari), "siniflar": alaka.get("siniflar"),
                                  "en_yeni_alakali_tarih": alaka.get("en_yeni_alakali_tarih"),
                                  "kismi": (alaka.get("kismi") or {}).get("not"), "hata": ana_hatasi,
                                  "uyarilar": list(ana.uyarilar) if ana is not None else [],
                                  "not": "ana arama kartları bu yanıtta yinelenmez (karsi_gorus=false ile alınır)"}
        kartlar, kismi = [], None
        if karsi_sonuc is not None:
            kartlar = kartlar_uret(istemci, karsi_sonuc, konu, oku)
            ek = ek + [s.replace("- ", "- karşı görüş: ", 1) for s in ek_satirlari(karsi_sonuc)]
            k = (karsi_sonuc.alaka or {}).get("kismi")
            if k:
                kismi = dict(k, **{"not": f"karşı görüş {k['not']}"
                                   + (" (karsi_gorus=true ile birlikte)" if k.get("devam") else "")})
        else:
            karsi_sonuc = AramaSonucu((), None, sayfa, adet, siralama, zaman_iso(istemci.saat()), False)
        iz = ictihat_izi_ozeti(ana_kartlari + kartlar) if karsi_sonuc.kol is not None else None
        return self._arama_paketi(istemci, karsi_sonuc, kartlar, ek, karsi, iz, kismi, cikti_sayfasi, dogr, kademe_adet,
                                  sure_bilgisi, karsi_cagrisi=True)

    def _arama_paketi(self, istemci, sonuc, kartlar, ek, karsi, iz, kismi, cikti_sayfasi, dogr, kademe_adet,
                      sure_bilgisi, karsi_cagrisi: bool = False) -> dict:
        from ..karar.kademe import EN_YENI_BASLIK
        alaka = sonuc.alaka or {}
        en_yeni_bilgi = alaka.get("en_yeni") if isinstance(alaka.get("en_yeni"), dict) else None
        gosterilen, ozet = kart_suz(kartlar, dogr, kademe_adet, kol_aramasi=sonuc.kol is not None,
                                    karsi_cagrisi=karsi_cagrisi, en_yeni=en_yeni_bilgi,
                                    elenen=alaka.get("elenen_metinsiz"))
        ek_kimlik = ozet.pop("_ek_kimlik")
        blok = ozet.pop("_blok")
        en_yeni = ozet["en_yeni_alakali"]
        bilgi = sure_bilgisi()
        ozet["sure_satiri"] = bilgi["sure_satiri"]
        en_yeni_blok = None
        if en_yeni_bilgi is not None and en_yeni_bilgi.get("durum") != "UYGULANMADI":
            # kart_no yer tutucuyla (ölçüm için en uzun basamak); kartlar kaydedilince gerçek numara yazılır
            en_yeni_blok = {"baslik": EN_YENI_BASLIK, "ilke": en_yeni_bilgi.get("ilke"),
                            "aday": en_yeni_bilgi.get("aday"),
                            "kararlar": [{"kart_no": 10 ** 6, "atif": kunye_metni(k.kunye),
                                          "karar_tarihi": k.kunye.karar_tarihi, "alaka_sinifi": k.alaka_sinifi,
                                          "resmi_baglanti": k.resmi_link, "ana_listede": k.kimlik not in ek_kimlik,
                                          "_kimlik": k.kimlik} for k in blok]}
            if not blok:
                en_yeni_blok["not"] = "en yeni bloğunda ALAKALI ya da okunmamış aday yok"
        self._en_yeni_ek = ek_kimlik
        try:
            sonuc_yapi = self._sinirli(gosterilen, ek, cikti_sayfasi, {
                "sure_sn": bilgi["sure_sn"], "kismi": kismi, "ozet": ozet, "en_yeni": en_yeni_blok,
                "karsi_gorus": karsi, "ictihat_izi": iz,
                "kaynak": sonuc.kaynak, "siralama": sonuc.siralama, "kaynak_baslangic": sonuc.sayfa,
                "adet": sonuc.sayfa_boyu, "toplam_bildirilen": sonuc.toplam_bildirilen,
                "onbellekten": sonuc.onbellekten, "alinma_zamani": sonuc.alinma_zamani,
                "en_yeni_alakali_tarih": en_yeni["karar_tarihi"] if en_yeni else None,
                "alaka": alaka, "kol": sonuc.kol, "listeler": list(sonuc.listeler),
                "uyarilar": list(sonuc.uyarilar), "arama_istek_sayisi": sonuc.istek_sayisi,
                "toplam_istek_sayisi": istemci.istek_sayisi})
        finally:
            self._en_yeni_ek = frozenset()
        no_kimlik = {}
        for kk in sonuc_yapi.get("kartlar", []):
            kart = self._kartlar.get(kk.get("kart_no"))
            if kart is not None and getattr(kart, "kimlik", None):
                no_kimlik[kart.kimlik] = kk["kart_no"]
        hedef = (sonuc_yapi.get("arama") or {}).get("en_yeni")
        for d in (hedef or {}).get("kararlar") or []:
            d["kart_no"] = no_kimlik.get(d.pop("_kimlik", None))        # bu sayfada değilse None
        if en_yeni:                              # hangi kart olduğu görünsün (bu sayfadaysa kart_no)
            if en_yeni.get("kimlik") in no_kimlik:
                sonuc_yapi["arama"]["ozet"]["en_yeni_alakali"]["kart_no"] = no_kimlik[en_yeni["kimlik"]]
        return sonuc_yapi

    def karar_getir(self, a: dict) -> dict:
        if "dosya" in a:
            return self._karar_getir_dosya(a)
        _izinli(a, {"kimlik", "esas", "karar", "tarih", "mahkeme_adi", "metin"})
        kimlik = _metin(a, "kimlik", zorunlu=True)
        alanlar = [_metin(a, ad) for ad in ("mahkeme_adi", "esas", "karar", "tarih")]
        metin_iste = _mantiksal(a, "metin", False)
        kunye = Kunye(*alanlar) if any(alanlar) else None
        kart, karar = kart_getir(self._karar(), kimlik, kunye)
        ek = {"metin": (karar.metin if karar is not None else None)} if metin_iste else {}
        return self._yeni([kart], **ek)

    def _mevzuat_ortak(self, a: dict, ek_adlar: set[str]) -> tuple[str, str | None, Path | None]:
        _izinli(a, {"kanun", "tur", "dosya"} | ek_adlar)
        if "dosya" in a and not self.dosya_acik:
            raise AracHatasi(DOSYA_KAPALI if self.dizin is None else DOSYA_PLATFORM)
        kanun = _metin(a, "kanun", zorunlu=True)
        tur = _metin(a, "tur")
        yol = guvenli_dosya(self.dizin, a["dosya"]) if "dosya" in a else None
        return kanun, tur, yol

    def mevzuat_kart(self, a: dict) -> dict:
        kanun, tur, yol = self._mevzuat_ortak(a, {"maddeler"})
        maddeler = _metin_listesi(a, "maddeler", EN_COK_MADDE, zorunlu=True)
        if yol is not None:
            kartlar = [kart_dosyadan(yol, kanun, m, self.saat) for m in maddeler]
        else:
            istemci = self._mevzuat()
            kartlar = [kart_uret(istemci, kanun, m, tur=tur) for m in maddeler]
            self.mevzuat_istek_sayisi += istemci.istek_sayisi
        return self._yeni(kartlar, **self._mevzuat_ek(kartlar))

    def mevzuat_madde(self, a: dict) -> dict:
        kanun, tur, yol = self._mevzuat_ortak(a, {"madde"})
        if type(a.get("madde")) is int:                      # istemci 344'ü sayı olarak gönderebilir
            a = {**a, "madde": str(a["madde"])}
        madde = _metin(a, "madde", zorunlu=True)
        if yol is not None:
            kart = kart_dosyadan(yol, kanun, madde, self.saat)
            sonuc, _, _, _ = madde_dosyadan(yol, kanun, madde, self.saat)
        else:
            istemci = self._mevzuat()
            kart = kart_uret(istemci, kanun, madde, tur=tur)
            sonuc = None
            if kart.durum is not Durum.ERISILEMEDI:
                try:   # aynı istemci: belge bellekte, yeni istek gitmez
                    sonuc = istemci.madde_getir(kart.kimlik or kanun, madde, tur)
                except KararHatasi:
                    sonuc = None
            self.mevzuat_istek_sayisi += istemci.istek_sayisi
        m = sonuc.madde if sonuc is not None else None
        madde_bilgisi = {
            "bulundu": m is not None, "madde_etiketi": kart.madde_etiketi,
            "kenar_basligi": dipnot_imlerini_sil(m.baslik) if m else None,
            "metin": dipnot_imlerini_sil(sonuc.metin) if sonuc is not None else None,
            "fikralar": [{"no": f.no, "metin": dipnot_imlerini_sil(f.metin)} for f in m.fikralar] if m else [],
            # kartla aynı değer (madde düzeyi; mevzuat.kart.islenemeyen_maddede)
            "islenemeyen_var": kart.islenemeyen_uyarisi if sonuc is not None else None,
        }
        return self._yeni([kart], madde=madde_bilgisi, **self._mevzuat_ek([kart]))

    def degisiklik_koprusu(self, a: dict) -> dict:
        _izinli(a, {"kanun", "madde", "fikra"})
        kanun = _metin(a, "kanun", zorunlu=True)
        madde = _metin(a, "madde", zorunlu=True)
        fikra = a.get("fikra")
        if fikra is not None and (isinstance(fikra, bool) or not isinstance(fikra, int)):
            raise AracHatasi("'fikra' tamsayı olmalı")
        istemci = self._mevzuat()
        try:
            kart = kopru_uret(istemci, kanun, madde, fikra)
        finally:
            self.mevzuat_istek_sayisi += istemci.istek_sayisi
        sozluk = kart.sozluk()
        return {"kartlar": [{"kart_no": None, "tur": "kopru", "atif": kart.atif, "durum": kart.durum.value,
                             "durum_nedeni": kart.durum_nedeni, "kart_metni": kart.metin()}],
                "kopru": sozluk, "kaynak_linkleri": kart.kaynak_linkleri(),
                "ek": "\n".join(["## EK: OKUNAMAYAN VEYA DOĞRULANAMAYAN KAYITLAR"]
                                 + [k.satir() for k in kart.kaynaklar if k.durum != "OKUNDU"]
                                 + [f"- {b}" for b in kart.bulunamayanlar])}

    @staticmethod
    def _mevzuat_ek(kartlar: list) -> dict:
        if any(k.durum is Durum.ERISILEMEDI for k in kartlar):
            return {"arama_linki": ARAMA_SAYFASI, "mevzuat_yonergesi": MEVZUAT_YONERGE}
        return {}

    def dogrula(self, a: dict) -> dict:
        _izinli(a, {"metin", "atiflar", "oku", "yargitay_site", "yargitay_kayit"})
        ysite = _mantiksal(a, "yargitay_site", False)
        ykayit = _mantiksal(a, "yargitay_kayit", False)
        if ykayit and not self.karar_dosya_acik:
            raise AracHatasi(KARAR_DOSYA_KAPALI if self.karar_dizin is None else DOSYA_PLATFORM)
        oku = _mantiksal(a, "oku", True)
        atiflar = a.get("atiflar")
        metin = a.get("metin")
        if atiflar is None and metin is None:
            raise AracHatasi("'metin' ya da 'atiflar' verilmeli")
        if atiflar is not None:
            if not isinstance(atiflar, list) or not 1 <= len(atiflar) <= EN_COK_ATIF:
                raise AracHatasi(f"'atiflar' 1-{EN_COK_ATIF} öğeli liste olmalı")
            for oge in atiflar:
                if isinstance(oge, str):
                    parcalar = [oge]
                elif isinstance(oge, dict):
                    if any(not isinstance(v, (str, int, type(None))) or isinstance(v, bool) for v in oge.values()):
                        raise AracHatasi("'atiflar' sözlük öğelerinin değerleri metin ya da sayı olmalı")
                    parcalar = [v if isinstance(v, str) else str(v) for v in oge.values() if v is not None]
                else:
                    raise AracHatasi("'atiflar' öğeleri dize ya da sözlük olmalı")
                for parca in parcalar:
                    if len(parca) > EN_COK_METIN:
                        raise AracHatasi(f"atıf en çok {EN_COK_METIN} karakter olmalı")
            metin = None
        else:
            if not isinstance(metin, str) or not metin.strip():
                raise AracHatasi("'metin' boş olmayan dize olmalı")
            if len(metin) > EN_COK_TASLAK:
                raise AracHatasi(f"'metin' en çok {EN_COK_TASLAK} karakter olmalı")
        kaynak = ResmiKaynak(self._karar(), self._mevzuat(), yargitay_site=ysite,
                             yargitay_kayit=self.karar_dizin if ykayit else None)
        try:
            sonuc = dogrula_sozluk(metin, atiflar, kaynak=kaynak, oku=oku)
        except (TypeError, ValueError) as hata:
            raise AracHatasi(str(hata)) from None
        for k in sonuc.get("kartlar", []):
            k.setdefault("durum", k.get("sonuc", ""))
        return sonuc

    def atif_listesi(self, a: dict) -> dict:
        _izinli(a, {"kart_nolari"})
        nolar = a.get("kart_nolari")
        if nolar is None:
            return self._paket(list(self._kartlar.items()), metinli=False)
        if not isinstance(nolar, list) or not all(isinstance(n, int) and not isinstance(n, bool) for n in nolar):
            raise AracHatasi("'kart_nolari' tamsayı listesi olmalı")
        eksik = [n for n in nolar if n not in self._kartlar]
        if eksik:
            raise AracHatasi("bu oturumda üretilmemiş (ya da kayıttan düşmüş) kart_no: " + ", ".join(map(str, eksik[:20])))
        return self._paket([(n, self._kartlar[n]) for n in nolar], metinli=False)

    # --- MCP arayüzü ---
    def _acik_adlar(self) -> tuple[str, ...] | None:
        return None if self.grup is None else GRUPLAR[self.grup]

    def tanimlar(self) -> list[dict]:
        adlar = self._acik_adlar()
        return [{**t, "annotations": dict(SALT_OKUNUR)} for t in arac_tanimlari(self.dosya_acik, self.karar_dosya_acik)
                if adlar is None or t["name"] in adlar]

    def cagir(self, ad: str, argumanlar: dict) -> dict:
        adlar = self._acik_adlar()
        if adlar is not None and ad not in adlar:
            raise KeyError(ad)
        islev = {"karar_ara": self.karar_ara, "karar_getir": self.karar_getir, "mevzuat_madde": self.mevzuat_madde,
                 "mevzuat_kart": self.mevzuat_kart, "atif_listesi": self.atif_listesi, "dogrula": self.dogrula,
                 "degisiklik_koprusu": self.degisiklik_koprusu}[ad]
        bas = time.monotonic()
        try:
            yapi = islev(argumanlar)
        except CozumHatasi as hata:
            adaylar = [{"kimlik": k, "ad": a, "rg_tarihi": r} for k, a, r in hata.adaylar]
            return self._hata(ad, bas, str(hata), {"adaylar": adaylar})
        except (AracHatasi, SorguReddedildi, YerelDosyaHatasi, ayar.AyarHatasi) as hata:
            return self._hata(ad, bas, str(hata))
        except KararHatasi as hata:    # işleyicinin yakalamadığı erişim hatası (beklenmez): ERİŞİLEMEDİ olarak bildir
            yapi = self._erisilemedi(ad, hata)
        except Exception as hata:      # noqa: BLE001  — iç ayrıntı ve yığın izi istemciye ve günlüğe yazılmaz
            return self._hata(ad, bas, _ic_hata_iletisi(ad, argumanlar, hata), gunluk_turu=type(hata).__name__)
        sayim: dict[str, int] = {}
        for k in yapi.get("kartlar", []):
            sayim[k["durum"]] = sayim.get(k["durum"], 0) + 1
        if not yapi.get("kartlar") and yapi.get("durum"):
            sayim[yapi["durum"]] = 1
        ozet = ",".join(f"{d}:{n}" for d, n in sorted(sayim.items())) or "kart yok"
        self._gunluk(f"hukukkit mcp: {ad} durum={ozet} süre={time.monotonic() - bas:.2f}s")
        return {"content": [{"type": "text", "text": json.dumps(yapi, ensure_ascii=False, indent=1)}],
                "structuredContent": yapi, "isError": False}

    def _hata(self, ad: str, bas: float, ileti: str, ek: dict | None = None, gunluk_turu: str = "") -> dict:
        self._gunluk(f"hukukkit mcp: {ad} hata={gunluk_turu or 'kullanım'} süre={time.monotonic() - bas:.2f}s")
        if ad in MEVZUAT_ARACLARI:
            return {"content": [{"type": "text", "text": f"HATA: {ileti}"}], "structuredContent": {"hata": ileti, **(ek or {})},
                    "isError": True}
        yapi = {"hata": ileti, **(ek or {}), "uyari": UYARI}
        return {"content": [{"type": "text", "text": f"HATA: {ileti}\n{UYARI}"}], "structuredContent": yapi, "isError": True}
