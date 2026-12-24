"""Yargı kararı kaynağı (bedesten) için HTTP istemcisinin çekirdeği. Yalnız standart kütüphane.

Ağ erişimi ortak çekirdek `hukukkit.ag` üzerinden yürür (hız sınırı, dosya kilidi, engel, taşıyıcı). İlkeler:
- Dürüst User-Agent; çerez, Referer, Origin gönderilmez; yönlendirme izlenmez.
- İstekler arasında en az `BEDESTEN_ARALIGI` (4 sn; ag.KAYNAK_ARALIGI) beklenir (süreçler arası: durum önbellek
  klasöründe tutulur). Daha sık istek 429 ile sonuçlanır.
- İki erişim kanalı: searchDocuments/getDocumentContent `ag.Erisim("karar")`; UYAP Emsal ve Danıştay KA görünümlerinin
  getEmsalKarar/getDocContent uçları `ag.Erisim("emsal")` (ayrı engel kaydı ve 429 penceresi, ayrı 4 sn aralık; sunucu
  iki ucu ayrı sayaçla sınırlıyor).
- Sorgu biçimi: `*` istek atılmadan reddedilir; tırnaksız çok terimli sorgu (sunucuda VEYA) "+" önekli VE'ye
  çevrilir (`bedesten_sorgusu`); AND/OR/NOT işleçli sorgu olduğu gibi gider; artan sıralama (asc) gönderilmez.
- Zaman aşımı ve kopan bağlantı bir kez yeniden denenir, 429'da kaynak başına 10 dakikada bir kez beklenir (ag.Erisim);
  başka hata yinelenmez. Erişim sınırı/engel belirtisinde (HTTP hata kodu, yönlendirme, HTML, CAPTCHA, bozuk yanıt)
  kaynak bir süre kapatılır; bu sürede yapılan çağrılar ağa gitmeden `ErisimSiniriHatasi` verir.
"""
from __future__ import annotations

import datetime as _dt
import json
import math
import re
import time

from .. import ag
from ..daire import no_sade
from .hatalar import AgHatasi, ErisimSiniriHatasi, KaynakHatasi, SorguReddedildi
from .captcha import bayt_metin, captcha_json_mi, captcha_izi_var
from .kart import kunye_makullugu
from .metin import html_metne, icerik_bayt, icerik_coz, pdf_metne
from .onbellek import OMUR_ARAMA, OMUR_KARAR, OMUR_KUNYE, Onbellek, ozet
from .tipler import (KAYNAK_ADI, AYM_TURLERI, KIMLIK_DESENI, MAHKEME_KODLARI, MAHKEME_TURLERI, SITE_TURLERI, TAKMA_ADLAR, TUR_KISA, AramaOgesi,
                     AramaSonucu, KararMetni, Kunye, aym_kimlik_coz, site_kimlik_coz, zaman_iso)

TABAN = "https://bedesten.adalet.gov.tr/emsal-karar"
USER_AGENT = ag.kullanici_araci("karar istemcisi")
UYGULAMA_ADI = "UyapMevzuat"          # yalnız istek zarfındaki applicationName alanı; ayrı bir HTTP başlığı gönderilmez
EN_AZ_BEKLEME = ag.EN_AZ_BEKLEME
VARSAYILAN_BEKLEME = ag.VARSAYILAN_BEKLEME
ENGEL_SURESI = ag.ENGEL_BEKLENMEYEN       # varsayılan engel (5 dk)
EN_COK_ENGEL = ag.EN_COK_ENGEL
ZAMAN_ASIMI = ag.ZAMAN_ASIMI
VARSAYILAN_SAYFA_BOYU = 50
EN_COK_SAYFA_BOYU = 100          # Bedesten pageSize üst sınırı
EN_COK_SORGU = 500
DANISTAY_KA_ONEKI = "danistay-ka:"
EN_COK_NUMARA = 20               # numara dizininde aynı esas+karar numaralı en çok kayıt (farklı daireler)

_TUR_SIRASI = ("yargitay", "danistay", "istinaf", "yerel", "kyb")
SIRALAMALAR = ("alaka_tarih", "alaka", "tarih")
VARSAYILAN_SIRALAMA = "alaka_tarih"
_ESDEGER = {"yargitay-site": "yargitay_site", "yargitay site": "yargitay_site", "anayasa": "aym", "anayasa mahkemesi": "aym", "anayasamahkemesi": "aym", "aym-bb": "aym_bb",
            "aym-norm": "aym_norm", "aym_nd": "aym_norm", "aym-nd": "aym_norm"}
