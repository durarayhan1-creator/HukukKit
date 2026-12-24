"""Kart modeli: bir kararın künyesi, bağlantısı ve DURUMU. Ağ erişimi yoktur.

EN ÖNEMLİ KURAL: durum OKUNDU yalnız TAM METİN alınmış VE künye o metinle UYUŞUYORSA verilir.
Kuşkuda YALNIZ_KÜNYE. Kartta metnin kendisi saklanmaz.
"""
from __future__ import annotations

import datetime as _dt
import re
import unicodedata

from hukukkit.daire import kunye_adi
from hukukkit.karar.tipler import AramaOgesi, Durum, KararMetni, Kart, Kunye, kaynak_adi, resmi_link
from hukukkit.harf import tr_kucuk

EN_AZ_METIN = 200           # karakter; altı tam metin sayılmaz
BASLIK_UZUNLUGU = 3000      # daire adı metnin yalnız başında aranır
KUNYE_BILINMIYOR = "künye bilinmiyor"

EN_ESKI_YIL = 1900
_AYLAR = ("ocak", "şubat", "mart", "nisan", "mayıs", "haziran",
          "temmuz", "ağustos", "eylül", "ekim", "kasım", "aralık")
_R_NUMARA = re.compile(r"\s*(\d{4})\s*/\s*(\d+)\s*")
_R_NUMARA_DAIRELI = re.compile(r"\s*(\d{4})\s*/\s*\d{1,3}\s*[-–]\s*(\d+)\s*")   # HGK yazımı: "2012/3-320"
_R_TARIH = re.compile(r"\s*(\d{1,2})\.(\d{1,2})\.(\d{4})\s*")
_R_PARCA = re.compile(r"\d+|[^\W\d_]{3,}")
_KURUM_ONEKLERI = ("yargıtay", "danıştay")      # künyedeki kurum öneki; karar metninin başında bulunmayabilir


def _katla(s: str) -> str:
    return tr_kucuk(unicodedata.normalize("NFC", s))


def _dolu(s: str | None) -> str | None:
    """Boş ya da yalnız boşluk olan alan yok sayılır."""
    if s is None:
        return None
    s = " ".join(str(s).split())
    return s or None


def kunye_al(oge: AramaOgesi) -> Kunye:
    """Arama öğesinden künye."""
    return Kunye(mahkeme=oge.mahkeme, esas_no=oge.esas_no, karar_no=oge.karar_no,
                 karar_tarihi=oge.karar_tarihi, mahkeme_turu=oge.mahkeme_turu, kesinlesme=oge.kesinlesme,
                 basvuru_no=oge.basvuru_no)


# ------------------------------------------------------------------ künye makullük denetimi
def bugun() -> _dt.date:
    """Gelecek tarih denetiminin dayanağı (testte yamalanır)."""
    return _dt.date.today()


def tarih_coz(tarih: str | None) -> _dt.date | None:
    """"GG.AA.YYYY" -> date; çözülemezse None."""
    m = _R_TARIH.fullmatch(tarih or "")
    if not m:
        return None
    try:
        return _dt.date(int(m.group(3)), int(m.group(2)), int(m.group(1)))
    except ValueError:
        return None


def _yil(numara: str | None) -> int | None:
    """"YYYY/N" ya da daire ekli "YYYY/D-N" (HGK) -> YYYY; çözülemezse None."""
    m = _R_NUMARA.fullmatch(numara or "") or _R_NUMARA_DAIRELI.fullmatch(numara or "")
    return int(m.group(1)) if m else None


def iso_yerel_gun(iso: str | None) -> set[_dt.date] | None:
    """Kaynağın ISO zaman damgası (yerel gece yarısının UTC karşılığı) -> olası Türkiye yerel günleri (UTC+2 ya da +3).
    Çözülemezse None."""
    if not isinstance(iso, str) or not iso.strip():
        return None
    ham = iso.strip().replace("Z", "+00:00")
    try:
        an = _dt.datetime.fromisoformat(ham)
    except ValueError:
        return None
    if an.tzinfo is None:
        return {an.date()}
    utc = an.astimezone(_dt.timezone.utc).replace(tzinfo=None)
    return {(utc + _dt.timedelta(hours=h)).date() for h in (2, 3)}


