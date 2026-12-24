"""Kullanıcının tarayıcıdan kaydettiği mevzuat.gov.tr sayfasını AĞSIZ okur. Yalnız standart kütüphane.

mevzuat.gov.tr tarayıcı dışı istemcilere yanıt vermeyebilir; bu durumda kullanıcı sayfayı tarayıcıda açıp kaydeder ve
`--dosya` ile okutur. Desteklenen kayıt biçimleri:
- tam metin çerçevesinin (`MevzuatFihristDetayIframe`) kendisi, "Yalnız HTML";
- tam sayfa (`mevzuat?MevzuatNo=…`): çerçeve içeriği dosyada yoksa açıkça söylenir; tek dosya HTML araçlarının
  `<iframe srcdoc="…">` içine gömdüğü içerik okunur;
- MHTML (`.mhtml`/`.mht`, çok parçalı MIME) ve Safari `.webarchive` (ikili plist): HTML parçaları ayrı ayrı denenir.
Hangi parçanın kullanıldığı ve neyin bulunamadığı `notlar` alanında yazılır. Dosya yolu ve adı karta yazılmaz.

İzinli klasörden güvenli okuma (`KokluYol`, MCP sunucusunun `dosya` parametresi): yol bir kez denetlenip sonra yeniden
yolla açılmaz. Klasör bir dizin tanıtıcısıyla açılır; her bileşen bir öncekinin tanıtıcısına göre (`dir_fd`) ve bağ
izlenmeden (`O_NOFOLLOW`) açılır. Açılan dosyanın tanıtıcısı üzerinden (`fstat`) sıradan dosya ve tek adlı (sert bağ yok)
olduğu, platform izin veriyorsa (macOS `F_GETPATH`, Linux `/proc/self/fd`) gerçek yolunun klasörün altında kaldığı yeniden
denetlenir; okuma aynı tanıtıcıdan yapılır. `O_NOFOLLOW` ya da `dir_fd` olmayan platformda (ör. Windows) güvenli okuma
yapılmaz, istek reddedilir.
Sınırlar: izinli klasörün kendi yolu (ayardaki yol) açılırken yeniden çözülür; klasörün üst dizinlerini değiştirebilen bir
süreç klasörü başka yere yönlendirebilir. Tanıtıcıdan gerçek yol alınamayan platformda (macOS ve `/proc`lu Linux dışı) dosya
açıldıktan SONRA ara klasörün klasör dışına taşınması fark edilmez; okunan yine açılış anında klasörün altında olan dosyadır. Dosya açıldıktan sonra içeriğini (aynı dosyaya yazarak) değiştiren bir süreç
okunan içeriği değiştirebilir; bu, klasör altında kalan aynı dosyadır.
"""
from __future__ import annotations

import email
import email.policy
import errno
import hashlib
import html as _html
import os
import plistlib
import re
import stat
import sys
import urllib.parse
from dataclasses import dataclass
from pathlib import Path

from .ayristir import ayristir, html_coz
from .tipler import Belge, Kimlik

EN_BUYUK_DOSYA = 64 * 1024 * 1024
_R_SRCDOC = re.compile(r"""<iframe\b[^>]*?\bsrcdoc\s*=\s*(?:"([^"]*)"|'([^']*)')""", re.I | re.S)
_R_ADRES = re.compile(r"(?:/mevzuat\?|MevzuatFihristDetayIframe\?)([^\"'\s<>]{10,300})", re.I)


class YerelDosyaHatasi(ValueError):
    """Yerel dosya okunamadı ya da biçimi tanınmadı. Ağ hatası değildir."""


@dataclass(frozen=True)
class YerelSayfa:
    belge: Belge
    bicim: str                          # ör. "HTML (tam metin çerçevesi)", "MHTML", "webarchive"
    notlar: tuple[str, ...]             # hangi parça kullanıldı, ne bulunamadı
    sayfa_kimligi: Kimlik | None        # dosyadaki adres parametrelerinden (MevzuatTur/Tertip/No); yoksa None
    ozet: str                           # dosya içeriğinin sha256 özetinin ilk 16 hanesi (ad/yol değil)


