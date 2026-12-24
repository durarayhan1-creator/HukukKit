"""`hukukkit kur`: HukukKit'i yapay zekâ uygulamalarının yerel MCP ayarına ekler ya da ayardan çıkarır.

Yalnız kullanıcının adını verdiği uygulamanın ayar dosyasına dokunur. Dosyadaki öbür ayarlar korunur, ilk değişiklikten
önce yanına bir yedek konur, okunamayan ya da bozuk dosya değiştirilmez. Ağ kullanılmaz, başka program çalıştırılmaz.
"""
from __future__ import annotations

import argparse
import json
import os
import shlex
import shutil
import sys
import tempfile
import tomllib
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from .arg import Ayristirici

AD = "hukukkit"
YEDEK_EKI = ".hukukkit-yedek"
BAS_IMI = "# >>> hukukkit"
SON_IMI = "# <<< hukukkit"


class KurHatasi(Exception):
    """Ayar dosyası değiştirilmeden durulur; ileti kullanıcıya gösterilir."""


def _claude_masaustu() -> Path:
    if sys.platform == "darwin":
        kok = Path.home() / "Library" / "Application Support"
    elif os.name == "nt":
        kok = Path(os.environ.get("APPDATA") or Path.home() / "AppData" / "Roaming")
    else:
        kok = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    return kok / "Claude" / "claude_desktop_config.json"


def _codex() -> Path:
    return Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex") / "config.toml"


@dataclass(frozen=True)
class Uygulama:
    gorunen: str
    dosya: Callable[[], Path]
    bicim: str      # "json" | "toml"
    sonra: str


UYGULAMALAR: dict[str, Uygulama] = {
    "claude": Uygulama("Claude Desktop", _claude_masaustu, "json", "Claude uygulamasını tamamen kapatıp yeniden açın."),
    "chatgpt": Uygulama("ChatGPT masaüstü ve Codex", _codex, "toml",
                        "ChatGPT uygulamasını (ya da Codex'i) tamamen kapatıp yeniden açın."),
    "antigravity": Uygulama("Antigravity (Gemini)", lambda: Path.home() / ".gemini" / "config" / "mcp_config.json", "json",
                            "Antigravity'yi kapatıp yeniden açın."),
    "gemini-cli": Uygulama("Gemini CLI", lambda: Path.home() / ".gemini" / "settings.json", "json",
                           "Gemini CLI'yi yeniden başlatın."),
}


def baslatma_komutu(yurutucu: str | None = None) -> list[str]:
    """Uygulamanın çalıştıracağı komut, tam yolla: masaüstü uygulamaları kabuğun PATH'ini görmeyebilir."""
    python = Path(yurutucu or sys.executable)
    if "uv" in python.parts and any(p.startswith(("archive-v", "environments-v")) for p in python.parts):
        raise KurHatasi("HukukKit geçici olarak (uvx ile) çalışıyor. Önce kalıcı kurun: README'deki "
                        "`uv tool install …` komutu, ardından yeniden `hukukkit kur …`.")
    betik = python.parent / ("hukukkit.exe" if os.name == "nt" else "hukukkit")
    return [str(betik), "mcp"] if betik.is_file() else [str(python), "-m", "hukukkit", "mcp"]


def _oku(yol: Path) -> str:
    try:
        return yol.read_text(encoding="utf-8-sig")
    except FileNotFoundError:
        return ""
    except (OSError, UnicodeDecodeError) as hata:
        raise KurHatasi(f"ayar dosyası okunamadı, değiştirilmedi: {yol} ({type(hata).__name__})") from hata


