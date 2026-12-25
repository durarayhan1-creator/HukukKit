"""Kaynak doğrulama: taslaktaki her karar ve madde atfı için doğrulama kartı, okunamayanlar eki ve KAYNAK LİNKLERİ bloğu.

Ağ yalnız verilen `kaynak` nesnesi üzerinden kullanılır (gerçek uygulamada `dogrula.kaynak.ResmiKaynak`; testte sahte).
Kurallar:
- Bulunamayan atıf için link ve künye ÜRETİLMEZ; sonuç EŞLEŞMEDİ / DOĞRULANAMADI ve nedeni yazılır.
- Karar numarayla bulunursa künye alan alan karşılaştırılır (✔/✘); uyuşmayan alan iki değeriyle yazılır (KISMİ).
  Aynı künyeyle birden çok farklı kayıt varsa BELİRSİZ: hiçbirinin linki KAYNAK LİNKLERİ'ne girmez.
  Farklı kaynaklardaki aynı karar (kurum ailesi + normalleştirilmiş daire + esas + karar + tarih; hukukkit.daire) tek
  kayıttır: sonuç EŞLEŞTİ kalır, öteki kaynakların linki kartta "Ayrıca" ve KAYNAK LİNKLERİ satırında "ayrıca:" olur.
- Tam metni okunamayan karar EK: OKUNAMAYANLAR listesine nedeniyle girer; link yine verilir.
- Madde için: resmî sayfa linki, PDF linki, alınma zamanı ve madde metninin ilk satırı (madde var mı denetimi).

MCP için tek giriş: `dogrula_sozluk(metin=..., atif_listesi=..., kaynak=...)` (bkz. işlev açıklaması).
"""
from __future__ import annotations

import dataclasses
import re

from dataclasses import dataclass, field

from ..mevzuat.kart import AYM_UYARISI
from ..mevzuat.tipler import MADDE_ONEKLERI, dipnot_imlerini_sil, madde_turu
from .ayikla import (NO_COZULEMEDI, TARIH_COZULEMEDI, KararAtfi, MaddeAtfi, atiflar, karar_atiflari, madde_atiflari, mahkeme_coz,
                     taninmayanlar, tarih_coz)
from .karsilastir import (AYNI, BELIRSIZ, BICIM, DOGRULANAMADI, ESLESMEDI, ESLESTI, FARKLI, KISMI, SONUCLAR, YOK,
                          alan_ozeti, degerlendir)
from .kaynak import tekillestir

BASLIK_KART = "## DOĞRULAMA KARTLARI"
BASLIK_OKUNAMAYAN = "## EK: OKUNAMAYANLAR"
BASLIK_LINK = "## KAYNAK LİNKLERİ (doğrulama için)"
UYARI = ("Bu çıktı yardımcıdır; her atfı resmî bağlantıdan siz doğrulayın. Bulunamayan atıf için link ya da künye "
         "üretilmez. Karar künyesiyle yalnız EŞLEŞTİ kartında atıf yapın; KISMİ kartta ✘ alanı resmî değerle düzeltin.")
YALNIZ_KUNYE_NOTU = "Yalnız künye doğrulandı; kararın atıftaki ilkeyi söyleyip söylemediği denetlenmedi"
EN_COK_ATIF = 200
EN_COK_OKU = 10        # bir çalıştırmada tam metni okunacak en çok karar
EN_COK_ADAY_GOSTER = 5
_ISARET = {AYNI: "✔", BICIM: "≈", FARKLI: "✘", YOK: "—"}


@dataclass
class DogrulamaKarti:
    no: int
    tur: str                            # "karar" | "madde"
    atif: str                           # metindeki yazım
    sonuc: str                          # EŞLEŞTİ | KISMİ | BELİRSİZ | EŞLEŞMEDİ | DOĞRULANAMADI
    neden: str = ""
    aranan: str = ""                    # aranan künye ya da madde (sabit atıf biçimi)
    bulunan: str = ""                   # bulunan resmî künye / kanun adı
    alanlar: str = ""                   # alan karşılaştırma özeti (✔/✘)
    alan_tablosu: list[dict] = field(default_factory=list)   # [{ad, atif, kaynak, sonuc, isaret}]
    resmi_link: str | None = None
    pdf_link: str | None = None
    rg_link: str | None = None
    kanun_sayfasi: str | None = None    # madde bulunamadığında yalnız bilgi için (KAYNAK LİNKLERİ'nde doğrulanamadı)
    pdf_ara: str = ""                   # PDF'te aranacak yazım ("MADDE 49")
    kimlik: str | None = None
    kaynak_adi: str = ""
    metin_durumu: str = ""              # OKUNDU | YALNIZ_KÜNYE | ERİŞİLEMEDİ | "" (istek yok)
    metin_nedeni: str = ""
    ilk_satir: str = ""                 # madde metninin ilk satırı
    alinma_zamani: str = ""
    aramalar: list[str] = field(default_factory=list)
    adaylar: list[dict] = field(default_factory=list)       # BELİRSİZ / KISMİ: öteki kayıtlar (künye + link)
    ek_linkler: list[dict] = field(default_factory=list)    # EŞLEŞTİ/KISMİ: aynı kararı teyit eden öteki kaynaklar
    uyarilar: list[str] = field(default_factory=list)

    def sozluk(self) -> dict:
        return {k: (list(v) if isinstance(v, list) else v) for k, v in vars(self).items()}


