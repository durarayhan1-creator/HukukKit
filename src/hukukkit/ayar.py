"""Ayarlar: komut satırı argümanı > HUKUKKIT_* ortam değişkeni > ayar dosyası. VARSAYILAN YOK
(tek istisna: `onbellek` verilmezse kullanıcı önbellek klasörü kullanılır; bkz. hukukkit.karar.onbellek).

Ayar dosyası TOML'dur; yolu HUKUKKIT_AYAR ile verilir, verilmezse
$XDG_CONFIG_HOME/hukukkit/ayar.toml (XDG_CONFIG_HOME yoksa ~/.config/hukukkit/ayar.toml).
Örnek:
    onbellek      = "/yol/onbellek-klasoru"
    mevzuat_dizin = "/yol/kayitli-sayfalar"
"""
from __future__ import annotations

import os
import tomllib
from pathlib import Path

AYARLAR = {
    "onbellek": "disk önbelleği klasörü (karar istemcisi); verilmezse kullanıcı önbellek klasörü kullanılır",
    "pencere_sayisi": "kullanılmaz (geriye uyum)",
    "pencere_k": "kullanılmaz (geriye uyum)",
    "kaynak_sayfa_sayisi": "kullanılmaz (geriye uyum)",
    "alaka_metin_sayisi": "karar aramasında alaka denetimi için kaynak başına (Bedesten'de mahkeme türü başına) çağrı başına tam metni çekilen en çok YENİ aday (varsayılan 10; 0 kapatır; kota devam=true çağrılarıyla dolar)",
    "metin_kotasi": "karar aramasında Yargıtay ve BAM gruplarının arama başına toplam metin kotası (devam çağrıları dahil; varsayılan 25)",
    "sure_butcesi": "karar_ara çağrısının toplam çalışma süresi, sn (varsayılan 45; 0 sınırsız); dolunca kısmî sonuçla dönülür, devam=true sürdürür",
    "aym_metin_sayisi": "karar aramasında AYM (bireysel başvuru, norm denetimi) listesinin arama başına toplam metin kotası (varsayılan 30; devam çağrılarıyla dolar; 0 kapatır)",
    "yenilik_gecisi": "karar aramasında tarih sıralı yenilik geçişi (1 açık, 0 kapalı; varsayılan açık)",
    "istek_butcesi": "bir karar aramasında istek sayacı bu sınıra ulaşınca alaka denetimi metni istenmez (yalnız alaka metin isteklerini durdurur; arama ve yenilik istekleri sayaca girer ama bütçeyle kesilmez)",
    "karar_dizin": "MCP sunucusunda karar araçlarının `dosya` parametresinin (kaydedilmiş Yargıtay Karar Arama sayfası) "
                   "okuyabileceği tek klasör; verilmezse `dosya` kapalıdır",
    "mevzuat_dizin": "MCP sunucusunda mevzuat araçlarının `dosya` parametresinin okuyabileceği tek klasör; "
                     "verilmezse `dosya` kapalıdır",
}


class AyarHatasi(Exception):
    pass


def _genislet(ham: str) -> Path:
    try:
        return Path(ham).expanduser()
    except RuntimeError:                # ev klasörü belirlenemedi (~ ya da ~kullanıcı)
        raise AyarHatasi("ev klasörü belirlenemedi; ayarlarda '~' yerine tam yol yazın") from None


def ayar_dosyasi() -> Path:
    if os.environ.get("HUKUKKIT_AYAR"):
        return _genislet(os.environ["HUKUKKIT_AYAR"])
    return _genislet(os.environ.get("XDG_CONFIG_HOME") or "~/.config") / "hukukkit" / "ayar.toml"


def _dosya_verisi() -> dict:
    yol = ayar_dosyasi()
    if not yol.is_file():
        return {}
    try:
        return tomllib.loads(yol.read_text(encoding="utf-8-sig"))       # Windows düzenleyicileri BOM ekleyebilir
    except UnicodeDecodeError:
        raise AyarHatasi(f"ayar dosyası okunamadı ({yol.name}): dosya UTF-8 değil") from None
    except tomllib.TOMLDecodeError as e:
        raise AyarHatasi(f"ayar dosyası okunamadı ({yol.name}): TOMLDecodeError: {e}. Windows yolunu tek tırnakla yazın: "
                         r"'C:\klasör\dosya'") from None
    except OSError as e:
        raise AyarHatasi(f"ayar dosyası okunamadı ({yol.name}): {type(e).__name__}") from None


def tam_sayi(ad: str) -> int | None:
    """Sayısal ayar: HUKUKKIT_<AD> ortam değişkeni, yoksa ayar dosyası; ikisinde de yoksa None."""
    if ad not in AYARLAR:
        raise KeyError(ad)
    ham = os.environ.get(f"HUKUKKIT_{ad.upper()}") or _dosya_verisi().get(ad)
    if ham is None or ham == "":
        return None
    if isinstance(ham, str) and ham.strip().isascii() and ham.strip().isdigit():
        return int(ham.strip())
    if isinstance(ham, int) and not isinstance(ham, bool):
        return ham
    raise AyarHatasi(f"'{ad}' ayarı tamsayı olmalı")


def _dosyadan(ad: str) -> str | None:
    deger = _dosya_verisi().get(ad)
    if deger is not None and not isinstance(deger, str):
        raise AyarHatasi(f"ayar dosyasında '{ad}' metin (yol) olmalı")
    return deger or None


def coz(ad: str, arguman: str | Path | None = None, zorunlu: bool = True,
        arguman_adi: str | None = None) -> Path | None:
    """Ayarı sırayla argümandan, ortam değişkeninden, ayar dosyasından çözer.
    zorunlu ise ve hiçbirinde yoksa açık bir Türkçe hata verir; değilse None döner."""
    if ad not in AYARLAR:
        raise KeyError(ad)
    ham = str(arguman) if arguman else (os.environ.get(f"HUKUKKIT_{ad.upper()}") or _dosyadan(ad))
    if ham:
        return _genislet(ham)
    if not zorunlu:
        return None
    secenekler = [f"{arguman_adi} DOSYA"] if arguman_adi else []
    secenekler += [f"HUKUKKIT_{ad.upper()} ortam değişkeni",
                   f"ayar dosyasında ({ayar_dosyasi()}) {ad} = \"...\" satırı"]
    raise AyarHatasi(f"'{ad}' ayarı verilmedi ({AYARLAR[ad]}). Şunlardan biriyle belirtin: "
                     + "; ".join(secenekler) + ". Varsayılan değer yoktur.")
