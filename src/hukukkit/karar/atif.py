"""Kartlardan atıf listesi: kaynak linkleri bloğu ve okunamayan/doğrulanamayan kayıtlar eki. Ağ erişimi yoktur.

Karar kartları (`Kart`) ve mevzuat kartları (`hukukkit.mevzuat.MevzuatKarti`) aynı listede, giriş sırasıyla yazılır.
JSON'da karar kartı `"tur": "karar"`, mevzuat kartı `"tur": "mevzuat"` taşır (`kart_sozlukten`)."""
from __future__ import annotations

from typing import Iterable, NamedTuple

from hukukkit.karar.kart import kunye_metni
from hukukkit.karar.tipler import Durum, Kart

BASLIK_KAYNAK = "## KAYNAK LİNKLERİ (doğrulama için)"
BASLIK_EK = "## EK: OKUNAMAYAN VEYA DOĞRULANAMAYAN KAYITLAR"
KAYIT_YOK = "- (kayıt yok)"


class AtifListesi(NamedTuple):
    kaynak_linkleri: str
    ek: str

    def metin(self) -> str:
        """İki blok, arada bir boş satır, sonda satır sonu."""
        return f"{self.kaynak_linkleri}\n\n{self.ek}\n"


def _tek_satir(s: str | None) -> str:
    return " ".join(str(s or "").split())


def kart_sozlukten(d: dict):
    """JSON sözlüğünden kart: `"tur": "mevzuat"` ise MevzuatKarti, öteki hâllerde (eski çıktılar dahil) karar Kart'ı."""
    if isinstance(d, dict) and d.get("tur") == "mevzuat":
        from hukukkit.mevzuat.kart import MevzuatKarti
        return MevzuatKarti.sozlukten(d)
    if isinstance(d, dict) and d.get("tur") not in (None, "karar"):
        raise ValueError(f"bilinmeyen kart türü: {d.get('tur')!r}")
    return Kart.sozlukten(d)


def _mevzuat_satirlari(kart) -> tuple[str, str | None]:
    """Mevzuat kartı için (kaynak satırı, ek satırı ya da None).
    Bağlantı: sayfa linki · PDF linki (PDF'te "MADDE N" arayın) · Resmî Gazete linki."""
    atif = _tek_satir(kart.atif)
    link = _tek_satir(kart.sayfa_linki)
    pdf = _tek_satir(kart.pdf_linki)
    rg = _tek_satir(getattr(kart, "rg_linki", None))
    parcalar = [link] if link else []
    if pdf:
        parcalar.append(f"PDF: {pdf} (PDF'te \"{_tek_satir(kart.madde_etiketi)}\" arayın)")
    if rg:
        parcalar.append(f"RG: {rg}")
    baglanti = " · ".join(parcalar) if link else "doğrulanamadı"
    uyarilar = []
    if getattr(kart, "yol", None) == "PDF":
        uyarilar.append("metin resmî PDF'ten alındı")
    if kart.aym_iptal:
        uyarilar.append("AYM iptal notu var")
    if kart.yururluk_durdurma:
        uyarilar.append("yürürlüğü durdurma notu var")
    if kart.islenemeyen_uyarisi:
        uyarilar.append("işlenemeyen hükümler uyarısı")
    if kart.kaynak == "kullanıcı kaydı, yerel dosya":
        uyarilar.append("kaynak: kullanıcı kaydı, yerel dosya")
    if kart.durum is not Durum.OKUNDU:
        uyarilar.append(f"durum: {kart.durum.value}; bkz. EK")
    satir = f"- {atif} — {baglanti}" + (f" ({'; '.join(uyarilar)})" if uyarilar else "")
    if kart.durum is Durum.OKUNDU:
        return satir, None
    durum = kart.durum.value
    neden = _tek_satir(kart.durum_nedeni) or "neden belirtilmedi"
    ek_satir = f"- {atif} — durum: {durum} — neden: {neden} — {link or 'bağlantı yok'}"
    if kart.yonerge:
        ek_satir += f" — resmî arama: {_tek_satir(kart.arama_linki)} — sayfayı tarayıcıdan kaydedip --dosya ile okutun"
    return satir, ek_satir


def atif_listesi(kartlar: Iterable) -> AtifListesi:
    """Her kart için bir satır; durumu OKUNDU olmayanlar ayrıca ekte nedeniyle yazılır.

    Karar ve mevzuat kartları karışık verilebilir. Aynı kimlik (mevzuatta kimlik + madde) yinelenirse yalnız ilki yazılır
    (kimliği olmayan kartlar ayrı sayılır). Giriş sırası korunur.
    """
    from hukukkit.mevzuat.kart import MevzuatKarti
    kaynak, ek = [BASLIK_KAYNAK], [BASLIK_EK]
    gorulen: set[str] = set()
    for kart in kartlar:
        if isinstance(kart, MevzuatKarti):
            if kart.kimlik is not None:
                anahtar = f"mevzuat:{kart.kimlik}:{kart.madde}"
                if anahtar in gorulen:
                    continue
                gorulen.add(anahtar)
            satir, ek_satir = _mevzuat_satirlari(kart)
            kaynak.append(satir)
            if ek_satir:
                ek.append(ek_satir)
            continue
        if not isinstance(kart, Kart):
            raise TypeError(f"atıf listesi yalnız Kart ya da MevzuatKarti alır; verilen: {type(kart).__name__}")
        if kart.kimlik is not None:
            if kart.kimlik in gorulen:
                continue
            gorulen.add(kart.kimlik)
        kunye = _tek_satir(kunye_metni(kart.kunye))
        link = _tek_satir(kart.resmi_link)
        satir = f"- {kunye} — {link or 'doğrulanamadı'}"
        if kart.durum is not Durum.OKUNDU:
            durum = kart.durum.value
            satir += f" (durum: {durum}; bkz. EK)"
            neden = _tek_satir(kart.durum_nedeni) or "neden belirtilmedi"
            ek.append(f"- {kunye} — durum: {durum} — neden: {neden} — {link or 'bağlantı yok'}")
        kaynak.append(satir)
    for blok in (kaynak, ek):
        if len(blok) == 1:
            blok.append(KAYIT_YOK)
    return AtifListesi("\n".join(kaynak), "\n".join(ek))
