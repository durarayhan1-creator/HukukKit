"""Anayasa Mahkemesi Kararlar Bilgi Bankası istemcisi (bireysel başvuru ve norm denetimi).

Arama ve tam metin aynı JSON ucundan gelir. Uçta sıralama ve tarih parametresi yoktur, gönderilmez; "-" sunucuda
işlemediği için hariç terimler sonuçta `haric_yerel` ile bildirilir. PDF/Word indirme ucu CAPTCHA ister, çağrılmaz.
Yanıttaki kişi adı taşıyabilen alanlar (basvuruAdi, uyeler, raportorler, kararKonusu …) hiç okunmaz."""
from __future__ import annotations

import datetime as _dt
import json
import re
import time

from .. import ag
from .captcha import bayt_metin, captcha_json_mi, captcha_izi_var
from .hatalar import ErisimSiniriHatasi, SorguReddedildi
from .istemci import (_R_BEDESTEN_PARCA, EN_COK_SAYFA_BOYU, EN_COK_SORGU, VARSAYILAN_SAYFA_BOYU, _ogenin_tarihi, _tam_mi,
                      harf_rakam_var)
from .kart import kunye_makullugu
from .metin import html_metne
from .onbellek import OMUR_ARAMA, OMUR_KARAR, OMUR_KUNYE, Onbellek, ozet
from .tipler import (AYM_TUR_ONEK, AYM_TURLERI, KAYNAK_AYM, AramaOgesi, AramaSonucu, KararMetni, Kunye, aym_kimlik_coz,
                     zaman_iso)

__all__ = ["AnayasaIstemcisi", "ErisimSiniriHatasi", "UC", "haric_ayir"]

UC = "https://kararlarbilgibankasi.anayasa.gov.tr/api/core/public/search"
EN_KISA_METIN = 60               # bundan kısa metin karar sayılmaz
_BASLIKLAR = {
    "User-Agent": ag.kullanici_araci("karar istemcisi"),
    "Content-Type": "application/json; charset=utf-8",
    "Accept": "application/json",
    "Accept-Encoding": "identity",
}
_TIP_TUR = {tip: tur for tur, tip in AYM_TURLERI.items()}
_KUNYE_ALANLARI = ("mahkeme", "esas_no", "karar_no", "karar_tarihi", "mahkeme_turu", "kesinlesme", "basvuru_no")
_R_NUMARA = re.compile(r"[0-9]{4}/[0-9]{1,7}")
_R_ISO_GUN = re.compile(r"([0-9]{4}-[0-9]{2}-[0-9]{2})(?![0-9])")


# ------------------------------------------------------------------ yardımcılar
def haric_ayir(sorgu: str) -> tuple[str, tuple[str, ...]]:
    """(gönderilecek sorgu, hariç terimler): "-" ile başlayan parçalar sorgudan çıkar, ötekiler aynen kalır."""
    kalan: list[str] = []
    haric: dict[str, None] = {}
    for parca in _R_BEDESTEN_PARCA.findall(sorgu or ""):
        if not parca.startswith("-"):
            kalan.append(parca)
            continue
        terim = " ".join(parca.lstrip("-").strip('"').split())
        if terim:
            haric[terim] = None
    return " ".join(kalan), tuple(haric)


def _alan(kayit: dict, ad: str) -> str | None:
    """Yanıt alanı tek satır dize olarak; boş ya da beklenmeyen türde ise None."""
    deger = kayit.get(ad)
    if _tam_mi(deger):
        return str(deger)
    return " ".join(deger.split()) or None if isinstance(deger, str) else None


def _numara(kayit: dict, ad: str) -> str | None:
    deger = _alan(kayit, ad)
    return deger if deger and _R_NUMARA.fullmatch(deger) else None


def _gun(iso: str | None) -> str | None:
    """"2099-03-04…" -> "04.03.2099"; takvimde olmayan gün None."""
    m = _R_ISO_GUN.match(iso or "")
    try:
        gun = _dt.date.fromisoformat(m.group(1)) if m else None
    except ValueError:
        return None
    return f"{gun.day:02d}.{gun.month:02d}.{gun.year:04d}" if gun else None


