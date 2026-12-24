"""karar_ara `kol` parametresi: hukuk | ceza | idare | vergi | otomatik. Kol kaynak seçimini belirler; dava türü kaynak
ELEMEZ (yalnız sınıflamada ve isteğe bağlı sorgu zenginleştirmesinde kullanılır). Ağ erişimi yoktur.

Otomatik sınıflama: sözlükteki (kol_sozlugu.json; tek dosya, kolay genişletilir, sabit daire numarası içermez) usul
kanunu işaretleri 3, dava türü sözcükleri 1 puan; en yüksek puanlı kol tekse o kol seçilir (idare ile vergi aynı
kaynakları kullandığından aralarındaki eşitlik belirsizlik sayılmaz). Puan yoksa ya da eşitlik varsa kol belirsizdir:
bütün kolların kaynakları aranır, kartta "kol belirsiz, tümü arandı" yazılır (durup sorulmaz).

Kol -> kaynak:
  hukuk : Bedesten Yargıtay (hukuk daireleri, HGK, İBBGK), istinaf (BAM hukuk) ve KYB (kanun yararına bozma), UYAP Emsal,
          Yargıtay Karar Arama, AYM
  ceza  : Bedesten Yargıtay (ceza daireleri, CGK, İBBGK) ve KYB, UYAP Emsal (BAM ceza), Yargıtay Karar Arama, AYM
  KYB kararları kademe 3'te "KYB" etiketiyle görünür (daire.daire_turu); `mahkeme=kyb` seçimi ayrıca geçerlidir.
  idare, vergi : Bedesten Danıştay, Danıştay Karar Arama, UYAP Emsal (BİM, idare/vergi mahkemeleri), AYM
Yerel (birinci derece) kararlar varsayılan olarak aranmaz ve listede yer almaz; yalnız `yerel=True` iken.
Kol dışı daire kararı künyeden belirlenir (hukukkit.daire.daire_turu) ve elenir; tür belirsiz künye elenmez.
"""
from __future__ import annotations

import functools
import json
from dataclasses import dataclass, field
from pathlib import Path

from ..daire import YEREL, daire_turu
from .hatalar import SorguReddedildi

KOLLAR = ("hukuk", "ceza", "idare", "vergi", "otomatik")
SOZLUK_YOLU = Path(__file__).with_name("kol_sozlugu.json")
BELIRSIZ = "belirsiz"
_USUL_PUAN, _DAVA_PUAN = 3, 1
_AILE = {"hukuk": "hukuk", "ceza": "ceza", "idare": "idari", "vergi": "idari"}
# Kolun kabul ettiği daire kolları (daire.daire_turu); None: tür belirsiz (elenmez).
_UYUMLU = {"hukuk": {"hukuk", "adli", "aym", None}, "ceza": {"ceza", "adli", "aym", None},
           "idari": {"idari", "aym", None}}
_KAYNAK = {
    "hukuk": ("yargitay", "istinaf", "kyb", "uyap_emsal", "yargitay_site", "aym_bb", "aym_norm"),
    "ceza": ("yargitay", "kyb", "uyap_emsal", "yargitay_site", "aym_bb", "aym_norm"),
    "idare": ("danistay", "danistay_ka", "uyap_emsal", "aym_bb", "aym_norm"),
    "vergi": ("danistay", "danistay_ka", "uyap_emsal", "aym_bb", "aym_norm"),
    BELIRSIZ: ("yargitay", "istinaf", "kyb", "danistay", "uyap_emsal", "yargitay_site", "danistay_ka", "aym_bb", "aym_norm"),
}

# Yan kaynaklar: kolun ana mahkemesi olmayan listeler. Birden çok sorguda yalnız İLK sorguyla aranır (karar.arama):
# sonraki sorgular aynı konunun başka yazımlarıdır ve ana mahkemede aranır (yan listeler az kart getirir).
_YAN = {"hukuk": ("aym_bb", "aym_norm"), "ceza": ("aym_bb", "aym_norm"),
        "idare": ("uyap_emsal", "aym_bb", "aym_norm"), "vergi": ("uyap_emsal", "aym_bb", "aym_norm")}