def _kunye_dize(d: dict) -> str:
    parca = []
    if d.get("mahkeme"):
        parca.append(d["mahkeme"])
    if d.get("başvuru no"):
        parca.append(f"B. No: {d['başvuru no']}")
    if d.get("esas"):
        parca.append(f"E. {d['esas']}")
    if d.get("karar"):
        parca.append(f"K. {d['karar']}")
    if d.get("tarih"):
        parca.append(d["tarih"])
    return ", ".join(parca) or "künye yok"


def _atif_alanlari(a: KararAtfi) -> dict:
    return {"daire": a.daire, "esas": a.esas, "karar": a.karar, "tarih": a.tarih, "başvuru no": a.basvuru_no}


_TUR_ADI = {"yargitay": "Yargıtay", "danistay": "Danıştay", "aym_bb": "Anayasa Mahkemesi",
            "aym_norm": "Anayasa Mahkemesi"}


def _aranan(a: KararAtfi) -> str:
    kurum = _TUR_ADI.get(a.mahkeme_turu, "")
    daire = a.daire or ""
    if kurum and daire.lower().startswith(kurum.lower()):
        kurum = ""
    mahkeme = " ".join(x for x in (kurum, daire) if x) or "mahkeme belirtilmemiş"
    return _kunye_dize({"mahkeme": mahkeme, "esas": a.esas, "karar": a.karar, "tarih": a.tarih,
                        "başvuru no": a.basvuru_no})


def _tablo(alanlar) -> list[dict]:
    return [{"ad": x.ad, "atif": x.atif, "kaynak": x.kaynak, "sonuc": x.sonuc, "isaret": _ISARET.get(x.sonuc, "")}
            for x in alanlar]


def _ara_sonucu(ham) -> dict:
    """Kaynağın karar_ara dönüşü: sözlük ya da eski (adaylar, hata) çifti."""
    if isinstance(ham, dict):
        return {"adaylar": list(ham.get("adaylar") or []), "hata": ham.get("hata"),
                "erisilemedi": bool(ham.get("erisilemedi", bool(ham.get("hata")))),
                "aramalar": list(ham.get("aramalar") or []), "uyarilar": list(ham.get("uyarilar") or [])}
    adaylar, hata = ham
    return {"adaylar": list(adaylar or []), "hata": hata, "erisilemedi": bool(hata), "aramalar": [], "uyarilar": []}


