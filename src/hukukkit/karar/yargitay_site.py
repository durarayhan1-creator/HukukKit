"""Yargıtay Karar Arama (karararama.yargitay.gov.tr) canlı istemcisi. Yalnız standart kütüphane.

Site bir tek sayfa uygulamasıdır; arayüzün kullandığı arka uç sitenin kendi alt alanındadır
(sitenin betiğindeki `baseURL`): https://karararama-services.yargitay.gov.tr. Uçlar belgelenmemiştir:
  GET /api/kararlar?page=<0 tabanlı>&size=<1-100>&searchText=<3-250 karakter>[&sortOrder=tarih_desc]
                    [&kararTarihiMin=yyyy-MM-dd][&kararTarihiMax=yyyy-MM-dd]
      -> Spring sayfası: content[] (id, dosyaYil, dosyaSira, kararYil, kararSira, kararTarihi, daireAdi, …),
         totalElements; ilk 1.000 sonuç sayfalanır.
  GET /api/kararlar/karar/<uuid>  -> aynı künye alanları + kvtcontent (karar metni, HTML)
Sitenin betiğinde CAPTCHA, oturum, token ya da giriş adımı yoktur; istekler çerezsiz atılır (sunucunun gönderdiği çerez
saklanmaz, geri gönderilmez). CAPTCHA/bot doğrulaması ya da giriş/oturum duvarı görülürse kaynak kapatılır, neden
"doğrulama gerekiyor" olur; çözülmez, aşılmaz.

Sorgu biçimi: site "+" önekini yok sayar, OR/AND'yi belirsiz yorumlar; bunlar gönderilmez
(`site_sorgusu_coz`). Tırnaklı ifade `"ifade"` aynen gider (matchType PHRASE). "-" hariç tutma yalnız tırnaklı sorguda
gönderilir; tırnaksız sorguda hariç terimler `AramaSonucu.haric_yerel`'e konur. Tarih sıralaması
(sortOrder=tarih_desc) düz metinle gönderilmez: tırnaksız sorgu tarih sıralamasında tırnaklı ifadeye ÇEVRİLİR (düz metin +
tarih_desc alakasız sonuç verir; reddetmek "en yeni" bloğunu boş bırakırdı). Alaka sırasıyla
tek tırnaklı ifadenin ilk sayfası 10'dan az sonuç verirse en çok 2 varyant ayrı tırnaklı sorguyla aranır (son sözcüğe
yaygın iyelik/belirtme eki; tespit/tesbit yazımı); sonuçlar kimlikle tekilleşir. Yanıttaki `matchType` ve `snippet`
öğeye alınır (AramaOgesi.eslesme_turu, ozet_parca); matchType FUZZY_ONLY öğeler metin okunmadan elenir
(sayı: AramaSonucu.elenen).

Ağ erişimi `hukukkit.ag.Erisim("yargitaysite")` üzerinden yürür: dürüst UA, kaynak başına en az 1 sn, zaman aşımında bir
yeniden deneme, engel kaydı. Kimlik biçimi "yargitay-site:<uuid>"; karar bağlantısı
https://karararama.yargitay.gov.tr/kararlar/<uuid>. Bu kaynak Bedesten'den AYRI seçilir (mahkeme=yargitay_site);
birleşik aramada aynı karar künyesiyle (daire, esas, karar, tarih) Bedesten kaydıyla tekilleşir.
"""
from __future__ import annotations

import dataclasses
import datetime as _dt
import html
import json
import re
import time
import urllib.parse

from .. import ag
from .captcha import bayt_metin, captcha_json_mi, captcha_izi_var
from .hatalar import AgHatasi, ErisimSiniriHatasi, KaynakHatasi, SorguReddedildi
from .istemci import EN_COK_SAYFA_BOYU, EN_COK_SORGU, VARSAYILAN_SAYFA_BOYU, harf_rakam_var
from .kart import kunye_makullugu
from .metin import html_metne
from .onbellek import OMUR_ARAMA, OMUR_KARAR, OMUR_KUNYE, Onbellek, ozet
from .tipler import KAYNAK_YARGITAY_SITE, AramaOgesi, AramaSonucu, KararMetni, Kunye, site_kimlik_coz, zaman_iso