def yan_kaynaklar(karar: "KolKarari") -> frozenset:
    """Kolun yan kaynak türleri; kol belirsizse boş. Sorguda AYM işareti varsa AYM yan kaynak sayılmaz."""
    return frozenset(t for t in _YAN.get(karar.kol, ()) if not (karar.aym_isareti and t.startswith("aym_")))


# Tamamlama sırası: kaynak türü ERİŞİLEMEDİ olunca sırayla denenecek kaynak türleri (ilk öğe türün kendisidir).
# Yargıtay: önce Bedesten, hata verirse Yargıtay Karar Arama; Danıştay: önce Bedesten, sonra Danıştay Karar Arama;
# istinaf ve yerel: UYAP Emsal. Bağlama karar.arama'dadır (yedek kaynak kol listesinde olmasa da aranır).
TAMAMLAMA: dict[str, tuple[str, ...]] = {
    "yargitay": ("yargitay", "yargitay_site"),
    "danistay": ("danistay", "danistay_ka"),
    "istinaf": ("uyap_emsal",),
    "yerel": ("uyap_emsal",),
}


def tamamlayicilar(tur: str) -> tuple[str, ...]:
    """`tur` hata verince sırayla denenecek yedek kaynak türleri (türün kendisi hariç); bilinmeyen tür -> ()."""
    if not isinstance(tur, str):
        return ()
    return tuple(t for t in TAMAMLAMA.get(tur, ()) if t != tur)


@functools.lru_cache(maxsize=1)
def sozluk() -> dict:
    """Sınıflama sözlüğü (kol_sozlugu.json)."""
    return json.loads(SOZLUK_YOLU.read_text(encoding="utf-8"))


@dataclass(frozen=True)
class KolKarari:
    istenen: str                    # kullanıcının verdiği değer (otomatik dahil)
    kol: str                        # hukuk | ceza | idare | vergi | belirsiz
    yontem: str                     # "verildi" | "otomatik"
    puanlar: dict = field(default_factory=dict)
    isaretler: dict = field(default_factory=dict)   # kol -> sorguda bulunan terimler
    aym_isareti: tuple = ()

    @property
    def belirsiz(self) -> bool:
        return self.kol == BELIRSIZ

    @property
    def aile(self) -> str | None:
        return _AILE.get(self.kol)

    def notu(self) -> str:
        if self.yontem == "verildi":
            return f"kol: {self.kol} (verildi)"
        if self.belirsiz:
            puan = ", ".join(f"{k} {v}" for k, v in self.puanlar.items() if v) or "işaret yok"
            return f"kol belirsiz, tümü arandı (otomatik sınıflama: {puan})"
        isaret = ", ".join(self.isaretler.get(self.kol, ()))
        return f"kol: {self.kol} (otomatik; işaretler: {isaret})"

    def sozluk(self) -> dict:
        return {"istenen": self.istenen, "kol": self.kol, "yontem": self.yontem, "puanlar": dict(self.puanlar),
                "isaretler": {k: list(v) for k, v in self.isaretler.items()}, "aym_isareti": list(self.aym_isareti),
                "not": self.notu()}


def kol_denetle(kol) -> str:
    from ..daire import sade
    if kol is None:
        return "otomatik"
    if not isinstance(kol, str) or sade(kol) not in KOLLAR:          # Türkçe büyük harf: "VERGİ", "İdare"
        raise SorguReddedildi(f"kol {', '.join(KOLLAR)} değerlerinden biri olmalı; istek atılmadı")
    return sade(kol)


def _gecenler(terimler: list[str], metin: str) -> list[str]:
    """Sorguda geçen sözlük terimleri (çekim eki yaklaşımı: karar.siralama terim deseni)."""
    from .siralama import _terim_kur, terim_gecisleri
    if not metin.strip():
        return []
    sayilar = terim_gecisleri(terimler, metin)
    return [t for t in terimler if sayilar.get(_terim_kur(t).metin)]


