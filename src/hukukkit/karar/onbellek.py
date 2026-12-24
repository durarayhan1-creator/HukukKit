"""Karar istemcisinin disk önbelleği ve süreçler arası durum dosyaları. Yalnız standart kütüphane.

Sorgu metni hiçbir dosya adında ya da dosya içeriğinde düz yazılmaz: anahtar daima `ozet()` çıktısıdır,
saklanan veri yalnız kaynağın yanıtından türetilir. Klasörler 0o700, dosyalar 0o600 izinlidir.
"""
from __future__ import annotations

import contextlib
import hashlib
import json
import os
import re
import sys
import tempfile
import time
from pathlib import Path

from .. import ayar

try:                                  # POSIX
    import fcntl
except ImportError:                   # pragma: no cover
    fcntl = None
try:                                  # Windows
    import msvcrt
except ImportError:
    msvcrt = None

_KILIT_DENEME = 60                    # msvcrt: her deneme ~10 sn bekler; toplam üst sınır


def _kilitle(tutamak: int) -> bool:
    """Dosya tanıtıcısına dışlayıcı kilit koyar; kilit alınana kadar bekler. Çapraz platform:
    POSIX'te fcntl.flock, Windows'ta msvcrt.locking (ilk bayt). İkisi de yoksa ya da kilit alınamazsa False (kilitsiz)."""
    if fcntl is not None:
        fcntl.flock(tutamak, fcntl.LOCK_EX)
        return True
    if msvcrt is not None:
        for _ in range(_KILIT_DENEME):
            try:
                os.lseek(tutamak, 0, os.SEEK_SET)
                msvcrt.locking(tutamak, msvcrt.LK_LOCK, 1)     # ~10 sn dener, alamazsa OSError
                return True
            except OSError:
                continue
    return False


def _kilidi_ac(tutamak: int) -> None:
    if fcntl is not None:
        fcntl.flock(tutamak, fcntl.LOCK_UN)
    elif msvcrt is not None:
        os.lseek(tutamak, 0, os.SEEK_SET)
        msvcrt.locking(tutamak, msvcrt.LK_UNLCK, 1)

OMUR_KARAR = 7 * 24 * 3600
OMUR_ARAMA = 12 * 3600            # aynı dosyanın sonraki aşamaları aynı aramayı yinelemesin (mevzuat metniyle aynı ömür)
OMUR_KUNYE = 30 * 24 * 3600
# Mevzuat istemcisi (hukukkit.mevzuat.istemci) aynı önbelleği kendi türleriyle kullanır.
OMUR_MEVZUAT_METIN = 12 * 3600
OMUR_MEVZUAT_ARAMA = 3600
OMUR_MEVZUAT_AD = 7 * 24 * 3600
OMUR_MEVZUAT_PDF = 12 * 3600
OMUR_DEVAM = 6 * 3600             # karar_ara devam=true: aday listesi ve okunan metin kaydı
OMUR_SINIF = OMUR_KARAR           # (karar kimliği + sorgu) alaka sınıfı
_OMURLER = {"ib": OMUR_KARAR, "arama": OMUR_ARAMA, "karar": OMUR_KARAR, "kunye": OMUR_KUNYE, "kunyeno": OMUR_KARAR, "devam": OMUR_DEVAM, "sinif": OMUR_SINIF,
            "mevzuatmetin": OMUR_MEVZUAT_METIN, "mevzuatarama": OMUR_MEVZUAT_ARAMA, "mevzuatad": OMUR_MEVZUAT_AD,
            "mevzuatpdf": OMUR_MEVZUAT_PDF}

_TUR = re.compile(r"[a-z]+")
_ANAHTAR = re.compile(r"[0-9a-f]{1,128}")
_DURUM_ADI = re.compile(r"[a-z][a-z_]{0,40}")
_DURUM_KLASORU = "durum"


