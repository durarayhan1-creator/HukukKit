"""Değişiklik köprüsü: bir maddedeki değişiklik etiketinden (Mülga, Değişik, Ek, İptal, Yeniden düzenleme) yola çıkıp
yalnız o maddeye bağlı hükümleri tek kartta toplar (değiştiren kanunun öbür maddeleri kartta yok).

Akış (her adımın kaynağı kartta OKUNDU / ERİŞİLEMEDİ / bulunamadı diye yazılır; tahmin yazılmaz):
  1. Ana kanunun tam metni (mevzuat.gov.tr) -> istenen maddenin bugünkü metni ve etiketleri: madde içi parantezli notlar
     (madde, fıkra, bent düzeyi), maddeye bağlı dipnotlar, yürürlük tablosu satırları (tablodaki madde listesi alınmaz).
  2. En yeni değiştiren kanun: mevzuat.gov.tr künyesi (ad, RG tarih/sayı) -> RG günlük sayfası -> bağlantı adında kanun
     numarası geçen belge (htm, yoksa pdf; mükerrer sayfalar en çok iki). RG okunamazsa mevzuat.gov.tr metni. Bu metinden:
     istenen maddeyi değiştiren madde; hemen öncesindeki ve sonrasındaki madde ana kanunu anıyorsa "yerine gelen aday
     (bitişik madde)"; yalnız bu hükümleri anan geçiş fıkraları; yalnız bunları kapsayan yürürlük bendi.
  Eski değiştiren kanunlar yalnız etiket satırıdır; metinleri aranmaz.
Kanun gerekçesi okunmaz (kaynak bu aracın kapsamında değil). "Yerine gelen aday" bitişiklik ölçütüdür, kesin çıkarım değildir.
"""
from __future__ import annotations

import html as _html
import re
from dataclasses import dataclass, field
from urllib.parse import urljoin

from ..hatalar import CozumHatasi, KararHatasi, SorguReddedildi
from ..karar.tipler import Durum
from ..harf import tr_kucuk
from .ayristir import _madde_parcalari, madde_basi, parantez_notlari
from .istemci import MevzuatIstemcisi, RgYok
from .kayit import KISALTMALAR, kisaltma_coz
import datetime as _dt

from .tipler import (ARAMA_SAYFASI, RG_ARSIV_SON_YIL, RG_GUNLUK, Belge, BelgeKunyesi, Fikra, Kimlik, Madde, MaddeAnahtari, _rg_tarihi,
                     rg_gunluk_linki, rg_linki_kur)

OKUNDU, ERISILEMEDI, BULUNAMADI = "OKUNDU", "ERİŞİLEMEDİ", "bulunamadı"
EN_COK_MUKERRER = 2          # günlük sayfadan izlenecek mükerrer sayfa
EN_COK_ALINTI = 4000         # tek hüküm alıntısı üst sınırı (aşılırsa "kısaltıldı" yazılır)
TARAMA_GUN = 20             # künyede RG tarihi yoksa kabul tarihinden sonra taranacak gün
EN_COK_TARAMA = 25          # bir kartta tarama için en çok günlük sayfa isteği
BASLIK = "DEĞİŞİKLİK KÖPRÜSÜ"
ESKI_METIN_UYARISI = ("Gösterilen metin bugün yürürlükte olandır. Araç maddenin eski hâlini vermez; olay değişiklikten önceyse "
                      "o günkü metne ve geçiş hükmüne ayrıca bakın.")

_TURLER = r"(?P<tur>[Dd]eğişik|[Ee]k|[Mm]ülga|İptal|iptal|[Yy]eniden\s+düzenleme)"
_R_ETIKET_BASI = re.compile(r"\((?:(?P<onek>Başlığı(?:yla|\s+ile)\s+[Bb]irlikte)\s+)?" + _TURLER + r"\b(?P<nitelik>[^():]{0,60}):")
_R_ATOM = re.compile(r"(?P<tarih>\d{1,2}/\d{1,2}/\d{4})\s*[-–]\s*(?P<kanun>(?:KHK|CBK)\s*[-–]\s*\d{1,5}|\d{1,5})\s*/\s*"
                     r"(?P<madde>\d{1,4}(?:\s*-\s*\d{1,4})?)")
_R_AYM = re.compile(r"Anayasa\s+Mahkemesi\w*\s+(?P<tarih>\d{1,2}/\d{1,2}/\d{4})\s+tarihli\s+ve\s+E\.?\s*:?\s*(?P<e>\d{4}/\d+)"
                    r"\s*,?\s*K\.?\s*:?\s*(?P<k>\d{4}/\d+)")
_SIRA = r"\s*['’]?\s*(?:[ıiuü]?nc[ıiuü]|[ıiuü]nc[ıiuü])?"
_R_DIPNOT_ATOM = re.compile(r"(?P<tarih>\d{1,2}/\d{1,2}/\d{4})\s+tarihli\s+ve\s+(?P<kanun>\d{1,5})\s+sayılı\s+"
                            r"(?P<tip>Kanun\s+Hükmünde\s+Kararname|Cumhurbaşkanlığı\s+Kararnamesi|Kanun)\w*\s+"
                            r"(?P<madde>\d{1,4})" + _SIRA + r"\s+maddesi")
_R_BENT = re.compile(r"^\s*([a-zçğıöşü]{1,2}|\d{1,2})\)\s")
_R_YURURLUK = re.compile(r"yürürlüğe\s+girer")
_R_SAYILI = re.compile(r"(?<!\d)(\d{1,5})\s+sayılı")
_SIRA_EKI = r"\s*['’]?\s*(?:[ıiuü]?nc[ıiuü])(?![a-zçğıöşü])"
_R_SIRA_NO = re.compile(r"(?<![\d/.])(?P<gec>geçici\s+)?(?P<a>\d{1,4})(?:\s*(?:ila|ile|-|–)\s*(?P<b>\d{1,4}))?" + _SIRA_EKI,
                        re.I)
_R_HEDEF = re.compile(r"(?P<gec>[Gg]eçici\s+)?(?P<no>\d{1,4})(?:\s*/\s*(?P<harf>[A-ZÇĞİÖŞÜ]))?" + _SIRA_EKI
                      + r"\s+madde(?:si|sine|sinin|sinde)")
_SAYI_ADI = {"birinci": 1, "ikinci": 2, "üçüncü": 3, "dördüncü": 4, "beşinci": 5, "altıncı": 6, "yedinci": 7,
             "sekizinci": 8, "dokuzuncu": 9, "onuncu": 10}