def karar_dogrula(no: int, atif: KararAtfi, kaynak, oku: bool = True) -> DogrulamaKarti:
    kart = DogrulamaKarti(no, "karar", atif.metin, DOGRULANAMADI, aranan=_aranan(atif), uyarilar=list(atif.uyarilar))
    if atif.mahkeme_turu == "kaynak_yok":
        kart.neden = f"merci ({atif.daire}) için araçta resmî arama ucu yok; araçla taranamadı, künye başka kaynaktan üretilmez"
        return kart
    if not (atif.esas or atif.karar or atif.basvuru_no):
        kart.neden = "atıfta esas, karar ya da başvuru numarası yok; aranamadı"
        return kart
    if atif.mahkeme_turu == "aym_bb" and not atif.basvuru_no:
        kart.neden = "AYM bireysel başvuru atfında başvuru numarası yok; aranamadı"
        return kart
    if atif.mahkeme_turu is None:
        kart.uyarilar.append("mahkeme yazılmadığı için Bedesten türlerinin hepsinde arandı; daire karşılaştırılmadı")
    r = _ara_sonucu(kaynak.karar_ara(atif))
    kart.aramalar, kart.uyarilar = r["aramalar"], kart.uyarilar + r["uyarilar"]
    adaylar = r["adaylar"]
    if r["hata"] and not adaylar:
        kart.neden = f"kaynağa erişilemedi: {r['hata']}" if r["erisilemedi"] else str(r["hata"])
        kart.metin_durumu = "ERİŞİLEMEDİ" if r["erisilemedi"] else ""
        return kart
    degerler = []
    for aday in adaylar:
        tam, kismi, alanlar = degerlendir(_atif_alanlari(atif), aday)
        degerler.append((aday, tam, kismi, alanlar))
    tamlar = [d for d in degerler if d[1]]
    if len(tamlar) > 1:                        # değişmez: aynı künyeli kayıtlar (kaynak sayısı) BELİRSİZ yapmaz
        birlesik = tekillestir([d[0] for d in tamlar], yalniz_kaynaklar_arasi=True)
        if len(birlesik) < len(tamlar):
            tamlar = [(b, *degerlendir(_atif_alanlari(atif), b)) for b in birlesik]
    kismiler = sorted([d for d in degerler if d[2]], key=lambda d: -sum(x.sonuc in (AYNI, BICIM) for x in d[3]))
    if len(tamlar) > 1:
        kart.sonuc = BELIRSIZ
        kart.neden = (f"atıfla uyuşan {len(tamlar)} farklı kayıt var; künye tek karara indirgenemedi (daire ya da tarih "
                      "ekleyin). Bu künyeyle atıf yapmayın")
        kart.adaylar = [{"kunye": _kunye_dize(d[0]), "link": d[0].get("link")} for d in tamlar[:EN_COK_ADAY_GOSTER]]
        return kart
    if tamlar:
        aday, _, _, alanlar = tamlar[0]
        kart.sonuc, kart.neden = ESLESTI, "künye alanları tek bir resmî kayıtla uyuşuyor. " + YALNIZ_KUNYE_NOTU
        if atif.daire is None:
            kart.uyarilar.append("atıfta daire yoktu; daire karşılaştırılmadı")
        if TARIH_COZULEMEDI in atif.uyarilar:
            kart.sonuc = KISMI
            kart.neden = ("numara resmî kayıtla uyuşuyor ama atıftaki tarih geçersiz; tarihi resmî değerle "
                          "düzeltmeden atıf yapmayın")
        elif atif.tarih is None:
            kart.uyarilar.append("atıfta tarih yoktu; tarih karşılaştırılmadı")
        if NO_COZULEMEDI in atif.uyarilar:
            kart.sonuc = KISMI
            kart.neden = ("okunabilen alanlar resmî kayıtla uyuşuyor ama atıftaki numaralardan biri okunamadı; atfı "
                          "\"E. …, K. …\" biçiminde yazıp yeniden denetleyin")
        elif not atif.basvuru_no:
            kart.uyarilar += [f"atıfta {ad} numarası yoktu; karşılaştırılmadı"
                              for ad, no_ in (("esas", atif.esas), ("karar", atif.karar)) if not no_]
    elif kismiler:
        aday, _, _, alanlar = kismiler[0]
        kart.sonuc = KISMI
        kart.neden = "kayıt numarayla bulundu ama bazı alanlar uyuşmuyor; ✘ alanları resmî değerle düzeltmeden atıf yapmayın"
        kart.adaylar = [{"kunye": _kunye_dize(d[0]), "link": d[0].get("link")}
                        for d in kismiler[1:1 + EN_COK_ADAY_GOSTER - 1]]
    else:
        if r["hata"] or r["uyarilar"]:
            kart.neden = ("arama tamamlanamadı (bazı kaynaklara erişilemedi); eşleşme bulunamadı ama "
                          "\"eşleşmedi\" denemez")
            kart.metin_durumu = "ERİŞİLEMEDİ" if r["erisilemedi"] else ""
            return kart
        kart.sonuc = ESLESMEDI
        kart.neden = ("bu künyeyle uyuşan karar resmî kaynakta bulunamadı; künye yanlış olabilir (daire, esas, karar ya "
                      "da tarih). Bu künyeyle atıf yapmayın")
        return kart
    kart.alanlar, kart.alan_tablosu = alan_ozeti(alanlar), _tablo(alanlar)
    kart.bulunan = _kunye_dize(aday)
    kart.resmi_link, kart.kaynak_adi, kart.kimlik = aday.get("link"), aday.get("kaynak", ""), aday.get("kimlik")
    if aday.get("kunye_uyarisi"):
        kart.uyarilar.append(f"künye uyarısı (kaynak kaydı): {aday['kunye_uyarisi']}")
    if not kart.resmi_link:
        kart.uyarilar.append("kaynak kaydından resmî link kurulamadı")
    if aday.get("_yerel"):
        kart.uyarilar.append("bulunan kayıt kullanıcının kaydettiği yerel dosyadır, resmî kaynak doğrulaması değildir; "
                             "kararı resmî sitede açıp karşılaştırın")
    for ek in aday.get("ayrica") or []:
        kart.uyarilar.append(f"aynı karar ayrıca: {ek.get('kaynak')}" + (f" ({ek['link']})" if ek.get("link") else ""))
        if ek.get("link") and ek["link"] != kart.resmi_link:
            kart.ek_linkler.append({"kaynak": ek.get("kaynak") or "", "link": ek["link"]})
    if oku and (aday.get("kimlik") or aday.get("_yerel")):
        kart.metin_durumu, kart.metin_nedeni = kaynak.karar_metni(aday)
    else:
        kart.metin_durumu, kart.metin_nedeni = "YALNIZ_KÜNYE", "tam metin istenmedi"
    return kart


