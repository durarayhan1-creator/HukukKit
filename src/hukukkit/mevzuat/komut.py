"""Mevzuat arama, madde getirme ve mevzuat kartı üretme.

  ara     SÖZCÜK [--tur kanun|yonetmelik|teblig|cb_karari|KOD] [--adet N]   (başlıkta arar)
  madde   KANUN MADDE                    (madde metnini ve kenar başlığını yazar)
  kart    KANUN MADDE [MADDE ...] [--rg-denetle] [--rg-yok]
                                        (durum, madde metni ve bağlantılı kart; atif-listesi'ne verilebilir)
  madde/kart ... --dosya YOL.html             (tarayıcıdan kaydedilmiş sayfayı AĞSIZ okur)

KANUN dört biçimde verilir: kimlik ("<tür>.<tertip>.<numara>", ör. sayfa adresindeki MevzuatTur/MevzuatTertip/MevzuatNo),
kanun numarası, kısaltma (HMK, TBK, TMK, İİK, "Tebligat" …) ya da TAM ad (resmî aramada tam eşleşme; aynı adla birden çok
kayıt varsa otomatik seçim yapılmaz, adaylar listelenir). Numara ve kısaltmada önce kayıt tablosundaki tertip, yoksa tertip
5 -> 3 -> 4 denenir (en çok 3 tertip); sayfadaki Kanun Numarası istenen numarayla doğrulanır. MADDE: 136, 183/A, "geçici 3", "ek 2".

Metin önce HTML tam metinden alınır; HTML yanıt vermezse ya da sayfadan madde çıkmazsa resmî PDF indirilir ve metne çevrilir.
Kartta `yol` HTML, PDF ya da yerel dosya yazar; PDF yolunda dipnotlar ayrıştırılamaz ve sayfa sonu kelime bölünmesi olabilir.
Kart kanun adı, madde, kenar başlığı, madde metni (yalnız OKUNDU), sayfa, PDF ve Resmî Gazete bağlantısı (künyedeki RG
tarih/sayısından isteksiz kurulur; bulunamazsa ana sayfa) ve alınma saatini ("alındı: GG.AA.YYYY SS:DD", Türkiye saati;
önbellekten geldiyse "(önbellek)") taşır. AYM iptal notu varsa en başta tek satır uyarıdır; yürürlüğü durdurma ve
işlenemeyen hükümler de tek satır uyarıdır. Resmî kaynaktan alınan madde güncel sayılır; tarih iddiası yazılmaz. Dipnot
imleri ("[1]") ad, başlık ve metinden sıyrılır; metindeki parantezli ibareler aynen kalır. Önbellek en çok 6 saat
kullanılır. Ek istek yalnız seçenekle: --rg-denetle (RG adresine HEAD). Kart, metni Resmî Gazete ve PDF ile elle
karşılaştırmanın yerini tutmaz; süre, vade ve parasal sınır içeren maddeleri resmî PDF'te okuyun.

--dosya ile kaynak "kullanıcı kaydı, yerel dosya" olur; durum en çok OKUNDU. Desteklenen kayıtlar: tam metin çerçevesi
(Yalnız HTML), srcdoc'lu tek dosya HTML, MHTML, Safari webarchive. Ayrıştırıcının bulamadığı bölümler açıkça yazılır.

Kaynak: mevzuat.gov.tr. BELGELENMEMİŞ iç uçlar kullanılır; kullanım koşulu metni bulunamamıştır. İstekler arasında en az 1 sn
beklenir. 429'da kaynak başına 10 dakikada bir kez Retry-After (yoksa 2 dk, en çok 5 dk) beklenip devam edilir; ikinci
429'da kaynak ERİŞİLEMEDİ. Öteki erişim sınırı ya da engel belirtisinde İSTEK YİNELENMEZ; kaynak bir süre kapatılır.
Zaman aşımında ve kopan bağlantıda bir kez yeniden denenir; yine yanıt yoksa aynı istek kısa süre atılmaz. ERİŞİLEMEDİ kartına resmî arama bağlantısı ve "sayfayı tarayıcıda açıp
kaydedin, --dosya ile okutun" yönergesi yazılır.

Durum: OKUNDU (madde metni resmî sayfadan/PDF'ten alındı, sayfadaki künye kimlikle tutarlı), YALNIZ_KÜNYE, ERİŞİLEMEDİ.

Çıkış kodu: 0 başarılı, 1 erişilemedi (en az bir kayıt), 2 kullanım, sorgu ya da çözüm hatası.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

from .. import ag
from ..arg import Ayristirici
from ..ayar import AyarHatasi
from ..hatalar import CozumHatasi, KararHatasi, SorguReddedildi
from ..karar.onbellek import Onbellek, onbellek_klasoru
from ..karar.tipler import Durum
from .istemci import EN_COK_ADET, VARSAYILAN_ADET, MevzuatIstemcisi
from .kart import (MevzuatKarti, aym_satiri, islenemeyen_maddede, kart_dosyadan, kart_satirlari, kart_uret, madde_dosyadan,
                   uyari_satirlari)
from .tipler import (ARAMA_SAYFASI, KAYNAK_ADI, TUR_KODLARI, YEREL_KAYNAK, YONERGE, NotSinifi, alindi_metni,
                     dipnot_imlerini_sil, rg_linki_kur)
from .yerel import YerelDosyaHatasi

BEKLEME_ORTAM = "HUKUKKIT_MEVZUAT_BEKLEME"


class _KullanimHatasi(Exception):
    pass


def _ayristirici(prog: str) -> Ayristirici:
    ap = Ayristirici(prog=prog, description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    alt = ap.add_subparsers(dest="komut", required=True, title="komutlar", parser_class=Ayristirici)
    ortak = argparse.ArgumentParser(add_help=False)
    ortak.add_argument("--bekleme", metavar="SN", help=f"istekler arası bekleme, saniye (varsayılan {ag.VARSAYILAN_BEKLEME:g}; 1'in altına inmez; "
                       f"ya da {BEKLEME_ORTAM})")
    ortak.add_argument("--onbellek", metavar="KLASÖR", type=Path,
                       help="önbellek klasörü (ya da HUKUKKIT_ONBELLEK / ayar dosyası; verilmezse kullanıcı önbellek klasörü)")
    ortak.add_argument("--onbellek-yok", action="store_true",
                       help="yanıt önbelleğini okuma ve yazma (hız sınırı ve engel durumu yine tutulur)")
    ortak.add_argument("--json", action="store_true", help="çıktıyı JSON olarak yaz")

    a = alt.add_parser("ara", parents=[ortak], help="mevzuat başlığında ara")
    a.add_argument("sozcuk", metavar="SÖZCÜK", help="aranacak ifade (başlıkta)")
    a.add_argument("--tur", metavar="TÜR", help=f"mevzuat türü: {', '.join(TUR_KODLARI)} ya da sayı kodu; verilmezse hepsi")
    a.add_argument("--adet", type=int, default=VARSAYILAN_ADET, metavar="N",
                   help=f"sonuç sayısı (varsayılan {VARSAYILAN_ADET}, en çok {EN_COK_ADET})")

    m = alt.add_parser("madde", parents=[ortak], help="madde metnini ve kenar başlığını yaz")
    m.add_argument("kanun", metavar="KANUN", help="kimlik (1.5.N), kanun numarası, kısaltma ya da tam ad")
    m.add_argument("madde", metavar="MADDE", help='madde: 136, 183/A, "geçici 3", "ek 2", "mükerrer 80"')
    m.add_argument("--tur", metavar="TÜR", help="ad aramasında mevzuat türü (ör. teblig)")
    m.add_argument("--dosya", metavar="YOL.html", help="tarayıcıdan kaydedilmiş sayfayı ağsız oku (KANUN yalnız karşılaştırma için)")

    k = alt.add_parser("kart", parents=[ortak], help="durum, madde metni ve bağlantılı mevzuat kartı üret")
    k.add_argument("kanun", metavar="KANUN", help="kimlik (1.5.N), kanun numarası, kısaltma ya da tam ad")
    k.add_argument("maddeler", nargs="+", metavar="MADDE", help="bir ya da daha çok madde")
    k.add_argument("--tur", metavar="TÜR", help="ad aramasında mevzuat türü (ör. teblig)")
    k.add_argument("--rg-denetle", action="store_true", help="Resmî Gazete adresini HEAD ile denetle (bir ek istek)")
    k.add_argument("--rg-yok", action="store_true", help="Resmî Gazete bağlantısını kurma (bağlantı ana sayfa olur)")
    k.add_argument("--dosya", metavar="YOL.html", help="tarayıcıdan kaydedilmiş sayfayı ağsız oku (KANUN yalnız karşılaştırma için)")
    return ap


def _bekleme(deger: str | None) -> float:
    ham = deger if deger is not None else os.environ.get(BEKLEME_ORTAM)
    if ham is None or not str(ham).strip():
        return ag.VARSAYILAN_BEKLEME
    try:
        sn = float(str(ham).strip().replace(",", "."))
    except ValueError:
        raise _KullanimHatasi("bekleme saniye cinsinden sayı olmalı") from None
    if sn != sn or sn in (float("inf"), float("-inf")):
        raise _KullanimHatasi("bekleme saniye cinsinden sayı olmalı")
    if sn < 1.0:
        print("NOT: bekleme 1 sn'nin altına inemez; 1 sn kullanılıyor.", file=sys.stderr)
    return sn


def _istemci(a, tasiyici, saat, uyu) -> MevzuatIstemcisi:
    try:
        kok = onbellek_klasoru(a.onbellek)
    except AyarHatasi as hata:
        raise _KullanimHatasi(str(hata)) from None
    saat = saat or time.time
    return MevzuatIstemcisi(Onbellek(kok, saat=saat), bekleme=_bekleme(a.bekleme), tasiyici=tasiyici, saat=saat,
                            uyu=uyu or time.sleep, onbellek_kullan=not a.onbellek_yok)


def istemci_saat(a):
    return getattr(a, "_saat", None) or time.time


def _json_yaz(nesne) -> None:
    print(json.dumps(nesne, ensure_ascii=False, indent=2))


def _cozum_hatasi(hata: CozumHatasi) -> _KullanimHatasi:
    satirlar = [str(hata)]
    for kimlik, ad, rg in hata.adaylar:
        satirlar.append(f"  aday: {kimlik} | {ad} | RG: {rg or 'bilinmiyor'}")
    return _KullanimHatasi("\n".join(satirlar))


def _erisilemedi(hata: KararHatasi, json_mi: bool) -> int:
    if json_mi:
        _json_yaz({"kaynak": KAYNAK_ADI, "durum": Durum.ERISILEMEDI.value, "durum_nedeni": str(hata),
                   "arama_linki": ARAMA_SAYFASI, "yonerge": YONERGE})
    print(f"{Durum.ERISILEMEDI.value}: {hata}", file=sys.stderr)
    print(f"YÖNERGE: {YONERGE}", file=sys.stderr)
    return 1


def _ara(a, istemci) -> int:
    sonuc = istemci.arama(a.sozcuk, a.tur, a.adet)
    if a.json:
        _json_yaz({"kaynak": sonuc.kaynak, "toplam_bildirilen": sonuc.toplam_bildirilen, "onbellekten": sonuc.onbellekten,
                   "alinma_zamani": sonuc.alinma_zamani, "kayitlar": [dict(vars(k)) for k in sonuc.kayitlar]})
        return 0
    toplam = "bilinmiyor" if sonuc.toplam_bildirilen is None else f"{sonuc.toplam_bildirilen} (doğrulanmamış)"
    print(f"kaynak: {sonuc.kaynak} | sonuç: {len(sonuc.kayitlar)} | sunucunun bildirdiği toplam: {toplam} | "
          f"önbellekten: {'evet' if sonuc.onbellekten else 'hayır'}")
    if not sonuc.kayitlar:
        print("sonuç yok")
    for i, k in enumerate(sonuc.kayitlar, 1):
        print(f"{i}. {k.ad}\n   kimlik: {k.kimlik} | tür: {k.tur_adi or '?'} | no: {k.no or '?'} | "
              f"kabul: {k.kabul_tarihi or '?'} | RG: {k.rg_tarihi or '?'} sayı {k.rg_sayisi or '?'}")
    return 0


def _madde(a, istemci) -> int:
    yerel = a.dosya is not None
    tutarli, gerekce, bicim = None, "", ""
    if yerel:
        sonuc, sayfa, tutarli, gerekce = madde_dosyadan(a.dosya, a.kanun, a.madde, istemci_saat(a))
        bicim = f"{sayfa.bicim}; dosya özeti (sha256, ilk 16): {sayfa.ozet}"
        eksikler = sayfa.notlar + sonuc.eksikler
    else:
        sonuc = istemci.madde_getir(a.kanun, a.madde, a.tur)
        eksikler = sonuc.eksikler
    m, k = sonuc.madde, sonuc.kimlik
    rg_linki, rg_notu = rg_linki_kur(sonuc.kunye.rg_tarihi, sonuc.kunye.rg_sayisi)      # ağ isteği yok
    if a.json:
        _json_yaz({"kaynak": YEREL_KAYNAK if yerel else KAYNAK_ADI, "kimlik": k.dize if k else None,
                   "kimlik_tutarli": tutarli, "kimlik_gerekcesi": gerekce or None, "kayit_bicimi": bicim or None,
                   "eksik_bolumler": list(eksikler), "yol": sonuc.yol, "uyarilar": list(sonuc.uyarilar),
                   "madde": sonuc.anahtar.atif,
                   "madde_etiketi": sonuc.anahtar.etiket, "bulundu": sonuc.bulundu, "ilk_satir": sonuc.ilk_satir,
                   "kenar_basligi": dipnot_imlerini_sil(m.baslik) if m else None,
                   "metin": dipnot_imlerini_sil(sonuc.metin),
                   "fikralar": [{"no": f.no, "metin": dipnot_imlerini_sil(f.metin)} for f in m.fikralar] if m else [],
                   "kunye": dict(vars(sonuc.kunye)),
                   "islenemeyen_var": islenemeyen_maddede(sonuc), "sayfa_linki": k.sayfa_linki if k else None,
                   "pdf_linki": k.pdf_linki if k else None, "rg_linki": rg_linki, "rg_notu": rg_notu,
                   "alinma_zamani": sonuc.alinma_zamani,
                   "onbellekten": sonuc.onbellekten})
        return 0
    siniflar = {n.sinif for n in sonuc.notlar}
    for satir in aym_satiri(NotSinifi.AYM_IPTAL in siniflar):        # AYM iptal uyarısı en başta, tek satır
        print(satir)
    ad = dipnot_imlerini_sil(sonuc.kunye.ad) or (k.dize if k else "mevzuat adı bulunamadı")
    baslik = dipnot_imlerini_sil(m.baslik) if m else ""
    print(f"{ad} {sonuc.anahtar.atif}" + (f" ({baslik})" if baslik else ""))
    if yerel:
        print(f"KAYNAK: {YEREL_KAYNAK} ({bicim}); kaydın tarihi bilinmiyor.")
        print(f"kimlik karşılaştırması: {'tutarlı' if tutarli else 'TUTARSIZ ya da doğrulanamadı'} — {gerekce}")
    if m is None:
        print(f"{sonuc.anahtar.etiket} metinde bulunamadı.")
    else:
        print()
        print(dipnot_imlerini_sil(m.metin))
        print()
    for satir in uyari_satirlari(NotSinifi.YURURLUK_DURDURMA in siniflar, islenemeyen_maddede(sonuc)):
        print(satir)
    print(f"yol: {sonuc.yol}")
    for u in sonuc.uyarilar:
        print(f"UYARI: {u}")
    for e in eksikler:
        if "dipnot" not in e:
            print(f"ayrıştırma: {e}")
    if k:
        print(f"link: {k.sayfa_linki}\nPDF: {k.pdf_linki} (PDF'te \"{sonuc.anahtar.etiket}\" arayın)")
    else:
        print("link: doğrulanamadı (dosyada mevzuat adresi yok; KANUN olarak kimlik verin)")
    print(f"RG: {rg_linki} ({rg_notu})")
    print(alindi_metni(sonuc.alinma_zamani, sonuc.onbellekten and not yerel))
    return 0


def _kart(a, istemci) -> int:
    if a.dosya is not None:
        kartlar = [kart_dosyadan(a.dosya, a.kanun, madde, istemci_saat(a)) for madde in a.maddeler]
    else:
        kartlar = [kart_uret(istemci, a.kanun, madde, tur=a.tur, rg=not a.rg_yok, rg_denetle=a.rg_denetle)
                   for madde in a.maddeler]
    if a.json:
        _json_yaz({"kartlar": [k.sozluk() for k in kartlar]})
    else:
        for i, k in enumerate(kartlar):
            if i:
                print()
            print("\n".join(kart_satirlari(k)))
    return 1 if any(k.durum is Durum.ERISILEMEDI for k in kartlar) else 0


def main(argv: list[str] | None = None, prog: str = "hukukkit mevzuat", *, tasiyici=None, saat=None, uyu=None) -> int:
    """`tasiyici`, `saat`, `uyu` yalnız test içindir (sahte ağ ve sahte saat)."""
    a = _ayristirici(prog).parse_args(argv)
    a._saat = saat
    try:
        # --dosya: ağ istemcisi ve önbellek hiç kurulmaz (ağsız).
        istemci = None if getattr(a, "dosya", None) is not None else _istemci(a, tasiyici, saat, uyu)
        try:
            return {"ara": _ara, "madde": _madde, "kart": _kart}[a.komut](a, istemci)
        except SorguReddedildi as hata:
            raise _KullanimHatasi(str(hata)) from None
        except CozumHatasi as hata:
            raise _cozum_hatasi(hata) from None
        except YerelDosyaHatasi as hata:
            raise _KullanimHatasi(f"--dosya: {hata}") from None
        except KararHatasi as hata:
            return _erisilemedi(hata, a.json)
    except _KullanimHatasi as hata:
        print(f"HATA: {hata}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