_R_FIKRA_ADI = re.compile(r"[a-zçğıöşü]*\s+(" + "|".join(_SAYI_ADI) + r")\s+f[ıi]kra")
_R_YENI_FIKRA = re.compile(r"[“\"]\s*\((\d{1,3})\)")
ADAY_ISARETI = "yerine gelen aday (bitişik madde)"
_R_BAGLANTI = re.compile(r"<a\b[^>]*?href\s*=\s*[\"']?([^\"' >]+)[\"']?[^>]*>(.*?)</a>", re.I | re.S)
_R_ETIKET = re.compile(r"<[^<>]*>")        # Word öznitelikleri uzun olabilir
_R_BELGE_ADI = re.compile(r"^\d{8}(?:M\d{0,2})?-\d{1,3}\.(?:htm|pdf)$", re.I)
_R_MUKERRER = re.compile(r"^\d{8}M\d{0,2}\.htm$", re.I)


def _tur_sade(tur: str) -> str:
    t = " ".join(tur.split()).lower()
    return {"değişik": "Değişik", "ek": "Ek", "mülga": "Mülga", "iptal": "İptal",
            "yeniden düzenleme": "Yeniden düzenleme"}.get(t, tur)


@dataclass(frozen=True)
class Etiket:
    """Tek değişiklik izi. kanun: "7589", "KHK-703" ya da None (AYM iptali); madde: değiştiren kanundaki madde ("19")."""
    tur: str                      # Mülga | Değişik | Ek | İptal | Yeniden düzenleme | tabloda
    kapsam: str                   # "madde" | "fıkra 4" | "fıkra 2, bent a" | "başlık"
    kaynak: str                   # "madde içi" | "dipnot N" | "yürürlük tablosu"
    ham: str                      # kaynaktaki metin, aynen
    tarih: str | None = None
    kanun: str | None = None
    madde: str | None = None
    nitelik: str = ""             # "cümle", "ibare", "birinci cümle" …
    aym: str | None = None        # "E. 2025/124, K. 2025/203"
    yururluk: str | None = None   # yürürlük tablosundaki tarih

    @property
    def kisa(self) -> str:
        if self.kanun:
            return f"{self.kanun}/{self.madde}" if self.madde else self.kanun
        return f"AYM {self.aym}" if self.aym else "değiştiren belirsiz"

    def sozluk(self) -> dict:
        return {"tur": self.tur, "kapsam": self.kapsam, "kaynak": self.kaynak, "tarih": self.tarih, "kanun": self.kanun,
                "madde": self.madde, "nitelik": self.nitelik, "aym": self.aym, "yururluk": self.yururluk, "ham": self.ham}

    def satir(self, yururluk: str | None = None) -> str:
        """Kartta tek satır. Tablo satırında tablonun madde listesi yazılmaz (ham'da da yok)."""
        s = f"- [{self.kapsam}] {self.tur}{(' ' + self.nitelik) if self.nitelik else ''} · {self.tarih or 'tarih yok'} · " \
            f"{self.kisa} · {self.kaynak}"
        if self.kaynak != "yürürlük tablosu":
            s += f" · {' '.join(self.ham.split())}"
        yur = yururluk or self.yururluk
        return s + (f" · yürürlük (tablo): {yur}" if yur else "")


def _kapsam(fikra_no: int | None, metin: str, konum: int, madde_basinda: bool) -> str:
    """Notun düştüğü yer: madde başı etiketinden sonra ve fıkra numarasından önceyse madde; değilse fıkra (ve bent)."""
    satir_bas = metin.rfind("\n", 0, konum) + 1
    satir = metin[satir_bas:konum]
    onu = metin[:konum]
    if fikra_no is None or (madde_basinda and f"({fikra_no})" not in onu):
        if fikra_no is None:
            bent = _R_BENT.match(satir)
            return f"bent {bent.group(1)}" if bent and satir_bas else "madde"
        return "madde"
    bent = _R_BENT.match(satir)
    return f"fıkra {fikra_no}" + (f", bent {bent.group(1)}" if bent and satir_bas else "")


def not_etiketleri(not_metni: str, kapsam: str, kaynak: str = "madde içi") -> list[Etiket]:
    """Parantezli not -> etiketler (notta birden çok değiştiren varsa her biri ayrı). Etiket değilse boş liste."""
    m = _R_ETIKET_BASI.match(not_metni)
    if not m:
        return []
    tur = _tur_sade(m.group("tur"))
    nitelik = " ".join(m.group("nitelik").split())
    if m.group("onek"):
        nitelik = ("başlığıyla birlikte " + nitelik).strip()
    kapsam = "başlık" if "başlık" in nitelik.lower() and kapsam == "madde" and "birlikte" not in nitelik else kapsam
    govde = not_metni[m.end():]
    atomlar = [Etiket(tur, kapsam, kaynak, not_metni, a.group("tarih"), re.sub(r"\s*[-–]\s*", "-", a.group("kanun")),
                      re.sub(r"\s+", "", a.group("madde")), nitelik) for a in _R_ATOM.finditer(govde)]
    if atomlar:
        return atomlar
    aym = _R_AYM.search(govde)
    if aym:
        return [Etiket(tur, kapsam, kaynak, not_metni, aym.group("tarih"), None, None, nitelik,
                       f"E. {aym.group('e')}, K. {aym.group('k')}")]
    return [Etiket(tur, kapsam, kaynak, not_metni, nitelik=nitelik)]


def dipnot_etiketleri(no: int, metin: str) -> list[Etiket]:
    """Dipnot metni ("… tarihli ve N sayılı Kanunun M inci maddesiyle … değiştirilmiştir") -> etiketler."""
    k = tr_kucuk(metin)
    if "yürürlükten kaldırıl" in k or "mülga" in k:
        tur = "Mülga"
    elif "iptal" in k:
        tur = "İptal"
    elif "eklen" in k:
        tur = "Ek"
    elif "değiştiril" in k or "değişik" in k:
        tur = "Değişik"
    else:
        return []
    kapsam = "başlık" if "başlı" in k and "madde" in k and "metne" in k else "dipnotta"
    sonuc = []
    for a in _R_DIPNOT_ATOM.finditer(metin):
        kanun = a.group("kanun")
        tip = " ".join(a.group("tip").split())
        if tip.startswith("Kanun Hükmünde"):
            kanun = f"KHK-{kanun}"
        elif tip.startswith("Cumhurbaşkanlığı"):
            kanun = f"CBK-{kanun}"
        sonuc.append(Etiket(tur, kapsam, f"dipnot {no}", metin, a.group("tarih"), kanun, a.group("madde")))
    if not sonuc:
        aym = _R_AYM.search(metin)
        if aym:
            sonuc.append(Etiket(tur, kapsam, f"dipnot {no}", metin, aym.group("tarih"), aym=f"E. {aym.group('e')}, K. {aym.group('k')}"))
    return sonuc