_R_NO = re.compile(r"(\d{4})/(\d{1,7})")
_R_TARIH_TR = re.compile(r"(\d{1,2})\.(\d{1,2})\.(\d{4})")
_R_TARIH_ISO = re.compile(r"(\d{4})-(\d{1,2})-(\d{1,2})")
_ASCII_KATLA = str.maketrans("ıçğöşü", "icgosu")
_ACIK_BASLANGIC = "1899-12-31T21:00:00.000Z"     # başlangıcı açık aralık için alt sınır (01.01.1900)
_ACIK_BITIS = "2100-12-31T20:59:59.999Z"         # bitişi açık aralık için üst sınır
BEDESTEN_ARALIGI = ag.KAYNAK_ARALIGI["karar"]
_R_BEDESTEN_PARCA = re.compile(r'[+-]?"[^"]*"|\S+')
_ISLECLER = ("AND", "OR", "NOT")


# ------------------------------------------------------------------ taşıyıcı (ag.genel_tasiyici üzerine ince katman)
_YonlendirmeYok = ag._YonlendirmeYok


def _acici():
    """Çerez işleyicisi olmayan, yönlendirme izlemeyen açıcı (ag.acici)."""
    return ag.acici()


def varsayilan_tasiyici(url: str, govde: bytes, basliklar: dict, zaman_asimi: float) -> tuple[int, dict, bytes]:
    """Tek bir POST isteği (ag.genel_tasiyici); (durum kodu, başlıklar, gövde) döner. Yönlendirme izlenmez, yineleme yok.
    HTTP hata kodları da (kod, başlıklar, gövde) olarak döner; bağlantı hatası ve zaman aşımı `AgHatasi` olur."""
    return ag.genel_tasiyici("POST", url, govde, basliklar, zaman_asimi, acici_uret=lambda: _acici())