def madde_dogrula(no: int, atif: MaddeAtfi, kaynak) -> DogrulamaKarti:
    from .kaynak import madde_etiketi
    kart = DogrulamaKarti(no, "madde", atif.metin, DOGRULANAMADI, aranan=atif.atif, pdf_ara=madde_etiketi(atif.madde),
                          uyarilar=list(getattr(atif, "uyarilar", ())))
    s = kaynak.madde(atif)
    if s.get("cozulen_ad"):                       # "Tebligat ve Harçlar Kanunu": yalnız bağlaçtan sonraki ad bulundu
        kart.aranan = dataclasses.replace(atif, kanun=s["cozulen_ad"]).atif
    kart.kaynak_adi = s.get("kaynak", "")
    kart.alinma_zamani = s.get("alinma_zamani", "") or ""
    if s.get("hata"):
        kart.neden = s["hata"]
        kart.metin_durumu = "ERİŞİLEMEDİ" if s.get("erisilemedi", True) else ""
        return kart
    kart.bulunan = dipnot_imlerini_sil(s.get("kanun_adi") or "")      # mevzuat kartıyla aynı: "[1]" imleri sıyrılır
    kart.uyarilar += list(s.get("uyarilar", ()))
    if s.get("kimlik_tutarli") is False:          # sayfa künyesi atıfla tutmadı: madde sonucu kullanılmaz
        kart.sonuc = DOGRULANAMADI
        kart.neden = "sayfa künyesi atıfla tutmadı" + (f" ({s['kimlik_gerekcesi']})" if s.get("kimlik_gerekcesi") else "")
        kart.kanun_sayfasi = s.get("sayfa_linki")
        kart.metin_durumu, kart.metin_nedeni = "YALNIZ_KÜNYE", "sayfa künyesi atıfla tutmadı"
        return kart
    if not s.get("bulundu"):
        kart.sonuc = ESLESMEDI
        kart.neden = s.get("neden") or "madde resmî metinde bulunamadı"
        kart.kanun_sayfasi = s.get("sayfa_linki")
        kart.metin_durumu, kart.metin_nedeni = "", "madde bulunamadı"
        return kart
    kart.resmi_link, kart.pdf_link, kart.rg_link = s.get("sayfa_linki"), s.get("pdf_linki"), s.get("rg_linki")
    kart.ilk_satir = s.get("ilk_satir", "") or ""
    kart.metin_durumu = s.get("durum", "OKUNDU")
    if s.get("yururlukte_degil"):
        kart.sonuc = KISMI
        kart.neden = f"madde numarası var ama madde yürürlükte değil: {s['yururlukte_degil'][:300]}"
        kart.alanlar = "madde ✔, yürürlük ✘"
    elif s.get("fikra_var") is False:
        kart.sonuc = KISMI
        kart.neden = f"madde bulundu ama {atif.fikra}. fıkra maddede yok"
        kart.alanlar = f"madde ✔, fıkra ✘ (atıf: {atif.fikra})"
    else:
        kart.sonuc = ESLESTI
        kart.neden = "madde resmî metinde bulundu"
        kart.alanlar = "madde ✔" + (", fıkra ✔" if s.get("fikra_var") else
                                    ", fıkra — (numarasız madde; karşılaştırılmadı)" if atif.fikra else "")
    return kart