def madde_etiketleri(belge: Belge, madde: Madde, fikra: int | None = None) -> list[Etiket]:
    """Maddenin bütün etiketleri: madde içi notlar (madde/fıkra/bent), bağlı dipnotlar, yürürlük tablosu satırları.
    `fikra` verilirse yalnız o fıkranın ve madde düzeyindeki etiketler (dipnot ve tablo satırları her zaman)."""
    sonuc: list[Etiket] = []
    for sira, f in enumerate(madde.fikralar):
        sonraki = 0                     # aynı not iki bentte yinelenebilir: her biri kendi konumunda aranır
        for n in parantez_notlari(f.metin):
            konum = f.metin.find(n, sonraki)
            sonraki = konum + len(n)
            kapsam = _kapsam(f.no, f.metin, konum, sira == 0)
            sonuc.extend(not_etiketleri(n, kapsam))
    if fikra is not None:
        sonuc = [e for e in sonuc if e.kapsam in ("madde", "başlık") or e.kapsam.startswith(f"fıkra {fikra}")
                 and (e.kapsam == f"fıkra {fikra}" or e.kapsam.startswith(f"fıkra {fikra},"))]
    for no in madde.dipnotlar:
        metin = belge.dipnotlar.get(no)
        if metin:
            sonuc.extend(dipnot_etiketleri(no, metin))
    fikra_kanunlari = {e.kanun for e in sonuc} if fikra is not None else None
    for s in belge.tablo:
        if madde.anahtar in _madde_parcalari(s.maddeler):
            if fikra_kanunlari is not None and " ".join(s.degistiren.split()) not in fikra_kanunlari:
                continue            # tablo fıkra ayırmaz: fıkra isteğinde yalnız o fıkrayı değiştiren kanunun satırı
            deg = " ".join(s.degistiren.split())
            kanun = deg if deg.isdigit() else None
            aym = _R_AYM.search(deg + " ")
            sonuc.append(Etiket("tabloda", "madde", "yürürlük tablosu", f"{s.degistiren} | {s.yururluk}",
                                None, kanun, None, "", f"E. {aym.group('e')}, K. {aym.group('k')}" if aym else None,
                                " ".join(s.yururluk.split()) or None))
    return sonuc


def _sira_tarih(tarih: str | None) -> tuple:
    g = _rg_tarihi(tarih)
    return (g.toordinal(),) if g else (0,)


def _madde_no(m: str | None) -> int | None:
    if not m:
        return None
    s = re.match(r"\d+", m)
    return int(s.group(0)) if s else None


def _alinti(metin: str) -> str:
    metin = metin.strip()
    if len(metin) <= EN_COK_ALINTI:
        return metin
    return metin[:EN_COK_ALINTI].rstrip() + f" … [kısaltıldı: {len(metin)} karakterin ilk {EN_COK_ALINTI}'ü; tam metin linkte]"


# ------------------------------------------------------------------ kart
@dataclass
class Kaynak:
    ad: str
    durum: str                  # OKUNDU | ERİŞİLEMEDİ | bulunamadı
    link: str | None
    neden: str = ""

    def satir(self) -> str:
        return f"- {self.durum} · {self.ad} · {self.link or 'link yok'}" + (f" · {self.neden}" if self.neden else "")


@dataclass
class Degistiren:
    kanun: str
    etiketler: list[Etiket]                 # istenen maddedeki
    tablo: list[str] = field(default_factory=list)       # yalnız RG taraması için (kartta yok)
    ad: str | None = None
    kabul: str | None = None
    rg_tarihi: str | None = None
    rg_sayisi: str | None = None
    rg_belge: str | None = None
    maddeler: list[tuple[str, str]] = field(default_factory=list)          # (etiket, metin) istenen maddeyi değiştiren
    adaylar: list[tuple[str, str, str]] = field(default_factory=list)      # (etiket, hedef, metin) bitişik, ana kanunu anan
    gecis: list[tuple[str, str]] = field(default_factory=list)             # (etiket, metin) bu hükümleri anan geçiş
    yururluk: list[tuple[str, str]] = field(default_factory=list)          # (etiket, ilgili bent)
    metin_kaynagi: str | None = None        # "Resmî Gazete" | "mevzuat.gov.tr" | None
    aranmadi: str = ""                      # RG aranmadıysa nedeni


