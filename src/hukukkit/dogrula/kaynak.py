"""Doğrulamanın resmî kaynak bağdaştırıcısı: karar istemcisi (Bedesten + AYM) ve mevzuat istemcisi (mevzuat.gov.tr).

Bu modül yalnız iki istemcinin GENEL arayüzünü kullanır (duck typing; testte sahte nesne verilebilir):
- karar istemcisi: `ara(sorgu=None, *, mahkeme=None, adet=..., esas=None, karar=None)` -> öğeleri `AramaOgesi` benzeri
  (`kimlik, mahkeme_turu, mahkeme, esas_no, karar_no, karar_tarihi, basvuru_no, kaynak, kunye_uyarisi`) olan sonuç;
  `getir(kimlik)`, `kunye(kimlik)` (tam metin `hukukkit.karar.kart_getir` ile okunur), `istek_sayisi`.
- mevzuat istemcisi: `coz(kanun)` -> (kimlik, bilgi); `madde_getir(kanun, madde, cozum=...)` -> `MaddeSonucu` benzeri
  (`kimlik.sayfa_linki`, `kimlik.pdf_linki`, `bulundu`, `ilk_satir`, `madde.fikralar`, `kunye.ad`, `notlar`,
  `alinma_zamani`, `yol`, `uyarilar`); `belge(kimlik)` (bellek önbelleği; ek istek yok) ve `kimlik_dogrula(kimlik,
  bilgi, belge)` -> (tutarlı mı, gerekçe), mevzuat kart yolundaki gibi; `istek_sayisi`.

Ağ kuralları istemcilerdedir (dürüst User-Agent, hız sınırı, engelde durma, CAPTCHA'ya dokunmama; yineleme yalnız
hukukkit.ag'deki durumlarda). Burada ayrıca hiçbir istek yinelenmez; bir atıf için en çok `EN_COK_ARAMA` arama yapılır. Link yalnız kaynağın döndürdüğü kimlikten kurulur;
bulunamayan kayıt için link ya da künye üretilmez.
"""
from __future__ import annotations

import dataclasses
import re
import time
from pathlib import Path

from ..daire import kunye_anahtari, kurum_ailesi
from ..daire import sade as _ad_sade
from ..hatalar import CozumHatasi, KararHatasi, SorguReddedildi
from ..mevzuat.kart import AYM_UYARISI
from ..mevzuat.tipler import madde_turu
from .ayikla import KISALTMALAR, KararAtfi, MaddeAtfi
from .karsilastir import degerlendir

KAYIT_UZANTILARI = (".html", ".htm", ".mhtml", ".mht", ".webarchive")
EN_COK_KAYIT_DOSYASI = 200   # --yargitay-kayit dizininde okunacak en çok dosya
EN_COK_KAYIT_DERINLIGI = 3
EN_COK_ARAMA = 3            # bir karar atfı için en çok arama isteği (filtreli + iki yedek)
ADET = 100                  # Bedesten sayfa boyu üst sınırı (karar.istemci.EN_COK_SAYFA_BOYU)
AYM_ADET = 50
RG_ANA_SAYFA = "https://www.resmigazete.gov.tr/"
YD_NOTU = "yürürlüğü durdurma notu var; maddeyi resmî PDF'te okuyun"
BEDESTEN_TURLERI = ("yargitay", "danistay", "istinaf", "yerel")
_KURUM = {"yargitay": "Yargıtay", "danistay": "Danıştay"}


def _ad_tutar(yazili: str, resmi: str) -> bool:
    """Adlardan birinin bütün sözcükleri öbüründe var mı? Ek ayrımı ("Önlenmesi" / "Önlenmesine") sözcük başıyla geçilir;
    resmî sayfa uzun adın yalnız ilk satırını verebildiği için aynı sözcükle başlayan kısa resmî ad da tutar."""
    y, r = ([k for k in (_ad_sade(x)[:4] for x in re.findall(r"\w+", ad) if len(x) > 3) if k != "kanu"] for ad in (yazili, resmi))
    return not y or not r or set(y) <= set(r) or (y[0] == r[0] and set(r) <= set(y))


_R_MADDE_BASI = re.compile(r"\s*(?:EK\s+|GEÇİCİ\s+)?MADDE\s+\d+(?:\s*/\s*[A-Z0-9]+)?\s*[-–—.]*\s*", re.IGNORECASE)
_R_KALKMA = re.compile(r"(?:(?:Başlığı|Madde\s+başlığı)\s*(?:yla|ile)\s+birlikte\s+)?(?:Mülga|İptal)\b")