def dogrula(metin: str | None = None, kaynak=None, *, atif_listesi: list | None = None, oku: bool = True) -> list[DogrulamaKarti]:
    """Metindeki (ya da verilen listedeki) her atıf için kart. Tam metin en çok EN_COK_OKU kararda okunur.
    atif_listesi öğeleri: KararAtfi, MaddeAtfi, atıf dizesi ("HMK m.1") ya da sözlük (bkz. `atif_coz`)."""
    if atif_listesi is not None:
        liste = []
        for oge in atif_listesi:
            liste.extend(atif_coz(oge))
    else:
        liste = atiflar(metin or "")
        liste += [_Taninmadi(yazim[:200], neden, tur) for tur, yazim, neden in taninmayanlar(metin or "", liste)]
    if len(liste) > EN_COK_ATIF:
        raise ValueError(f"çok fazla atıf (en çok {EN_COK_ATIF})")
    kartlar: list[DogrulamaKarti] = []
    okunan = 0
    for i, a in enumerate(liste, 1):
        if isinstance(a, KararAtfi):
            kart = karar_dogrula(i, a, kaynak, oku=oku and okunan < EN_COK_OKU)
            if kart.metin_durumu and kart.metin_nedeni != "tam metin istenmedi" and kart.resmi_link:
                okunan += 1
        elif isinstance(a, MaddeAtfi):
            kart = madde_dogrula(i, a, kaynak)
        elif isinstance(a, _Taninmadi):
            kart = DogrulamaKarti(i, a.tur, a.metin, DOGRULANAMADI, neden=a.neden, aranan=a.metin)
        else:
            raise TypeError("atıf KararAtfi ya da MaddeAtfi olmalı")
        kartlar.append(kart)
    return kartlar


_R_FIKRA_NO = re.compile(r"[1-9]\d{0,2}")              # ayikla._FIKRA ile aynı sınır (1-999)
_R_BENT_HARF = re.compile(r"[a-zçğıöşü]")               # tek harf (ayikla._FIKRA)
_R_MADDE_NO = re.compile(r"[1-9]\d{0,3}(?:\s*/\s*[A-Za-zÇĞİÖŞÜ])?")   # ayikla._MNO ile aynı sınır (1-9999, 183/A)
_R_MADDE_TURLU = re.compile(r"(ek\s+(?:geçici|gecici)|geçici|gecici|ek|mükerrer)(?![a-zçğıöşü])\s*(?:madde(?:si)?|md\.|m\.)?\s*(\S.*)?",
                            re.IGNORECASE)


@dataclass(frozen=True)
class _Taninmadi:
    metin: str
    neden: str
    tur: str = "bilinmiyor"