TABAN = "https://karararama-services.yargitay.gov.tr/api/kararlar"
SITE = "https://karararama.yargitay.gov.tr"
USER_AGENT = ag.kullanici_araci("karar istemcisi")
TUR = "yargitay_site"
ONEK = "yargitay-site"
EN_COK_SONUC = 1000               # site yalnız ilk 1.000 sonucu sayfalar
EN_AZ_SORGU, EN_COK_SITE_SORGU, EN_COK_SOZCUK = 3, 250, 30
EN_AZ_METIN = 60
_R_UUID = re.compile(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}")
_R_ISO = re.compile(r"(\d{4})-(\d{2})-(\d{2})(?:[T ][0-9:.]+(?:Z|[+-]\d{2}:?\d{2})?)?")
_R_TR = re.compile(r"(\d{1,2})[./](\d{1,2})[./](\d{4})")
# Giriş/oturum duvarı izi: yönlendirme hedefinde ya da HTML gövdede (parola alanı, giriş/oturum adresi).
_R_GIRIS = re.compile(r"(?:login|signin|sign-in|giris|oturum|auth|sso)", re.I)
_R_PAROLA = re.compile(r"<input\b[^>]*\btype\s*=\s*[\"']?password", re.I)
_R_PARCA = re.compile(r'[+-]?"[^"]*"|\S+')
_R_ETIKET = re.compile(r"<[^>]*>")
BULANIK = "FUZZY_ONLY"           # matchType: yalnız bulanık eşleşme (alakasız): elenir
VARYANT_ESIGI = 10               # tırnaklı ilk sorgu bundan az sonuç verirse varyant aranır
EN_COK_VARYANT = 2
EN_COK_OZET = 2000
# Bilinen yazım çiftleri (kökle birleşmiyor: "kira tesbiti" ayrı küme). Yalnız sözcük başında uygulanır.
YAZIM_CIFTLERI = {"tespit": "tesbit", "tesbit": "tespit"}
_UNLU_UYUMU = {"a": "ı", "ı": "ı", "e": "i", "i": "i", "o": "u", "u": "u", "ö": "ü", "ü": "ü"}


def _kucuk(s: str) -> str:
    return s.replace("I", "ı").replace("İ", "i").lower()


def site_sorgusu_coz(sorgu: str, *, tarih: bool = False) -> tuple[str, tuple[str, ...]]:
    """Kademe sorgusunu sitenin arama metnine çevirir: (gönderilecek metin, yerelde uygulanacak hariç terimler).
    "+" önekleri ve AND/OR/NOT işleçleri gönderilmez (NOT'tan sonraki terim hariç sayılır). Tırnaklı ifade aynen kalır.
    "-" hariç terimler yalnız sorguda tırnaklı ifade varsa metinde kalır; yoksa ikinci öğeye (tırnaksız) konur.
    `tarih=True`: tırnaklı ifade yoksa olumlu sözcükler tek tırnaklı ifade yapılır (düz metin + tarih_desc gönderilmez)."""
    olumlu: list[str] = []
    haric: list[str] = []
    sonraki_haric = False
    for p in _R_PARCA.findall(sorgu or ""):
        if p in ("AND", "OR", "NOT"):
            sonraki_haric = p == "NOT"
            continue
        if sonraki_haric:
            p, sonraki_haric = "-" + p.lstrip("+-"), False
        if p.startswith("-"):
            t = p[1:]
            if t.strip('"').strip():
                haric.append(t)
            continue
        t = p.lstrip("+")
        if t.strip('"').strip():
            olumlu.append(t)
    ifade_var = any(t.startswith('"') for t in olumlu)
    if tarih and olumlu and not ifade_var:
        olumlu, ifade_var = ['"' + " ".join(olumlu) + '"'], True
    if ifade_var:
        return " ".join(olumlu + ["-" + h for h in haric]), ()
    return " ".join(olumlu), tuple(dict.fromkeys(" ".join(h.strip('"').split()) for h in haric))