def varsayilan_klasor() -> Path:
    """Kullanıcı önbellek klasörü (işletim sistemine göre); depo içinde değildir."""
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Caches" / "hukukkit"
    if sys.platform.startswith("win"):
        yerel = os.environ.get("LOCALAPPDATA")
        taban = Path(yerel) if yerel else Path.home() / "AppData" / "Local"
        return taban / "hukukkit" / "Cache"
    xdg = os.environ.get("XDG_CACHE_HOME")
    return (Path(xdg) if xdg else Path.home() / ".cache") / "hukukkit"


def onbellek_klasoru(arguman: str | Path | None = None) -> Path:
    """Argüman > HUKUKKIT_ONBELLEK > ayar dosyası > kullanıcı önbellek klasörü."""
    return ayar.coz("onbellek", arguman, zorunlu=False) or varsayilan_klasor()


def ozet(*parcalar) -> str:
    """Parçaların kanonik JSON'unun sha256 özeti (hex). Önbellek anahtarı olarak kullanılır."""
    kanonik = json.dumps(list(parcalar), sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(kanonik.encode("utf-8")).hexdigest()


class Onbellek:
    """`kok/<tur>/<anahtar>.json` dosyalarında ömürlü girdiler, `kok/durum/<ad>.json` dosyalarında ömürsüz durum."""

    def __init__(self, kok: Path, saat=time.time):
        self.kok = Path(kok)
        self.saat = saat

    # --- yollar ---
    def _yol(self, tur: str, anahtar: str) -> Path:
        if not isinstance(tur, str) or not _TUR.fullmatch(tur):
            raise ValueError("önbellek türü yalnız küçük harf (a-z) olabilir")
        if not isinstance(anahtar, str) or not _ANAHTAR.fullmatch(anahtar):
            raise ValueError("önbellek anahtarı onaltılık özet olmalı")
        return self.kok / tur / f"{anahtar}.json"

    def _durum_yolu(self, ad: str) -> Path:
        if not isinstance(ad, str) or not _DURUM_ADI.fullmatch(ad):
            raise ValueError("durum adı yalnız küçük harf ve alt çizgi içerebilir")
        return self.kok / _DURUM_KLASORU / f"{ad}.json"

    # --- düşük düzey ---
    @staticmethod
    def _sil(yol: Path) -> bool:
        try:
            yol.unlink()
            return True
        except OSError:
            return False

    @staticmethod
    def _json_oku(yol: Path):
        """Dosyadaki JSON değeri; dosya okunamazsa OSError (yoksa FileNotFoundError), bozuksa ValueError."""
        try:
            return json.loads(yol.read_text(encoding="utf-8"))
        except (UnicodeDecodeError, ValueError, RecursionError):
            raise ValueError("bozuk önbellek dosyası") from None

    def _klasor(self, klasor: Path) -> None:
        for k in (self.kok, klasor):
            if not k.is_dir():
                k.mkdir(parents=True, exist_ok=True, mode=0o700)
                if os.name == "posix":
                    os.chmod(k, 0o700)

    def _atomik_yaz(self, yol: Path, nesne) -> None:
        self._klasor(yol.parent)
        metin = json.dumps(nesne, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        tutamak, gecici = tempfile.mkstemp(prefix=".gecici-", suffix=".tmp", dir=str(yol.parent))
        try:
            with os.fdopen(tutamak, "w", encoding="utf-8") as f:
                f.write(metin)
            if os.name == "posix":
                os.chmod(gecici, 0o600)
            for deneme in range(5):
                try:
                    os.replace(gecici, yol)
                    break
                except PermissionError:     # Windows: hedef o an başka süreçte açık
                    if deneme == 4:
                        raise
                    time.sleep(0.05 * (deneme + 1))
        except BaseException:
            self._sil(Path(gecici))
            raise

    @staticmethod
    def _zarf_gecerli(zarf) -> bool:
        return (isinstance(zarf, dict) and isinstance(zarf.get("veri"), dict)
                and isinstance(zarf.get("zaman"), (int, float)) and not isinstance(zarf.get("zaman"), bool))

    # --- ömürlü girdiler ---
    def oku(self, tur: str, anahtar: str, omur: float) -> dict | None:
        """Girdi varsa ve süresi dolmamışsa verisini döner; süresi dolmuş ya da bozuk dosya silinir ve None döner."""
        yol = self._yol(tur, anahtar)
        try:
            zarf = self._json_oku(yol)
        except OSError:
            return None
        except ValueError:
            self._sil(yol)
            return None
        if not self._zarf_gecerli(zarf) or self.saat() - zarf["zaman"] >= omur:
            self._sil(yol)
            return None
        return zarf["veri"]

    def yaz(self, tur: str, anahtar: str, veri: dict) -> None:
        """Girdiyi atomik olarak yazar (geçici dosya + os.replace)."""
        if not isinstance(veri, dict):
            raise ValueError("önbelleğe yalnız sözlük yazılır")
        self._atomik_yaz(self._yol(tur, anahtar), {"zaman": self.saat(), "veri": veri})

    # --- ömürsüz durum (hız sınırı, engel) ---
    def durum_oku(self, ad: str) -> dict | None:
        yol = self._durum_yolu(ad)
        try:
            veri = self._json_oku(yol)
        except OSError:                 # okunamayan engel/hız kaydı silinmez
            return None
        except ValueError:
            self._sil(yol)
            return None
        return veri if isinstance(veri, dict) else None

    def durum_yaz(self, ad: str, veri: dict) -> None:
        if not isinstance(veri, dict):
            raise ValueError("durum yalnız sözlük olabilir")
        self._atomik_yaz(self._durum_yolu(ad), veri)

    @contextlib.contextmanager
    def kilit(self, ad: str):
        """Süreçler arası dışlayıcı kilit (`kok/durum/<ad>.kilit`). Blok bitene kadar aynı kilidi isteyen öteki süreç
        bekler. POSIX'te fcntl.flock, Windows'ta msvcrt.locking kullanılır; ikisi de yoksa kilitsiz çalışır."""
        yol = self._durum_yolu(ad).with_suffix(".kilit")
        self._klasor(yol.parent)
        tutamak = os.open(yol, os.O_RDWR | os.O_CREAT, 0o600)
        alindi = False
        try:
            alindi = _kilitle(tutamak)
            yield
        finally:
            try:
                if alindi:
                    _kilidi_ac(tutamak)
            finally:
                os.close(tutamak)

    # --- bakım ---
    def bosalt(self) -> int:
        """Bütün girdileri (karar: arama/karar/kunye; mevzuat: metin/arama/ad/pdf) siler (süresi dolmamış olanlar dahil); silinen dosya sayısını döner.
        `durum/` klasörüne DOKUNMAZ: hız sınırı ve engel kaydı silinmez (önbelleği boşaltmak engeli kaldırmaz)."""
        silinen = 0
        for tur in _OMURLER:
            klasor = self.kok / tur
            if klasor.is_dir():
                for yol in sorted(klasor.glob("*.json")):
                    if self._sil(yol):
                        silinen += 1
        return silinen

    def temizle(self) -> int:
        """Süresi dolmuş (ya da bozuk) girdileri (karar ve mevzuat türleri) siler; silinen dosya sayısını döner."""
        silinen = 0
        simdi = self.saat()
        for tur, omur in _OMURLER.items():
            klasor = self.kok / tur
            if not klasor.is_dir():
                continue
            for yol in sorted(klasor.glob("*.json")):
                try:
                    zarf = self._json_oku(yol)
                    gecerli = self._zarf_gecerli(zarf) and simdi - zarf["zaman"] < omur
                except OSError:
                    continue
                except ValueError:
                    gecerli = False
                if not gecerli and self._sil(yol):
                    silinen += 1
        return silinen
