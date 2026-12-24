"""Mevzuat kartı: kanun adı, madde numarası, kenar başlığı, madde metni, resmî bağlantılar (sayfa, PDF, Resmî Gazete),
alınma saati/önbellek; ayrıca kartın DURUMU, kaynak adı ve uyarıları.

Durum (karar kartıyla aynı sözcükler):
- OKUNDU: madde metni resmî sayfadan ya da resmî PDF'ten (ya da `--dosya` ile kullanıcının kaydettiği sayfadan) alındı ve
  sayfadaki künye istenen kimlikle tutarlı.
- YALNIZ_KÜNYE: metin alındı ama madde bulunamadı ya da kimlik sayfada doğrulanamadı.
- ERİŞİLEMEDİ: kaynağa erişilemedi (erişim sınırı, ağ, bozuk yanıt).

`metin`: yalnız OKUNDU kartında dolar. Resmî metindeki parantezli ibareler aynen kalır; kanun adı, kenar başlığı ve
metinden yalnız dipnot imleri ("[1]") sıyrılır (`tipler.dipnot_imlerini_sil`).

`yol`: metnin nereden alındığı ("HTML", "PDF", "yerel dosya"). Bağlantılar: `sayfa_linki` (mevzuat sayfası), `pdf_linki`
(resmî PDF), `rg_linki` (künyedeki RG tarih/sayısından kurulan adres; bulunamazsa ana sayfa ve `rg_notu`'nda neden).
`onbellekten`: metin önbellekten geldiyse True (`alinma_zamani` o zaman ilk alınışın zamanıdır).

Sadelik: resmî kaynaktan alınan madde güncel sayılır; kartta güncellik ya da değişiklik tarihi iddiası,
dipnot metni, tablo satırı ve sabit "NOT:" satırı YOKTUR. AYM iptal notu kaynak metinde varsa düz metin kartının İLK satırı
tek satırlık uyarıdır. `islenemeyen_uyarisi` maddeye özgüdür (`islenemeyen_maddede`); araç çıktılarındaki
`islenemeyen_var` aynı değeri taşır.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from ..hatalar import KararHatasi
from ..karar.tipler import Durum, zaman_iso
from ..harf import tr_kucuk
from .istemci import MevzuatIstemcisi
from .tipler import (ARAMA_SAYFASI, KAYNAK_ADI, RG_ANA_SAYFA, RG_BULUNAMADI, YEREL_KAYNAK, YOL_HTML, YOL_PDF, YOL_YEREL,
                     YONERGE, Kimlik, MaddeAnahtari, MaddeSonucu, NotSinifi, alindi_metni, dipnot_imlerini_sil,
                     rg_linki_kur)

# sozlukten() sessizce yok sayar: eski çıktılarda bulunan, artık kartta olmayan anahtarlar
ESKI_ANAHTARLAR = ("guncellik", "guncellik_nedeni", "guncellik_dayanaklari", "notlar", "aciklama", "degisiklik",
                   "son_degisiklik", "madde_son_degisiklik", "kanun_son_degisiklik", "pdf_son_degisiklik")
AYM_UYARISI = "UYARI: AYM iptal notu var; maddeyi resmî PDF'te okuyun."
YEREL_TARIH_NOTU = "kaydın tarihi bilinmiyor"


@dataclass(frozen=True)
class MevzuatKarti:
    kimlik: str | None                  # "<tur>.<tertip>.<no>"
    madde: str                          # atıf biçimi: "m.136", "geçici m.3"
    madde_etiketi: str                  # metindeki yazım: "MADDE 136"
    durum: Durum
    durum_nedeni: str
    alinma_zamani: str
    kanun_adi: str | None = None
    kanun_no: str | None = None
    rg_tarihi: str | None = None
    rg_sayisi: str | None = None
    kenar_basligi: str = ""
    yol: str = YOL_HTML                 # "HTML" | "PDF" | "yerel dosya"
    metin: str | None = None            # madde metni (yalnız OKUNDU; dipnot imleri sıyrılmış)
    aym_iptal: bool = False
    yururluk_durdurma: bool = False
    islenemeyen_uyarisi: bool = False
    sayfa_linki: str | None = None
    pdf_linki: str | None = None
    rg_linki: str | None = None         # Resmî Gazete günlük sayı PDF'i (denetlendiyse) ya da ana sayfa
    rg_notu: str = ""                   # rg_linki nasıl kuruldu
    uyarilar: tuple[str, ...] = ()      # yol notları (PDF dipnot uyarısı, bitiş bulunamadı, PDF yedeği alınamadı …)
    kaynak: str = KAYNAK_ADI
    eksik_bolumler: tuple[str, ...] = ()    # ayrıştırıcının bulamadığı bölümler ve yerel kayıt notları
    yonerge: str = ""                       # ERİŞİLEMEDİ kartında: tarayıcıdan kaydedip --dosya ile okutma yönergesi
    arama_linki: str | None = None          # ERİŞİLEMEDİ kartında: resmî arama bağlantısı
    onbellekten: bool = False               # metin önbellekten geldi (alinma_zamani ilk alınışın zamanı)
    tur: str = field(default="mevzuat", init=False)

    @property
    def atif(self) -> str:
        """"<ad> (<no> sayılı) m.N" ya da eksik alanlarla kısaltılmış biçim. Kanun kısaltması ÜRETİLMEZ."""
        ad = self.kanun_adi or (f"{self.kanun_no} sayılı Kanun" if self.kanun_no else self.kimlik or "mevzuat bilinmiyor")
        if self.kanun_adi and self.kanun_no:
            ad = f"{self.kanun_adi} ({self.kanun_no} sayılı)"
        return f"{ad} {self.madde}"

    def sozluk(self) -> dict:
        return {
            "tur": self.tur, "kimlik": self.kimlik, "madde": self.madde, "madde_etiketi": self.madde_etiketi,
            "kanun_adi": self.kanun_adi, "kanun_no": self.kanun_no, "rg_tarihi": self.rg_tarihi, "rg_sayisi": self.rg_sayisi,
            "kenar_basligi": self.kenar_basligi, "durum": self.durum.value, "durum_nedeni": self.durum_nedeni,
            "yol": self.yol, "metin": self.metin, "aym_iptal": self.aym_iptal,
            "yururluk_durdurma": self.yururluk_durdurma,
            "islenemeyen_uyarisi": self.islenemeyen_uyarisi, "sayfa_linki": self.sayfa_linki, "pdf_linki": self.pdf_linki,
            "rg_linki": self.rg_linki, "rg_notu": self.rg_notu, "uyarilar": list(self.uyarilar),
            "alinma_zamani": self.alinma_zamani, "onbellekten": self.onbellekten, "kaynak": self.kaynak, "atif": self.atif,
            "eksik_bolumler": list(self.eksik_bolumler), "yonerge": self.yonerge, "arama_linki": self.arama_linki,
        }

    @classmethod
    def sozlukten(cls, d: dict) -> "MevzuatKarti":
        """Sözlükten kart. Eski çıktılardaki `ESKI_ANAHTARLAR` sessizce yok sayılır; eski çıktılardaki kanun adı, kenar
        başlığı ve metinden dipnot imleri sıyrılır."""
        if not isinstance(d, dict) or d.get("tur") != "mevzuat":
            raise ValueError("mevzuat kartı sözlüğü beklenen biçimde değil ('tur': 'mevzuat' yok)")
        try:
            durum = Durum(d.get("durum"))
        except ValueError:
            raise ValueError(f"bilinmeyen durum: {d.get('durum')!r}") from None
        kaynak = str(d.get("kaynak") or KAYNAK_ADI)
        yol = str(d.get("yol") or (YOL_YEREL if kaynak == YEREL_KAYNAK else YOL_HTML))
        if yol not in (YOL_HTML, YOL_PDF, YOL_YEREL):
            raise ValueError(f"bilinmeyen yol: {yol!r}")

        def s(ad):
            v = d.get(ad)
            return None if v is None else str(v)

        return cls(
            kimlik=s("kimlik"), madde=str(d.get("madde") or ""), madde_etiketi=str(d.get("madde_etiketi") or ""),
            durum=durum, durum_nedeni=str(d.get("durum_nedeni") or ""), alinma_zamani=str(d.get("alinma_zamani") or ""),
            kanun_adi=dipnot_imlerini_sil(s("kanun_adi")), kanun_no=s("kanun_no"), rg_tarihi=s("rg_tarihi"),
            rg_sayisi=s("rg_sayisi"), kenar_basligi=dipnot_imlerini_sil(str(d.get("kenar_basligi") or "")), yol=yol,
            metin=dipnot_imlerini_sil(s("metin")),
            aym_iptal=bool(d.get("aym_iptal")), yururluk_durdurma=bool(d.get("yururluk_durdurma")),
            islenemeyen_uyarisi=bool(d.get("islenemeyen_uyarisi")),
            sayfa_linki=s("sayfa_linki"), pdf_linki=s("pdf_linki"), rg_linki=s("rg_linki"), rg_notu=str(d.get("rg_notu") or ""),
            uyarilar=tuple(str(x) for x in d.get("uyarilar") or ()),
            kaynak=kaynak, eksik_bolumler=tuple(str(x) for x in d.get("eksik_bolumler") or ()),
            yonerge=str(d.get("yonerge") or ""), arama_linki=s("arama_linki"), onbellekten=bool(d.get("onbellekten")),
        )


# ------------------------------------------------------------------ düz metin kartı
def islenemeyen_maddede(sonuc: MaddeSonucu) -> bool:
    """İşlenemeyen hükümler uyarısı bu madde için mi? Kanunda bölüm var (`islenemeyen_var`) VE maddenin notlarında bölümde
    anılma (sezgisel) ya da "işlenemeyen" geçen not var. Kart (`islenemeyen_uyarisi`) ve araç çıktıları (`islenemeyen_var`)
    bu tek işlevi kullanır; ikisi ayrı ayrı hesaplanınca (kanun düzeyi / madde düzeyi) çelişiyordu."""
    return bool(sonuc.islenemeyen_var) and (
        any(n.kaynak == "islenemeyen" for n in sonuc.notlar)
        or any(("işlenemeyen" in tr_kucuk(n.metin) or "işlemeyen hüküm" in tr_kucuk(n.metin)) for n in sonuc.notlar))


def aym_satiri(aym_iptal: bool) -> list[str]:
    """AYM iptal notu varsa kartın EN BAŞINA girecek tek satır; yoksa boş liste."""
    return [AYM_UYARISI] if aym_iptal else []


def uyari_satirlari(yururluk_durdurma: bool, islenemeyen: bool) -> list[str]:
    """Kartta kalan öteki tek satırlık uyarılar (yürürlüğü durdurma, işlenemeyen hükümler). AYM iptali `aym_satiri` ile en
    başta yazılır."""
    s = []
    if yururluk_durdurma:
        s.append("UYARI: yürürlüğü durdurma notu var; maddeyi resmî PDF'te okuyun.")
    if islenemeyen:
        s.append("UYARI: işlenemeyen hükümler bölümü var; maddeyi etkileyip etkilemediğini resmî PDF'te okuyun.")
    return s


def kart_satirlari(kart: MevzuatKarti) -> list[str]:
    """Düz metin kartı: (varsa) AYM iptal uyarısı, atıf ve kenar başlığı, durum, yol, öteki uyarılar, madde metni (yalnız
    OKUNDU), bağlantılar, alınma saati."""
    s = aym_satiri(kart.aym_iptal) + [kart.atif + (f" ({kart.kenar_basligi})" if kart.kenar_basligi else ""),
         f"durum: {kart.durum.value} — {kart.durum_nedeni}",
         f"yol: {kart.yol}"]
    s.extend(uyari_satirlari(kart.yururluk_durdurma, kart.islenemeyen_uyarisi))
    for u in kart.uyarilar:
        s.append(f"UYARI: {u}")
    if kart.metin:
        s.append("metin:")
        s.extend(kart.metin.splitlines())
    s.append(f"link: {kart.sayfa_linki or 'doğrulanamadı'}")
    if kart.pdf_linki:
        s.append(f"PDF: {kart.pdf_linki} (PDF'te \"{kart.madde_etiketi}\" arayın)")
    if kart.rg_linki:
        s.append(f"RG: {kart.rg_linki}" + (f" ({kart.rg_notu})" if kart.rg_notu else ""))
    s.append(f"kimlik: {kart.kimlik or 'bilinmiyor'} | {alindi_metni(kart.alinma_zamani, kart.onbellekten)} | "
             f"kaynak: {kart.kaynak}" + (f" ({YEREL_TARIH_NOTU})" if kart.kaynak == YEREL_KAYNAK else ""))
    for e in kart.eksik_bolumler:
        if "dipnot" not in e:
            s.append(f"ayrıştırma: {e}")
    if kart.yonerge:
        s.append(f"resmî arama: {kart.arama_linki}")
        s.append(f"YÖNERGE: {kart.yonerge}")
    return s


def kart_metni(kart: MevzuatKarti) -> str:
    """Düz metin kartı tek dize olarak (CLI `kart` çıktısı ve MCP `kart_metni` alanı)."""
    return "\n".join(kart_satirlari(kart))


def kart_sonuctan(sonuc: MaddeSonucu, kimlik_tutarli: bool, kimlik_gerekcesi: str, arama_kaydi: dict | None = None, *,
                  yerel: bool = False, yerel_notlari: tuple[str, ...] = (),
                  rg: tuple[str, str] | None = None) -> MevzuatKarti:
    """Madde sonucundan kart. OKUNDU yalnız madde bulunduysa VE kimlik sayfada tutarlıysa.
    `rg`: istemci.rg_linki sonucu (bağlantı, not)."""
    k, a = sonuc.kimlik, sonuc.anahtar
    yol = YOL_YEREL if yerel else sonuc.yol
    if sonuc.madde is None:
        durum, neden = Durum.YALNIZ_KUNYE, f"tam metin alındı ama {a.etiket} metinde bulunamadı"
    elif not kimlik_tutarli:
        durum, neden = Durum.YALNIZ_KUNYE, f"madde metni alındı ama kimlik doğrulanamadı: {kimlik_gerekcesi}"
    else:
        nereden = {YOL_YEREL: "kullanıcının kaydettiği yerel dosyadan", YOL_PDF: "resmî PDF'ten"}.get(yol, "resmî sayfadan")
        durum, neden = Durum.OKUNDU, f"madde metni {nereden} alındı; {kimlik_gerekcesi}"
    kayit = arama_kaydi or {}
    siniflar = {n.sinif for n in sonuc.notlar}
    if rg is None:
        rg = rg_linki_kur(sonuc.kunye.rg_tarihi or kayit.get("rg_tarihi"), sonuc.kunye.rg_sayisi or kayit.get("rg_sayisi"))
    rg_linki, rg_notu = rg
    return MevzuatKarti(
        kimlik=k.dize if k else None, madde=a.atif, madde_etiketi=a.etiket, durum=durum, durum_nedeni=neden,
        alinma_zamani=sonuc.alinma_zamani, kanun_adi=dipnot_imlerini_sil(sonuc.kunye.ad), kanun_no=sonuc.kunye.numara,
        rg_tarihi=sonuc.kunye.rg_tarihi or kayit.get("rg_tarihi"), rg_sayisi=sonuc.kunye.rg_sayisi or kayit.get("rg_sayisi"),
        kenar_basligi=dipnot_imlerini_sil(sonuc.madde.baslik) if sonuc.madde else "", yol=yol,
        metin=dipnot_imlerini_sil(sonuc.metin) if durum is Durum.OKUNDU else None,
        aym_iptal=NotSinifi.AYM_IPTAL in siniflar, yururluk_durdurma=NotSinifi.YURURLUK_DURDURMA in siniflar,
        islenemeyen_uyarisi=islenemeyen_maddede(sonuc),
        sayfa_linki=k.sayfa_linki if k else None, pdf_linki=k.pdf_linki if k else None, rg_linki=rg_linki, rg_notu=rg_notu,
        uyarilar=tuple(sonuc.uyarilar), kaynak=YEREL_KAYNAK if yerel else KAYNAK_ADI,
        eksik_bolumler=tuple(yerel_notlari) + tuple(sonuc.eksikler), onbellekten=bool(sonuc.onbellekten) and not yerel,
    )


def kart_hatadan(kanun, madde, hata: Exception, alinma_zamani: str, kimlik: Kimlik | None = None) -> MevzuatKarti:
    """Kaynağa erişilemediğinde kart (durum ERİŞİLEMEDİ)."""
    a = MaddeAnahtari.coz(madde)
    return MevzuatKarti(
        kimlik=kimlik.dize if kimlik else None, madde=a.atif if a else str(madde), madde_etiketi=a.etiket if a else str(madde),
        durum=Durum.ERISILEMEDI, durum_nedeni=str(hata) or type(hata).__name__, alinma_zamani=alinma_zamani,
        kanun_adi=None if kimlik or not isinstance(kanun, str) or kanun.isdigit() else kanun,
        sayfa_linki=kimlik.sayfa_linki if kimlik else None, pdf_linki=kimlik.pdf_linki if kimlik else None,
        rg_linki=RG_ANA_SAYFA, rg_notu="kaynağa erişilemedi; " + RG_BULUNAMADI, yonerge=YONERGE, arama_linki=ARAMA_SAYFASI,
    )


def kart_uret(istemci: MevzuatIstemcisi, kanun, madde, *, tur=None, rg: bool = True,
              rg_denetle: bool = False) -> MevzuatKarti:
    """Ad/numara/kısaltma/kimlik ve madde -> kart. Çözüm ve sorgu hataları (`CozumHatasi`, `SorguReddedildi`) yükseltilir;
    erişim hataları ERİŞİLEMEDİ kartına döner.

    Ek istek yalnız seçenekle atılır: `rg_denetle=True` Resmî Gazete adresine HEAD. `rg=True` (varsayılan) RG bağlantısını
    künyedeki tarih/sayıdan İSTEKSİZ kurar; `rg=False` ana sayfa. Ek istek başarısız olursa kart düşmez, `rg_notu`na
    yazılır."""
    from ..hatalar import CozumHatasi, SorguReddedildi
    kimlik = None
    try:
        kimlik, bilgi = istemci.coz(kanun, tur)
        sonuc = istemci.madde_getir(kanun, madde, tur, cozum=(kimlik, bilgi))
        belge, _, _ = istemci.belge(sonuc.kimlik)       # önbellek kapalıysa yeniden istek atılabilir
    except (CozumHatasi, SorguReddedildi):
        raise
    except KararHatasi as hata:
        return kart_hatadan(kanun, madde, hata, zaman_iso(istemci.saat()), kimlik)
    tutarli, gerekce = istemci.kimlik_dogrula(sonuc.kimlik, bilgi, belge)
    kayit = bilgi.get("kayit") or {}
    if rg:
        rg_bilgi = istemci.rg_linki(sonuc.kunye.rg_tarihi or kayit.get("rg_tarihi"),
                                    sonuc.kunye.rg_sayisi or kayit.get("rg_sayisi"), denetle=rg_denetle)
    else:
        rg_bilgi = (RG_ANA_SAYFA, "RG bağlantısı istenmedi; ana sayfa bağlantısı")
    return kart_sonuctan(sonuc, tutarli, gerekce, kayit, rg=rg_bilgi)


# ------------------------------------------------------------------ yerel dosya (ağsız)
def yerel_kimlik_dogrula(kanun, sayfa) -> tuple[Kimlik | None, bool, str]:
    """KANUN argümanını kaydedilmiş sayfayla karşılaştırır: (kimlik, tutarlı mı, gerekçe). Ağa çıkmaz."""
    from .istemci import KANUN_TURU, sade
    from .kayit import kisaltma_coz
    kunye, adres = sayfa.belge.kunye, sayfa.sayfa_kimligi
    kanun = " ".join(str(kanun or "").split())
    # Dosyadaki ilk adres başka bir kanuna giden bağlantı olabilir: numarayla uyuşmayan adresten link kurulmaz.
    numara = (kunye.numara or "").strip()
    if Kimlik.coz(kanun) is None and adres is not None and adres.tur == KANUN_TURU and numara and str(adres.no) != numara:
        adres = None
    verilen = Kimlik.coz(kanun)
    if verilen is not None:
        if adres is not None and adres != verilen:
            return verilen, False, f"dosyadaki adres ({adres.dize}) verilen kimlikle ({verilen.dize}) uyuşmuyor"
        if verilen.tur == KANUN_TURU:
            if not kunye.numara:
                return verilen, False, "dosyada 'Kanun Numarası' bulunamadı"
            if kunye.numara.strip() != str(verilen.no):
                return verilen, False, f"dosyadaki kanun numarası ({kunye.numara}) verilen kimlikle uyuşmuyor"
            return verilen, True, f"dosyadaki kanun numarası ({kunye.numara}) verilen kimlikle uyuşuyor"
        if adres == verilen:
            return verilen, True, "dosyadaki adres parametreleri verilen kimlikle uyuşuyor"
        return verilen, False, "kanun dışı mevzuatta dosyada numara ya da adres yok; kimlik doğrulanamadı"
    kisa = kisaltma_coz(kanun) if not kanun.isdigit() else None
    if kisa is not None:
        if kunye.numara and kunye.numara.strip() == str(kisa):
            return adres, True, f"dosyadaki kanun numarası ({kunye.numara}) kısaltmanın numarasıyla ({kisa}) uyuşuyor"
        return adres, False, f"dosyadaki kanun numarası kısaltmanın numarasıyla ({kisa}) uyuşmuyor ya da bulunamadı"
    if kanun.isdigit():
        if kunye.numara and kunye.numara.strip() == kanun:
            return adres, True, f"dosyadaki kanun numarası ({kunye.numara}) verilen numarayla uyuşuyor"
        return adres, False, "dosyadaki kanun numarası verilen numarayla uyuşmuyor ya da bulunamadı"
    if kunye.ad and sade(kunye.ad) == sade(kanun):
        return adres, True, "dosyadaki mevzuat adı verilen adla uyuşuyor"
    return adres, False, "dosyadaki mevzuat adı verilen adla uyuşmuyor ya da bulunamadı"


def madde_dosyadan(yol, kanun, madde, saat=None):
    """Yerel dosyadan madde sonucu: (MaddeSonucu, YerelSayfa, tutarlı mı, gerekçe). Ağa çıkmaz."""
    import time as _time
    from ..hatalar import SorguReddedildi
    from .ayristir import bolum_raporu, madde_notlari
    from .yerel import dosya_oku
    anahtar = MaddeAnahtari.coz(madde)
    if anahtar is None:
        raise SorguReddedildi("madde numarası geçersiz (ör. 136, 183/A, geçici 3, ek 2)")
    sayfa = dosya_oku(yol)
    kimlik, tutarli, gerekce = yerel_kimlik_dogrula(kanun, sayfa)
    b = sayfa.belge
    m = b.madde(anahtar)
    sonuc = MaddeSonucu(kimlik=kimlik, anahtar=anahtar, madde=m, kunye=b.kunye,
                        notlar=madde_notlari(b, m) if m else (),
                        islenemeyen_var=bool(b.islenemeyen), alinma_zamani=zaman_iso((saat or _time.time)()),
                        onbellekten=False, eksikler=bolum_raporu(b), yol=YOL_YEREL)
    return sonuc, sayfa, tutarli, gerekce


def kart_dosyadan(yol, kanun, madde, saat=None) -> MevzuatKarti:
    """Kaydedilmiş sayfadan kart (ağsız): kaynak "kullanıcı kaydı, yerel dosya", yol "yerel dosya", durum en çok OKUNDU.
    Resmî Gazete bağlantısı ana sayfadır (denetim isteği atılmaz)."""
    sonuc, sayfa, tutarli, gerekce = madde_dosyadan(yol, kanun, madde, saat)
    notlar = (f"kayıt biçimi: {sayfa.bicim}; dosya özeti (sha256, ilk 16): {sayfa.ozet}",) + sayfa.notlar
    return kart_sonuctan(sonuc, tutarli, gerekce, yerel=True, yerel_notlari=notlar)