def atif_coz(oge) -> list:
    """Atıf listesi öğesi -> atıf nesneleri.
    - KararAtfi / MaddeAtfi: olduğu gibi.
    - dize: ayıklayıcıdan geçer ("Yargıtay 3. HD E. 2024/1 K. 2024/2", "HMK m.1"); atıf tanınmazsa DOĞRULANAMADI kartı.
    - sözlük, karar: {"tur": "karar", "mahkeme": "Yargıtay 3. HD", "esas": "2024/1", "karar": "2024/2",
      "tarih": "12.03.2024", "basvuru_no": ...}; madde: {"tur": "madde", "kanun": "HMK", "madde": "1", "fikra": "2",
      "bent": "a"}. "tur" verilmezse "kanun" anahtarı varsa madde sayılır."""
    if isinstance(oge, (KararAtfi, MaddeAtfi)):
        return [oge]
    if isinstance(oge, str):
        bulunan = atiflar(oge)
        return bulunan or [_Taninmadi(" ".join(oge.split())[:200], "atıf tanınmadı (desteklenen yazımlar: README)")]
    if isinstance(oge, dict):
        tur = oge.get("tur") or ("madde" if oge.get("kanun") else "karar")
        if tur == "madde":
            kanun, madde = str(oge.get("kanun") or "").strip(), str(oge.get("madde") or "").strip()
            if not kanun or not madde:
                return [_Taninmadi(str(oge)[:200], "madde atfında kanun ve madde gerekli", "madde")]
            if re.fullmatch(r"\d+\s*/\s*[a-zçğıöşü]", madde):       # "183/a" -> "183/A" (harfli madde büyük yazılır)
                madde = madde[:-1] + madde[-1].replace("i", "İ").replace("ı", "I").upper()
            dize = f"{kanun} m.{madde}"
            mt_ = _R_MADDE_TURLU.fullmatch(madde)
            if mt_:
                # "geçici 3", "geçici3", "Geçici Madde 3", "ek m.2"; numarasız "geçici" çözülemez (istek düşmez)
                if not mt_.group(2):
                    return [_Taninmadi(f"{kanun} {madde}"[:200], "madde numarası çözülemedi", "madde")]
                dize = f"{kanun} {MADDE_ONEKLERI[madde_turu(mt_.group(1))]}m.{mt_.group(2)}"
            # Fıkra/bent kesilmeden ya da sessizce düşmeden denetlenir ("123456" -> "123", "x" -> yok sayma YOK).
            fikra = "" if oge.get("fikra") in (None, "") else str(oge["fikra"]).strip()
            bent = "" if oge.get("bent") in (None, "") else str(oge["bent"]).strip().strip("()").replace("I", "ı").lower()
            if fikra:
                if not _R_FIKRA_NO.fullmatch(fikra):
                    return [_Taninmadi(f"{dize}/{fikra}"[:200], "fıkra numarası geçersiz", "madde")]
                dize += f"/{fikra}"
            if bent:
                if not _R_BENT_HARF.fullmatch(bent):
                    return [_Taninmadi(f"{dize}-{bent}"[:200], "bent geçersiz", "madde")]
                dize += f"-{bent}"
            m = madde_atiflari(dize)
            no_metni = re.sub(r"^(?:madde(?:si)?|md\.|m\.)\s*", "", (mt_.group(2) if mt_ else madde).strip(),
                              flags=re.IGNORECASE)
            if not _R_MADDE_NO.fullmatch(no_metni):
                return [_Taninmadi(dize[:200], "madde numarası geçersiz", "madde")]
            if not m:
                return [_Taninmadi(dize[:200], "madde atfı çözülemedi", "madde")]
            a = m[0]
            if (a.madde.split()[-1] != no_metni.replace(" ", "").upper() or (a.fikra or "") != fikra
                    or (a.bent or "") != bent):
                return [_Taninmadi(dize[:200], "madde numarası geçersiz", "madde")]   # kesilme: atıf kullanılmaz
            return [a]
        mahkeme = str(oge.get("mahkeme") or "").strip()
        daire_alani = str(oge.get("daire") or "").strip()
        if daire_alani and daire_alani not in mahkeme:     # ayrı verilen daire düşmesin
            mahkeme = daire_alani if mahkeme in daire_alani else f"{mahkeme} {daire_alani}"
        tarih = str(oge.get("tarih") or "").strip()
        if tarih and not tarih_coz(tarih):
            return [_Taninmadi(f"{mahkeme} {tarih}".strip()[:200], "karar tarihi çözülemedi (GG.AA.YYYY yazın)", "karar")]
        mt, daire = mahkeme_coz(mahkeme)
        bno = oge.get("basvuru_no") or oge.get("başvuru no")
        if bno:
            mt = "aym_bb"
        elif mt == "aym":
            mt = "aym_norm"
        dize = " ".join(x for x in (mahkeme, f"E. {oge['esas']}" if oge.get("esas") else "",
                                    f"K. {oge['karar']}" if oge.get("karar") else "",
                                    f"B. No: {bno}" if bno else "", tarih_coz(tarih) or "") if x)
        k = karar_atiflari(dize)
        # verilen her numara çözülmeli: biri düşerse kalanla EŞLEŞTİ denmesin
        if not k or any(oge.get(ad) and getattr(k[0], ad) is None for ad in ("esas", "karar")):
            return [_Taninmadi(dize[:200], "karar atfında esas, karar ya da başvuru numarası çözülemedi", "karar")]
        a = k[0]
        uyarilar = tuple(u for u in a.uyarilar if not (mt and u == "mahkeme metinden anlaşılamadı"))
        return [KararAtfi(dize, 0, len(dize), mt or a.mahkeme_turu, daire or a.daire, a.esas, a.karar, a.basvuru_no,
                          tarih_coz(tarih) or a.tarih, uyarilar)]
    return [_Taninmadi(str(oge)[:200], "atıf öğesi dize ya da sözlük olmalı")]


def _tek(s) -> str:
    return " ".join(str(s or "").split())