@dataclass
class KopruKarti:
    kanun_girdisi: str
    madde_girdisi: str
    durum: Durum
    durum_nedeni: str = ""
    ana_ad: str | None = None
    ana_no: str | None = None
    kisaltma: str | None = None
    madde_etiketi: str | None = None
    fikra: int | None = None
    kenar_basligi: str | None = None
    madde_bulundu: bool = False
    madde_metni: str | None = None
    etiketler: list[Etiket] = field(default_factory=list)
    degistiren: Degistiren | None = None     # en yeni değiştiren kanun
    kaynaklar: list[Kaynak] = field(default_factory=list)
    bulunamayanlar: list[str] = field(default_factory=list)
    _tarama: int = 0                       # RG taraması istek sayacı

    @property
    def atif(self) -> str:
        ad = self.kisaltma or self.ana_no or self.kanun_girdisi
        no = f" ({self.ana_no})" if self.kisaltma and self.ana_no else ""
        m = self.madde_girdisi
        return f"{ad}{no} {m}" + (f"/{self.fikra}" if self.fikra is not None else "")

    def sozluk(self) -> dict:
        return {
            "baslik": f"{BASLIK}: {self.atif}", "durum": self.durum.value, "durum_nedeni": self.durum_nedeni,
            "kanun": {"ad": self.ana_ad, "numara": self.ana_no, "kisaltma": self.kisaltma},
            "madde": {"etiket": self.madde_etiketi, "fikra": self.fikra, "kenar_basligi": self.kenar_basligi,
                      "bulundu": self.madde_bulundu, "metin": self.madde_metni},
            "eski_metin_uyarisi": ESKI_METIN_UYARISI if self.etiketler and self.madde_metni is not None else "",
            "etiketler": [e.sozluk() for e in self.etiketler],
            "degistiren": None if (d := self.degistiren) is None else {
                "kanun": d.kanun, "ad": d.ad, "kabul_tarihi": d.kabul, "rg_tarihi": d.rg_tarihi, "rg_sayisi": d.rg_sayisi,
                "rg_belgesi": d.rg_belge, "metin_kaynagi": d.metin_kaynagi, "aranmadi": d.aranmadi,
                "degistiren_maddeler": [{"madde": a, "metin": m} for a, m in d.maddeler],
                "yerine_gelen_adaylar": [{"madde": a, "hedef": h, "isaret": ADAY_ISARETI, "metin": m} for a, h, m in d.adaylar],
                "gecis_hukumleri": [{"madde": a, "metin": m} for a, m in d.gecis],
                "yururluk": [{"madde": a, "metin": m} for a, m in d.yururluk]},
            "kaynaklar": [{"ad": k.ad, "durum": k.durum, "link": k.link, "neden": k.neden} for k in self.kaynaklar],
            "bulunamayanlar": list(self.bulunamayanlar),
        }

    def metin(self) -> str:
        s = [f"## {BASLIK}: {self.atif}", f"Durum: {self.durum.value}" + (f" ({self.durum_nedeni})" if self.durum_nedeni else "")]
        if self.ana_ad:
            s.append(f"Kanun: {self.ana_ad} ({self.ana_no})")
        if self.madde_etiketi:
            s.append(f"Madde: {self.madde_etiketi}" + (f" – {self.kenar_basligi}" if self.kenar_basligi else "")
                     + (f" · istenen fıkra: {self.fikra}" if self.fikra is not None else ""))
        if self.madde_metni is not None:
            s += ["", "### Maddenin bugünkü metni (mevzuat.gov.tr)", self.madde_metni]
            if self.etiketler:
                s.append(f"UYARI: {ESKI_METIN_UYARISI}")
        s += ["", "### 1. Maddedeki değişiklik etiketleri"]
        tablo = {e.kanun: e.yururluk for e in self.etiketler if e.kaynak == "yürürlük tablosu" and e.kanun}
        yazilan: set[str] = set()
        for e in self.etiketler:
            if e.kaynak == "yürürlük tablosu" and e.kanun and any(x.kanun == e.kanun and x.kaynak != e.kaynak
                                                                  for x in self.etiketler):
                continue                      # aynı kanunun etiket satırına yürürlük tarihi olarak eklendi
            ilk = e.kanun is not None and e.kanun not in yazilan
            yazilan.add(e.kanun or "")
            s.append(e.satir(tablo.get(e.kanun) if ilk and e.kaynak != "yürürlük tablosu" else None))
        if not self.etiketler and self.madde_bulundu:
            s.append("- Maddede değişiklik etiketi bulunamadı (madde içi not, dipnot ve yürürlük tablosu tarandı).")
        d = self.degistiren
        if d is not None:
            if len({e.kanun for e in self.etiketler if e.kanun}) > 1:
                s.append(f"- Değiştiren metin yalnız en yeni değişiklik için okunur ({d.kanun}); öbürleri yalnız etiket satırıdır.")
            s += ["", f"### 2. Değiştiren hüküm ({d.kanun} sayılı Kanun)",
                  f"Ad: {d.ad or 'bulunamadı'} · kabul: {d.kabul or 'bulunamadı'} · RG: {d.rg_tarihi or 'bulunamadı'}"
                  f" sayı {d.rg_sayisi or 'bulunamadı'}"]
            if d.aranmadi:
                s.append(f"- Aranmadı: {d.aranmadi}")
            if d.metin_kaynagi:
                s.append(f"Metin kaynağı: {d.metin_kaynagi}" + (f" ({d.rg_belge})" if d.rg_belge and d.metin_kaynagi == "Resmî Gazete" else ""))
                bloklar = (("istenen maddeyi değiştiren madde", [f"- {a}: {m}" for a, m in d.maddeler]),
                           ("3. Yerine gelen aday (bitişik madde)",
                            [f"- {a} → {h} · {ADAY_ISARETI}: {m}" for a, h, m in d.adaylar]),
                           ("4. Geçiş hükmü", [f"- {a}: {m}" for a, m in d.gecis]),
                           ("5. Yürürlük", [f"- {a}: {m}" for a, m in d.yururluk]))
                for i, (ad, satirlar) in enumerate(bloklar):
                    if i:
                        s += ["", f"### {ad}"]
                    s += satirlar or [f"- bulunamadı ({ad.split('. ', 1)[-1].lower()})"]
            elif not d.aranmadi:
                s.append("- Değiştiren kanunun metni okunamadı (bkz. BULUNAMAYANLAR).")
        s += ["", "### KAYNAKLAR"] + [k.satir() for k in self.kaynaklar]
        s += ["", "### BULUNAMAYANLAR"] + ([f"- {b}" for b in self.bulunamayanlar] or ["- yok"])
        s.append("- Kanun gerekçesi okunmadı (bu aracın kaynakları arasında değil); 'yerine gelen aday' yalnız bitişiklik "
                 "ölçütüdür, kesin çıkarım değildir.")
        return "\n".join(s)

    def kaynak_linkleri(self) -> str:
        satirlar = ["## KAYNAK LİNKLERİ (doğrulama için)"]
        satirlar += [f"- {k.ad}: {k.link} ({k.durum})" for k in self.kaynaklar if k.link]
        return "\n".join(satirlar)


# ------------------------------------------------------------------ yardımcılar
def _madde_girdisi(madde, fikra) -> tuple[MaddeAnahtari, int | None]:
    """"107", "109/2" (rakamlı eğik çizgi = fıkra), "183/A", "geçici 3"."""
    if isinstance(madde, str):
        m = re.fullmatch(r"\s*(.*?\d)\s*/\s*(\d{1,3})\s*", madde)
        if m:
            if fikra is not None and str(fikra).strip() != str(int(m.group(2))):
                raise SorguReddedildi("madde içindeki fıkra ile 'fikra' farklı; istek atılmadı")
            madde, fikra = m.group(1), int(m.group(2))
    anahtar = MaddeAnahtari.coz(madde)
    if anahtar is None:
        raise SorguReddedildi("madde numarası geçersiz (ör. 107, 109/2, 183/A, geçici 3); istek atılmadı")
    if fikra is not None and (isinstance(fikra, bool) or not isinstance(fikra, int) or not 1 <= fikra <= 999):
        raise SorguReddedildi("fıkra 1-999 arasında tamsayı olmalı; istek atılmadı")
    return anahtar, fikra


def _kisaltma(no: str | None) -> str | None:
    if not no or not no.isdigit():
        return None
    adlar = [k for k, v in KISALTMALAR.items() if v == int(no) and k.isupper() and len(k) <= 5]
    return adlar[0] if adlar else None


def gunluk_baglantilari(sayfa_url: str, html: str) -> list[tuple[str, str]]:
    """RG günlük sayfasındaki (tam adres, bağlantı metni) çiftleri."""
    sonuc = []
    for m in _R_BAGLANTI.finditer(html):
        href = _html.unescape(m.group(1).strip())
        metin = " ".join(_html.unescape(_R_ETIKET.sub(" ", m.group(2))).split())
        try:
            adres = urljoin(sayfa_url, href)
        except ValueError:                      # bozuk adres (ör. kapanmayan "[")
            continue
        sonuc.append((adres, metin))
    return sonuc


