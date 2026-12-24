"""UYAP Emsal ve Danıştay Karar Arama görünümleri.

İki sitenin de arka ucu Bedesten'in "emsal-karar" hizmetidir; istek yalnız oraya, Bedesten istemcisinin "emsal"
kanalından gider (hız sınırı, engel ve yanıt denetimi oradadır). Sitelerin kendi adreslerine istek atılmaz.
Uçta alaka sırası yoktur: her sıralama kipinde karar tarihi azalan istenir. Tarih süzgeci yerelde uygulanır."""
from __future__ import annotations

from dataclasses import replace

from .hatalar import SorguReddedildi
from .istemci import (EN_COK_SAYFA_BOYU, EN_COK_SORGU, VARSAYILAN_SAYFA_BOYU, BedestenIstemcisi, _ogenin_tarihi, _tam_mi,
                      harf_rakam_var)
from .onbellek import OMUR_ARAMA, ozet
from .sorgu import _R_ISLEC_PARCA, _islec_sozcugu, _kucult
from .tipler import (KAYNAK_DANISTAY, KAYNAK_EMSAL, SITE_TURLERI, AramaOgesi, AramaSonucu, KararMetni, Kunye,
                     site_kimlik_coz, zaman_iso)

__all__ = ["DanistayIstemcisi", "EmsalIstemcisi", "KAYNAK_DANISTAY", "KAYNAK_EMSAL", "kelime_listeleri"]

ARAMA_UCU = "/getEmsalKarar"
METIN_UCU = "/getDocContent"
_KARAR_TARIHI_ALANI = 2          # sortFieldKod


def kelime_listeleri(sorgu: str) -> dict[str, list[str]]:
    """Sorguyu ucun üç sözcük listesine dağıtır. Tırnaklı ifade tırnağıyla tek öğedir (tırnaksız çok sözcüklü öğe
    sunucuda süzgeçsiz aramaya döner). Yinelenen terim bir kez yazılır."""
    parcalar = [(isaret, govde, _islec_sozcugu(isaret, govde)) for isaret, govde in _R_ISLEC_PARCA.findall(sorgu or "")]
    islecler = {islec for *_, islec in parcalar if islec}
    isaretsiz_hedef = "andKelimeler" if islecler and "OR" not in islecler else "orKelimeler"
    listeler: dict[str, dict[str, str]] = {"andKelimeler": {}, "orKelimeler": {}, "notKelimeler": {}}
    onceki_islec = None
    for isaret, govde, islec in parcalar:
        if islec:
            onceki_islec = islec
            continue
        terim = " ".join(govde.strip('"').split())
        if not terim.strip("+-"):            # boş tırnak ya da tek başına işaret terim değildir
            continue
        if govde.startswith('"'):
            terim = f'"{terim}"'
        if isaret == "-" or onceki_islec == "NOT":
            hedef = "notKelimeler"
        else:
            hedef = "andKelimeler" if isaret else isaretsiz_hedef
        listeler[hedef].setdefault(_kucult(terim), terim)
        onceki_islec = None
    return {ad: list(terimler.values()) for ad, terimler in listeler.items()}


