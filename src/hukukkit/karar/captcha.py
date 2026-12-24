"""Yanıtta doğrulama (CAPTCHA) isteği var mı? Yalnız algılama: çözme, aşma ve ağ erişimi yoktur.

Sözcüğün geçmesi yetmez (karar metinleri de "captcha" diyebilir); yapısal iz aranır. HTML izleri `html.parser` ile,
JSON izleri "anahtar: değer" desenleriyle bulunur. ag.py geç içe aktardığı için bu modül proje modülü içe aktarmaz."""
from __future__ import annotations

import re
from html.parser import HTMLParser

_KUTU_SINIFLARI = frozenset({"g-recaptcha", "h-captcha", "cf-turnstile", "captcha"})
_BAYRAK_KIMLIGI = "isdisplaycaptcha"
_ICERIKSIZ_ETIKETLER = frozenset({"input", "meta", "img", "br", "hr", "link"})
_ON_ELEME = ("captcha", "sitekey", "turnstile")      # her iz bunlardan birini içerir; yoksa ayrıştırmaya gerek yok

_R_WIDGET_CAGRISI = re.compile(r"\bgrecaptcha\s*\.\s*(?:render|execute)\s*\(", re.I)
_R_BAYRAK_ALANI = re.compile(r"""(["'])isDisplayCaptcha\1\s*:\s*(?:true\b|(["'])\s*true\s*\2)""", re.I)
_R_ZAMAN_ASIMI_ALANI = re.compile(r"""(["'])detailMessage\1\s*:\s*(["'])\s*reCaptchaTimeout\s*\2""", re.I)
_R_HATA_ALANI = re.compile(r'"FMTE"\s*:\s*"((?:\\.|[^"\\])*)"', re.I | re.S)


class _IzArayici(HTMLParser):
    """Sayfadaki etiketleri gezer; ilk doğrulama izinde `bulundu` True olur."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.bulundu = False
        self._betik: list[str] | None = None         # açık <script> içeriği
        self._bayrak: tuple[str, list[str]] | None = None     # (etiket adı, metin) isDisplayCaptcha kimlikli etiket

    def handle_starttag(self, tag, attrs) -> None:
        self._bayrak_kapat(None)
        for ad, deger in attrs:
            deger = (deger or "").lower()
            if ad == "data-sitekey" or (ad == "class" and not _KUTU_SINIFLARI.isdisjoint(deger.split())):
                self.bulundu = True
            elif ad == "id" and deger.strip() == _BAYRAK_KIMLIGI and tag not in _ICERIKSIZ_ETIKETLER:
                self._bayrak = (tag, [])
        if tag == "script":
            self._betik = []

    def handle_endtag(self, tag) -> None:
        self._bayrak_kapat(tag)
        if tag == "script" and self._betik is not None:
            if _R_WIDGET_CAGRISI.search("".join(self._betik)):
                self.bulundu = True
            self._betik = None

    def handle_data(self, data) -> None:
        if self._betik is not None:
            self._betik.append(data)
        if self._bayrak is not None:
            self._bayrak[1].append(data)

    def bitir(self) -> None:
        self.close()
        self._bayrak_kapat(None)

    def _bayrak_kapat(self, biten: str | None) -> None:
        """Bayrak etiketinin ilk dolu metnini değerlendirir; metin henüz boşsa etiketin kendisi kapanana dek bekler."""
        if self._bayrak is None:
            return
        etiket, parcalar = self._bayrak
        metin = "".join(parcalar).strip().lower()
        if metin == "true":
            self.bulundu = True
        if metin or biten == etiket:
            self._bayrak = None


def _alan_izi(metin: str) -> bool:
    """Sayfada ve JSON'da ortak izler: isDisplayCaptcha doğru ya da FMTE değerinde DisplayCaptcha."""
    return (_R_BAYRAK_ALANI.search(metin) is not None
            or any("displaycaptcha" in deger.lower() for deger in _R_HATA_ALANI.findall(metin)))


def captcha_izi_var(govde: str) -> bool:
    """HTML (ya da HTML yerine gelen JSON) gövdesi doğrulama istiyor mu."""
    if not isinstance(govde, str) or not govde:
        return False
    kucuk = govde.lower()
    if not any(iz in kucuk for iz in _ON_ELEME):
        return False
    if _alan_izi(govde) or _R_ZAMAN_ASIMI_ALANI.search(govde):
        return True
    arayici = _IzArayici()
    try:
        arayici.feed(govde.replace("<![", "< ["))    # bozuk işaretli bölüm ayrıştırıcıyı durdurmasın
        arayici.bitir()
    except (AssertionError, ValueError):
        pass                                         # bozuk HTML: o ana dek bulunan geçerlidir
    return arayici.bulundu


def captcha_json_mi(govde: str) -> bool:
    """JSON metni (hata zarfı) doğrulama istiyor mu."""
    if not isinstance(govde, str) or not govde:
        return False
    return "recaptchatimeout" in govde.lower() or _alan_izi(govde)


def bayt_metin(icerik: bytes) -> str:
    """Baytları UTF-8 metne çevirir; bozuk bayt U+FFFD olur, boş girdi ""."""
    return bytes(icerik).decode("utf-8", errors="replace") if icerik else ""