def kanun_baglantisi(baglantilar: list[tuple[str, str]], kanun: str) -> tuple[str | None, list[str]]:
    """Bağlantı metninde kanun numarası geçen belge (htm önce) ve izlenecek mükerrer sayfalar."""
    desen = re.compile(rf"(?<!\d){re.escape(kanun)}(?!\d)")
    adaylar = [u for u, t in baglantilar if desen.search(t) and _R_BELGE_ADI.match(u.rsplit("/", 1)[-1])]
    adaylar.sort(key=lambda u: not u.lower().endswith(".htm"))
    mukerrer = [u for u, _ in baglantilar if _R_MUKERRER.match(u.rsplit("/", 1)[-1])]
    return (adaylar[0] if adaylar else None), list(dict.fromkeys(mukerrer))


_R_FIKRA_SATIRI = re.compile(r"(?m)^\s*(?:(?:GEÇİCİ\s+)?MADDE\s+\d{1,4}\s*[-–—]\s*)?\((\d{1,3})\)")


def _fikra_bol(metin: str) -> tuple[Fikra, ...]:
    """Madde metnini satır başındaki "(N)" ile fıkralara böler; numara yoksa tek fıkra."""
    baslar = [(m.start(), int(m.group(1))) for m in _R_FIKRA_SATIRI.finditer(metin)]
    if not baslar:
        return (Fikra(None, metin.strip()),)
    parcalar = []
    if metin[:baslar[0][0]].strip():
        parcalar.append(Fikra(None, metin[:baslar[0][0]].strip()))
    for i, (bas, no) in enumerate(baslar):
        son = baslar[i + 1][0] if i + 1 < len(baslar) else len(metin)
        parcalar.append(Fikra(no, metin[bas:son].strip()))
    if parcalar[0].no is None and len(parcalar) > 1:          # "GEÇİCİ MADDE 1-" tek başına satırdaysa ilk fıkraya katılır
        parcalar[1] = Fikra(parcalar[1].no, parcalar[0].metin + "\n" + parcalar[1].metin)
        del parcalar[0]
    return tuple(parcalar)


_R_YORUM = re.compile(r"<!--.*?-->|<!\[[^\]]*\]>", re.S)
_R_ATLANAN = re.compile(r"<(script|style|head|xml|title)\b.*?</\1\s*>", re.S | re.I)
_R_BLOK = re.compile(r"<br\s*/?>|</?(?:p|div|tr|li|h[1-6]|table|blockquote|pre)\b[^>]*>", re.I)


def html_satirlari(html: str) -> list[str]:
    """RG HTML'i -> paragraf satırları. Word dışa aktarımındaki yerleşim tabloları ve koşullu yorumlar metni yutmasın diye
    ayrıştırıcı yerine düz dönüşüm: yorumlar ve baş bölüm atılır, blok etiketleri satır sonu olur, öteki etiketler silinir."""
    h = re.sub(r"\s+", " ", _R_ATLANAN.sub(" ", _R_YORUM.sub(" ", html)))      # kaynaktaki satır kırılmaları metin değildir
    h = _R_BLOK.sub("\n", h)
    h = _html.unescape(_R_ETIKET.sub("", h)).replace("\xa0", " ")
    return [" ".join(s.split()) for s in h.split("\n") if s.strip()]


def rg_maddeleri(tur: str, metin: str) -> list[Madde]:
    """Değiştiren kanunun RG metnini maddelere böler. Madde başı yalnız sıradaki numaraysa kabul edilir (ilk başlıktan sonra
    MADDE k, önceki + 1 ile önceki + 3 arası; GEÇİCİ MADDE kendi sırasıyla): değiştirilen kanundan alıntılanan "MADDE 168-"
    gibi iç başlıklar maddeyi bölmez.
    tür "html": paragraflar; "pdf": satırlar."""
    if tur == "html":
        satirlar = html_satirlari(metin)
    else:
        satirlar = [" ".join(s.split()) for s in metin.splitlines()]
    beklenen: dict[str, int | None] = {"MADDE": None, "GEÇİCİ MADDE": None}     # None: ilk başlık her numarayla
    maddeler: list[tuple[MaddeAnahtari, list[str]]] = []
    for satir in satirlar:
        mb = madde_basi(satir) if satir else None
        b = beklenen.get(mb[0].tur, 0) if mb else 0
        if mb and b != 0 and not mb[0].harf and (b is None or b <= mb[0].no <= b + 2):
            beklenen[mb[0].tur] = mb[0].no + 1
            maddeler.append((mb[0], [satir]))
        elif maddeler and satir:
            maddeler[-1][1].append(satir)
    return [Madde(a, "", _fikra_bol("\n".join(s))) for a, s in maddeler]


def _ilk_cumle(metin: str) -> str:
    """Değişiklik maddesinin hüküm cümlesi (alıntılanan yeni metinden önceki kısım)."""
    tek = " ".join(metin.split())
    kes = min([i for i in (tek.find("“"), tek.find('"')) if i > 0] or [len(tek)])
    tek = tek[:kes].rstrip()
    return tek if len(tek) <= 400 else tek[:400].rstrip() + " …"


def _ana_kanunu_anar(metin: str, ana_no: str) -> bool:
    """Madde ana kanunu değiştiriyor mu: hüküm cümlesinde (alıntılanan yeni metinden önce) geçen ilk "N sayılı" ana
    kanundur. Yalnız alıntılanan metinde geçen atıf sayılmaz (7251 m.53: 3402'ye eklenen metin 6100'ü anar)."""
    ilk = _R_SAYILI.search(_ilk_cumle(metin))
    return ilk is not None and ilk.group(1) == ana_no


def _hedef(metin: str, ana_no: str) -> tuple[str, int | None, str | None, int | None] | None:
    """Hüküm cümlesinin ana kanunda dokunduğu yer: (tür, no, harf, fıkra). "6100 sayılı Kanunun 109 uncu maddesine
    aşağıdaki fıkra eklenmiştir. “(4) …" -> ("MADDE", 109, None, 4). Ana kanun anılmıyorsa None."""
    ilk = _ilk_cumle(metin)
    m = re.search(rf"(?<!\d){re.escape(ana_no)}\s+sayılı", ilk)
    if not m:
        return None
    h = _R_HEDEF.search(ilk, m.end())
    if not h:
        return ("MADDE", None, None, None)
    sonra = ilk[h.end():h.end() + 80]
    fa = _R_FIKRA_ADI.match(sonra)          # "maddesi" + "nin birinci fıkrası" (RG'de "fikrası" yazımı da var)
    fikra = _SAYI_ADI[fa.group(1)] if fa else None
    if fikra is None and re.search(r"fıkra\s+eklenmiştir", ilk):
        y = _R_YENI_FIKRA.search(" ".join(metin.split()))
        fikra = int(y.group(1)) if y else None
    return ("GEÇİCİ MADDE" if h.group("gec") else "MADDE", int(h.group("no")), h.group("harf"), fikra)