def okunamayanlar(kartlar: list[DogrulamaKarti]) -> list[dict]:
    """Tam metni okunamayan karar ve erişilemeyen kaynaklar: no, atıf, durum, neden, link."""
    sonuc = []
    for k in kartlar:
        if k.metin_durumu in ("YALNIZ_KÜNYE", "ERİŞİLEMEDİ") or (
                k.tur == "karar" and k.sonuc in (ESLESTI, KISMI) and k.metin_durumu != "OKUNDU"):
            sonuc.append({"no": k.no, "atif": _tek(k.atif), "durum": k.metin_durumu or "okunmadı",
                          "neden": _tek(k.metin_nedeni or k.neden), "link": k.resmi_link})
    return sonuc


def okunamayan_blogu(kartlar: list[DogrulamaKarti]) -> str:
    satirlar = [BASLIK_OKUNAMAYAN]
    liste = okunamayanlar(kartlar)
    if not liste:
        satirlar.append("- (kayıt yok)")
    for o in liste:
        satirlar.append(f"- {o['no']}. {o['atif']} — {o['durum']} — neden: {o['neden']} — {o['link'] or 'bağlantı yok'}")
    return "\n".join(satirlar)


def _ek_link_metni(k: DogrulamaKarti) -> str:
    """Aynı kararı teyit eden öteki kaynaklar, aynı satırda: " · ayrıca: <link> (<kaynak>)"."""
    return "".join(f" · ayrıca: {e['link']}" + (f" ({_tek(e['kaynak'])})" if e.get("kaynak") else "")
                   for e in k.ek_linkler)


def link_blogu(kartlar: list[DogrulamaKarti]) -> str:
    """"## KAYNAK LİNKLERİ (doğrulama için)": her karar ve madde için bir satır; link yoksa "doğrulanamadı"."""
    satirlar = [BASLIK_LINK]
    if not kartlar:
        satirlar.append("- (kayıt yok)")
    for k in kartlar:
        if k.tur == "karar" and k.sonuc == ESLESTI and k.resmi_link:
            satirlar.append(f"- {_tek(k.bulunan)} — {k.resmi_link}{_ek_link_metni(k)}")
        elif k.tur == "karar" and k.sonuc == KISMI and k.resmi_link:
            ust = ", ".join(x["ad"] for x in k.alan_tablosu if x["sonuc"] == FARKLI) or "tarih"
            satirlar.append(f"- {_tek(k.aranan)} — {k.resmi_link}{_ek_link_metni(k)} (KISMİ: {ust} ✘; resmî künye: "
                            f"{_tek(k.bulunan)}; düzeltmeden atıf yapmayın)")
        elif k.tur == "madde" and k.sonuc in (ESLESTI, KISMI) and k.resmi_link:
            ek = f" · PDF: {k.pdf_link} (PDF'te \"{k.pdf_ara}\" arayın)" if k.pdf_link else ""
            ek += f" · Resmî Gazete: {k.rg_link}" if k.rg_link else ""
            durum = "" if k.sonuc == ESLESTI else f" ({k.sonuc}: {_tek(k.neden)})"
            satirlar.append(f"- {_tek(k.aranan)} — {k.resmi_link}{ek}{durum}")
        else:
            ek = f"; kanun sayfası: {k.kanun_sayfasi}" if k.kanun_sayfasi else ""
            satirlar.append(f"- {_tek(k.aranan)} — doğrulanamadı ({k.sonuc}: {_tek(k.neden)}{ek})")
    return "\n".join(satirlar)