def _kayittan_oge(kayit, tur: str, sira: int) -> AramaOgesi | None:
    """Yanıttaki kaydın yalnız künye alanlarından öğe; kimliği geçersizse None."""
    if not isinstance(kayit, dict) or not isinstance(kayit.get("id"), str):
        return None
    kimlik = f"{AYM_TUR_ONEK[tur]}:{kayit['id'].lower()}"
    if aym_kimlik_coz(kimlik) is None:
        return None
    mahkeme, esas, karar, basvuru = "Anayasa Mahkemesi", None, None, None
    if tur == "aym_bb":
        mahkeme = " ".join(filter(None, (mahkeme, _alan(kayit, "kararVerenBirimLabel"))))
        basvuru = _numara(kayit, "basvuruNo")
        sonuc = _alan(kayit, "kararTuruBasvuruSonucuLabel")
    else:
        esas, karar = _numara(kayit, "esasNo"), _numara(kayit, "kararNo")
        sonuc = _alan(kayit, "kararTuruDosyaSonucuLabel")
    tarih = _gun(_alan(kayit, "kararTarihi"))
    uyarilar = [kunye_makullugu(Kunye(mahkeme, esas, karar, tarih, tur, None, basvuru))]
    ham_tarih = kayit.get("kararTarihi")
    if tarih is None and ham_tarih is not None and str(ham_tarih).strip():
        uyarilar.append("karar tarihi çözülemedi")
    return AramaOgesi(kimlik=kimlik, mahkeme_turu=tur, mahkeme=mahkeme, esas_no=esas, karar_no=karar, karar_tarihi=tarih,
                      sunucu_sirasi=sira, karar_turu=sonuc, kaynak=KAYNAK_AYM, basvuru_no=basvuru,
                      kunye_uyarisi="; ".join(filter(None, uyarilar)) or None)


def _kunye_sozlugu(o: AramaOgesi) -> dict:
    return {ad: getattr(o, ad) for ad in _KUNYE_ALANLARI}


def _kanonik(karar_kimligi: str) -> str:
    """Bellek ve önbellek anahtarı: uuid büyük harfle yazılsa da aynı karar."""
    return karar_kimligi.lower() if aym_kimlik_coz(karar_kimligi) else karar_kimligi