def kunye_makullugu(kunye: Kunye | None, iso: str | None = None, simdi: _dt.date | None = None) -> str | None:
    """Künye tarihinin makullüğü. Sorun yoksa None; varsa bulguların "; " ile birleşimi.
    Denetimler: tarih çözülüyor mu, gelecekte mi, EN_ESKI_YIL'dan önce mi, karar no yılı tarihin yılıyla aynı mı,
    karar yılı esas (ya da başvuru) yılından küçük mü; `iso` verilirse kaynağın ISO tarihi ile GG.AA.YYYY tutarlı mı."""
    if kunye is None:
        return None
    bulgular: list[str] = []
    ham = _dolu(kunye.karar_tarihi)
    gun = tarih_coz(ham) if ham else None
    if ham and gun is None:
        bulgular.append(f"karar tarihi çözülemedi ({ham[:20]})")
    if gun is not None:
        if gun > (simdi or bugun()):
            bulgular.append(f"karar tarihi gelecekte ({ham})")
        if gun.year < EN_ESKI_YIL:
            bulgular.append(f"karar tarihi {EN_ESKI_YIL}'den önce ({ham})")
    karar_yili, esas_yili = _yil(_dolu(kunye.karar_no)), _yil(_dolu(kunye.esas_no) or _dolu(kunye.basvuru_no))
    if gun is not None and karar_yili is not None and karar_yili != gun.year:
        bulgular.append(f"karar no yılı ({karar_yili}) karar tarihinin yılıyla ({gun.year}) aynı değil")
    son_yil = karar_yili if karar_yili is not None else (gun.year if gun is not None else None)
    if son_yil is not None and esas_yili is not None and son_yil < esas_yili:
        bulgular.append(f"karar yılı ({son_yil}) esas/başvuru yılından ({esas_yili}) küçük")
    if iso is not None and gun is not None:
        gunler = iso_yerel_gun(iso)
        if gunler is None:
            bulgular.append("kaynağın ISO karar tarihi çözülemedi")
        elif gun not in gunler:
            bulgular.append(f"kaynağın iki tarih alanı uyuşmuyor (ISO {str(iso)[:30]} / {ham})")
    return "; ".join(bulgular) or None


def _birlestir_uyari(*uyarilar: str | None) -> str | None:
    parcalar: list[str] = []
    for u in uyarilar:
        for p in (u or "").split("; "):
            if p and p not in parcalar:
                parcalar.append(p)
    return "; ".join(parcalar) or None


def kunye_metni(kunye: Kunye | None) -> str:
    """Sabit atıf biçimi: "<mahkeme>, E. YYYY/N, K. YYYY/N, GG.AA.YYYY". Eksik alan atlanır.
    AYM bireysel başvuruda: "Anayasa Mahkemesi <birim>, B. No: YYYY/N, GG.AA.YYYY"."""
    if kunye is None:
        return KUNYE_BILINMIYOR
    parcalar: list[str] = []
    mahkeme = kunye_adi(kunye.mahkeme_turu, _dolu(kunye.mahkeme))     # yalnız gösterim; ham alan değişmez
    if mahkeme:
        parcalar.append(mahkeme)
    esas, karar, tarih = _dolu(kunye.esas_no), _dolu(kunye.karar_no), _dolu(kunye.karar_tarihi)
    basvuru = _dolu(kunye.basvuru_no)
    if basvuru:
        parcalar.append(f"B. No: {basvuru}")
    if esas:
        parcalar.append(f"E. {esas}")
    if karar:
        parcalar.append(f"K. {karar}")
    if tarih:
        parcalar.append(tarih)
    return ", ".join(parcalar) if parcalar else KUNYE_BILINMIYOR


def _numara_var(numara: str, metin: str) -> bool:
    """"YYYY/N" metinde geçiyor mu? Daire ekli "YYYY/3-N" yazımı da kabul edilir; rakam sınırı korunur."""
    m = _R_NUMARA.fullmatch(numara)
    if not m:
        return False
    yil, sira = m.group(1), str(int(m.group(2)))
    # Son ek: "YYYY/N-M" yazımında sıra no M'dir; N aranıyorsa eşleşmez ("YYYY/N-YYYY/M" aralığı ise eşleşir).
    desen = (rf"(?<!\d){yil}\s*/\s*(?:\d{{1,3}}\s*[-–]\s*)?0*{sira}(?!\d)"
             r"(?!\s*[-–]\s*\d+(?![\d/]))")
    return re.search(desen, metin) is not None


