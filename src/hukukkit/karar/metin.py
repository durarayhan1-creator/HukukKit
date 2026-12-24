"""Karar içeriğini çözme ve HTML'den temiz düz metin çıkarma. Yalnız standart kütüphane; ağ erişimi yok."""
from __future__ import annotations

import base64
import binascii
import html as _html
import re
import unicodedata
from html.parser import HTMLParser

# İçeriği tümüyle atılan etiketler.
_ATILAN = {"script", "style", "head"}
# Paragraf düzeyi: önünde ve ardında boş satır.
_PARAGRAF = {"p", "h1", "h2", "h3", "h4", "h5", "h6", "table", "ul", "ol", "dl", "blockquote", "pre", "hr"}
# Satır düzeyi: önünde ve ardında satır sonu.
_SATIR = {"div", "tr", "li", "dt", "dd", "section", "article", "header", "footer", "main", "nav", "aside",
          "address", "figure", "figcaption", "form", "fieldset", "caption", "thead", "tbody", "tfoot", "center",
          "title", "body", "html"}
_HUCRE = {"td", "th"}

_SIFIR_GENISLIK = dict.fromkeys(map(ord, "​‌‍⁠﻿­"))
_OZEL_BOSLUK = dict.fromkeys(map(ord, "            "
                                      "  　"), " ")
_SATIR_SONU = re.compile(r"\r\n?|[\u0085  \x0b\x0c]")
_BOSLUK = re.compile(r"[ \t]+")
_HER_BOSLUK = re.compile(r"\s+")
_ETIKET_VAR = re.compile(r"<[A-Za-z/!?]")


def icerik_bayt(b64: str) -> bytes:
    """Base64 kodlu içeriği bayta çevirir. Boşluk ve satır sonları yok sayılır; bozuksa ValueError."""
    if not isinstance(b64, str):
        raise ValueError("içerik çözülemedi: Base64 dize bekleniyordu")
    sikisik = _HER_BOSLUK.sub("", b64)
    if len(sikisik) % 4 in (2, 3) and not sikisik.endswith("="):
        sikisik += "=" * (4 - len(sikisik) % 4)          # eksik dolgu tamamlanır
    try:
        return base64.b64decode(sikisik, validate=True)
    except (binascii.Error, ValueError):
        raise ValueError("içerik çözülemedi: geçersiz Base64") from None


def _pypdf_cikar(ham: bytes) -> str:
    import io

    from pypdf import PdfReader
    okuyucu = PdfReader(io.BytesIO(ham))
    return "\n\n".join((sayfa.extract_text() or "") for sayfa in okuyucu.pages)


def pdf_metne(ham: bytes, cikarici=None) -> tuple[str | None, str]:
    """PDF baytlarını düz metne çevirir: (metin ya da None, neden). Hata yükseltmez; okunamazsa metin None ve neden dolu.
    `cikarici` yalnız test içindir (bayt -> metin); verilmezse pypdf kullanılır."""
    if not ham.startswith(b"%PDF"):
        return None, "PDF içeriği beklenen imzayla başlamıyor (%PDF)"
    try:
        metin = (cikarici or _pypdf_cikar)(ham)
    except ImportError:
        return None, "PDF okuyucu (pypdf) kurulu değil"
    except Exception as hata:  # noqa: BLE001  — bozuk PDF: nedeni türüyle bildirilir, ayrıntı yazılmaz
        return None, f"PDF metne çevrilemedi ({type(hata).__name__})"
    if not isinstance(metin, str):
        return None, "PDF metne çevrilemedi (beklenmeyen çıktı)"
    metin = "\n".join(_BOSLUK.sub(" ", s).strip() for s in metin.translate(_SIFIR_GENISLIK).splitlines())
    metin = re.sub(r"\n{3,}", "\n\n", metin).strip()
    if not metin:
        return None, "PDF'ten metin çıkmadı (taranmış görüntü olabilir)"
    return metin, ""