def site_sorgusu(sorgu: str) -> str:
    """Sitenin arama metni (bkz. `site_sorgusu_coz`; tırnaksız sorguda hariç terimler metne girmez)."""
    return site_sorgusu_coz(sorgu)[0]


def _cekim_varyanti(ifade: str) -> str | None:
    """Son sözcüğe yaygın iyelik/belirtme eki: ünsüzle bitende -ı/-i/-u/-ü, ünlüyle bitende -sı/-si/-su/-sü (ünlü
    uyumu son ünlüye göre). Son sözcük zaten ı/i/u/ü ile bitiyorsa (büyük olasılıkla ekli) varyant yok. Ünsüz
    yumuşaması uygulanmaz."""
    sozcukler = ifade.split()
    if not sozcukler:
        return None
    son = _kucuk(sozcukler[-1])
    if not son.isalpha() or son[-1] in "ıiuü":
        return None
    unlu = next((c for c in reversed(son) if c in _UNLU_UYUMU), None)
    if unlu is None:
        return None
    ek = ("s" if son[-1] in "aeoö" else "") + _UNLU_UYUMU[unlu]
    return " ".join(sozcukler[:-1] + [sozcukler[-1] + ek])


def _yazim_varyanti(ifade: str) -> str | None:
    """Bilinen yazım çiftine göre (YAZIM_CIFTLERI; sözcük başı) değiştirilmiş ifade; çift yoksa None."""
    degisti = False
    cikti = []
    for s in ifade.split():
        k = _kucuk(s)
        for kok, karsi in YAZIM_CIFTLERI.items():
            if k.startswith(kok):
                s, degisti = karsi + s[len(kok):], True
                break
        cikti.append(s)
    return " ".join(cikti) if degisti else None


def varyantlar(ifade: str) -> list[str]:
    """Tırnaklı ifadenin (tırnaksız içeriği) en çok `EN_COK_VARYANT` varyantı: çekim, yazım, çekim+yazım sırasıyla."""
    cekim = _cekim_varyanti(ifade)
    adaylar = [cekim, _yazim_varyanti(ifade), _yazim_varyanti(cekim) if cekim else None]
    sonuc: list[str] = []
    for a in adaylar:
        if a and a != ifade and a not in sonuc:
            sonuc.append(a)
    return sonuc[:EN_COK_VARYANT]


def _ozet_parca(v) -> str | None:
    """snippet: <em> ve öteki etiketler atılır, HTML varlıkları çözülür, boşluk sadeleşir."""
    if not isinstance(v, str):
        return None
    metin = " ".join(html.unescape(_R_ETIKET.sub("", v)).split())
    return metin[:EN_COK_OZET] or None


def _tarih(v) -> str | None:
    """'2026-10-26' / '2026-10-26T…' / '26.10.2026' -> '26.10.2026'; çözülemezse None."""
    if not isinstance(v, str):
        return None
    m = _R_ISO.fullmatch(v.strip())
    gun = None
    try:
        if m:
            gun = _dt.date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        else:
            m = _R_TR.fullmatch(v.strip())
            if m:
                gun = _dt.date(int(m.group(3)), int(m.group(2)), int(m.group(1)))
    except ValueError:
        return None
    return gun.strftime("%d.%m.%Y") if gun else None


def _no(yil, sira) -> str | None:
    if isinstance(yil, bool) or isinstance(sira, bool):
        return None
    try:
        y, s = int(yil), int(sira)
    except (TypeError, ValueError):
        return None
    return f"{y}/{s}" if 1800 <= y <= 2200 and s > 0 else None


def _dize(v) -> str | None:
    return " ".join(v.split()) or None if isinstance(v, str) else None


def _daire(v) -> str | None:
    """Sitenin "(Kapatılan)14. Hukuk Dairesi" yazımından etiket atılır (Bedesten yazımıyla künye eşleşsin)."""
    d = _dize(v)
    return _dize(re.sub(r"^\(\s*kapatılan\s*\)\s*", "", d, flags=re.I)) if d else None