class EmsalKararIstemcisi:
    """İki görünümün ortak tabanı. Durum tutmaz; erişim, önbellek ve künyeler verilen Bedesten istemcisindedir."""

    TUR = ""
    TUR_LISTESI: tuple[str, ...] = ()
    GORUNEN_AD = ""

    def __init__(self, bedesten: BedestenIstemcisi):
        self.bedesten = bedesten
        self.onek, self.kaynak = SITE_TURLERI[self.TUR]

    @property
    def saat(self):
        return self.bedesten.saat

    @property
    def istek_sayisi(self) -> int:
        """Hep 0: istekler Bedesten istemcisinde sayılır (iki kez toplanmasın)."""
        return 0

    @property
    def _erisim(self):
        return self.bedesten._erisim_emsal

    # --- arama ---
    def _istek_verisi(self, sorgu, sayfa, sayfa_boyu) -> dict:
        """Argümanları denetler ve isteğin `data` alanını kurar."""
        if not isinstance(sorgu, str) or not sorgu.strip():
            raise SorguReddedildi("sorgu boş ya da metin değil; istek atılmadı")
        sorgu = sorgu.strip()
        if not harf_rakam_var(sorgu):
            raise SorguReddedildi("sorguda harf ya da rakam yok; istek atılmadı")
        if len(sorgu) > EN_COK_SORGU:
            raise SorguReddedildi(f"sorgu çok uzun (en çok {EN_COK_SORGU} karakter); istek atılmadı")
        if not _tam_mi(sayfa) or sayfa < 1:
            raise SorguReddedildi("sayfa 1 ya da daha büyük tamsayı olmalı; istek atılmadı")
        if not _tam_mi(sayfa_boyu) or not 1 <= sayfa_boyu <= EN_COK_SAYFA_BOYU:
            raise SorguReddedildi(f"sayfa boyu 1 ile {EN_COK_SAYFA_BOYU} arasında tamsayı olmalı; istek atılmadı")
        listeler = kelime_listeleri(sorgu)
        if not listeler["andKelimeler"] and not listeler["orKelimeler"]:
            raise SorguReddedildi("sorguda yalnız hariç tutulan terim var; istek atılmadı")
        veri = {**listeler, "itemTypeList": list(self.TUR_LISTESI), "pageSize": sayfa_boyu,
                "sortFieldKod": _KARAR_TARIHI_ALANI, "sortDirection": "DESC"}
        if sayfa > 1:
            veri["pageNumber"] = sayfa
        return veri

    def _sakli_liste(self, anahtar: str) -> tuple[tuple[AramaOgesi, ...], int | None, str] | None:
        """Önbellekteki (öğeler, toplam, alınma); yoksa ya da biçimi bozuksa None."""
        kayit = self.bedesten._onbellekten("arama", anahtar, OMUR_ARAMA)
        if kayit is None:
            return None
        try:
            ogeler = tuple(AramaOgesi(**o) for o in kayit["ogeler"])
            toplam, alinma = kayit["toplam"], str(kayit["alinma"])
        except (KeyError, TypeError):
            return None
        if not all(isinstance(o.kimlik, str) for o in ogeler):
            return None
        return ogeler, toplam if _tam_mi(toplam) else None, alinma

    def _gorunum_ogesi(self, o: AramaOgesi) -> AramaOgesi:
        return replace(o, kimlik=f"{self.onek}:{o.kimlik}", kaynak=self.kaynak, mahkeme_turu=o.mahkeme_turu or self.TUR)

    def arama(self, sorgu, sayfa=1, *, sayfa_boyu=VARSAYILAN_SAYFA_BOYU, siralama="alaka_tarih", tarih_bas=None,
              tarih_bit=None) -> AramaSonucu:
        """Tek istekle arar; öğeler karar tarihi azalan sırayla ve yalnız künyeyle döner. Tarih aralığı (uçlar dahil)
        gelen sayfaya yerelde uygulanır; önbellekte süzülmemiş liste durur."""
        b = self.bedesten
        veri = self._istek_verisi(sorgu, sayfa, sayfa_boyu)
        anahtar = ozet("emsal-karar-arama", veri)
        sakli = self._sakli_liste(anahtar)
        if sakli is not None:
            ogeler, toplam, alinma = sakli
        else:
            yanit = b._istek(ARAMA_UCU, veri, sayfalama=False, uygulama=False, kanal="emsal")
            ogeler = tuple(self._gorunum_ogesi(o)
                           for o in b._ogeleri_ayristir(yanit, sayfa, sayfa_boyu, None, None, kanal="emsal"))
            toplam = yanit.get("total") if _tam_mi(yanit.get("total")) else None
            alinma = zaman_iso(b.saat())
            b._onbellege("arama", anahtar, {"ogeler": [dict(vars(o)) for o in ogeler], "toplam": toplam,
                                            "alinma": alinma})
        for o in ogeler:
            kunye = b._kunyeler[o.kimlik] = b._kunye_sozlugu(o)
            if sakli is None:
                b._onbellege("kunye", ozet("kunye", o.kimlik), kunye)
                b._numaraya_yaz(o)

        def aralikta(o: AramaOgesi) -> bool:
            gun = _ogenin_tarihi(o.karar_tarihi)
            return gun is None or ((tarih_bas is None or gun >= tarih_bas) and (tarih_bit is None or gun <= tarih_bit))

        return AramaSonucu(tuple(filter(aralikta, ogeler)), toplam, sayfa, sayfa_boyu, siralama, alinma,
                           sakli is not None, kaynak=self.kaynak)

    # --- karar metni ve künye ---
    def getir(self, karar_kimligi) -> KararMetni:
        """Karar metni (getDocContent). Kimlik bu görünümün önekini taşımalıdır."""
        cozulen = site_kimlik_coz(karar_kimligi)         # kimlik parçasının biçimini de denetler
        if cozulen is None or cozulen[0] != self.TUR:
            raise SorguReddedildi(f"{self.GORUNEN_AD} karar kimliği geçersiz ({self.onek}:<id>); istek atılmadı")
        return self.bedesten.metin_getir(karar_kimligi, cozulen[1], METIN_UCU, uygulama=False, kaynak=self.kaynak,
                                         kanal="emsal")

    def kunye(self, karar_kimligi) -> Kunye | None:
        return self.bedesten.kunye(karar_kimligi)

    def metin_onbellekte(self, karar_kimligi) -> bool:
        return self.bedesten.metin_onbellekte(karar_kimligi)


class EmsalIstemcisi(EmsalKararIstemcisi):
    """UYAP Emsal: ilk derece, istinaf, KYB ve Uyuşmazlık Mahkemesi kararları."""

    TUR = "uyap_emsal"
    TUR_LISTESI = ("YERELHUKUK", "ISTINAFHUKUK", "KYB", "UYUSMAZLIK")
    GORUNEN_AD = "UYAP Emsal"


class DanistayIstemcisi(EmsalKararIstemcisi):
    """Danıştay Karar Arama: Danıştay kararları."""

    TUR = "danistay_ka"
    TUR_LISTESI = ("DANISTAYKARAR",)
    GORUNEN_AD = "Danıştay Karar Arama"