def yururlukten_kalkma_notu(metin: str | None) -> str:
    """Madde metni yalnız parantezli notlardan oluşuyor ve sonuncusu "(Mülga: …)" ya da "(İptal: …)" ise o not; değilse "".
    Yalnız bir fıkrası kalkmış maddede geriye metin kaldığı için "" döner."""
    kalan = re.sub(r"\[\d+\]", "", metin or "")
    bas = _R_MADDE_BASI.match(kalan)
    kalan = kalan[bas.end():] if bas else kalan
    son = ""
    while kalan.startswith("("):
        derinlik = 0
        for i, c in enumerate(kalan):
            derinlik += (c == "(") - (c == ")")
            if not derinlik:
                break
        if derinlik:                    # kapanmayan parantez: karar verilmez
            return ""
        son, kalan = kalan[:i + 1], kalan[i + 1:].lstrip(" \t\n.")
    return " ".join(son.split()) if not kalan and _R_KALKMA.match(son[1:].lstrip()) else ""

# Metinde geçen ama kayıt tablosunda (mevzuat/kayit.py) başka adla duran kısaltmalar -> tablodaki anahtar.
# Yalnız YAZIM eşlemesidir; kanun numarası burada yazılmaz (numara kayıt tablosundan gelir, sayfada doğrulanır).
EK_KISALTMALAR = {
    "AY": "ANAYASA", "TebK": "TEBLİGAT", "TebligatK": "TEBLİGAT", "HarçK": "HARÇLAR", "HarçlarK": "HARÇLAR",
    "İmarK": "İMAR", "ÇevreK": "ÇEVRE", "KDVK": "KDV", "AVK": "AVUKATLIK",
}


def _kisaltma_coz(kisaltma: str) -> int | None:
    """Kısaltma -> kanun numarası (mevzuat/kayit.py tablosu); tabloda yoksa None. Ağ yok."""
    try:
        from ..mevzuat.kayit import kisaltma_coz
    except ImportError:                      # pragma: no cover - mevzuat katmanı yoksa
        return None
    return kisaltma_coz(kisaltma) or (kisaltma_coz(EK_KISALTMALAR[kisaltma]) if kisaltma in EK_KISALTMALAR else None)


def kisaltma_mi(kanun: str) -> bool:
    return kanun in KISALTMALAR or kanun.replace("İ", "I") in KISALTMALAR or kanun in EK_KISALTMALAR


def madde_etiketi(madde: str) -> str:
    """"49" -> "MADDE 49", "geçici 3" -> "GEÇİCİ MADDE 3", "ek 2" -> "EK MADDE 2" (PDF'te aranacak yazım)."""
    onek, _, no = madde.rpartition(" ")
    return f"{madde_turu(onek)} {no}"


def _no_sade(no: str | None) -> str | None:
    """"2099/3-10" -> "2099/10" (Bedesten süzgeci YYYY/N ister; daire eki karşılaştırmada "biçim farkı" sayılır)."""
    if not no:
        return None
    yil, _, sira = no.partition("/")
    return f"{yil}/{sira.split('-')[-1]}"


def _oge_sozluk(o, link: str | None) -> dict:
    tur = getattr(o, "mahkeme_turu", None)
    birim = getattr(o, "mahkeme", None)
    kurum = _KURUM.get(tur)
    mahkeme = f"{kurum} {birim}" if kurum and birim and kurum.lower() not in birim.lower() else (birim or kurum)
    return {"kimlik": o.kimlik, "mahkeme": mahkeme, "daire": birim, "esas": getattr(o, "esas_no", None),
            "karar": getattr(o, "karar_no", None), "tarih": getattr(o, "karar_tarihi", None),
            "başvuru no": getattr(o, "basvuru_no", None), "link": link, "kaynak": getattr(o, "kaynak", ""),
            "mahkeme_turu": tur, "kunye_uyarisi": getattr(o, "kunye_uyarisi", None)}


def _link(o) -> str | None:
    """Resmî karar sayfası: karar katmanının kendi kart üreticisinden (kimlikten kurulur; tahmin yok)."""
    try:
        from ..karar import kart_kunyeden
        return kart_kunyeden(o, "").resmi_link
    except Exception:                         # sahte öğe ya da beklenmeyen biçim: link yok
        return None


def _no_tutar(a: str | None, b: str | None) -> bool:
    return bool(a and b) and _no_sade(a) == _no_sade(b)