def _hedef_yazi(h, ad: str) -> str:
    tur, no, harf, fikra = h
    if no is None:
        return ad
    return f"{ad} {'geçici ' if tur == 'GEÇİCİ MADDE' else ''}{no}{('/' + harf) if harf else ''}" \
           + (f"/{fikra}" if fikra else "")


def _sira_nolari(metin: str) -> tuple[set[int], set[int]]:
    """Metindeki sıra sayılı numaralar ("11 inci, 12 nci", "1 ila 5 inci", "geçici 1 inci"): (maddeler, geçici)."""
    normal, gecici = set(), set()
    for m in _R_SIRA_NO.finditer(metin):
        a, b = int(m.group("a")), int(m.group("b") or m.group("a"))
        (gecici if m.group("gec") else normal).update(range(a, b + 1) if 0 <= b - a <= 50 else (a, b))
    for m in re.finditer(r"(?<![\d/.])(\d{1,4})\s*(?:,|ve)\s*(?=\d{1,4}" + _SIRA_EKI + ")", metin):
        normal.add(int(m.group(1)))       # "11 inci, 12 nci ve 22 nci": eksiz yazılmış ara numara da sayılır
    return normal, gecici


def _yururluk_bendi(metin: str, maddeler: set[int], gecici: set[int]) -> str:
    """Yürürlük maddesinden yalnız bu maddeleri kapsayan bent(ler); kapsayan yoksa "Diğer" bendi. Bent yoksa metnin
    tamamı (tek cümlelik yürürlük maddesi)."""
    satirlar = [x for x in metin.splitlines() if x.strip()]
    bent_i = [i for i, x in enumerate(satirlar) if _R_BENT.match(x)]
    if not bent_i:
        return _alinti(metin)
    bas, son = satirlar[:bent_i[0]], []
    bentler: list[list[str]] = []
    for i in range(bent_i[0], len(satirlar)):
        x = satirlar[i]
        if i in bent_i:
            bentler.append([x])
        elif _R_YURURLUK.search(x) and i > bent_i[-1]:
            son.append(x)
        else:
            bentler[-1].append(x)
    secilen, kalan_m, kalan_g = [], set(maddeler), set(gecici)
    for b in bentler:
        n, g = _sira_nolari(" ".join(b))
        if n & maddeler or g & gecici:
            secilen.append(b)
            kalan_m -= n
            kalan_g -= g
    if kalan_m or kalan_g or not secilen:
        secilen += [b for b in bentler if re.search(r"[Dd]iğer", b[0]) and b not in secilen]
    if not secilen:
        return _alinti(metin)
    return _alinti("\n".join(bas + [x for b in secilen for x in b] + son))


def _anar(metin: str, tur: str, nolar: set[int]) -> bool:
    if not nolar:
        return False
    n, g = _sira_nolari(metin)
    return bool((g if tur == "GEÇİCİ MADDE" else n) & nolar)


def degistiren_metni_ayikla(d: Degistiren, belge: Belge, ana_no: str, istenen: set[int],
                            istenen_anahtar: MaddeAnahtari | None = None, ad: str | None = None) -> None:
    """Değiştiren kanunun ayrıştırılmış metninden yalnız istenen maddeye bağlı hükümler:
    - `istenen` numaralı maddeler (etiketteki değiştiren madde); etiket madde vermiyorsa hüküm cümlesi istenen maddeye
      dokunan maddeler;
    - bunların hemen öncesindeki ve sonrasındaki madde, ana kanunu anıyorsa: yerine gelen aday (bitişik madde);
    - yalnız istenen maddeyi ya da adayın ana kanundaki maddesini anan geçici/geçiş fıkraları;
    - yürürlük maddesinden yalnız bu maddeleri kapsayan bent."""
    ad = ad or ana_no
    normal = {m.anahtar.no: m for m in belge.maddeler if m.anahtar.tur == "MADDE" and not m.anahtar.harf}
    if not istenen and istenen_anahtar is not None:
        istenen = {no for no, m in normal.items()
                   if (h := _hedef(m.metin, ana_no)) and (h[0], h[1], h[2]) == (istenen_anahtar.tur, istenen_anahtar.no,
                                                                                 istenen_anahtar.harf or None)}
    for no in sorted(istenen):
        if no in normal:
            d.maddeler.append((normal[no].anahtar.atif, _alinti(normal[no].metin)))
    hedef_m: dict[str, set[int]] = {"MADDE": set(), "GEÇİCİ MADDE": set()}
    if istenen_anahtar is not None:
        hedef_m.setdefault(istenen_anahtar.tur, set()).add(istenen_anahtar.no)
    for no in sorted({n + k for n in istenen for k in (-1, 1)} - istenen):
        m = normal.get(no)
        if m is None or _R_YURURLUK.search(m.metin) and not _ana_kanunu_anar(m.metin, ana_no):
            continue
        h = _hedef(m.metin, ana_no) if _ana_kanunu_anar(m.metin, ana_no) else None
        if h is None:
            continue
        d.adaylar.append((m.anahtar.atif, _hedef_yazi(h, ad), _alinti(m.metin)))
        if h[1] is not None:
            hedef_m[h[0]].add(h[1])
    desen = re.compile(rf"(?<!\d){re.escape(ana_no)}\s+sayılı")
    gecici_nolar: set[int] = set()
    for m in belge.maddeler:
        if m.anahtar.tur != "GEÇİCİ MADDE":
            continue
        for f in m.fikralar:
            baska = [n for n in _R_SAYILI.findall(f.metin) if n != ana_no]
            if not (desen.search(f.metin) or not baska):
                continue
            if _anar(f.metin, "MADDE", hedef_m["MADDE"]) or _anar(f.metin, "GEÇİCİ MADDE", hedef_m["GEÇİCİ MADDE"]):
                d.gecis.append((m.anahtar.atif + (f"/{f.no}" if f.no is not None else ""), _alinti(f.metin)))
                gecici_nolar.add(m.anahtar.no)
    ilgili = istenen | {normal_no for normal_no, m in normal.items() if m.anahtar.atif in {a for a, _, _ in d.adaylar}}
    for m in belge.maddeler:
        if m.anahtar.tur == "MADDE" and _R_YURURLUK.search(m.metin) and not desen.search(m.metin):
            d.yururluk.append((m.anahtar.atif, _yururluk_bendi(m.metin, ilgili, gecici_nolar)))