def _adres_kimligi(metinler: list[str]) -> Kimlik | None:
    for metin in metinler:
        for m in _R_ADRES.finditer(_html.unescape(metin)):
            q = urllib.parse.parse_qs(m.group(1))
            try:
                tur, tertip, no = (int(q[a][0]) for a in ("MevzuatTur", "MevzuatTertip", "MevzuatNo"))
            except (KeyError, ValueError, IndexError):
                continue
            return Kimlik(tur, tertip, no)
    return None


def _mhtml_parcalari(veri: bytes) -> list[tuple[str, str]]:
    ileti = email.message_from_bytes(veri, policy=email.policy.default)
    parcalar = []
    for i, parca in enumerate(ileti.walk()):
        if parca.get_content_type() == "text/html":
            try:
                icerik = parca.get_content()
            except (LookupError, ValueError):
                icerik = html_coz(parca.get_payload(decode=True) or b"")
            konum = parca.get("Content-Location", "") or ""
            parcalar.append((f"MHTML parçası {i}" + (" (tam metin çerçevesi)" if "FihristDetayIframe" in konum else ""),
                             icerik if isinstance(icerik, str) else html_coz(icerik)))
    return parcalar


def _webarchive_parcalari(veri: bytes) -> list[tuple[str, str]]:
    try:
        kok = plistlib.loads(veri)
    except (plistlib.InvalidFileException, ValueError, OverflowError, TypeError, RecursionError) as hata:
        raise YerelDosyaHatasi(f"webarchive okunamadı ({type(hata).__name__})") from None
    parcalar: list[tuple[str, str]] = []

    def gez(arsiv, ad):
        if not isinstance(arsiv, dict):
            return
        ana = arsiv.get("WebMainResource") or {}
        veri_ = ana.get("WebResourceData") if isinstance(ana, dict) else None
        if isinstance(veri_, (bytes, bytearray)):
            parcalar.append((ad, html_coz(bytes(veri_))))
        altlar = arsiv.get("WebSubframeArchives")
        for j, alt in enumerate(altlar if isinstance(altlar, list) else []):
            gez(alt, f"webarchive alt çerçeve {j + 1}")

    try:
        gez(kok, "webarchive ana sayfa")
    except RecursionError:                      # kendine başvuran arşiv
        raise YerelDosyaHatasi("webarchive okunamadı (RecursionError)") from None
    return parcalar


# ------------------------------------------------------------------ izinli klasörden güvenli okuma
GUVENLI_ACMA = (hasattr(os, "O_NOFOLLOW") and hasattr(os, "O_DIRECTORY") and os.open in os.supports_dir_fd)
_BAG_YOK = getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_CLOEXEC", 0)
_BUYUK = f"dosya çok büyük (en çok {EN_BUYUK_DOSYA // (1024 * 1024)} MB)"
# Yalnız test içindir: kanca(asama) "acmadan_once" (klasör tanıtıcısı alındıktan sonra, bileşenler açılmadan önce),
# "ara_acildi" (her ara klasör tanıtıcısından sonra) ve "actiktan_sonra" (dosya tanıtıcısı alındıktan sonra, denetim ve
# okumadan önce) aşamalarında çağrılır.
_kanca = None


@dataclass(frozen=True)
class KokluYol:
    """İzinli klasör (`kok`, çözülmüş mutlak yol) ve altındaki göreli yol bileşenleri. `dosya_oku` bunu alınca dosyayı
    `guvenli_oku` ile açar. Bileşenlerde '', '.', '..', ayırıcı ve NUL bulunamaz (oluştururken denetlenir)."""
    kok: Path
    parcalar: tuple[str, ...]

    def __post_init__(self):
        ayiricilar = {os.sep, os.altsep} - {None}
        if not self.parcalar or any(not isinstance(p, str) or p in ("", ".", "..") or "\x00" in p
                                    or any(a in p for a in ayiricilar) for p in self.parcalar):
            raise YerelDosyaHatasi("dosya yolu geçersiz")


def _kancayi_cagir(asama: str) -> None:
    if _kanca is not None:
        _kanca(asama)