def _no_coz(no) -> tuple[int, int] | None:
    m = re.fullmatch(r"(\d{4})/(\d{1,7})", no.strip()) if isinstance(no, str) else None
    return (int(m.group(1)), int(m.group(2))) if m and 1800 <= int(m.group(1)) <= 2200 and int(m.group(2)) > 0 else None


def karar_linki(uuid: str) -> str:
    return f"{SITE}/kararlar/{urllib.parse.quote(uuid.lower(), safe='-')}"


class YargitaySiteIstemcisi:
    """Arama ve karar metni. Arayüz site görünümleriyle aynıdır (arama, getir, kunye, kaynak, saat, istek_sayisi)."""
    TUR = TUR
    GORUNEN_AD = "Yargıtay Karar Arama"

    def __init__(self, onbellek: Onbellek | None = None, *, bekleme: float = ag.VARSAYILAN_BEKLEME, tasiyici=None,
                 saat=time.time, uyu=time.sleep, zaman_asimi: float = ag.ZAMAN_ASIMI, onbellek_kullan: bool = True):
        self.onbellek = onbellek
        self.saat = saat
        self.onbellek_kullan = bool(onbellek_kullan)
        self.onek, self.kaynak = ONEK, KAYNAK_YARGITAY_SITE
        self._erisim = ag.Erisim("yargitaysite", onbellek, bekleme=bekleme, tasiyici=tasiyici, saat=saat, uyu=uyu,
                                 zaman_asimi=zaman_asimi)
        self._kunyeler: dict[str, dict] = {}

    @property
    def istek_sayisi(self) -> int:
        return self._erisim.istek_sayisi

    # --- önbellek ---
    def _onbellekten(self, tur: str, anahtar: str, omur: float) -> dict | None:
        if self.onbellek is None or not self.onbellek_kullan:
            return None
        try:
            return self.onbellek.oku(tur, anahtar, omur)
        except OSError:
            return None

    def _onbellege(self, tur: str, anahtar: str, veri: dict) -> None:
        if self.onbellek is None or not self.onbellek_kullan:
            return
        try:
            self.onbellek.yaz(tur, anahtar, veri)
        except OSError:
            pass

    # --- tek istek yolu ---
    def _istek(self, url: str) -> dict:
        basliklar = {"User-Agent": USER_AGENT, "Accept": "application/json", "Accept-Encoding": "identity"}
        durum, b, icerik = self._erisim.istek("GET", url, None, basliklar)
        if durum in (401, 403) and (captcha_izi_var(bayt_metin(icerik)) or captcha_json_mi(bayt_metin(icerik))):
            raise self._erisim.engelle("doğrulama gerekiyor (CAPTCHA/oturum; çözülmez, aşılmaz)", durum, ag.ENGEL_RET)
        if 300 <= durum < 400 and _R_GIRIS.search(b.get("location", "")):
            raise self._erisim.engelle("doğrulama gerekiyor (giriş/oturum duvarı; aşılmaz)", durum, ag.ENGEL_BEKLENMEYEN)
        if durum == 401:
            raise self._erisim.engelle("doğrulama gerekiyor (giriş/oturum istendi; aşılmaz)", durum, ag.ENGEL_RET)
        self._erisim.durum_denetle(durum, b)
        if icerik.startswith(b"\xef\xbb\xbf"):
            icerik = icerik[3:]
        if "html" in b.get("content-type", "").lower() or icerik.lstrip().startswith(b"<"):
            if captcha_izi_var(bayt_metin(icerik)):
                raise self._erisim.engelle("doğrulama gerekiyor (CAPTCHA; çözülmez, aşılmaz)", 200)
            if _R_PAROLA.search(bayt_metin(icerik)):
                raise self._erisim.engelle("doğrulama gerekiyor (giriş/oturum sayfası; aşılmaz)", 200)
            raise self._erisim.engelle("JSON yerine HTML yanıt (engel, giriş ya da bakım sayfası olabilir)", 200)
        try:
            kok = json.loads(icerik.decode("utf-8"))
        except (UnicodeDecodeError, ValueError, RecursionError):
            kok = None
        if isinstance(kok, dict) and captcha_json_mi(json.dumps({k: v for k, v in kok.items()
                                                                 if k not in ("content", "kvtcontent")},
                                                                ensure_ascii=False)):
            raise self._erisim.engelle("doğrulama gerekiyor (CAPTCHA; çözülmez, aşılmaz)", 200)
        if not isinstance(kok, dict):
            raise self._erisim.engelle("JSON olmayan ya da bozuk yanıt (Yargıtay Karar Arama)", 200)
        return kok

    # --- arama ---
    def arama(self, sorgu: str, sayfa: int = 1, *, sayfa_boyu: int = VARSAYILAN_SAYFA_BOYU,
              siralama: str = "alaka_tarih", tarih_bas: _dt.date | None = None,
              tarih_bit: _dt.date | None = None) -> AramaSonucu:
        """Arar (sayfa 1 tabanlı; sunucuya 0 tabanlı gider). siralama="tarih" iken sunucuya tarih azalan sıralaması
        (sortOrder=tarih_desc) gider ve sorgu tırnaklı olur (tırnaksızsa çevrilir); öteki modlarda sitenin alaka sırası
        gelir (yerel tarih sıralaması kartlarda yapılır). Tarih aralığı sunucuda süzülür. Alaka sırasında tek tırnaklı
        ifadeli ilk sayfa `VARYANT_ESIGI`'nden az sonuç verirse en çok `EN_COK_VARYANT` ek istek atılır (bkz. modül
        belgesi); öteki durumlarda TEK istek. FUZZY_ONLY öğeler elenir (`elenen`)."""
        if not isinstance(sorgu, str) or not sorgu.strip():
            raise SorguReddedildi("sorgu boş; istek atılmadı")
        sorgu = sorgu.strip()
        if not harf_rakam_var(sorgu) or len(sorgu) > EN_COK_SORGU:
            raise SorguReddedildi("sorgu geçersiz ya da çok uzun; istek atılmadı")
        metin, haric = site_sorgusu_coz(sorgu, tarih=siralama == "tarih")
        if not EN_AZ_SORGU <= len(metin) <= EN_COK_SITE_SORGU or len(metin.split()) > EN_COK_SOZCUK:
            raise SorguReddedildi(f"Yargıtay Karar Arama sorgusu {EN_AZ_SORGU}-{EN_COK_SITE_SORGU} karakter ve en çok "
                                  f"{EN_COK_SOZCUK} sözcük olmalı; istek atılmadı")
        if isinstance(sayfa, bool) or not isinstance(sayfa, int) or sayfa < 1:
            raise SorguReddedildi("sayfa 1 ya da daha büyük tamsayı olmalı; istek atılmadı")
        if isinstance(sayfa_boyu, bool) or not isinstance(sayfa_boyu, int) or not 1 <= sayfa_boyu <= EN_COK_SAYFA_BOYU:
            raise SorguReddedildi(f"sayfa boyu 1 ile {EN_COK_SAYFA_BOYU} arasında tamsayı olmalı; istek atılmadı")
        if (sayfa - 1) * sayfa_boyu >= EN_COK_SONUC:
            raise SorguReddedildi(f"Yargıtay Karar Arama yalnız ilk {EN_COK_SONUC} sonucu sayfalar; istek atılmadı")
        params: list[tuple[str, str]] = [("page", str(sayfa - 1)), ("size", str(sayfa_boyu)), ("searchText", metin)]
        if siralama == "tarih":
            params.append(("sortOrder", "tarih_desc"))
        if tarih_bas:
            params.append(("kararTarihiMin", tarih_bas.isoformat()))
        if tarih_bit:
            params.append(("kararTarihiMax", tarih_bit.isoformat()))
        sonuc = self._liste(params, sayfa, sayfa_boyu, siralama)
        ifadeler = [p for p in _R_PARCA.findall(metin) if p.startswith('"')]
        sayi = sonuc.toplam_bildirilen if sonuc.toplam_bildirilen is not None else len(sonuc.ogeler) + sonuc.elenen
        if siralama != "tarih" and sayfa == 1 and len(ifadeler) == 1 and sayi < VARYANT_ESIGI:
            sonuc = self._varyantla(sonuc, params, metin, ifadeler[0], sayfa_boyu, siralama)
        return dataclasses.replace(sonuc, haric_yerel=haric) if haric else sonuc

    def _varyantla(self, sonuc: AramaSonucu, params, metin: str, ifade: str, sayfa_boyu: int,
                   siralama: str) -> AramaSonucu:
        """Varyant sorgularını ayrı tırnaklı isteklerle arar ve ana sonuca kimlikle tekilleştirerek ekler. Varyant
        isteği hata verirse kalan varyantlar aranmaz, ana sonuç uyarıyla döner (istek sayacı ag.Erisim'dedir)."""
        ogeler = list(sonuc.ogeler)
        gorulen = {o.kimlik for o in ogeler}
        toplam, elenen, onbellekten = sonuc.toplam_bildirilen, sonuc.elenen, sonuc.onbellekten
        listeler = [{"kaynak": self.kaynak, "gonderilen_sorgu": metin, "toplam": sonuc.toplam_bildirilen,
                     "durum": "ana", "elenen": sonuc.elenen}]
        uyarilar = list(sonuc.uyarilar)
        for v in varyantlar(ifade[1:-1]):
            v_metin = metin.replace(ifade, f'"{v}"', 1)
            v_params = [(k, v_metin if k == "searchText" else d) for k, d in params]
            try:
                ek = self._liste(v_params, 1, sayfa_boyu, siralama)
            except (ErisimSiniriHatasi, AgHatasi, KaynakHatasi) as hata:
                uyarilar.append(f"{self.GORUNEN_AD}: varyant sorgusu {v_metin} aranamadı ({hata})")
                break
            for o in ek.ogeler:
                if o.kimlik not in gorulen:
                    gorulen.add(o.kimlik)
                    ogeler.append(dataclasses.replace(o, sunucu_sirasi=len(ogeler) + 1, gonderilen_sorgu=v_metin))
            if ek.toplam_bildirilen is not None:
                toplam = (toplam or 0) + ek.toplam_bildirilen     # üst sınır (kesişim düşülmedi)
            elenen += ek.elenen
            onbellekten = onbellekten and ek.onbellekten
            listeler.append({"kaynak": self.kaynak, "gonderilen_sorgu": v_metin, "toplam": ek.toplam_bildirilen,
                             "durum": "varyant", "elenen": ek.elenen})
        return dataclasses.replace(sonuc, ogeler=tuple(ogeler), toplam_bildirilen=toplam, elenen=elenen,
                                   onbellekten=onbellekten, listeler=tuple(listeler), uyarilar=tuple(uyarilar))

    def numara_ara(self, esas: str | None = None, karar: str | None = None, *, sayfa_boyu: int = EN_COK_SAYFA_BOYU,
                   tarih_bas: _dt.date | None = None, tarih_bit: _dt.date | None = None) -> AramaSonucu:
        """Esas ve/veya karar numarasıyla (YYYY/N) TEK istek: sitenin yıl-sıra aralık süzgeçleri (searchText gönderilmez).
        Daire süzgeci uygulanmaz (site daire kimliği ister); daire karşılaştırması çağırandadır."""
        e, k = _no_coz(esas), _no_coz(karar)
        if (esas and e is None) or (karar and k is None) or not (e or k):
            raise SorguReddedildi("esas/karar numarası YYYY/N biçiminde olmalı; istek atılmadı")
        if isinstance(sayfa_boyu, bool) or not isinstance(sayfa_boyu, int) or not 1 <= sayfa_boyu <= EN_COK_SAYFA_BOYU:
            raise SorguReddedildi(f"sayfa boyu 1 ile {EN_COK_SAYFA_BOYU} arasında tamsayı olmalı; istek atılmadı")
        params: list[tuple[str, str]] = [("page", "0"), ("size", str(sayfa_boyu))]
        for onek, no in (("esas", e), ("karar", k)):
            if no:
                params += [(f"{onek}YilMin", str(no[0])), (f"{onek}YilMax", str(no[0])),
                           (f"{onek}SiraMin", str(no[1])), (f"{onek}SiraMax", str(no[1]))]
        if tarih_bas:
            params.append(("kararTarihiMin", tarih_bas.isoformat()))
        if tarih_bit:
            params.append(("kararTarihiMax", tarih_bit.isoformat()))
        return self._liste(params, 1, sayfa_boyu, "alaka")

    def _liste(self, params, sayfa: int, sayfa_boyu: int, siralama: str) -> AramaSonucu:
        url = TABAN + "?" + urllib.parse.urlencode(params, quote_via=urllib.parse.quote)
        anahtar = ozet("yargitay-site-arama", params)
        sakli = self._onbellekten("arama", anahtar, OMUR_ARAMA)
        ogeler = toplam = alinma = None
        onbellekten = False
        if sakli is not None:
            try:
                ogeler = tuple(AramaOgesi(**o) for o in sakli["ogeler"])
                toplam = sakli["toplam"] if isinstance(sakli["toplam"], int) else None
                alinma, onbellekten = str(sakli["alinma"]), True
            except (KeyError, TypeError):
                ogeler = None
        if ogeler is None:
            kok = self._istek(url)
            liste = kok.get("content")
            if not isinstance(liste, list):
                raise self._erisim.engelle("beklenmeyen yanıt şeması (Yargıtay Karar Arama)", 200)
            ofset = (sayfa - 1) * sayfa_boyu
            ogeler = tuple(o for o in (self._oge(h, ofset + i + 1) for i, h in enumerate(liste)) if o is not None)
            if liste and not ogeler:            # hiçbir kayıt okunamadı: şema değişmiş; "sonuç yok" sayılmaz
                raise self._erisim.engelle("beklenmeyen yanıt şeması (Yargıtay Karar Arama)", 200)
            t = kok.get("totalElements")
            toplam = t if isinstance(t, int) and not isinstance(t, bool) and t >= 0 else None
            alinma = zaman_iso(self.saat())
            self._onbellege("arama", anahtar, {"ogeler": [dict(vars(o)) for o in ogeler], "toplam": toplam,
                                               "alinma": alinma})
        kalan = [o for o in ogeler if o.eslesme_turu != BULANIK]     # önbellekte ham liste; eleme her okumada
        for o in kalan:
            kunye = self._kunye_sozlugu(o)
            self._kunyeler[o.kimlik] = kunye
            if not onbellekten:
                self._onbellege("kunye", ozet("kunye", o.kimlik), kunye)
        return AramaSonucu(tuple(kalan), toplam, sayfa, sayfa_boyu, siralama, alinma, onbellekten, kaynak=self.kaynak,
                           elenen=len(ogeler) - len(kalan))

    def _oge(self, ham, sira: int) -> AramaOgesi | None:
        if not isinstance(ham, dict):
            return None
        uuid = ham.get("id")
        if not isinstance(uuid, str) or not _R_UUID.fullmatch(uuid):
            return None
        daire = _daire(ham.get("daireAdi"))
        tarih = _tarih(ham.get("kararTarihi"))
        kunye = Kunye(daire, _no(ham.get("dosyaYil"), ham.get("dosyaSira")), _no(ham.get("kararYil"), ham.get("kararSira")),
                      tarih, TUR)
        uyari = kunye_makullugu(kunye)
        if tarih is None and ham.get("kararTarihi") is not None:
            uyari = "; ".join(x for x in (uyari, "karar tarihi çözülemedi") if x)
        return AramaOgesi(kimlik=f"{ONEK}:{uuid.lower()}", mahkeme_turu=TUR, mahkeme=daire, esas_no=kunye.esas_no,
                          karar_no=kunye.karar_no, karar_tarihi=tarih, sunucu_sirasi=sira,
                          karar_turu=_dize(ham.get("ustKararTuruTitle")), kaynak=self.kaynak, kunye_uyarisi=uyari,
                          eslesme_turu=_dize(ham.get("matchType")).upper() if _dize(ham.get("matchType")) else None,
                          ozet_parca=_ozet_parca(ham.get("snippet")))

    @staticmethod
    def _kunye_sozlugu(o: AramaOgesi) -> dict:
        return {"mahkeme": o.mahkeme, "esas_no": o.esas_no, "karar_no": o.karar_no, "karar_tarihi": o.karar_tarihi,
                "mahkeme_turu": o.mahkeme_turu, "kesinlesme": None, "basvuru_no": None}

    # --- tam metin ---
    def metin_onbellekte(self, karar_kimligi) -> bool:
        """Karar metni disk önbelleğinde geçerli mi (ağa gitmez)."""
        cozum = site_kimlik_coz(karar_kimligi)
        if cozum is None or cozum[0] != TUR or not _R_UUID.fullmatch(cozum[1]):
            return False
        sakli = self._onbellekten("karar", ozet("yargitay-site-karar", cozum[1].lower()), OMUR_KARAR)
        return sakli is not None and (sakli.get("metin") is None or isinstance(sakli.get("metin"), str))

    def getir(self, karar_kimligi) -> KararMetni:
        cozum = site_kimlik_coz(karar_kimligi)
        if cozum is None or cozum[0] != TUR or not _R_UUID.fullmatch(cozum[1]):
            raise SorguReddedildi("Yargıtay Karar Arama kimliği geçersiz (yargitay-site:<uuid>); istek atılmadı")
        uuid = cozum[1].lower()
        anahtar = ozet("yargitay-site-karar", uuid)
        sakli = self._onbellekten("karar", anahtar, OMUR_KARAR)
        if sakli is not None and (sakli.get("metin") is None or isinstance(sakli.get("metin"), str)):
            return KararMetni(karar_kimligi, sakli.get("metin"), "text/html", str(sakli.get("alinma") or ""), True,
                              str(sakli.get("neden") or ""), kaynak=self.kaynak)
        kok = self._istek(f"{TABAN}/karar/{uuid}")
        alinma = zaman_iso(self.saat())
        if str(kok.get("id") or "").lower() != uuid:
            return KararMetni(karar_kimligi, None, None, alinma, False, "kaynak bu kimlikle karar döndürmedi",
                              kaynak=self.kaynak)
        icerik = kok.get("kvtcontent")
        metin = html_metne(icerik) if isinstance(icerik, str) and icerik.strip() else None
        neden = ""
        if not metin or len(metin) < EN_AZ_METIN:
            metin, neden = None, "karar metni boş ya da çok kısa"
        oge = self._oge(kok, 1)
        if oge is not None:
            self._kunyeler.setdefault(karar_kimligi, self._kunye_sozlugu(oge))
        self._onbellege("karar", anahtar, {"metin": metin, "neden": neden, "alinma": alinma})
        return KararMetni(karar_kimligi, metin, "text/html", alinma, False, neden, kaynak=self.kaynak)

    def kunye(self, karar_kimligi) -> Kunye | None:
        if not isinstance(karar_kimligi, str) or not karar_kimligi:
            return None
        veri = self._kunyeler.get(karar_kimligi)
        if veri is None:
            veri = self._onbellekten("kunye", ozet("kunye", karar_kimligi), OMUR_KUNYE)
        if not isinstance(veri, dict):
            return None
        return Kunye(*(_dize(veri.get(a)) for a in ("mahkeme", "esas_no", "karar_no", "karar_tarihi", "mahkeme_turu",
                                                      "kesinlesme", "basvuru_no")))


__all__ = ["TABAN", "YargitaySiteIstemcisi", "karar_linki", "site_sorgusu", "site_sorgusu_coz", "varyantlar"]