def _tarih_var(tarih: str, metin: str, katli: str) -> bool:
    """"GG.AA.YYYY" metinde bilinen yazımlardan biriyle geçiyor mu?"""
    m = _R_TARIH.fullmatch(tarih)
    if not m:
        return False
    gun, ay, yil = int(m.group(1)), int(m.group(2)), m.group(3)
    if not (1 <= gun <= 31 and 1 <= ay <= 12):
        return False
    sayisal = rf"(?<!\d)0?{gun}\s*([./-])\s*0?{ay}\s*\1\s*{yil}(?!\d)"
    if re.search(sayisal, metin):
        return True
    adli = rf"(?<!\d)0?{gun}\s+{_AYLAR[ay - 1]}\s+{yil}(?!\d)"
    return re.search(adli, katli) is not None


def _mahkeme_var(mahkeme: str, katli_bas: str) -> bool:
    """Adın anlamlı parçaları (rakamlar, en az 3 harfli sözcükler) metnin başında geçiyor mu?"""
    parcalar = _R_PARCA.findall(_katla(mahkeme))
    if not parcalar:
        return False        # karşılaştırılacak parça yok: kuşkuda doğrulanmamış say
    for p in parcalar:
        if p.isdigit():
            if not re.search(rf"(?<!\d){p}(?!\d)", katli_bas):
                return False
        elif p == "yargıtay" and p not in katli_bas:
            # UYAP Emsal metni "3. Hukuk Dairesi" ile başlar, "Yargıtay" yazmaz: YALNIZ Yargıtay önekinin yokluğu
            # uyuşmazlık değildir; metin başka bir kurumun adını taşıyorsa uyuşmaz. Danıştay öneki gevşetilmez
            # (kurum adı yokluğu Danıştay künyesini Yargıtay "3. Hukuk Dairesi" metniyle eşleştirmesin).
            if any(d in katli_bas for d in _KURUM_ONEKLERI if d != p):
                return False
        elif p not in katli_bas:
            return False
    return True


def _say(adlar: list[str]) -> str:
    return adlar[0] if len(adlar) == 1 else ", ".join(adlar[:-1]) + " ve " + adlar[-1]


def kunye_metinle_uyum(kunye: Kunye | None, metin: str | None) -> tuple[bool, str]:
    """Künyede bulunan HER alan metinde bulunuyorsa (True, gerekçe); değilse (False, gerekçe)."""
    if not metin or len(metin) < EN_AZ_METIN:
        return False, "tam metin alınamadı ya da metin çok kısa"
    esas = _dolu(kunye.esas_no) if kunye else None
    karar = _dolu(kunye.karar_no) if kunye else None
    basvuru = _dolu(kunye.basvuru_no) if kunye else None
    if kunye is None or (not esas and not karar and not basvuru):
        return False, "künyede esas ve karar numarası yok; metinle karşılaştırılamadı"
    metin = unicodedata.normalize("NFC", metin)
    katli = tr_kucuk(metin)
    tarih, mahkeme = _dolu(kunye.karar_tarihi), _dolu(kunye.mahkeme)
    bulunan: list[str] = []
    eksik: list[str] = []

    def isle(ad: str, var: bool) -> None:
        (bulunan if var else eksik).append(ad)

    if basvuru:
        isle("başvuru no", _numara_var(basvuru, metin))
    if esas:
        isle("esas no", _numara_var(esas, metin))
    if karar:
        isle("karar no", _numara_var(karar, metin))
    if tarih:
        isle("tarih", _tarih_var(tarih, metin, katli))
    if mahkeme:
        isle("daire", _mahkeme_var(mahkeme, katli[:BASLIK_UZUNLUGU]))
    if eksik:
        return False, f"{_say(eksik)} metinde bulunamadı"
    return True, f"{_say(bulunan)} metinde bulundu"


def oge_alanlari(oge: AramaOgesi | None) -> dict:
    """Arama öğesinden karta geçen arama bilgileri (alaka sırası, kademe, gönderilen sorgu, kaynak)."""
    if oge is None:
        return {}
    return {"alaka_sirasi": oge.alaka_sirasi if oge.alaka_sirasi is not None else oge.sunucu_sirasi,
            "bulma_kademesi": oge.kademe, "gonderilen_sorgu": oge.gonderilen_sorgu, "kaynak": oge.kaynak,
            "pencere": oge.pencere, "pencere_alaka_sirasi": oge.sunucu_sirasi if oge.pencere else None,
            "kaynak_sayfa": oge.kaynak_sayfa, "alaka_sinifi": oge.alaka_sinifi, "alaka_gecis": oge.alaka_gecis,
            "alaka_notu": oge.alaka_notu, "yenilik_gecisi": oge.yenilik, "kademe_no": oge.kademe_no,
            "kademe": _kademe_basligi(oge.kademe_no), "daire_turu": oge.daire_turu,
            "karsi_gorus": oge.karsi_gorus}