def rapor(kartlar: list[DogrulamaKarti]) -> str:
    """Markdown: doğrulama kartları, EK: OKUNAMAYANLAR, KAYNAK LİNKLERİ."""
    satirlar = [BASLIK_KART, ""]
    if not kartlar:
        satirlar += ["- (atıf bulunamadı)", ""]
    for k in kartlar:
        ad = {"karar": "Karar", "madde": "Madde"}.get(k.tur, "Atıf")
        satirlar.append(f"### {k.no}. {ad}: {_tek(k.atif)} — **{k.sonuc}**")
        if AYM_UYARISI in k.uyarilar:                       # AYM iptal uyarısı kartın ilk satırı, bir kez
            satirlar.append(f"- {AYM_UYARISI}")
        satirlar.append(f"- Sonuç: **{k.sonuc}** — {_tek(k.neden)}")
        satirlar.append(f"- Aranan: {_tek(k.aranan)}")
        if k.bulunan:
            satirlar.append(f"- Bulunan: {_tek(k.bulunan)}" + (f" ({k.kaynak_adi})" if k.kaynak_adi else ""))
        if k.alan_tablosu:
            satirlar += ["", "| Alan | Atıf | Resmî kaynak | Sonuç |", "|---|---|---|---|"]
            satirlar += [f"| {x['ad']} | {x['atif'] or '—'} | {x['kaynak'] or '—'} | {x['isaret']} {x['sonuc']} |"
                         for x in k.alan_tablosu]
            satirlar.append("")
        elif k.alanlar:
            satirlar.append(f"- Alanlar: {k.alanlar}")
        if k.ilk_satir:
            satirlar.append(f"- Madde metninin ilk satırı (resmî metinden, PDF'le karşılaştırın): {_tek(k.ilk_satir)[:300]}")
        if k.metin_durumu:
            satirlar.append(f"- Metin: {k.metin_durumu}" + (f" — {_tek(k.metin_nedeni)}" if k.metin_nedeni else ""))
        satirlar.append(f"- Resmî link: {k.resmi_link or 'doğrulanamadı'}")
        for e in k.ek_linkler:
            satirlar.append(f"- Ayrıca ({_tek(e['kaynak']) or 'kaynak adı yok'}): {e['link']}")
        if k.pdf_link:
            satirlar.append(f"- PDF: {k.pdf_link} (PDF'te \"{k.pdf_ara}\" arayın)")
        if k.rg_link:
            satirlar.append(f"- Resmî Gazete: {k.rg_link}")
        if k.alinma_zamani:
            satirlar.append(f"- Alınma zamanı: {k.alinma_zamani}")
        for d in k.adaylar:
            satirlar.append(f"- Öteki aday: {_tek(d['kunye'])} — {d.get('link') or 'bağlantı yok'}")
        for a in k.aramalar:
            satirlar.append(f"- Arama: {_tek(a)}")
        for u in k.uyarilar:
            if u != AYM_UYARISI:
                satirlar.append(f"- Uyarı: {_tek(u)}")
        satirlar.append("")
    satirlar += [okunamayan_blogu(kartlar), "", link_blogu(kartlar), "", f"> {UYARI}", ""]
    return "\n".join(satirlar)


def ozet(kartlar: list[DogrulamaKarti]) -> dict:
    d = {"toplam": len(kartlar), "karar": sum(k.tur == "karar" for k in kartlar),
         "madde": sum(k.tur == "madde" for k in kartlar)}
    d.update({s: sum(k.sonuc == s for k in kartlar) for s in SONUCLAR})
    return d


def dogrula_sozluk(metin: str | None = None, atif_listesi: list | None = None, *, kaynak=None, oku: bool = True) -> dict:
    """MCP aracının çağıracağı tek işlev. Girdi: taslak metni (`metin`) ya da atıf listesi (`atif_listesi`: dize ya da
    sözlük öğeleri; bkz. `atif_coz`). İkisi birden verilirse liste kullanılır. `kaynak` verilmezse gerçek resmî kaynak
    (önbellekli) kurulur. Dönüş (JSON'a çevrilebilir):
      {"kartlar": [kart sözlükleri], "okunamayanlar": [{no, atif, durum, neden, link}],
       "ek_okunamayanlar": "## EK: OKUNAMAYANLAR ...", "kaynak_linkleri": "## KAYNAK LİNKLERİ (doğrulama için) ...",
       "rapor": tam Markdown, "ozet": {toplam, karar, madde, EŞLEŞTİ, KISMİ, BELİRSİZ, EŞLEŞMEDİ, DOĞRULANAMADI},
       "istek_sayisi": int | None, "uyari": str}
    Geçersiz girdide ValueError/TypeError (istek atılmaz)."""
    if atif_listesi is None and not isinstance(metin, str):
        raise TypeError("metin (dize) ya da atif_listesi (liste) verilmeli")
    if atif_listesi is not None and not isinstance(atif_listesi, (list, tuple)):
        raise TypeError("atif_listesi liste olmalı")
    if kaynak is None:
        from ..karar import Onbellek, onbellek_klasoru
        from .kaynak import ResmiKaynak
        kaynak = ResmiKaynak.kur(Onbellek(onbellek_klasoru()))
    kartlar = dogrula(metin, kaynak, atif_listesi=list(atif_listesi) if atif_listesi is not None else None, oku=oku)
    return {
        "kartlar": [k.sozluk() for k in kartlar],
        "okunamayanlar": okunamayanlar(kartlar),
        "ek_okunamayanlar": okunamayan_blogu(kartlar),
        "kaynak_linkleri": link_blogu(kartlar),
        "rapor": rapor(kartlar),
        "ozet": ozet(kartlar),
        "istek_sayisi": getattr(kaynak, "istek_sayisi", None),
        "uyari": UYARI,
    }