# ------------------------------------------------------------------ üretim
def kopru_uret(istemci: MevzuatIstemcisi, kanun, madde, fikra: int | None = None, tur=None) -> KopruKarti:
    """Köprü kartı. Hata kartı düşürmez: okunamayan her kaynak kartta ERİŞİLEMEDİ ya da bulunamadı olarak yazılır.
    Geçersiz girdi `SorguReddedildi` (istek atılmaz); ana kanun çözülemezse `CozumHatasi` yükselir."""
    anahtar, fikra = _madde_girdisi(madde, fikra)
    kart = KopruKarti(str(kanun), anahtar.atif, Durum.OKUNDU, madde_etiketi=anahtar.etiket, fikra=fikra)
    try:
        kimlik, bilgi = istemci.coz(kanun, tur)
    except (CozumHatasi, SorguReddedildi):
        raise
    except KararHatasi as hata:
        kart.durum, kart.durum_nedeni = Durum.ERISILEMEDI, str(hata)
        kart.kaynaklar.append(Kaynak("ana kanun (mevzuat.gov.tr)", ERISILEMEDI, ARAMA_SAYFASI, str(hata)))
        kart.bulunamayanlar.append("ana kanun çözülemediği için etiket, kardeş hüküm ve Resmî Gazete aranmadı")
        return kart
    try:
        belge, _, _ = istemci.belge(kimlik)
    except CozumHatasi:
        raise
    except KararHatasi as hata:
        kart.durum, kart.durum_nedeni = Durum.ERISILEMEDI, str(hata)
        kart.kaynaklar.append(Kaynak("ana kanun (mevzuat.gov.tr)", ERISILEMEDI, kimlik.sayfa_linki, str(hata)))
        kart.bulunamayanlar.append("ana kanun okunamadığı için etiket, kardeş hüküm ve Resmî Gazete aranmadı")
        return kart
    kart.ana_ad, kart.ana_no = belge.kunye.ad, belge.kunye.numara or (str(kimlik.no) if kimlik.tur == 1 else None)
    kart.kisaltma = (str(kanun).strip().upper() if kisaltma_coz(str(kanun)) else None) or _kisaltma(kart.ana_no)
    kart.kaynaklar.append(Kaynak(f"ana kanun {kart.ana_no or kimlik.dize} (mevzuat.gov.tr, {belge.yol})", OKUNDU,
                                 kimlik.sayfa_linki))
    m = belge.madde(anahtar)
    if m is None:
        kart.durum, kart.durum_nedeni = Durum.YALNIZ_KUNYE, "madde metinde bulunamadı"
        kart.bulunamayanlar.append(f"{anahtar.etiket} ana kanun metninde bulunamadı")
        return kart
    kart.madde_bulundu, kart.kenar_basligi = True, m.baslik or None
    if fikra is not None and not any(f.no == fikra for f in m.fikralar):
        kart.bulunamayanlar.append(f"{anahtar.etiket} içinde ({fikra}) numaralı fıkra bulunamadı")
    kart.madde_metni = "\n".join(f.metin for f in m.fikralar if fikra is None or f.no == fikra or f.no is None) or m.metin
    kart.etiketler = madde_etiketleri(belge, m, fikra)
    if not kart.etiketler:
        return kart
    kanunlar: dict[str, list[Etiket]] = {}
    for e in kart.etiketler:
        if e.kanun:
            kanunlar.setdefault(e.kanun, []).append(e)
    aym = [e for e in kart.etiketler if not e.kanun and e.aym]
    if aym:
        kart.bulunamayanlar.append("AYM iptal kararının Resmî Gazete metni bu araçla aranmadı (karar künyesi etikette: "
                                   + "; ".join(sorted({e.aym for e in aym})) + ")")
    if not kanunlar:
        return kart
    no = max(kanunlar, key=lambda k: max(_sira_tarih(e.tarih) for e in kanunlar[k]))     # en yeni değişiklik
    d = Degistiren(no, kanunlar[no])
    d.tablo = [f"{s.degistiren} | {s.maddeler} | {s.yururluk}" for s in belge.tablo if " ".join(s.degistiren.split()) == no]
    d.kabul = next((e.tarih for e in kanunlar[no] if e.tarih), None)
    kart.degistiren = d
    if not no.isdigit():
        d.aranmadi = f"{no}: KHK ve CBK için Resmî Gazete araması bu araçta yok"
        kart.bulunamayanlar.append(d.aranmadi)
        return kart
    _degistiren_oku(istemci, kart, d, anahtar)
    return kart


def _degistiren_oku(istemci: MevzuatIstemcisi, kart: KopruKarti, d: Degistiren, anahtar: MaddeAnahtari) -> None:
    ana_no = kart.ana_no or ""
    mevzuat_belgesi = None
    try:
        dk, _ = istemci.coz(d.kanun)
        mevzuat_belgesi, _, _ = istemci.belge(dk)
        k = mevzuat_belgesi.kunye
        d.ad, d.rg_tarihi, d.rg_sayisi = k.ad, k.rg_tarihi, k.rg_sayisi
        d.kabul = k.kabul_tarihi or d.kabul
        kart.kaynaklar.append(Kaynak(f"değiştiren kanun {d.kanun} künyesi ve metni (mevzuat.gov.tr)", OKUNDU, dk.sayfa_linki))
    except CozumHatasi as hata:
        kart.kaynaklar.append(Kaynak(f"değiştiren kanun {d.kanun} (mevzuat.gov.tr)", BULUNAMADI, None, str(hata)))
        kart.bulunamayanlar.append(f"{d.kanun} sayılı kanun mevzuat.gov.tr'de bulunamadı; RG tarihi künyeden alınamadı")
    except KararHatasi as hata:
        kart.kaynaklar.append(Kaynak(f"değiştiren kanun {d.kanun} (mevzuat.gov.tr)", ERISILEMEDI,
                                     Kimlik(1, 5, int(d.kanun)).sayfa_linki, str(hata)))
        kart.bulunamayanlar.append(f"{d.kanun} sayılı kanunun künyesi okunamadı; RG tarihi künyeden alınamadı")
    rg_belge = _rg_bul(istemci, kart, d)
    istenen = {n for n in (_madde_no(e.madde) for e in d.etiketler) if n is not None}
    ad = kart.kisaltma or ana_no
    if rg_belge is not None:
        d.metin_kaynagi = "Resmî Gazete"
        degistiren_metni_ayikla(d, rg_belge, ana_no, istenen, anahtar, ad)
    elif mevzuat_belgesi is not None and mevzuat_belgesi.maddeler:
        d.metin_kaynagi = "mevzuat.gov.tr (RG asıl metni okunamadı)"
        degistiren_metni_ayikla(d, mevzuat_belgesi, ana_no, istenen, anahtar, ad)