def _tanitici_yolu(fd: int) -> str | None:
    """Açık tanıtıcının gösterdiği dosyanın gerçek yolu; platform desteklemiyorsa None."""
    if sys.platform == "darwin":
        import fcntl
        if hasattr(fcntl, "F_GETPATH"):
            ham = fcntl.fcntl(fd, fcntl.F_GETPATH, bytes(1024))
            return os.fsdecode(ham.split(b"\x00", 1)[0])
        return None
    vekil = f"/proc/self/fd/{fd}"
    if sys.platform.startswith("linux") and os.path.exists(vekil):
        return os.readlink(vekil)
    return None


def _acma_hatasi(hata: OSError) -> YerelDosyaHatasi:
    if hata.errno in (errno.ELOOP, errno.EMLINK, errno.ENOTDIR):     # EMLINK: bazı BSD'lerde O_NOFOLLOW sonucu
        return YerelDosyaHatasi("dosya yolunda sembolik bağ ya da klasör olmayan bileşen var; kabul edilmez")
    if hata.errno == errno.ENOENT:
        return YerelDosyaHatasi("dosya bulunamadı")
    return YerelDosyaHatasi(f"dosya okunamadı ({type(hata).__name__})")


def guvenli_oku(yol: KokluYol) -> bytes:
    """`yol.kok` altındaki dosyayı bağ izlemeden açar, tanıtıcı üzerinden denetler ve o tanıtıcıdan okur.
    Ret: sembolik bağ (son bileşen ya da ara klasör), klasör olmayan ara bileşen, sıradan olmayan dosya (FIFO, aygıt,
    klasör), birden çok adı olan dosya (sert bağ), gerçek yolu klasör dışında görünen dosya, sınırı aşan boyut.
    İletilere yol yazılmaz."""
    if not GUVENLI_ACMA:
        raise YerelDosyaHatasi("bu platformda bağ izlemeden açma (O_NOFOLLOW, dir_fd) yok; dosya güvenli okunamaz")
    acik: list[int] = []
    try:
        try:
            dizin = os.open(yol.kok, os.O_RDONLY | os.O_DIRECTORY | _BAG_YOK)
        except OSError:
            raise YerelDosyaHatasi("izinli klasör açılamadı") from None
        acik.append(dizin)
        _kancayi_cagir("acmadan_once")
        try:
            for ara in yol.parcalar[:-1]:
                dizin = os.open(ara, os.O_RDONLY | os.O_DIRECTORY | _BAG_YOK, dir_fd=dizin)
                acik.append(dizin)
                _kancayi_cagir("ara_acildi")
            # O_NONBLOCK: FIFO açılırken beklemesin (aşağıda S_ISREG ile reddedilir).
            fd = os.open(yol.parcalar[-1], os.O_RDONLY | _BAG_YOK | getattr(os, "O_NONBLOCK", 0), dir_fd=dizin)
        except OSError as hata:
            raise _acma_hatasi(hata) from None
        acik.append(fd)
        _kancayi_cagir("actiktan_sonra")
        durum = os.fstat(fd)
        if not stat.S_ISREG(durum.st_mode):
            raise YerelDosyaHatasi("dosya sıradan bir dosya değil")
        if durum.st_nlink != 1:
            raise YerelDosyaHatasi("dosya sert bağlı ya da silinmiş (ad sayısı 1 değil); kabul edilmez")
        gercek = _tanitici_yolu(fd)
        if gercek is not None:
            # Kökün yolu da tanıtıcıdan alınır: iki yol aynı çekirdek yazımıyla gelir (harf duyarsız dosya sisteminde
            # ayardaki yolun harf farkı yanlış ret üretmesin).
            kok_gercek = os.path.realpath(_tanitici_yolu(acik[0]) or yol.kok)
            try:
                icinde = os.path.commonpath([os.path.realpath(gercek), kok_gercek]) == kok_gercek
            except ValueError:
                icinde = False
            if not icinde:
                raise YerelDosyaHatasi("dosya izinli klasörün dışında; kabul edilmez")
        if durum.st_size > EN_BUYUK_DOSYA:
            raise YerelDosyaHatasi(_BUYUK)
        parcalar, toplam = [], 0
        while True:
            parca = os.read(fd, 1024 * 1024)
            if not parca:
                break
            toplam += len(parca)
            if toplam > EN_BUYUK_DOSYA:
                raise YerelDosyaHatasi(_BUYUK)
            parcalar.append(parca)
        return b"".join(parcalar)
    except OSError as hata:
        raise YerelDosyaHatasi(f"dosya okunamadı ({type(hata).__name__})") from None
    finally:
        for t in reversed(acik):
            try:
                os.close(t)
            except OSError:
                pass