def icerik_coz(b64: str) -> str:
    """Base64 kodlu UTF-8 içeriği dizeye çevirir. Boşluk ve satır sonları yok sayılır; bozuksa ValueError."""
    ham = icerik_bayt(b64)
    try:
        return ham.decode("utf-8")
    except UnicodeDecodeError:
        raise ValueError("içerik çözülemedi: UTF-8 değil") from None


class _Ayiklayici(HTMLParser):
    """Etiketleri atar; blok etiketlerinde satır/paragraf sonu, hücre aralarında boşluk üretir."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parcalar: list[str] = []
        self._atla: dict[str, int] = {}
        self._kirilma = 0            # bekleyen kırılma: 0 yok, 1 satır sonu, 2 boş satır
        self._pre = 0

    def _kir(self, duzey: int) -> None:
        self._kirilma = max(self._kirilma, duzey)

    def handle_starttag(self, tag: str, attrs) -> None:
        if tag in _ATILAN:
            self._atla[tag] = self._atla.get(tag, 0) + 1
            return
        if tag == "body":
            self._atla.pop("head", None)                  # kapanmamış <head> gövdeyi yutmasın
        if self._atla:
            return
        if tag == "br":
            self._kirilma = min(2, self._kirilma + 1)
        elif tag in _PARAGRAF:
            self._kir(2)
            if tag == "pre":
                self._pre += 1
        elif tag in _SATIR:
            self._kir(1)
        elif tag in _HUCRE:
            self.parcalar.append(" ")

    def handle_startendtag(self, tag: str, attrs) -> None:
        if tag in _ATILAN:
            return                                        # <script/> gibi kendini kapatan etiket içerik atlatmaz
        self.handle_starttag(tag, attrs)
        if tag == "pre":
            self._pre = max(0, self._pre - 1)

    def handle_endtag(self, tag: str) -> None:
        if tag in _ATILAN:
            if self._atla.get(tag):
                self._atla[tag] -= 1
                if not self._atla[tag]:
                    del self._atla[tag]
            return
        if self._atla:
            return
        if tag in _PARAGRAF:
            self._kir(2)
            if tag == "pre":
                self._pre = max(0, self._pre - 1)
        elif tag in _SATIR:
            self._kir(1)
        elif tag in _HUCRE:
            self.parcalar.append(" ")

    def handle_data(self, data: str) -> None:
        if self._atla or not data:
            return
        if not self._pre:
            data = _HER_BOSLUK.sub(" ", data)             # HTML'de kaynak satır sonu boşluktur
            if not data.strip():
                self.parcalar.append(" ")
                return
        if self._kirilma:
            self.parcalar.append("\n" * self._kirilma)
            self._kirilma = 0
        self.parcalar.append(data)


def _duzle(metin: str) -> str:
    metin = unicodedata.normalize("NFC", metin)
    metin = metin.translate(_SIFIR_GENISLIK).translate(_OZEL_BOSLUK)
    metin = _SATIR_SONU.sub("\n", metin)
    satirlar: list[str] = []
    for satir in metin.split("\n"):
        satir = _BOSLUK.sub(" ", satir).strip()
        if satir or (satirlar and satirlar[-1]):
            satirlar.append(satir)
    return "\n".join(satirlar).strip()


def html_metne(html: str) -> str:
    """HTML'i temiz düz metne çevirir (script/style/head atılır, varlıklar çözülür, boşluklar sadeleşir, NFC).
    Etiketsiz düz metinde satır sonları korunur. Bozuk ya da kapanışı eksik HTML'de hata vermez."""
    if not isinstance(html, str):
        raise TypeError("html_metne dize bekler")
    if not _ETIKET_VAR.search(html):
        return _duzle(_html.unescape(html))
    ayiklayici = _Ayiklayici()
    try:
        ayiklayici.feed(html)
        ayiklayici.close()
    except Exception:                                     # ayrıştırıcı hatasında o ana dek toplanan metinle yetinilir
        pass
    return _duzle("".join(ayiklayici.parcalar))