def siniflandir(sorgular: list[str], kol: str = "otomatik") -> KolKarari:
    """Kol kararı: verilen kol aynen; otomatikte sözlüğe göre sınıflama (bkz. modül belgesi)."""
    kol = kol_denetle(kol)
    metin = " ".join(s for s in sorgular if s)
    s = sozluk()
    aym = tuple(_gecenler(list(s.get("aym", ())), metin))
    if kol != "otomatik":
        return KolKarari(kol, kol, "verildi", aym_isareti=aym)
    puanlar: dict[str, int] = {}
    isaretler: dict[str, list[str]] = {}
    for k in ("hukuk", "ceza", "idare", "vergi"):
        usul = _gecenler(list(s.get("usul", {}).get(k, ())), metin)
        dava = _gecenler(list(s.get("dava_turu", {}).get(k, ())), metin)
        puanlar[k] = _USUL_PUAN * len(usul) + _DAVA_PUAN * len(dava)
        if usul or dava:
            isaretler[k] = usul + dava
    sirali = sorted(puanlar.items(), key=lambda kv: -kv[1])
    (bir, p1), (iki, p2) = sirali[0], sirali[1]
    if p1 > 0 and (p1 > p2 or {bir, iki} == {"idare", "vergi"}):
        secilen = bir if p1 > p2 else "idare"
        return KolKarari("otomatik", secilen, "otomatik", puanlar, isaretler, aym)
    return KolKarari("otomatik", BELIRSIZ, "otomatik", puanlar, isaretler, aym)


def kaynaklar(karar: KolKarari, yerel: bool = False) -> list[str]:
    """Kolun mahkeme kodları (karar.istemci.kaynaklari_coz girdisi). yerel=True: Bedesten yerel türü de eklenir."""
    liste = list(_KAYNAK[karar.kol])
    if yerel and karar.kol in ("hukuk", BELIRSIZ):
        liste.insert(liste.index("uyap_emsal"), "yerel")
    return liste


def ele(ogeler, karar: KolKarari | None, yerel: bool = False):
    """(kalan öğeler, elenen kol dışı sayısı, elenen yerel sayısı). Kol dışı: künyeden belirlenen daire kolu kolla
    uyumsuz (kol belirsizse eleme yok). Yerel (birinci derece) karar yerel=False iken elenir. Tür belirsiz elenmez."""
    kalan, kol_disi, yerel_sayi = [], 0, 0
    uyumlu = _UYUMLU.get(karar.aile) if karar is not None and not karar.belirsiz else None
    for o in ogeler:
        tur = daire_turu(o.mahkeme_turu, o.mahkeme)
        if tur.kademe == YEREL and not yerel:
            yerel_sayi += 1
            continue
        if uyumlu is not None and tur.kol not in uyumlu:
            kol_disi += 1
            continue
        kalan.append(o)
    return kalan, kol_disi, yerel_sayi


def karsi_terimler(karar: KolKarari) -> list[str]:
    """Karşı görüş sorgusunun terimleri (sözlük; kol başına en çok iki)."""
    tablo = sozluk().get("karsi_gorus", {})
    return list(tablo.get(karar.kol) or tablo.get(BELIRSIZ) or ())[:2]


def zenginlestir(sorgular: list[str], en_cok: int) -> list[str]:
    """Sözlükteki zenginleştirme anahtarı sorguda geçerse değerleri ek sorgu olarak eklenir (en çok `en_cok` sorgu)."""
    from ..daire import sade
    tablo = sozluk().get("zenginlestirme", {})
    sonuc = list(sorgular)
    for s in sorgular:
        for anahtar, ekler in tablo.items():
            if sade(anahtar) in sade(s):
                for e in ekler:
                    if e not in sonuc and len(sonuc) < en_cok:
                        sonuc.append(e)
    return sonuc