def dosya_oku(yol) -> YerelSayfa:
    """Kaydedilmiş sayfayı okur ve en çok madde çıkan HTML parçasını ayrıştırır. Ağa çıkmaz.
    `yol` bir `KokluYol` ise dosya izinli klasörden `guvenli_oku` ile okunur; değilse (komut satırı `--dosya`, kullanıcının
    kendi verdiği yol) doğrudan okunur."""
    if isinstance(yol, KokluYol):
        veri = guvenli_oku(yol)
    else:
        p = Path(yol).expanduser()
        try:
            if p.stat().st_size > EN_BUYUK_DOSYA:
                raise YerelDosyaHatasi(_BUYUK)
            veri = p.read_bytes()
        except OSError as hata:
            raise YerelDosyaHatasi(f"dosya okunamadı ({type(hata).__name__})") from None
    ozet = hashlib.sha256(veri).hexdigest()[:16]
    bas = veri[:4096]
    if veri.startswith(b"bplist00"):
        bicim, parcalar = "webarchive", _webarchive_parcalari(veri)
    elif b"MIME-Version" in bas and b"multipart/related" in bas.lower():
        bicim, parcalar = "MHTML", _mhtml_parcalari(veri)
    else:
        metin = html_coz(veri)
        if "<" not in metin[:4096]:
            raise YerelDosyaHatasi("dosya HTML, MHTML ya da webarchive değil")
        bicim, parcalar = "HTML", [("dosyanın kendisi", metin)]
        for j, m in enumerate(_R_SRCDOC.finditer(metin)):
            parcalar.append((f"gömülü çerçeve (srcdoc) {j + 1}", _html.unescape(m.group(1) or m.group(2) or "")))
    if not parcalar:
        raise YerelDosyaHatasi(f"{bicim}: dosyada HTML parçası bulunamadı")

    adaylar = [(ad, ayristir(metin)) for ad, metin in parcalar]
    secilen_ad, belge = max(adaylar, key=lambda a: len(a[1].maddeler))
    notlar: list[str] = []
    if len(parcalar) > 1:
        notlar.append(f"{len(parcalar)} HTML parçası denendi; kullanılan: {secilen_ad}")
    tum = [m for _, m in parcalar]
    kimlik = _adres_kimligi(tum)
    if not belge.maddeler:
        cerceve = any("mevzuatDetayIframe" in m or "MevzuatFihristDetayIframe" in m for m in tum)
        if cerceve:
            hedef = f" ({kimlik.metin_linki})" if kimlik else ""
            notlar.append("kayıt tam sayfa: mevzuat metni çerçevenin (iframe) içinde ve dosyada yok. Tarayıcıda çerçeve "
                          f"adresini{hedef} ayrı açıp kaydedin ya da tek dosya HTML/MHTML/webarchive olarak kaydedin")
        else:
            notlar.append("dosyada mevzuat metni yapısı bulunamadı (mevzuat.gov.tr sayfası olmayabilir)")
    if kimlik is None:
        notlar.append("dosyada mevzuat adresi (MevzuatTur/MevzuatTertip/MevzuatNo) bulunamadı: kimlik ve resmî linkler "
                      "yalnız KANUN olarak kimlik verilirse yazılır")
    return YerelSayfa(belge, f"{bicim}" + ("" if secilen_ad == "dosyanın kendisi" else f" ({secilen_ad})"),
                      tuple(notlar), kimlik, ozet)