# ------------------------------------------------------------------ yardımcılar
def _sayi_mi(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def _tam_mi(v) -> bool:
    return isinstance(v, int) and not isinstance(v, bool)


_KESIN_BOS = {"null", "none", "nan", "undefined", "-", "--", "yok", "bilinmiyor"}
# "kesin", "kesinleşti", "kesinleşmedi"; "kesinti", "kesintisiz" eşleşmez. Ardından gelen "olmay…/olma…/değil" olumsuzdur.
_R_KESIN = re.compile(r"\bkesin(?!t)(?:leş|les)?\w*(?:\s*,?\s*(olma\w*|değil\w*|degil\w*))?", re.IGNORECASE)

def kesinlesme_coz(v) -> str | None:
    """Kaynağın kesinleşme alanı: boş, "null" metni ya da kesinleşme bildirmeyen içerik (ör. eski Danıştay kayıtlarında
    anahtar sözcükler) -> None (alan yazılmaz); kesinleşme sözcüğü varsa yalnız o durum ("KESİNLEŞTİ", "Kesin").
    Olumsuz biçim kesin sayılmaz: "kesin olmayıp …" / "kesin değildir" -> "kesin değil"; "Kesinleşmedi", "KESİNLEŞMEMİŞ"
    kaynaktaki sözcükle; kısa alan ("Kesin olmayan karar", "Kesin değil") olduğu gibi. "kesinti…" eşleşmez."""
    d = _dize(v)
    if d is None:
        return None
    if " ".join(d.split()).lower().strip(" .") in _KESIN_BOS:
        return None
    m = _R_KESIN.search(d.replace("İ", "i").replace("I", "ı"))
    if m is None:
        return None
    if len(d) <= 40 and "," not in d:
        return " ".join(d.split())
    if m.group(1):
        return "kesin değil"
    return d[m.start():m.end()].split()[0]          # olumsuz ek ("kesinleşmedi") sözcükte kalır


def _dize(v) -> str | None:
    """Yanıt alanını dizeye indirger: None/boş -> None; sayı -> dize; başka tür -> None."""
    if isinstance(v, str):
        return v.strip() or None
    if _tam_mi(v):
        return str(v)
    return None


def _tarih_coz(deger, ad: str) -> _dt.date | None:
    if deger is None:
        return None
    if isinstance(deger, _dt.datetime):
        return deger.date()
    if isinstance(deger, _dt.date):
        return deger
    if isinstance(deger, str):
        m = _R_TARIH_TR.fullmatch(deger.strip())
        parcalar = (m.group(3), m.group(2), m.group(1)) if m else None
        if not m:
            m = _R_TARIH_ISO.fullmatch(deger.strip())
            parcalar = m.groups() if m else None
        if parcalar:
            try:
                return _dt.date(*(int(p) for p in parcalar))
            except ValueError:
                pass
    raise SorguReddedildi(f"{ad} geçersiz: tarih GG.AA.YYYY ya da YYYY-AA-GG biçiminde olmalı; istek atılmadı")


def _ogenin_tarihi(metin: str | None) -> _dt.date | None:
    m = _R_TARIH_TR.fullmatch(metin.strip()) if isinstance(metin, str) else None
    if not m:
        return None
    try:
        return _dt.date(int(m.group(3)), int(m.group(2)), int(m.group(1)))
    except ValueError:
        return None


def _no_coz(deger, ad: str) -> tuple[int, int] | None:
    if deger is None:
        return None
    m = _R_NO.fullmatch(deger.strip()) if isinstance(deger, str) else None
    if not m:
        raise SorguReddedildi(f"{ad} numarası YYYY/N biçiminde olmalı; istek atılmadı")
    return int(m.group(1)), int(m.group(2))


def kaynaklari_coz(mahkeme_turleri) -> tuple[list[str], list[str], list[str]]:
    """Kısa adları ve takma adları çözer: (Bedesten kısa adları, AYM kısa adları, site kısa adları); sıra korunur,
    yinelenen atılır. Verilmezse bütün Bedesten türleri. Site görünümleri (istekler bedesten.adalet.gov.tr/emsal-karar'a
    gider): uyap_emsal (UYAP Emsal), danistay_ka (Danıştay Karar Arama)."""
    if mahkeme_turleri is None:
        kisalar = list(_TUR_SIRASI)
    elif isinstance(mahkeme_turleri, str):
        kisalar = [t for t in mahkeme_turleri.split(",")] if "," in mahkeme_turleri else [mahkeme_turleri]
    else:
        try:
            kisalar = list(mahkeme_turleri)
        except TypeError:
            raise SorguReddedildi("mahkeme türü dize ya da dizi olmalı; istek atılmadı") from None
    gecerliler = ", ".join(MAHKEME_KODLARI)
    bedesten: list[str] = []
    aym: list[str] = []
    siteler: list[str] = []
    for kisa in kisalar:
        if not isinstance(kisa, str):
            raise SorguReddedildi(f"mahkeme türü dize olmalı (geçerli türler: {gecerliler}); istek atılmadı")
        ad = kisa.strip().replace("İ", "i").replace("I", "i").lower().translate(_ASCII_KATLA)
        ad = _ESDEGER.get(ad, ad)
        if not ad:
            continue
        acik = TAKMA_ADLAR.get(ad, (ad,))
        for tek in acik:
            if tek in MAHKEME_TURLERI:
                hedef = bedesten
            elif tek in AYM_TURLERI:
                hedef = aym
            elif tek in SITE_TURLERI:
                hedef = siteler
            else:
                raise SorguReddedildi(f"bilinmeyen mahkeme türü (geçerli türler: {gecerliler}); istek atılmadı")
            if tek not in hedef:
                hedef.append(tek)
    if not bedesten and not aym and not siteler:
        raise SorguReddedildi(f"en az bir mahkeme türü gerekli (geçerli türler: {gecerliler}); istek atılmadı")
    return bedesten, aym, siteler


def mahkeme_coz(mahkeme_turleri) -> tuple[list[str], list[str]]:
    """Geriye uyum: (Bedesten kısa adları, AYM kısa adları). Site türleri (uyap_emsal, danistay_ka) için
    `kaynaklari_coz` kullanılır."""
    bedesten, aym, _ = kaynaklari_coz(mahkeme_turleri)
    return bedesten, aym


def _turleri_coz(mahkeme_turleri) -> list[str]:
    """Bedesten tür adları (itemType). AYM ve site türleri bu istemcide aranmaz (karar.arama.KararIstemcisi birlikte arar)."""
    bedesten, _, _ = kaynaklari_coz(mahkeme_turleri)
    if not bedesten:
        raise SorguReddedildi("bu türler Bedesten'de aranmaz (Anayasa Mahkemesi türleri AYM istemcisiyle aranır; "
                              "uyap_emsal ve danistay_ka kendi istemcileriyle); istek atılmadı")
    return [MAHKEME_TURLERI[k] for k in bedesten]


def harf_rakam_var(sorgu: str) -> bool:
    return any(c.isalnum() for c in sorgu)


def bedesten_sorgusu(sorgu: str) -> str:
    """Bedesten searchDocuments `phrase` alanına gidecek biçim. İstek atmaz.
    - `*` içeren sorgu reddedilir (sunucu: "Sadece harf ve rakam içeren aramalar yapılabilir").
    - AND/OR/NOT işleci varsa sorgu olduğu gibi gider (kullanıcının açık işleci; sunucu işleç olarak uygular).
    - Birden çok olumlu terim varsa önekli olmayan her terime (sözcük ya da tırnaklı ifade) "+" eklenir: tırnaksız düz
      sözcük sunucuda VEYA'dır, gönderilmez. "-" hariç terimleri korunur. Tek terim olduğu gibi gider."""
    if "*" in sorgu:
        raise SorguReddedildi("Bedesten '*' kabul etmiyor (yalnız harf ve rakam); istek atılmadı")
    parcalar = _R_BEDESTEN_PARCA.findall(sorgu)
    if any(p in _ISLECLER for p in parcalar):
        return " ".join(parcalar)
    olumlu = [p for p in parcalar if not p.startswith("-")]
    if len(olumlu) < 2:
        return " ".join(parcalar)
    return " ".join(p if p.startswith(("+", "-")) else "+" + p for p in parcalar)


# ------------------------------------------------------------------ istemci
class BedestenIstemcisi:
    """Arama ve karar metni getirme. Tek istek yolu `_istek`'tir; hız sınırı ve engel denetimi oradadır."""

    def __init__(self, onbellek: Onbellek | None = None, *, bekleme: float = VARSAYILAN_BEKLEME, tasiyici=None,
                 saat=time.time, uyu=time.sleep, zaman_asimi: float = ZAMAN_ASIMI, onbellek_kullan: bool = True,
                 pdf_cikarici=None):
        self.onbellek = onbellek
        self.pdf_cikarici = pdf_cikarici          # yalnız test: bayt -> metin (verilmezse pypdf)
        self.tasiyici = tasiyici or varsayilan_tasiyici
        self.saat = saat
        self.onbellek_kullan = bool(onbellek_kullan)
        # Durum dosyaları önceki sürümle aynı adı taşır (durum/son_istek.json, durum/engel.json): önek boş.
        self._erisim = ag.Erisim("karar", onbellek, bekleme=bekleme, saat=saat, uyu=uyu, zaman_asimi=zaman_asimi,
                                 durum_oneki="", tasiyici=self._tasi)
        # UYAP Emsal / Danıştay KA uçları (getEmsalKarar, getDocContent): ayrı engel kaydı, 429 penceresi ve hız aralığı.
        self._erisim_emsal = ag.Erisim("emsal", onbellek, bekleme=bekleme, saat=saat, uyu=uyu, zaman_asimi=zaman_asimi,
                                       tasiyici=self._tasi)
        self._kunyeler: dict[str, dict] = {}

    def _erisim_sec(self, kanal: str) -> ag.Erisim:
        if kanal == "emsal":
            return self._erisim_emsal
        if kanal == "karar":
            return self._erisim
        raise ValueError("bilinmeyen erişim kanalı")

    def _tasi(self, yontem, url, govde, basliklar, zaman_asimi):
        """ag.Erisim'in taşıyıcı imzasını karar taşıyıcısına (url, gövde, başlıklar, zaman aşımı) uyarlar."""
        return self.tasiyici(url, govde, basliklar, zaman_asimi)

    @property
    def bekleme(self) -> float:
        return self._erisim.bekleme

    @property
    def zaman_asimi(self) -> float:
        return self._erisim.zaman_asimi

    @property
    def istek_sayisi(self) -> int:
        """İki kanalın (searchDocuments ve emsal-karar görünümleri) toplam isteği."""
        return self._erisim.istek_sayisi + self._erisim_emsal.istek_sayisi

    def _engelle(self, neden: str, kod: int | None, bekle_sn: int = ENGEL_SURESI, *,
                 kanal: str = "karar") -> ErisimSiniriHatasi:
        return self._erisim_sec(kanal).engelle(neden, kod, bekle_sn)

    # --- yanıt önbelleği ---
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
    def _istek(self, uc: str, data: dict, sayfalama: bool, *, uygulama: bool = True, kanal: str = "karar") -> dict:
        """Kaynağa tek bir POST atar ve yanıtın `data` sözlüğünü döner. Hiçbir durumda yineleme yapmaz.
        Engel denetimi, hız sınırı (dosya kilidi altında) ve istek ag.Erisim.istek içindedir.
        `uygulama=False`: zarfta applicationName gönderilmez (UYAP Emsal / Danıştay Karar Arama uçları onsuz çağrılır).
        `kanal="emsal"`: istek emsal erişim nesnesinden geçer. Çağrının süre sınırı (`son_an`) ana nesneden alınır ve
        emsal kanalındaki 429 uyarısı ana nesneye taşınır (karar.arama yalnız ana nesneyi izler)."""
        erisim = self._erisim_sec(kanal)
        zarf: dict = {"data": data}
        if uygulama:
            zarf["applicationName"] = UYGULAMA_ADI
        if sayfalama:
            zarf["paging"] = True
        govde = json.dumps(zarf, ensure_ascii=False).encode("utf-8")
        basliklar = {
            "User-Agent": USER_AGENT,
            "Content-Type": "application/json; charset=utf-8",
            "Accept": "application/json",
            "Accept-Encoding": "identity",
        }
        if erisim is not self._erisim:
            erisim.son_an = self._erisim.son_an
        try:
            durum, yanit_basliklari, icerik = erisim.istek("POST", TABAN + uc, govde, basliklar)
        finally:
            if erisim is not self._erisim and erisim.uyari_429:
                self._erisim.uyari_429 = self._erisim.uyari_429 or erisim.uyari_429
                erisim.uyari_429 = None
        return self._yaniti_denetle(durum, yanit_basliklari, icerik, kanal=kanal)

    def _yaniti_denetle(self, durum, yanit_basliklari, icerik, *, kanal: str = "karar") -> dict:
        b = {str(k).lower(): str(v) for k, v in dict(yanit_basliklari or {}).items()}
        self._erisim_sec(kanal).durum_denetle(durum, b)
        govde = bytes(icerik)
        if govde.startswith(b"\xef\xbb\xbf"):
            govde = govde[3:]
        if "html" in b.get("content-type", "").lower() or govde.lstrip().startswith(b"<"):
            if captcha_izi_var(bayt_metin(govde)):
                raise self._engelle("doğrulama gerekiyor (CAPTCHA; çözülmez, aşılmaz)", 200, kanal=kanal)
            raise self._engelle("JSON yerine HTML yanıt (engel ya da bakım sayfası olabilir)", 200, kanal=kanal)
        try:
            kok = json.loads(govde.decode("utf-8"))
        except (UnicodeDecodeError, ValueError, RecursionError):
            kok = None
        if not isinstance(kok, dict) or kok.get("metadata") is None:
            raise self._engelle("JSON olmayan ya da bozuk yanıt", 200, kanal=kanal)
        ust = kok["metadata"]
        if not isinstance(ust, dict) or ust.get("FMTY") != "SUCCESS":
            if captcha_json_mi(json.dumps(ust, ensure_ascii=False)):     # yapısal iz (DisplayCaptcha, reCaptchaTimeout …)
                raise self._engelle("doğrulama gerekiyor (CAPTCHA; çözülmez, aşılmaz)", 200, kanal=kanal)
            kod = aciklama = None
            if isinstance(ust, dict):
                kod, aciklama = _dize(ust.get("FMC")), _dize(ust.get("FMTE"))
            aciklama = " ".join((aciklama or "açıklama yok").split())[:120]
            raise KaynakHatasi(f"kaynak hata döndürdü: {kod or 'kod yok'} ({aciklama})")
        if not isinstance(kok.get("data"), dict):
            raise self._engelle("beklenmeyen yanıt şeması", 200, kanal=kanal)
        return kok["data"]

    # --- arama ---
    def arama(self, sorgu, mahkeme_turleri=None, tarih_bas=None, tarih_bit=None, sayfa=1, *,
              sayfa_boyu=VARSAYILAN_SAYFA_BOYU, siralama=VARSAYILAN_SIRALAMA, daire=None, esas=None,
              karar=None) -> AramaSonucu:
        """TEK istekle karar arar; öğeler sunucu sırasıyla ve yalnız künyeyle döner (kaynak arama yanıtında metin vermez).
        Sorgu `bedesten_sorgusu` ile denetlenip gönderilir (`*` reddedilir; tırnaksız çok terim "+" önekli VE olur;
        kademe çevirisi karar.arama'dadır). Yalnız siralama="tarih" iken sunucuya KARAR_TARIHI azalan sıralaması
        gönderilir (artan sıralama hiç gönderilmez: sunucu yok sayıyor); öteki modlarda sunucunun alaka sırası gelir.
        Tarih aralığı kapsayıcıdır (Türkiye yerel günü). Geçersiz argümanda istek atılmadan `SorguReddedildi`."""
        if sorgu is None:
            sorgu = ""
        if not isinstance(sorgu, str):
            raise SorguReddedildi("sorgu metin olmalı; istek atılmadı")
        sorgu = sorgu.strip()
        if daire is not None:
            if not isinstance(daire, str):
                raise SorguReddedildi("daire adı metin olmalı; istek atılmadı")
            daire = daire.strip() or None
        esas_no, karar_no = _no_coz(esas, "esas"), _no_coz(karar, "karar")
        if not sorgu and esas_no is None and karar_no is None:
            raise SorguReddedildi("sorgu boş; istek atılmadı")
        if sorgu and not harf_rakam_var(sorgu):
            raise SorguReddedildi("sorguda harf ya da rakam yok; istek atılmadı")
        if len(sorgu) > EN_COK_SORGU or (daire and len(daire) > EN_COK_SORGU):
            raise SorguReddedildi(f"sorgu çok uzun (en çok {EN_COK_SORGU} karakter); istek atılmadı")
        turler = _turleri_coz(mahkeme_turleri)
        bas, bit = _tarih_coz(tarih_bas, "başlangıç tarihi"), _tarih_coz(tarih_bit, "bitiş tarihi")
        if bas and bit and bas > bit:
            raise SorguReddedildi("başlangıç tarihi bitiş tarihinden sonra olamaz; istek atılmadı")
        if not _tam_mi(sayfa) or sayfa < 1:
            raise SorguReddedildi("sayfa 1 ya da daha büyük tamsayı olmalı; istek atılmadı")
        if not _tam_mi(sayfa_boyu) or not 1 <= sayfa_boyu <= EN_COK_SAYFA_BOYU:
            raise SorguReddedildi(f"sayfa boyu 1 ile {EN_COK_SAYFA_BOYU} arasında tamsayı olmalı; istek atılmadı")
        if siralama not in SIRALAMALAR:
            raise SorguReddedildi(f"sıralama {', '.join(SIRALAMALAR)} değerlerinden biri olmalı; istek atılmadı")
        if sorgu:
            sorgu = bedesten_sorgusu(sorgu)

        data: dict = {"pageSize": sayfa_boyu, "pageNumber": sayfa, "itemTypeList": turler}
        if sorgu:
            data["phrase"] = sorgu
        if daire:
            data["birimAdi"] = daire
        if esas_no:
            data["esasNoYil"], data["esasNoSira"] = esas_no
        if karar_no:
            data["kararNoYil"], data["kararNoSira"] = karar_no
        # Kaynak karar tarihini yerel gece yarısının UTC karşılığı olarak tutar (bir önceki gün 21:00Z).
        try:
            if bit and not bas:      # aralığın yalnız bir ucu gönderilirse sunucu süzgeci yok sayıyor
                data["kararTarihiStart"] = _ACIK_BASLANGIC
            if bas and not bit:
                data["kararTarihiEnd"] = _ACIK_BITIS
            if bas:
                data["kararTarihiStart"] = (bas - _dt.timedelta(days=1)).isoformat() + "T21:00:00.000Z"
            if bit:
                data["kararTarihiEnd"] = bit.isoformat() + "T20:59:59.999Z"
        except OverflowError:
            raise SorguReddedildi("başlangıç tarihi geçersiz; istek atılmadı") from None
        if siralama == "tarih":
            data["sortFields"] = ["KARAR_TARIHI"]
            data["sortDirection"] = "desc"

        anahtar = ozet("arama", data)
        sakli = self._onbellekten("arama", anahtar, OMUR_ARAMA)
        if sakli is not None:
            try:
                ogeler = tuple(AramaOgesi(**o) for o in sakli["ogeler"])
                toplam = sakli["toplam"] if _tam_mi(sakli["toplam"]) else None
                sonuc = AramaSonucu(ogeler, toplam, sayfa, sayfa_boyu, siralama, str(sakli["alinma"]), True)
            except (KeyError, TypeError):
                sonuc = None                               # beklenmeyen biçimli girdi: yok sayılır, ağa gidilir
            if sonuc is not None:
                for o in sonuc.ogeler:
                    self._kunyeler.setdefault(o.kimlik, self._kunye_sozlugu(o))
                return sonuc

        yanit = self._istek("/searchDocuments", data, sayfalama=True)
        ogeler = self._ogeleri_ayristir(yanit, sayfa, sayfa_boyu, bas, bit)
        toplam = yanit.get("total") if _tam_mi(yanit.get("total")) else None
        alinma = zaman_iso(self.saat())
        self._onbellege("arama", anahtar, {"ogeler": [dict(vars(o)) for o in ogeler], "toplam": toplam,
                                           "alinma": alinma})
        for o in ogeler:
            kunye = self._kunye_sozlugu(o)
            self._kunyeler[o.kimlik] = kunye
            self._onbellege("kunye", ozet("kunye", o.kimlik), kunye)
            self._numaraya_yaz(o)
        return AramaSonucu(ogeler, toplam, sayfa, sayfa_boyu, siralama, alinma, False)

    # --- numaradan künye (doğrulama: resmî kaynaktan yeni alınmış künye için ikinci istek atılmaz) ---
    def _numaraya_yaz(self, o: AramaOgesi) -> None:
        """Resmî kaynağın döndürdüğü öğeyi esas+karar numarasıyla dizine ekler (aynı numaralı bütün kayıtlar durur)."""
        e, k = no_sade(o.esas_no), no_sade(o.karar_no)
        if not e or not k:
            return
        anahtar = ozet("kunyeno", e, k)
        kayitlar = [x for x in self._numara_kayitlari(anahtar) if x.get("kimlik") != o.kimlik]
        kayitlar.append(dict(vars(o)))
        self._onbellege("kunyeno", anahtar, {"ogeler": kayitlar[-EN_COK_NUMARA:]})

    def _numara_kayitlari(self, anahtar: str) -> list[dict]:
        liste = (self._onbellekten("kunyeno", anahtar, OMUR_KARAR) or {}).get("ogeler")
        return [x for x in liste if isinstance(x, dict)] if isinstance(liste, list) else []

    def numaradan(self, esas, karar) -> tuple[AramaOgesi, ...]:
        """Son `OMUR_KARAR` içinde resmî kaynağın döndürdüğü, bu esas ve karar numaralı kayıtlar. Ağa gitmez."""
        e, k = no_sade(esas), no_sade(karar)
        if not e or not k:
            return ()
        try:
            return tuple(AramaOgesi(**x) for x in self._numara_kayitlari(ozet("kunyeno", e, k)))
        except TypeError:                                  # başka sürümün kaydı: yok sayılır, ağda aranır
            return ()

    @staticmethod
    def _kunye_sozlugu(o: AramaOgesi) -> dict:
        return {"mahkeme": o.mahkeme, "esas_no": o.esas_no, "karar_no": o.karar_no,
                "karar_tarihi": o.karar_tarihi, "mahkeme_turu": o.mahkeme_turu, "kesinlesme": o.kesinlesme}

    def _ogeleri_ayristir(self, yanit: dict, sayfa: int, sayfa_boyu: int,
                          bas: _dt.date | None, bit: _dt.date | None, *, kanal: str = "karar") -> tuple[AramaOgesi, ...]:
        if "emsalKararList" in yanit:
            liste = yanit["emsalKararList"]
            if liste is None:
                liste = []
        elif yanit.get("total") in (0, None) and not isinstance(yanit.get("total"), bool):
            liste = []
        else:
            liste = None
        if not isinstance(liste, list):
            raise self._engelle("beklenmeyen yanıt şeması", 200, kanal=kanal)
        if liste and not any(isinstance(h, dict) and _dize(h.get("documentId")) for h in liste):
            # hiçbir kayıtta belge kimliği yok: şema değişmiş; "sonuç yok" sayılmaz
            raise self._engelle("beklenmeyen yanıt şeması", 200, kanal=kanal)
        ofset = yanit.get("start")
        if not _tam_mi(ofset) or ofset < 0:
            ofset = (sayfa - 1) * sayfa_boyu
        ogeler: list[AramaOgesi] = []
        for sira, ham in enumerate(liste):
            if not isinstance(ham, dict):
                continue
            kimlik = _dize(ham.get("documentId"))
            if not kimlik:
                continue
            tarih = _dize(ham.get("kararTarihiStr"))
            iso = ham.get("kararTarihi") if isinstance(ham.get("kararTarihi"), str) else None
            gun = _ogenin_tarihi(tarih)
            if gun is not None and ((bas and gun < bas) or (bit and gun > bit)):
                continue                                   # aralık dışı (tarihi çözülemeyen öğe tutulur)
            tur = ham.get("itemType")
            tur_adi = tur.get("name") if isinstance(tur, dict) else None
            kunye = Kunye(_dize(ham.get("birimAdi")), _dize(ham.get("esasNo")), _dize(ham.get("kararNo")), tarih)
            ogeler.append(AramaOgesi(
                kimlik=kimlik,
                mahkeme_turu=TUR_KISA.get(tur_adi) if isinstance(tur_adi, str) else None,
                mahkeme=kunye.mahkeme,
                esas_no=kunye.esas_no,
                karar_no=kunye.karar_no,
                karar_tarihi=tarih,
                sunucu_sirasi=ofset + sira + 1,
                karar_turu=_dize(ham.get("kararTuru")),
                kesinlesme=kesinlesme_coz(ham.get("kesinlesmeDurumu")),
                kunye_uyarisi=kunye_makullugu(kunye, iso=iso),
            ))
        return tuple(ogeler)

    # --- karar metni ---
    def getir(self, karar_kimligi) -> KararMetni:
        """Karar metnini getirir (temiz düz metin). Metin okunamıyorsa `metin=None` ve `neden` dolu döner."""
        if (not isinstance(karar_kimligi, str) or not KIMLIK_DESENI.fullmatch(karar_kimligi)
                or aym_kimlik_coz(karar_kimligi) or site_kimlik_coz(karar_kimligi)):
            raise SorguReddedildi("karar kimliği geçersiz; istek atılmadı")
        return self.metin_getir(karar_kimligi, karar_kimligi, "/getDocumentContent")

    def metin_onbellekte(self, karar_kimligi) -> bool:
        """Karar metni disk önbelleğinde geçerli mi (ağa gitmez; istek bütçesi önbellekteki metni saymaz)."""
        if not isinstance(karar_kimligi, str):
            return False
        sakli = self._metin_kaydi(karar_kimligi)
        return sakli is not None and (sakli.get("metin") is None or isinstance(sakli.get("metin"), str))

    def _metin_kaydi(self, karar_kimligi: str) -> dict | None:
        """Metnin önbellek kaydı. Danıştay Karar Arama görünümü Bedesten'deki belgeyi aynı documentId ile verir: biri
        okunduysa öteki için yeniden istek atılmaz."""
        sakli = self._onbellekten("karar", ozet("karar", karar_kimligi), OMUR_KARAR)
        if sakli is not None:
            return sakli
        if karar_kimligi.startswith(DANISTAY_KA_ONEKI):
            es = karar_kimligi.removeprefix(DANISTAY_KA_ONEKI)
        elif karar_kimligi.isdigit():
            es = DANISTAY_KA_ONEKI + karar_kimligi
        else:
            return None
        sakli = self._onbellekten("karar", ozet("karar", es), OMUR_KARAR)
        return sakli if sakli is not None and isinstance(sakli.get("metin"), str) else None

    def metin_getir(self, karar_kimligi: str, belge_kimligi: str, uc: str, *, uygulama: bool = True,
                    kaynak: str = KAYNAK_ADI, kanal: str = "karar") -> KararMetni:
        """`uc` (ör. /getDocumentContent, /getDocContent) üzerinden belge metni. `karar_kimligi` kayıt/önbellek anahtarı,
        `belge_kimligi` kaynağa giden documentId'dir. Doğrulama çağırana aittir."""
        anahtar = ozet("karar", karar_kimligi)
        sakli = self._metin_kaydi(karar_kimligi)
        if sakli is not None and (sakli.get("metin") is None or isinstance(sakli.get("metin"), str)):
            return KararMetni(karar_kimligi, sakli.get("metin"), _dize(sakli.get("mime")),
                              str(sakli.get("alinma") or ""), True, str(sakli.get("neden") or ""), kaynak=kaynak)

        yanit = self._istek(uc, {"documentId": belge_kimligi}, sayfalama=False, uygulama=uygulama, kanal=kanal)
        icerik = yanit.get("content")
        if icerik is None or (isinstance(icerik, str) and not icerik.strip()):
            # Başarılı zarf ama içerik yok (ör. kayıt bulunamadı): erişim sınırı belirtisi değildir; engel konmaz,
            # sonuç önbelleğe yazılmaz (içerik sonradan gelebilir).
            return KararMetni(karar_kimligi, None, _dize(yanit.get("mimeType")), zaman_iso(self.saat()), False,
                              "kaynak karar içeriği döndürmedi", kaynak=kaynak)
        if not isinstance(icerik, str):
            raise self._engelle("beklenmeyen yanıt şeması", 200, kanal=kanal)
        mime = _dize(yanit.get("mimeType"))
        metin, neden = None, ""
        if mime is None or "html" in mime.lower():
            try:
                metin = html_metne(icerik_coz(icerik)) or None
            except ValueError:
                raise self._engelle("bozuk yanıt: karar içeriği çözülemedi", 200, kanal=kanal) from None
            if metin is None:
                neden = "karar metni boş"
        elif "pdf" in mime.lower():
            try:
                ham = icerik_bayt(icerik)
            except ValueError:
                raise self._engelle("bozuk yanıt: karar içeriği çözülemedi", 200, kanal=kanal) from None
            metin, neden = pdf_metne(ham, self.pdf_cikarici)
            if metin is None:
                # PDF çevrilemedi: önbelleğe yazılmaz (okuyucu sonradan kurulabilir ya da düzelebilir).
                return KararMetni(karar_kimligi, None, mime, zaman_iso(self.saat()), False, neden, kaynak=kaynak)
        else:
            neden = f"metin türü desteklenmiyor: {mime[:80]}"
        alinma = zaman_iso(self.saat())
        self._onbellege("karar", anahtar, {"metin": metin, "mime": mime, "neden": neden, "alinma": alinma})
        return KararMetni(karar_kimligi, metin, mime, alinma, False, neden, kaynak=kaynak)

    # --- künye ---
    def kunye(self, karar_kimligi) -> Kunye | None:
        """Daha önce aramada görülmüş kararın künyesi (bellek ya da önbellek); yoksa None. Ağa gitmez."""
        if not isinstance(karar_kimligi, str) or not karar_kimligi:
            return None
        veri = self._kunyeler.get(karar_kimligi)
        if veri is None:
            veri = self._onbellekten("kunye", ozet("kunye", karar_kimligi), OMUR_KUNYE)
        if not isinstance(veri, dict):
            return None
        return Kunye(*(_dize(veri.get(a)) for a in ("mahkeme", "esas_no", "karar_no", "karar_tarihi", "mahkeme_turu",
                                                      "kesinlesme")))