def _json_yeni(metin: str, yol: Path, komut: list[str] | None) -> str | None:
    """Yeni dosya metni; değişiklik gerekmiyorsa None."""
    try:
        ayar = json.loads(metin) if metin.strip() else {}
    except ValueError as hata:
        raise KurHatasi(f"ayar dosyası geçerli JSON değil, değiştirilmedi: {yol}") from hata
    sunucular = ayar.get("mcpServers", {}) if isinstance(ayar, dict) else None
    if not isinstance(sunucular, dict):
        raise KurHatasi(f"ayar dosyasının yapısı beklenenden farklı, değiştirilmedi: {yol}")
    eski = sunucular.get(AD)
    if komut is None:
        if AD not in sunucular:
            return None
        del sunucular[AD]
    else:
        yeni = {**(eski if isinstance(eski, dict) else {}), "command": komut[0], "args": komut[1:]}
        if yeni == eski:
            return None
        sunucular[AD] = yeni
        ayar["mcpServers"] = sunucular
    return json.dumps(ayar, ensure_ascii=False, indent=2) + "\n"


def _toml_coz(metin: str, yol: Path) -> dict:
    try:
        return tomllib.loads(metin)
    except tomllib.TOMLDecodeError as hata:
        raise KurHatasi(f"ayar dosyası geçerli TOML değil, değiştirilmedi: {yol}") from hata


def _toml_yeni(metin: str, yol: Path, komut: list[str] | None) -> str | None:
    """Kendi bölümü iki açıklama satırı arasında durur; dosyanın geri kalanı harfi harfine korunur."""
    _toml_coz(metin, yol)
    satirlar = metin.splitlines(keepends=True)
    bas = next((i for i, s in enumerate(satirlar) if s.strip() == BAS_IMI), None)
    son = next((i for i, s in enumerate(satirlar) if s.strip() == SON_IMI and bas is not None and i > bas), None)
    if bas is not None and son is None:
        raise KurHatasi(f"ayar dosyasındaki hukukkit bölümünün sonu bulunamadı, değiştirilmedi: {yol}")
    if bas is not None:
        bolum_ayari = _toml_coz("".join(satirlar[bas:son + 1]), yol)
        if set(bolum_ayari) - {"mcp_servers"} or set(bolum_ayari.get("mcp_servers", {})) - {AD}:
            raise KurHatasi(f"hukukkit bölümünün içine başka ayarlar eklenmiş, değiştirilmedi: {yol}. "
                            f"O ayarları \"{SON_IMI}\" satırının altına taşıyıp komutu yeniden çalıştırın.")
    kalan = metin if bas is None else "".join(satirlar[:bas] + satirlar[son + 1:])
    sunucular = _toml_coz(kalan, yol).get("mcp_servers", {})
    if isinstance(sunucular, dict) and AD in sunucular:
        raise KurHatasi(f"[mcp_servers.{AD}] bölümü elle eklenmiş, değiştirilmedi: {yol}. "
                        "Bölümü silip komutu yeniden çalıştırın ya da olduğu gibi kullanın.")
    if komut is None:
        return None if bas is None else kalan
    dizge = lambda s: json.dumps(s, ensure_ascii=False)     # noqa: E731  JSON dizgesi geçerli bir TOML dizgesidir
    bolum = "\n".join([BAS_IMI, f"[mcp_servers.{AD}]", f"command = {dizge(komut[0])}",
                       f"args = [{', '.join(map(dizge, komut[1:]))}]", "startup_timeout_sec = 60",
                       "tool_timeout_sec = 180", SON_IMI]) + "\n"
    if bas is not None:
        onu, ardi = "".join(satirlar[:bas]), "".join(satirlar[son + 1:])
        yeni = onu + bolum + ardi
    else:
        yeni = kalan + ("" if not kalan or kalan.endswith("\n") else "\n") + ("\n" if kalan.strip() else "") + bolum
    if AD not in _toml_coz(yeni, yol).get("mcp_servers", {}):
        raise KurHatasi(f"hukukkit bölümü güvenle eklenemedi, değiştirilmedi: {yol}")
    return None if yeni == metin else yeni