def tekil_anahtar(d: dict) -> tuple | None:
    """Aynı kararın farklı kaynaklardaki kaydı: (kurum ailesi, normalleştirilmiş daire, esas, karar, tarih date);
    esas, karar ya da tarih eksikse None. Normalleştirme hukukkit.daire'dedir (bütün kaynaklarda aynı)."""
    return kunye_anahtari(d.get("mahkeme_turu"), d.get("daire") or d.get("mahkeme"), d.get("esas"), d.get("karar"),
                          d.get("tarih"))


def tekillestir(adaylar: list[dict], *, yalniz_kaynaklar_arasi: bool = False) -> list[dict]:
    """Aynı künyeli kayıtları birleştirir: ilk bulunan kalır, ötekiler onun "ayrica" listesine (kaynak, link) girer; aynı
    link bir kez yazılır. Girdi sözlükleri değiştirilmez. `yalniz_kaynaklar_arasi=True` iken yalnız FARKLI kaynaklardan
    gelen kayıtlar birleşir (karar/arama.py rrf_birlestir kuralı; hizmet.karar_dogrula güvencesi)."""
    tekil: list[dict] = []
    anahtarlar: dict[tuple, dict] = {}
    for d in adaylar:
        a = tekil_anahtar(d)
        if a is not None and a in anahtarlar and (
                not yalniz_kaynaklar_arasi or anahtarlar[a].get("kaynak") != d.get("kaynak")):
            ilk = anahtarlar[a]
            gorulen = {ilk.get("link")} | {e.get("link") for e in ilk["ayrica"]}
            for e in [{"kaynak": d.get("kaynak"), "link": d.get("link")}] + list(d.get("ayrica") or []):
                if e.get("link") and e["link"] in gorulen:
                    continue
                gorulen.add(e.get("link"))
                ilk["ayrica"].append(dict(e))
            continue
        d = dict(d, ayrica=[dict(e) for e in (d.get("ayrica") or [])])
        if a is not None:
            anahtarlar.setdefault(a, d)
        tekil.append(d)
    return tekil


def kayit_dosyalari(dizin: Path) -> list[Path]:
    """Dizindeki kaydedilmiş sayfalar (bağ izlenmez, en çok `EN_COK_KAYIT_DERINLIGI` alt düzey, en çok
    `EN_COK_KAYIT_DOSYASI` dosya; ad sırasıyla). Ağ yok."""
    if not str(dizin).strip():
        raise ValueError("--yargitay-kayit bir klasör olmalı")
    kok = Path(dizin).expanduser()
    if not kok.is_dir():
        raise ValueError("--yargitay-kayit bir klasör olmalı")
    sonuc: list[Path] = []
    yigin = [(kok, 0)]
    while yigin and len(sonuc) < EN_COK_KAYIT_DOSYASI:
        klasor, derinlik = yigin.pop(0)
        try:
            girdiler = sorted(klasor.iterdir(), key=lambda p: p.name)
        except OSError:
            continue
        for p in girdiler:
            if p.is_symlink() or p.name.startswith("."):
                continue
            if p.is_dir() and derinlik < EN_COK_KAYIT_DERINLIGI:
                yigin.append((p, derinlik + 1))
            elif p.is_file() and p.suffix.lower() in KAYIT_UZANTILARI and len(sonuc) < EN_COK_KAYIT_DOSYASI:
                sonuc.append(p)
    return sonuc