# ------------------------------------------------------------------ istemci
class AnayasaIstemcisi:
    """AYM araması ve karar metni. Bedesten'den ayrı erişim nesnesi (ayrı hız sınırı ve engel kaydı) kullanır."""

    def __init__(self, onbellek: Onbellek | None = None, *, bekleme: float = ag.VARSAYILAN_BEKLEME, tasiyici=None,
                 saat=time.time, uyu=time.sleep, zaman_asimi: float = ag.ZAMAN_ASIMI, onbellek_kullan: bool = True):
        self.onbellek = onbellek
        self.tasiyici = tasiyici
        self.saat = saat
        self.onbellek_kullan = bool(onbellek_kullan)
        self._erisim = ag.Erisim("aym", onbellek, bekleme=bekleme, saat=saat, uyu=uyu, zaman_asimi=zaman_asimi,
                                 tasiyici=self._tasi if tasiyici else None)
        self._kunyeler: dict[str, dict] = {}

    def _tasi(self, yontem, url, govde, basliklar, zaman_asimi):
        """Erisim'in taşıyıcı imzasını yöntemsiz karar taşıyıcısına uyarlar."""
        return self.tasiyici(url, govde, basliklar, zaman_asimi)

    @property
    def istek_sayisi(self) -> int:
        return self._erisim.istek_sayisi

    # --- önbellek (disk hatası işi durdurmaz) ---
    def _oku(self, tur: str, anahtar: str, omur: float) -> dict | None:
        if self.onbellek is None or not self.onbellek_kullan:
            return None
        try:
            return self.onbellek.oku(tur, anahtar, omur)
        except OSError:
            return None

    def _yaz(self, tur: str, anahtar: str, veri: dict) -> None:
        if self.onbellek is None or not self.onbellek_kullan:
            return
        try:
            self.onbellek.yaz(tur, anahtar, veri)
        except OSError:
            pass

    # --- istek ---
    def _sor(self, istek: dict) -> dict:
        """Tek POST; yanıtın kök sözlüğü (`data` listesi kesin var). Engel belirtisinde kaynak kapatılır."""
        govde = json.dumps(istek, ensure_ascii=False).encode("utf-8")
        durum, basliklar, icerik = self._erisim.istek("POST", UC, govde, dict(_BASLIKLAR))
        self._erisim.durum_denetle(durum, basliklar)
        icerik = bytes(icerik).removeprefix(b"\xef\xbb\xbf")
        html_mi = "html" in str(basliklar.get("content-type", "")).lower() or icerik.lstrip().startswith(b"<")
        kok = None
        if html_mi:
            captcha = captcha_izi_var(bayt_metin(icerik))
        else:
            try:
                kok = json.loads(icerik)
            except (ValueError, RecursionError):
                pass
            # Karar metni (`data`) dışarıda: metindeki sözcükler engel sayılmasın.
            captcha = isinstance(kok, dict) and captcha_json_mi(
                json.dumps({ad: v for ad, v in kok.items() if ad != "data"}, ensure_ascii=False))
        if captcha:
            neden = "doğrulama gerekiyor (CAPTCHA; çözülmez, aşılmaz)"
        elif html_mi:
            neden = "JSON yerine HTML yanıt (engel ya da bakım sayfası olabilir)"
        elif not isinstance(kok, dict) or not isinstance(kok.get("data"), list):
            neden = "beklenmeyen yanıt şeması (AYM)"
        else:
            return kok
        raise self._erisim.engelle(neden, 200)

    # --- arama ---
    def _sakli_liste(self, anahtar: str) -> tuple[tuple[AramaOgesi, ...], int | None, str] | None:
        kayit = self._oku("arama", anahtar, OMUR_ARAMA)
        if kayit is None:
            return None
        try:
            ogeler = tuple(AramaOgesi(**o) for o in kayit["ogeler"])
            toplam, alinma = kayit["toplam"], str(kayit["alinma"])
        except (KeyError, TypeError):
            return None                                  # başka sürümün ya da bozuk kayıt: ağa gidilir
        if not all(isinstance(o.kimlik, str) for o in ogeler):
            return None
        return ogeler, toplam if _tam_mi(toplam) else None, alinma

    def arama(self, sorgu, tur="aym_bb", sayfa=1, *, sayfa_boyu=VARSAYILAN_SAYFA_BOYU, siralama="alaka_tarih",
              tarih_bas: _dt.date | None = None, tarih_bit: _dt.date | None = None) -> AramaSonucu:
        """Tek istekle arar; öğeler sunucu sırasıyla ve yalnız künyeyle döner. `siralama` yalnız sonuca yazılır. Tarih
        aralığı (uçlar dahil) gelen sayfaya yerelde uygulanır; tarihi bilinmeyen öğe tutulur."""
        if not isinstance(tur, str) or tur not in AYM_TURLERI:
            raise SorguReddedildi(f"bilinmeyen AYM türü (geçerli türler: {', '.join(AYM_TURLERI)}); istek atılmadı")
        if not isinstance(sorgu, str) or not sorgu.strip():
            raise SorguReddedildi("sorgu boş ya da metin değil; istek atılmadı")
        sorgu = sorgu.strip()
        if not harf_rakam_var(sorgu):
            raise SorguReddedildi("sorguda harf ya da rakam yok; istek atılmadı")
        if len(sorgu) > EN_COK_SORGU:
            raise SorguReddedildi(f"sorgu çok uzun (en çok {EN_COK_SORGU} karakter); istek atılmadı")
        gonderilen, haric = haric_ayir(sorgu)
        if not harf_rakam_var(gonderilen):
            raise SorguReddedildi("sorguda yalnız hariç tutulan terim var; istek atılmadı")
        if not _tam_mi(sayfa) or sayfa < 1:
            raise SorguReddedildi("sayfa 1 ya da daha büyük tamsayı olmalı; istek atılmadı")
        if not _tam_mi(sayfa_boyu) or not 1 <= sayfa_boyu <= EN_COK_SAYFA_BOYU:
            raise SorguReddedildi(f"sayfa boyu 1 ile {EN_COK_SAYFA_BOYU} arasında tamsayı olmalı; istek atılmadı")

        istek = {"kararTipi": AYM_TURLERI[tur], "query": gonderilen, "page": sayfa, "size": sayfa_boyu}
        anahtar = ozet("aym-arama", istek)
        sakli = self._sakli_liste(anahtar)
        if sakli is not None:
            ogeler, toplam, alinma = sakli
        else:
            kok = self._sor(istek)
            adaylar = (_kayittan_oge(k, tur, sira)
                       for sira, k in enumerate(kok["data"], start=(sayfa - 1) * sayfa_boyu + 1))
            ogeler = tuple(o for o in adaylar if o is not None)
            toplam = kok.get("total") if _tam_mi(kok.get("total")) and kok["total"] >= 0 else None
            alinma = zaman_iso(self.saat())
            self._yaz("arama", anahtar, {"ogeler": [dict(vars(o)) for o in ogeler], "toplam": toplam, "alinma": alinma})

        secilen = []
        for o in ogeler:
            self._kunyeler[o.kimlik] = _kunye_sozlugu(o)
            if sakli is None:
                self._yaz("kunye", ozet("kunye", o.kimlik), self._kunyeler[o.kimlik])
            gun = _ogenin_tarihi(o.karar_tarihi)
            if gun is None or (tarih_bas or gun) <= gun <= (tarih_bit or gun):
                secilen.append(o)
        return AramaSonucu(tuple(secilen), toplam, sayfa, sayfa_boyu, siralama, alinma, sakli is not None,
                           kaynak=KAYNAK_AYM, haric_yerel=haric)

    # --- karar metni ---
    def _metin_kaydi(self, karar_kimligi: str) -> dict | None:
        """Metnin geçerli önbellek kaydı (okunamayan kısa metnin kaydı da geçerlidir)."""
        kayit = self._oku("karar", ozet("aym-karar", _kanonik(karar_kimligi)), OMUR_KARAR)
        gecerli = kayit is not None and "metin" in kayit and isinstance(kayit["metin"], (str, type(None)))
        return kayit if gecerli else None

    def getir(self, karar_kimligi) -> KararMetni:
        """Kararın tam metni (düz metin). Metin yoksa `metin=None` ve `neden` dolu döner."""
        cozulen = aym_kimlik_coz(karar_kimligi)
        if cozulen is None:
            raise SorguReddedildi("AYM karar kimliği geçersiz (beklenen: aym-bb:<uuid> ya da aym-nd:<uuid>); istek atılmadı")
        tip, uuid = cozulen
        kayit = self._metin_kaydi(karar_kimligi)
        if kayit is not None:
            return KararMetni(karar_kimligi, kayit["metin"], "text/html", str(kayit.get("alinma") or ""), True,
                              str(kayit.get("neden") or ""), kaynak=KAYNAK_AYM)

        veri = self._sor({"kararTipi": tip, "id": uuid, "page": 1, "size": 1})["data"]
        alinma = zaman_iso(self.saat())
        oge = _kayittan_oge(veri[0], _TIP_TUR[tip], 1) if veri else None
        icerik = veri[0].get("icerik") if oge is not None else None
        eksik = None                                     # içerik sonradan gelebilir: bu iki durum önbelleğe yazılmaz
        if oge is None or oge.kimlik != _kanonik(karar_kimligi):
            eksik = "kaynak bu kimlikle karar döndürmedi"
        elif not isinstance(icerik, str) or not icerik.strip():
            eksik = "kaynak karar içeriği döndürmedi"
        if eksik:
            return KararMetni(karar_kimligi, None, None, alinma, False, eksik, kaynak=KAYNAK_AYM)

        metin, neden = html_metne(icerik), ""
        if len(metin) < EN_KISA_METIN:
            metin, neden = None, "karar metni boş ya da çok kısa"
        else:
            # Aramada görülmemiş kararın künyesi de bilinsin; diske de yazılır ki metin önbellekten dönünce kaybolmasın.
            kunye = self._kunyeler.setdefault(oge.kimlik, _kunye_sozlugu(oge))
            self._yaz("kunye", ozet("kunye", oge.kimlik), kunye)
        self._yaz("karar", ozet("aym-karar", oge.kimlik), {"metin": metin, "neden": neden, "alinma": alinma})
        return KararMetni(karar_kimligi, metin, "text/html", alinma, False, neden, kaynak=KAYNAK_AYM)

    def metin_onbellekte(self, karar_kimligi) -> bool:
        """`getir` ağa gitmeden dönebilir mi."""
        return aym_kimlik_coz(karar_kimligi) is not None and self._metin_kaydi(karar_kimligi) is not None

    # --- künye ---
    def kunye(self, karar_kimligi) -> Kunye | None:
        """Aramada ya da metin okurken görülmüş kararın künyesi (bellek, yoksa disk). Ağa gitmez."""
        if not isinstance(karar_kimligi, str) or not karar_kimligi:
            return None
        kimlik = _kanonik(karar_kimligi)
        veri = self._kunyeler.get(kimlik) or self._oku("kunye", ozet("kunye", kimlik), OMUR_KUNYE)
        return Kunye(**{ad: _alan(veri, ad) for ad in _KUNYE_ALANLARI}) if isinstance(veri, dict) else None