def _yaz(yol: Path, metin: str) -> Path | None:
    """Geçici dosya + yer değiştirme; dosya varsa önceki hâlinin yedeği alınır. Yedeğin yolunu döndürür."""
    hedef = yol.resolve()       # ayar dosyası sembolik bağsa bağ korunur
    yedek = None
    try:
        hedef.parent.mkdir(parents=True, exist_ok=True)
        if hedef.exists():
            yedek = hedef.with_name(hedef.name + YEDEK_EKI)
            shutil.copy2(hedef, yedek)
        no, gecici = tempfile.mkstemp(prefix=".hukukkit-", dir=hedef.parent)
        try:
            with os.fdopen(no, "w", encoding="utf-8", newline="") as f:
                f.write(metin)
            if hedef.exists():
                shutil.copymode(hedef, gecici)
            os.replace(gecici, hedef)
        except BaseException:
            Path(gecici).unlink(missing_ok=True)
            raise
    except OSError as hata:
        raise KurHatasi(f"ayar dosyası yazılamadı: {hedef} ({type(hata).__name__})") from hata
    return yedek


def uygula(ad: str, *, kaldir: bool = False, goster: bool = False, komut: list[str] | None = None) -> str:
    """Bir uygulamanın ayarını değiştirir; kullanıcıya gösterilecek sonucu döndürür."""
    u = UYGULAMALAR[ad]
    yol = u.dosya()
    if not kaldir and komut is None:
        komut = baslatma_komutu()
    metin = _oku(yol)
    yeni = (_json_yeni if u.bicim == "json" else _toml_yeni)(metin, yol, None if kaldir else komut)
    if yeni is None:
        return f"{u.gorunen}: " + ("HukukKit zaten ekli değil." if kaldir else "HukukKit zaten ekli.") + f" ({yol})"
    if goster:
        ne = "çıkarılacak" if kaldir else f"eklenecek, komut: {' '.join(komut or [])}"
        return f"{u.gorunen}: {ne}\n  dosya: {yol}\n  (yalnız gösterildi, dosya değişmedi)"
    yedek = _yaz(yol, yeni)
    return "\n".join([f"{u.gorunen}: HukukKit {'çıkarıldı' if kaldir else 'eklendi'}.", f"  dosya: {yol}",
                      *([f"  önceki hâlin yedeği: {yedek}"] if yedek else []), f"  {u.sonra}"])


def _claude_code_metni() -> str:
    try:
        komut = baslatma_komutu()
    except KurHatasi:
        komut = ["hukukkit", "mcp"]
    dizge = " ".join(f'"{p}"' if " " in p else p for p in komut) if os.name == "nt" else shlex.join(komut)
    return f"claude mcp add --scope user {AD} -- {dizge}"


def main(argv: list[str] | None = None, prog: str = "hukukkit kur") -> int:
    ap = Ayristirici(prog=prog, formatter_class=argparse.RawDescriptionHelpFormatter,
                     description="HukukKit'i yapay zekâ uygulamasının yerel MCP ayarına ekler.\n\nuygulamalar:\n" +
                     "\n".join(f"  {a:<12} {u.gorunen}" for a, u in UYGULAMALAR.items()))
    ap.add_argument("uygulama", nargs="*", metavar="UYGULAMA", help="; ".join(UYGULAMALAR))
    ap.add_argument("--kaldir", action="store_true", help="HukukKit'i bu uygulamanın ayarından çıkar")
    ap.add_argument("--goster", action="store_true", help="dosyayı değiştirme, ne yapılacağını göster")
    a = ap.parse_args(argv)
    bilinmeyen = [x for x in a.uygulama if x not in UYGULAMALAR]
    if bilinmeyen:
        print(f"HATA: bilinmeyen uygulama: {', '.join(bilinmeyen)} (seçenekler: {', '.join(UYGULAMALAR)})", file=sys.stderr)
        return 2
    if not a.uygulama:
        ap.print_help()
        print(f"\nClaude Code için şu komutu terminalde çalıştırın:\n  {_claude_code_metni()}")
        return 0
    cikis = 0
    for ad in dict.fromkeys(a.uygulama):
        try:
            print(uygula(ad, kaldir=a.kaldir, goster=a.goster))
        except KurHatasi as hata:
            print(f"HATA: {UYGULAMALAR[ad].gorunen}: {hata}", file=sys.stderr)
            cikis = 1
    return cikis


if __name__ == "__main__":
    sys.exit(main())