class ResmiKaynak:
    """hizmet.dogrula'nın `kaynak` arayüzü: karar_ara, karar_metni, madde, istek_sayisi.

    Yargıtay atıfları için iki isteğe bağlı ek kaynak: `yargitay_site=True` canlı Yargıtay Karar Arama sitesinde esas/karar
    numarasıyla tek istek; `yargitay_kayit=DİZİN` kullanıcının kaydettiği sayfalarda (ağsız). Aynı karar birden çok
    kaynakta bulunursa künyeyle tekilleşir (ilk bulunan kalır; BELİRSİZ'e yol açmaz)."""

    def __init__(self, karar_istemcisi=None, mevzuat_istemcisi=None, *, en_cok_arama: int = EN_COK_ARAMA,
                 yargitay_site: bool = False, yargitay_kayit: Path | None = None):
        self.karar_istemcisi = karar_istemcisi
        self.mevzuat_istemcisi = mevzuat_istemcisi
        self.en_cok_arama = max(1, int(en_cok_arama))
        self._kanun_hatalari: dict[str, dict] = {}
        self.yargitay_site = bool(yargitay_site)
        self.yargitay_kayit = Path(yargitay_kayit) if yargitay_kayit is not None else None
        self._kayit_adaylari: list[dict] | None = None
        self._kayit_notlari: list[str] = []

    @classmethod
    def kur(cls, onbellek=None, *, tasiyici=None, aym_tasiyici=None, mevzuat_tasiyici=None, saat=None, uyu=None,
            bekleme: float | None = None, onbellek_kullan: bool = True, ysite_tasiyici=None,
            yargitay_site: bool = False, yargitay_kayit: Path | None = None) -> "ResmiKaynak":
        """Gerçek istemcilerle kurar (aynı önbellek). Taşıyıcılar yalnız test içindir (sahte ağ)."""
        from ..karar import istemci_kur
        from ..mevzuat import MevzuatIstemcisi
        saat, uyu = saat or time.time, uyu or time.sleep
        ek = {} if bekleme is None else {"bekleme": bekleme}
        k = istemci_kur(onbellek, tasiyici=tasiyici, aym_tasiyici=aym_tasiyici, saat=saat, uyu=uyu,
                        onbellek_kullan=onbellek_kullan, ysite_tasiyici=ysite_tasiyici, **ek)
        m = MevzuatIstemcisi(onbellek, tasiyici=mevzuat_tasiyici, saat=saat, uyu=uyu, onbellek_kullan=onbellek_kullan, **ek)
        return cls(k, m, yargitay_site=yargitay_site, yargitay_kayit=yargitay_kayit)

    @property
    def istek_sayisi(self) -> int:
        return sum(int(getattr(i, "istek_sayisi", 0) or 0) for i in (self.karar_istemcisi, self.mevzuat_istemcisi)
                   if i is not None)

    # ------------------------------------------------------------------ karar
    def _planlar(self, a: KararAtfi) -> list[dict]:
        tur = a.mahkeme_turu
        if tur == "aym_bb":
            return [{"sorgu": a.basvuru_no, "mahkeme": ["aym_bb"], "adet": AYM_ADET}] if a.basvuru_no else []
        if tur == "aym_norm":
            return [{"sorgu": n, "mahkeme": ["aym_norm"], "adet": AYM_ADET} for n in (a.esas, a.karar) if n]
        if tur == "emsal_site":               # Bedesten türü değil: numara metin sorgusu, UYAP Emsal + Danıştay Karar Arama
            return [{"sorgu": f'"{n}"', "mahkeme": ["uyap_emsal", "danistay_ka"], "adet": AYM_ADET}
                    for n in (a.esas, a.karar) if n]
        mahkeme = [tur] if tur in BEDESTEN_TURLERI else None
        esas, karar = _no_sade(a.esas), _no_sade(a.karar)
        planlar = []
        if esas or karar:
            planlar.append({"esas": esas, "karar": karar})
        if esas and karar:                     # yedekler: numaralardan biri yanlış yazılmış olabilir (KISMİ için)
            planlar += [{"esas": esas}, {"karar": karar}]
        for p in planlar:
            p.update(mahkeme=mahkeme, adet=ADET)
        return planlar

    @staticmethod
    def _plan_metni(p: dict) -> str:
        parca = [f"sorgu \"{p['sorgu']}\"" if p.get("sorgu") else None,
                 f"esas={p['esas']}" if p.get("esas") else None, f"karar={p['karar']}" if p.get("karar") else None,
                 f"mahkeme={','.join(p['mahkeme'])}" if p.get("mahkeme") else "mahkeme=Bedesten türlerinin hepsi"]
        return ", ".join(x for x in parca if x)

    def _elde_olan(self, a: KararAtfi) -> dict | None:
        """Atıf dört alanıyla (daire, esas, karar, tarih) yazılmışsa ve resmî kaynağın son 7 günde döndürdüğü TEK kayıt
        dördünü de tutuyorsa o kayıt; yoksa None (ağda aranır). Eksik alanlı, uyuşmayan ya da birden çok kayda uyan atıf
        burada karara bağlanmaz: KISMİ, BELİRSİZ ve EŞLEŞMEDİ yalnız ağ aramasından çıkar."""
        bul = getattr(self.karar_istemcisi, "numaradan", None)
        if (bul is None or self.yargitay_site or self.yargitay_kayit is not None
                or not (a.daire and a.esas and a.karar and a.tarih)):
            return None
        atif = {"daire": a.daire, "esas": a.esas, "karar": a.karar, "tarih": a.tarih}
        adaylar = tekillestir([_oge_sozluk(o, _link(o)) for o in bul(a.esas, a.karar)])
        tam = []
        for d in adaylar:
            ayni_kurum = (a.mahkeme_turu in (None, "emsal_site")
                          or kurum_ailesi(d["mahkeme_turu"], d["mahkeme"]) == kurum_ailesi(a.mahkeme_turu, a.daire))
            if ayni_kurum and degerlendir(atif, d)[0]:
                tam.append(d)
        return tam[0] if len(tam) == 1 and tam[0].get("link") else None

    def karar_ara(self, atif: KararAtfi) -> dict:
        """{"adaylar": [künye sözlükleri], "hata": str|None, "erisilemedi": bool, "aramalar": [...], "uyarilar": [...]}.
        Filtreli arama tek istektir; atıfla esas+karar (AYM'de başvuru/esas) birlikte tutan kayıt çıkmazsa en çok
        `en_cok_arama`ya kadar yedek arama yapılır. Erişim hatasında durulur (yineleme yok)."""
        sonuc = {"adaylar": [], "hata": None, "erisilemedi": False, "aramalar": [], "uyarilar": []}
        if self.karar_istemcisi is None:
            sonuc["hata"] = "karar istemcisi kurulmadı"
            return sonuc
        gorulen: set[str] = set()
        elde = self._elde_olan(atif)
        if elde is not None:
            sonuc["adaylar"] = [elde]
            sonuc["aramalar"].append(f"esas={atif.esas}, karar={atif.karar}: künye son 7 gün içinde resmî kaynaktan "
                                     "alınmış (önbellek); istek atılmadı")
            return sonuc
        for p in self._planlar(atif)[:self.en_cok_arama]:
            metin = self._plan_metni(p)
            try:
                # Numara araması künye içindir: alaka denetimi metinleri (atıf başına ~25 istek) çekilmez.
                arama = self.karar_istemcisi.ara(p.get("sorgu"), mahkeme=p.get("mahkeme"), adet=p["adet"],
                                                 esas=p.get("esas"), karar=p.get("karar"),
                                                 alaka_metin_sayisi=0, aym_metin_sayisi=0)
            except SorguReddedildi as hata:
                sonuc["aramalar"].append(f"{metin}: reddedildi ({hata})")
                sonuc["hata"] = f"sorgu reddedildi: {hata}"
                break
            except KararHatasi as hata:
                sonuc["aramalar"].append(f"{metin}: ERİŞİLEMEDİ ({hata})")
                sonuc["hata"], sonuc["erisilemedi"] = str(hata) or type(hata).__name__, True
                sonuc["uyarilar"].append(f"Bedesten araması: ERİŞİLEMEDİ — {hata}")
                break
            ogeler = list(getattr(arama, "ogeler", ()) or ())
            sonuc["aramalar"].append(f"{metin}: {len(ogeler)} sonuç")
            sonuc["uyarilar"] += [str(u) for u in (getattr(arama, "uyarilar", ()) or ())]
            for o in ogeler:
                if o.kimlik in gorulen:
                    continue
                gorulen.add(o.kimlik)
                sonuc["adaylar"].append(_oge_sozluk(o, _link(o)))
            if self._tam_numara(atif, sonuc["adaylar"]):
                break
        if atif.mahkeme_turu == "yargitay" and (atif.esas or atif.karar):
            if self.yargitay_site:
                self._site_ara(atif, sonuc, gorulen)
            if self.yargitay_kayit is not None:
                self._kayitta_ara(atif, sonuc, gorulen)
        tekil = tekillestir(sonuc["adaylar"])
        sonuc["adaylar"] = tekil
        return sonuc

    def _site_ara(self, atif: KararAtfi, sonuc: dict, gorulen: set) -> None:
        """Canlı Yargıtay Karar Arama: esas/karar numarasıyla TEK istek (yineleme yok)."""
        site = getattr(self.karar_istemcisi, "yargitay_site", None)
        metin = f"Yargıtay Karar Arama: esas={_no_sade(atif.esas) or '-'}, karar={_no_sade(atif.karar) or '-'}"
        if site is None:
            sonuc["aramalar"].append(f"{metin}: istemci yok")
            return
        try:
            arama = site.numara_ara(_no_sade(atif.esas), _no_sade(atif.karar))
        except SorguReddedildi as hata:
            sonuc["aramalar"].append(f"{metin}: reddedildi ({hata})")
            return
        except KararHatasi as hata:
            sonuc["aramalar"].append(f"{metin}: ERİŞİLEMEDİ ({hata})")
            sonuc["uyarilar"].append(f"Yargıtay Karar Arama araması: ERİŞİLEMEDİ — {hata}")
            if not sonuc["adaylar"] and not sonuc["hata"]:
                sonuc["hata"], sonuc["erisilemedi"] = str(hata) or type(hata).__name__, True
            return
        ogeler = list(getattr(arama, "ogeler", ()) or ())
        sonuc["aramalar"].append(f"{metin}: {len(ogeler)} sonuç")
        for o in ogeler:
            if o.kimlik in gorulen:
                continue
            gorulen.add(o.kimlik)
            sonuc["adaylar"].append(_oge_sozluk(o, _link(o)))

    def _kayit_yukle(self) -> list[dict]:
        """Dizindeki kayıtları bir kez okur: liste sayfalarındaki öğeler ve karar sayfaları (ağsız)."""
        if self._kayit_adaylari is not None:
            return self._kayit_adaylari
        from ..karar import kayit
        adaylar: list[dict] = []
        okunamayan = dogrulama = 0
        dosyalar = kayit_dosyalari(self.yargitay_kayit)
        for yol in dosyalar:
            liste = karar = None
            for okuyucu in (kayit.sonuc_listesi_oku, kayit.karar_sayfasi_oku):
                try:
                    r = okuyucu(yol)
                except kayit.YerelDosyaHatasi:
                    continue
                if okuyucu is kayit.sonuc_listesi_oku:
                    liste = r
                else:
                    karar = r
            if liste is None and karar is None:
                okunamayan += 1
                continue
            if (liste and liste.dogrulama_sayfasi) or (karar and karar.dogrulama_sayfasi):
                dogrulama += 1
                continue
            for o in (liste.ogeler if liste else ()):
                d = {"kimlik": kayit.site_kimligi(o.kimlik), "mahkeme": f"Yargıtay {kayit._kart_dairesi(o.daire)}"
                     if o.daire else "Yargıtay", "daire": kayit._kart_dairesi(o.daire), "esas": o.esas_no,
                     "karar": o.karar_no, "tarih": o.karar_tarihi, "başvuru no": None, "link": o.link,
                     "kaynak": kayit.KAYNAK_KAYIT, "mahkeme_turu": "yargitay", "kunye_uyarisi": o.kunye_uyarisi,
                     "_yerel": ("YALNIZ_KÜNYE", "kullanıcı kaydındaki sonuç listesinden; tam metin kayıtta yok")}
                adaylar.append(d)
            if karar is not None and not (liste and liste.ogeler) and (karar.esas_no or karar.karar_no):
                kart = kayit.karardan_kart(karar)
                d = {"kimlik": kayit.site_kimligi(karar.kimlik), "mahkeme": f"Yargıtay {karar.kunye.mahkeme}"
                     if karar.kunye.mahkeme else "Yargıtay", "daire": karar.kunye.mahkeme, "esas": karar.esas_no,
                     "karar": karar.karar_no, "tarih": karar.karar_tarihi, "başvuru no": None, "link": karar.link,
                     "kaynak": kayit.KAYNAK_KAYIT, "mahkeme_turu": "yargitay", "kunye_uyarisi": karar.kunye_uyarisi,
                     "_yerel": (kart.durum.value, kart.durum_nedeni)}
                adaylar.append(d)
        self._kayit_notlari = [f"kayıt dizini: {len(dosyalar)} dosya okundu"
                               + (f" (sınır {EN_COK_KAYIT_DOSYASI}; fazlası kırpıldı)"
                                  if len(dosyalar) >= EN_COK_KAYIT_DOSYASI else "")
                               + (f", {okunamayan} okunamadı" if okunamayan else "")
                               + (f", {dogrulama} doğrulama sayfası atlandı" if dogrulama else "")]
        self._kayit_adaylari = adaylar
        return adaylar

    def _kayitta_ara(self, atif: KararAtfi, sonuc: dict, gorulen: set) -> None:
        try:
            adaylar = self._kayit_yukle()
        except (ValueError, OSError) as hata:
            sonuc["aramalar"].append(f"kullanıcı kaydı: okunamadı ({hata})")
            return
        bulunan = 0
        for d in adaylar:
            if not (_no_tutar(atif.esas, d.get("esas")) or _no_tutar(atif.karar, d.get("karar"))):
                continue
            anahtar = d.get("kimlik") or f"kayit:{d.get('esas')}:{d.get('karar')}:{d.get('tarih')}"
            if anahtar in gorulen:
                continue
            gorulen.add(anahtar)
            sonuc["adaylar"].append(dict(d))
            bulunan += 1
        sonuc["aramalar"].append(f"kullanıcı kaydı (yerel, ağsız; {'; '.join(self._kayit_notlari)}): {bulunan} sonuç")

    @staticmethod
    def _tam_numara(a: KararAtfi, adaylar: list[dict]) -> bool:
        """Atıftaki numaraların hepsi aynı kayıtta tutuyor mu (yedek arama gereksiz)?"""
        for d in adaylar:
            istenen = [(a.esas, d.get("esas")), (a.karar, d.get("karar")), (a.basvuru_no, d.get("başvuru no"))]
            istenen = [(x, y) for x, y in istenen if x]
            if istenen and all(_no_tutar(x, y) for x, y in istenen):
                return True
        return False

    def karar_metni(self, aday: dict) -> tuple[str, str]:
        """Seçilen kaydın tam metni okunur: (OKUNDU | YALNIZ_KÜNYE | ERİŞİLEMEDİ, neden). Tek istek, yineleme yok."""
        if aday.get("_yerel"):
            return aday["_yerel"]                 # kullanıcı kaydı: ağa gidilmez
        if self.karar_istemcisi is None or not aday.get("kimlik"):
            return "YALNIZ_KÜNYE", "kimlik yok; tam metin okunamadı"
        from ..karar import kart_getir
        try:
            kart, _ = kart_getir(self.karar_istemcisi, aday["kimlik"])
        except SorguReddedildi as hata:
            return "YALNIZ_KÜNYE", f"kimlik geçersiz: {hata}"
        durum = getattr(kart.durum, "value", kart.durum)
        return str(durum), str(kart.durum_nedeni or "")

    # ------------------------------------------------------------------ madde
    def _kanun_girdisi(self, kanun: str) -> tuple[str | None, str | None]:
        """(mevzuat istemcisine verilecek kanun, hata). Kısaltma kayıt tablosunda yoksa istek atılmaz."""
        if kanun.isdigit():
            return kanun, None
        if kisaltma_mi(kanun):
            no = _kisaltma_coz(kanun)
            if no is None:
                return None, (f"\"{kanun}\" kısaltması kayıt tablosunda yok; istek atılmadı (kanunun tam adını ya da "
                              "numarasını yazın)")
            return str(no), None
        return kanun, None                    # tam ad: istemci resmî aramayla çözer (tam eşleşme; otomatik seçim yok)

    def madde(self, atif: MaddeAtfi) -> dict:
        """`_madde_oku`; bağlaçlı ad ("Tebligat ve Harçlar Kanunu") resmî aramada bulunamazsa kısa adlar da denenir.
        Kısa adla bulunduysa sonuçta `cozulen_ad` döner. Erişim hatasında kısa ada geçilmez."""
        ilk = sonuc = self._madde_oku(atif)
        for ad in atif.kisa_adlar:
            if not sonuc.get("cozulemedi"):
                break
            sonuc = self._madde_oku(dataclasses.replace(atif, kanun=ad))
            if not sonuc.get("hata"):
                return {**sonuc, "cozulen_ad": ad}
        else:
            if sonuc.get("cozulemedi"):
                return ilk
        if atif.yazili_ad and sonuc.get("kanun_adi") and not _ad_tutar(atif.yazili_ad, sonuc["kanun_adi"]):
            sonuc["uyarilar"] = [*sonuc.get("uyarilar", ()), f"atıfta yazılı ad ({atif.yazili_ad} …) bu numaralı kanunun adıyla "
                                 "tam tutmuyor; madde numaraya göre denetlendi, atıfın hangi kanuna ait olduğuna bakın"]
        return sonuc

    def _madde_oku(self, atif: MaddeAtfi) -> dict:
        """Madde sonucu sözlüğü: bulundu, kimlik_tutarli, kimlik_gerekcesi, kanun_adi, kanun_no, sayfa_linki, pdf_linki,
        rg_linki, ilk_satir, durum, fikra_var, alinma_zamani, kaynak, uyarilar, neden; hata varsa "hata" (+ "erisilemedi").
        durum: OKUNDU (madde bulundu, sayfa künyesi atıfla tutuyor), YALNIZ_KÜNYE (sayfa künyesi tutmadı), "" (madde
        bulunamadı; metin OKUNDU sayılmaz)."""
        girdi, hata = self._kanun_girdisi(atif.kanun)
        if hata:
            return {"hata": hata, "erisilemedi": False, "kaynak": "kayıt tablosu (ağsız)"}
        if self.mevzuat_istemcisi is None:
            return {"hata": "mevzuat istemcisi kurulmadı", "erisilemedi": False}
        if girdi in self._kanun_hatalari:          # aynı kanun için başarısız çözümü yineleme
            return dict(self._kanun_hatalari[girdi])
        ist = self.mevzuat_istemcisi
        from ..mevzuat.tipler import MaddeAnahtari
        if MaddeAnahtari.coz(atif.madde) is None:     # çözümden (olası istekten) önce
            return {"hata": "sorgu reddedildi: madde numarası geçersiz; istek atılmadı", "erisilemedi": False,
                    "kaynak": "mevzuat.gov.tr"}
        try:
            # mevzuat kart yolu (mevzuat/kart.py kart_uret): çöz, maddeyi getir, sayfa künyesini atıfla karşılaştır.
            # belge() istemcinin bellek önbelleğinden gelir; ek istek atılmaz.
            cozum = ist.coz(girdi)
            s = ist.madde_getir(girdi, atif.madde, cozum=cozum)
            belge, _, _ = ist.belge(s.kimlik)
            tutarli, gerekce = ist.kimlik_dogrula(s.kimlik, cozum[1], belge)
        except CozumHatasi as h:
            d = {"hata": f"kanun çözülemedi: {h}", "erisilemedi": False, "kaynak": "mevzuat.gov.tr", "cozulemedi": True}
            self._kanun_hatalari[girdi] = d
            return dict(d)
        except SorguReddedildi as h:
            return {"hata": f"sorgu reddedildi: {h}", "erisilemedi": False, "kaynak": "mevzuat.gov.tr"}
        except KararHatasi as h:
            d = {"hata": str(h) or type(h).__name__, "erisilemedi": True, "kaynak": "mevzuat.gov.tr"}
            self._kanun_hatalari[girdi] = d
            return dict(d)
        kimlik = getattr(s, "kimlik", None)
        kunye = getattr(s, "kunye", None)
        uyarilar = [str(u) for u in (getattr(s, "uyarilar", ()) or ())]
        siniflar = {getattr(getattr(n, "sinif", None), "value", getattr(n, "sinif", ""))
                    for n in getattr(s, "notlar", ()) or ()}      # not metni (dipnot, tablo satırı) rapora taşınmaz
        if "AYM_İPTAL" in siniflar:
            uyarilar.insert(0, AYM_UYARISI)
        if "YÜRÜRLÜĞÜ_DURDURMA" in siniflar:
            uyarilar.append(YD_NOTU)
        if getattr(s, "islenemeyen_var", False):
            uyarilar.append("kanunda \"işlenemeyen hükümler\" bölümü var; maddenin anılıp anılmadığını PDF'te kontrol edin")
        fikra_var = None
        madde = getattr(s, "madde", None)
        if madde is not None and atif.fikra:
            nolar = {f.no for f in getattr(madde, "fikralar", ()) if getattr(f, "no", None)}
            if nolar:
                fikra_var = int(atif.fikra) in nolar
            elif int(atif.fikra) > sum(1 for x in str(getattr(madde, "metin", "") or "").split("\n") if x.strip()) > 0:
                fikra_var = False        # numarasız madde: metnin satır sayısından büyük fıkra olamaz
        if atif.bent and madde is not None:
            uyarilar.append(f"bent ({atif.bent}) otomatik karşılaştırılmadı; madde metninde kontrol edin")
        bulundu = bool(getattr(s, "bulundu", False))
        if not tutarli:
            durum, neden = "YALNIZ_KÜNYE", f"sayfa künyesi atıfla tutmadı ({gerekce})"
        elif bulundu:
            durum, neden = "OKUNDU", ""
        else:                                    # sayfa okundu ama madde yok: metin OKUNDU sayılmaz
            durum, neden = "", f"{madde_etiketi(atif.madde)} resmî metinde bulunamadı (kanun sayfası okundu)"
        return {
            "bulundu": bulundu,
            "kimlik_tutarli": bool(tutarli),
            "kimlik_gerekcesi": str(gerekce or ""),
            "kanun_adi": getattr(kunye, "ad", None) or "",
            "kanun_no": getattr(kunye, "numara", None),
            "rg_tarihi": getattr(kunye, "rg_tarihi", None),
            "sayfa_linki": getattr(kimlik, "sayfa_linki", None),
            "pdf_linki": getattr(kimlik, "pdf_linki", None),
            "rg_linki": RG_ANA_SAYFA,
            "ilk_satir": getattr(s, "ilk_satir", None) or "",
            "durum": durum,
            "yol": getattr(s, "yol", ""),
            "fikra_var": fikra_var,
            "alinma_zamani": getattr(s, "alinma_zamani", ""),
            "kaynak": "mevzuat.gov.tr",
            "uyarilar": uyarilar,
            "neden": neden,
            "yururlukte_degil": yururlukten_kalkma_notu(getattr(madde, "metin", None)),
        }