def _kademe_basligi(no: int | None) -> str | None:
    if no is None:
        return None
    from .kademe import baslik
    return baslik(no)


def kart_kunyeden(oge: AramaOgesi, alinma_zamani: str,
                  neden: str = "tam metin istenmedi; yalnız arama sonucundaki künye") -> Kart:
    """Metin okunmadan, yalnız arama sonucundaki künyeden kart (durum YALNIZ_KÜNYE)."""
    kunye = kunye_al(oge)
    return Kart(kunye=kunye, durum=Durum.YALNIZ_KUNYE, durum_nedeni=neden, alinma_zamani=alinma_zamani,
                kimlik=oge.kimlik, resmi_link=resmi_link(oge.kimlik), neden_bu_sonuc=oge.neden,
                kunye_uyarisi=_birlestir_uyari(oge.kunye_uyarisi, kunye_makullugu(kunye)), **oge_alanlari(oge))


def kart_metinden(kunye: Kunye | None, karar: KararMetni, neden_bu_sonuc: str = "", *,
                  oge: AramaOgesi | None = None, kunye_uyarisi: str | None = None) -> Kart:
    """Alınan karar metnine göre kart. OKUNDU yalnız metin tam, künye metinle uyumlu VE künye makullük denetiminden
    geçmişse (tarih gelecekte değil, numara yılları tutarlı …); aksi YALNIZ_KÜNYE."""
    bilinmiyor = kunye is None
    if kunye is None:
        kunye = Kunye(None, None, None, None)
    uyari = _birlestir_uyari(kunye_uyarisi, oge.kunye_uyarisi if oge else None,
                             None if bilinmiyor else kunye_makullugu(kunye))
    if karar.metin is None:
        durum, neden = Durum.YALNIZ_KUNYE, (karar.neden or "karar metni okunamadı")
    else:
        uyum, gerekce = kunye_metinle_uyum(kunye, karar.metin)
        if uyum and uyari:
            durum, neden = Durum.YALNIZ_KUNYE, f"metin alındı, künye metinle uyuştu ama künye makul değil: {uyari}"
        elif uyum:
            durum, neden = Durum.OKUNDU, f"tam metin alındı; {gerekce}"
        else:
            durum, neden = Durum.YALNIZ_KUNYE, f"metin alındı ama künye doğrulanamadı: {gerekce}"
            if bilinmiyor:
                neden = f"{KUNYE_BILINMIYOR}: {neden}"
    ek = oge_alanlari(oge)
    ek["kaynak"] = karar.kaynak
    return Kart(kunye=kunye, durum=durum, durum_nedeni=neden, alinma_zamani=karar.alinma_zamani,
                kimlik=karar.kimlik, resmi_link=resmi_link(karar.kimlik),
                neden_bu_sonuc=neden_bu_sonuc, kunye_uyarisi=uyari, **ek)


def kart_hatadan(kunye: Kunye | None, kimlik: str | None, hata: Exception, alinma_zamani: str,
                 neden_bu_sonuc: str = "", *, oge: AramaOgesi | None = None) -> Kart:
    """Kaynağa erişilemediğinde kart (durum ERİŞİLEMEDİ)."""
    kunye = kunye if kunye is not None else Kunye(None, None, None, None)
    uyari = _birlestir_uyari(oge.kunye_uyarisi if oge else None, kunye_makullugu(kunye))
    ek = oge_alanlari(oge)
    ek.setdefault("kaynak", kaynak_adi(kimlik))
    return Kart(kunye=kunye, durum=Durum.ERISILEMEDI,
                durum_nedeni=str(hata) or type(hata).__name__, alinma_zamani=alinma_zamani,
                kimlik=kimlik, resmi_link=resmi_link(kimlik), neden_bu_sonuc=neden_bu_sonuc, kunye_uyarisi=uyari, **ek)