def _gunluk_ara(istemci: MevzuatIstemcisi, kart: KopruKarti, d: Degistiren, sayfa: str, *, tarama: bool
                ) -> tuple[str, str | None]:
    """Günlük sayfa (ve en çok iki mükerrer sayfa) -> (durum, belge adresi). Taramada sayfa başına kaynak satırı yazılmaz."""
    sayfalar, gorulen = [sayfa], set()
    while sayfalar and len(gorulen) <= EN_COK_MUKERRER:      # günlük sayfa + en çok EN_COK_MUKERRER
        u = sayfalar.pop(0)
        if u in gorulen:
            continue
        gorulen.add(u)
        if tarama:
            kart._tarama += 1
        try:
            _, html, _, _ = istemci.rg_belgesi(u)
        except RgYok as hata:
            if not tarama:
                kart.kaynaklar.append(Kaynak(f"RG günlük sayfa {d.rg_tarihi}", BULUNAMADI, u, str(hata)))
            continue
        except KararHatasi as hata:
            kart.kaynaklar.append(Kaynak("RG günlük sayfa", ERISILEMEDI, u, str(hata)))
            return ERISILEMEDI, None
        if not tarama:
            kart.kaynaklar.append(Kaynak(f"RG günlük sayfa {d.rg_tarihi}", OKUNDU, u))
        belge_url, mukerrer = kanun_baglantisi(gunluk_baglantilari(u, html), d.kanun)
        if belge_url:
            if tarama:
                kart.kaynaklar.append(Kaynak("RG günlük sayfa (tarama ile bulundu)", OKUNDU, u))
            return OKUNDU, belge_url
        sayfalar.extend(m for m in mukerrer if m not in gorulen)
    return BULUNAMADI, None


def _tarama_gunleri(d: Degistiren) -> list[_dt.date]:
    """Künyede RG tarihi yoksa: yürürlük tablosundaki tarihler, sonra kabul tarihinden sonraki günler (sırayla)."""
    kabul = _rg_tarihi(d.kabul)
    if kabul is None:
        return []
    adaylar = []
    for t in d.tablo:
        for m in re.finditer(r"(?<!\d)\d{1,2}[./]\d{1,2}[./]\d{4}(?!\d)", t):
            g = _rg_tarihi(m.group(0))
            if g and 0 < (g - kabul).days <= 60:
                adaylar.append(g)
    adaylar += [kabul + _dt.timedelta(days=n) for n in range(1, TARAMA_GUN + 1)]
    return list(dict.fromkeys(adaylar))


def _rg_bul(istemci: MevzuatIstemcisi, kart: KopruKarti, d: Degistiren) -> Belge | None:
    g = _rg_tarihi(d.rg_tarihi)
    belge_url = None
    if g is not None and g.year <= RG_ARSIV_SON_YIL:
        link, _ = rg_linki_kur(d.rg_tarihi, d.rg_sayisi)
        d.aranmadi = f"RG {d.rg_tarihi}: {RG_ARSIV_SON_YIL} ve öncesi sayılar tek PDF nüshadır; kanun metni bu araçla ayıklanmaz"
        kart.kaynaklar.append(Kaynak(f"RG {d.rg_tarihi} nüshası", BULUNAMADI, link, "aranmadı (arşiv PDF)"))
        kart.bulunamayanlar.append(d.aranmadi)
        return None
    if g is not None:
        durum, belge_url = _gunluk_ara(istemci, kart, d, rg_gunluk_linki(d.rg_tarihi), tarama=False)
        if durum == ERISILEMEDI:
            kart.bulunamayanlar.append(f"{d.kanun}: RG günlük sayfası okunamadı; asıl metin alınamadı")
            return None
        if belge_url is None:
            kart.bulunamayanlar.append(f"{d.kanun}: RG {d.rg_tarihi} sayfasında bağlantı adında kanun numarası geçen "
                                       "belge bulunamadı")
            return None
    else:
        gunler = [x for x in _tarama_gunleri(d) if x.year > RG_ARSIV_SON_YIL]
        if not gunler:
            kart.bulunamayanlar.append(f"{d.kanun}: RG tarihi ve kabul tarihi bulunamadı; RG asıl metni aranmadı")
            return None
        for gun in gunler:
            if kart._tarama >= EN_COK_TARAMA:
                break
            durum, belge_url = _gunluk_ara(istemci, kart, d, RG_GUNLUK.format(yil=gun.year, ay=gun.month, gun=gun.day),
                                           tarama=True)
            if durum == ERISILEMEDI:
                kart.bulunamayanlar.append(f"{d.kanun}: RG taraması erişim hatasında durdu; asıl metin alınamadı")
                return None
            if belge_url:
                d.rg_tarihi = f"{gun.day}/{gun.month}/{gun.year}"
                d.aranmadi = ""
                kart.bulunamayanlar.append(f"{d.kanun}: RG tarihi künyeden değil, günlük sayfa taramasıyla bulundu "
                                           f"({d.rg_tarihi}; bağlantı adında kanun numarası geçiyor)")
                break
        if belge_url is None:
            kart.bulunamayanlar.append(f"{d.kanun}: kabul tarihinden sonraki RG günlük sayfalarında (en çok "
                                       f"{EN_COK_TARAMA} istek) kanun bulunamadı")
            return None
    d.rg_belge = belge_url
    try:
        tur, metin, _, _ = istemci.rg_belgesi(belge_url)
    except KararHatasi as hata:
        durum = BULUNAMADI if isinstance(hata, RgYok) else ERISILEMEDI
        kart.kaynaklar.append(Kaynak(f"RG asıl metin {d.kanun}", durum, belge_url, str(hata)))
        kart.bulunamayanlar.append(f"{d.kanun}: RG asıl metni okunamadı")
        return None
    maddeler = rg_maddeleri(tur, metin)
    if not maddeler:
        kart.kaynaklar.append(Kaynak(f"RG asıl metin {d.kanun}", BULUNAMADI, belge_url, "belgede madde başı bulunamadı"))
        kart.bulunamayanlar.append(f"{d.kanun}: RG belgesinde madde ayrıştırılamadı")
        return None
    duz = " ".join(_R_ETIKET.sub(" ", metin).split()) if tur == "html" else " ".join(metin.split())
    no_m = re.search(r"Kanun\s+No\.?\s*:?\s*(\d{1,5})", duz)
    if no_m and no_m.group(1) != d.kanun:
        kart.kaynaklar.append(Kaynak(f"RG asıl metin {d.kanun}", BULUNAMADI, belge_url,
                                     f"belgedeki kanun numarası {no_m.group(1)}; eşleşmedi"))
        kart.bulunamayanlar.append(f"{d.kanun}: RG belgesi başka kanuna ait çıktı")
        return None
    dogrulama = "belgedeki 'Kanun No' tuttu" if no_m else "günlük sayfadaki bağlantı adından eşleşti"
    kart.kaynaklar.append(Kaynak(f"RG asıl metin {d.kanun} ({tur})", OKUNDU, belge_url, dogrulama))
    return Belge(BelgeKunyesi(), tuple(maddeler))


__all__ = ["Etiket", "KopruKarti", "dipnot_etiketleri", "gunluk_baglantilari", "kanun_baglantisi",
           "kopru_uret", "madde_etiketleri", "not_etiketleri", "rg_maddeleri"]
