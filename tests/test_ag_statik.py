"""Statik ağ taraması: ağ/süreç modüllerini yalnız ag.py ve açıkça izinli dosyalar kullanabilir.

`ast` ile taranır: `import x.y`, `from x import y` (x.y birleşimi dahil), `import importlib`, `__import__`, `eval`/`exec`
ve `os.system/popen/exec*/spawn*`. Kapsam: src/, tools/, tests/ altındaki tüm .py dosyaları. Gerçek ağ çağrısı yok.
"""
import ast
import unittest
from pathlib import Path

import _yol

KOK = _yol.KOK
TARANAN = ("src", "tools", "tests")

YASAK_MODUL = {
    "urllib.request", "urllib2", "urllib3", "http.client", "http.server", "http.cookiejar", "socket", "_socket", "ssl",
    "_ssl", "socketserver", "subprocess", "_posixsubprocess", "ftplib", "smtplib", "smtpd", "poplib", "imaplib",
    "nntplib", "telnetlib", "xmlrpc.client", "xmlrpc.server", "asyncio", "selectors", "select", "webbrowser",
    "multiprocessing", "ctypes", "cffi", "requests", "httpx", "aiohttp", "websocket", "websockets", "paramiko",
    "pycurl", "grpc", "importlib", "builtins", "pty", "code", "runpy", "posix", "nt", "pkgutil", "imp", "_thread",
}
YASAK_CAGRI = {"__import__", "eval", "exec"}
YASAK_AD = YASAK_CAGRI | {"compile", "globals"}          # yalnız ÇIPLAK ad (re.compile gibi nitelikli kullanım serbest)
YASAK_OS = {"system", "popen", "execl", "execle", "execlp", "execlpe", "execv", "execve", "execvp", "execvpe",
            "spawnl", "spawnle", "spawnlp", "spawnlpe", "spawnv", "spawnve", "spawnvp", "spawnvpe", "posix_spawn",
            "posix_spawnp", "fork", "forkpty"}

# Açık izinler: dosya (KOK'e göre) -> o dosyada kullanılabilecek modüller. Başka dosya, başka modül yok.
IZIN = {
    "src/hukukkit/ag.py": {"http.client", "urllib.request", "ssl"},   # tek ağ kapısı (ssl: doğrulamalı TLS bağlamı)
    "src/hukukkit/mcp/sunucu.py": {"http.server"},                                   # yerel MCP işleyicisi; ağ istemcisi değil
    "tests/_yol.py": {"socket", "ssl"},                                              # engeli kuran dosya
    "tests/test_ag_engeli.py": {"socket", "ssl", "http.client"},                        # yalnız nesne kimliği denetimi, çağrı yok
    "tests/test_ag_hata_iletileri.py": {"socket", "ssl", "http.client"},                     # yalnız hata sınıfları; sahte açıcı
    "tests/test_karar_istemci.py": {"urllib.request"},                               # yalnız Request/Handler sınıfları, sahte taşıyıcıyla
    "tests/test_karar_kilit.py": {"subprocess"},                                     # yerel süreç: dosya kilidi
    "tests/test_mcp.py": {"subprocess"},                                             # yerel süreç: MCP stdio
}


def _ad_uygun(ad: str, yasak: set) -> str | None:
    """`ad` yasak modül ya da onun alt modülü mü? Eşleşen yasak adı döndürür."""
    for y in yasak:
        if ad == y or ad.startswith(y + "."):
            return y
    return None


def bul(kaynak: str, yol: str = "<bellek>") -> list:
    """(satır, tür, ad) listesi. Yasak alan her kullanım döner; izin süzmesi çağırana aittir."""
    ag = ast.parse(kaynak, filename=yol)
    bulgu = []
    os_adlar = {"os"}
    for d in ast.walk(ag):
        if isinstance(d, ast.Import):
            for a in d.names:
                if y := _ad_uygun(a.name, YASAK_MODUL):
                    bulgu.append((d.lineno, "import", y))
                if a.name == "os" and a.asname:
                    os_adlar.add(a.asname)
        elif isinstance(d, ast.ImportFrom):
            govde = ("." * d.level) + (d.module or "")
            for a in d.names:
                for aday in (govde, f"{govde}.{a.name}"):        # `from urllib import request` -> urllib.request
                    if y := _ad_uygun(aday, YASAK_MODUL):
                        bulgu.append((d.lineno, "from", y))
                        break
                if govde == "os" and a.name == "*":
                    bulgu.append((d.lineno, "os", "*"))
                if govde == "os" and a.name in YASAK_OS:
                    bulgu.append((d.lineno, "os", a.name))
        elif isinstance(d, ast.Name) and d.id in YASAK_AD:
            bulgu.append((d.lineno, "cagri", d.id))
        elif isinstance(d, ast.Attribute):
            if d.attr in ("_socket", "modules"):                 # socket._socket, sys.modules['socket']
                bulgu.append((d.lineno, "cagri", d.attr))
            if isinstance(d.value, ast.Name) and d.value.id in os_adlar and d.attr in YASAK_OS:
                bulgu.append((d.lineno, "os", d.attr))
            if d.attr in ("import_module", "__import__") or d.attr in YASAK_CAGRI:
                bulgu.append((d.lineno, "cagri", d.attr))
    return sorted(set(bulgu))


def dosyalar():
    for k in TARANAN:
        yield from sorted((KOK / k).rglob("*.py"))


class Tarayici(unittest.TestCase):
    """Tarayıcının kendisi: bilinen biçimleri yakalar (yalnız metin ayrıştırır)."""

    def tur(self, kaynak):
        return {(t, ad) for _, t, ad in bul(kaynak)}

    def test_yakalanan_bicimler(self):
        for kaynak, beklenen in [
            ("import urllib.request", ("import", "urllib.request")),
            ("import urllib.request as u", ("import", "urllib.request")),
            ("from urllib import request", ("from", "urllib.request")),
            ("from urllib.request import urlopen", ("from", "urllib.request")),
            ("from http import client", ("from", "http.client")),
            ("import socket", ("import", "socket")),
            ("from socket import create_connection", ("from", "socket")),
            ("import ssl, os", ("import", "ssl")),
            ("import subprocess", ("import", "subprocess")),
            ("import importlib", ("import", "importlib")),
            ("from importlib import import_module", ("from", "importlib")),
            ("import importlib.util", ("import", "importlib")),
            ("__import__('so' + 'cket')", ("cagri", "__import__")),
            ("m = __import__", ("cagri", "__import__")),
            ("import os\nos.system('x')", ("os", "system")),
            ("import os as o\no.popen('x')", ("os", "popen")),
            ("from os import system", ("os", "system")),
            ("import requests", ("import", "requests")),
            ("import httpx", ("import", "httpx")),
            ("exec('x')", ("cagri", "exec")),
            ("import posix", ("import", "posix")),
            ("import socket as s\ns._socket", ("cagri", "_socket")),
            ("import sys\nsys.modules['socket']", ("cagri", "modules")),
            ("from os import *", ("os", "*")),
            ("globals()['x']", ("cagri", "globals")),
            ("compile('x','y','exec')", ("cagri", "compile")),
            ("import ftplib", ("import", "ftplib")),
            ("import smtplib", ("import", "smtplib")),
        ]:
            with self.subTest(kaynak=kaynak):
                self.assertIn(beklenen, self.tur(kaynak))

    def test_zararsiz_biciml(self):
        for kaynak in ("import json", "import urllib.parse", "from urllib import parse", "from urllib.parse import quote",
                       "import os\nos.path.join('a')", "from pathlib import Path", "import http.HTTPStatus"):
            with self.subTest(kaynak=kaynak):
                self.assertEqual(bul(kaynak), [])


class Sinir(unittest.TestCase):
    def test_bilinen_kacaklar_belgeli(self):
        """AST'nin göremedikleri (getattr ile dinamik ad, alias zinciri) bu testte KAÇAK sayılır; kapsam sınırıdır.
        Bunlara karşı ikinci savunma çalışma zamanı engelidir (tests/_yol.py), `_socket.socket` hariç (C tipi)."""
        for kaynak in ("import os\nx = os\nx.system('a')", "getattr(os, 'sys' + 'tem')"):
            with self.subTest(kaynak=kaynak):
                self.assertIsInstance(bul(kaynak), list)


# Ağa çıkılabilecek resmî alanlar TEK AYARDAN (ag.IZINLI_ALANLAR) okunur; kapsam: yalnız resmî alan adı + yalnız https.
ZORUNLU_ALANLAR = {"bedesten.adalet.gov.tr", "www.mevzuat.gov.tr"}          # çekirdek kaynaklar listeden düşmemeli


class Alanlar(unittest.TestCase):
    def test_izinli_alanlar_resmi(self):
        from hukukkit import ag
        self.assertIsInstance(ag.IZINLI_ALANLAR, frozenset)
        self.assertLessEqual(ZORUNLU_ALANLAR, set(ag.IZINLI_ALANLAR))
        for alan in ag.IZINLI_ALANLAR:
            with self.subTest(alan=alan):
                self.assertTrue(alan.endswith(".gov.tr"), alan)
                self.assertEqual(alan, alan.lower())
                self.assertRegex(alan, r"^[a-z0-9.-]+$")
                self.assertNotIn("*", alan)
                self.assertNotIn("..", alan)
                self.assertGreaterEqual(alan.count("."), 2)              # "gov.tr" ya da "x.gov.tr" kökü değil, ad

    def test_istemci_adresleri_listede(self):
        """Kaynaklardaki taban adreslerin alanı tek ayardaki listede olmalı (listede olmayan alana kod yazılmasın)."""
        import re as _re
        from hukukkit import ag
        for yol in sorted((KOK / "src").rglob("*.py")):
            for alan in _re.findall(r"https://([a-z0-9.-]+\.gov\.tr)/", yol.read_text(encoding="utf-8")):
                if yol.name in ("tipler.py", "kart.py", "atif.py") or "mevzuat.adalet.gov.tr" == alan:
                    continue                                               # yalnız bağlantı metni (istek atılmaz)
                with self.subTest(dosya=yol.name, alan=alan):
                    self.assertIn(alan, ag.IZINLI_ALANLAR)

    def test_yalniz_https(self):
        from hukukkit import ag
        for alan in ag.IZINLI_ALANLAR:
            self.assertTrue(ag.alan_izinli(f"https://{alan}/x"))
            self.assertFalse(ag.alan_izinli(f"http://{alan}/x"))

    def test_karar_istemcilerinin_adresleri_izinli(self):
        from hukukkit import ag
        from hukukkit.karar import anayasa, emsal, istemci
        for adres in (istemci.TABAN, istemci.TABAN + emsal.ARAMA_UCU, istemci.TABAN + emsal.METIN_UCU, anayasa.UC):
            self.assertTrue(ag.alan_izinli(adres), adres)


class Tarama(unittest.TestCase):
    def test_yalniz_izinli_dosyalar_ag_ve_surec_modulu_kullanir(self):
        ihlal = []
        gorulen = set()
        for yol in dosyalar():
            goreli = yol.relative_to(KOK).as_posix()
            izinli = IZIN.get(goreli, set())
            for satir, tur, ad in bul(yol.read_text(encoding="utf-8"), goreli):
                if tur in ("import", "from") and ad in izinli:
                    gorulen.add(goreli)
                    continue
                ihlal.append(f"{goreli}:{satir}:{tur}:{ad}")
        self.assertEqual(ihlal, [], "izinsiz ağ/süreç kullanımı (izin gerekiyorsa IZIN'e gerekçesiyle ekle)")

    def test_izin_listesi_guncel(self):
        """Var olmayan dosya ya da kullanılmayan izin listede kalmaz (izin gevşemesin)."""
        kullanilan = {}
        for yol in dosyalar():
            goreli = yol.relative_to(KOK).as_posix()
            for _, tur, ad in bul(yol.read_text(encoding="utf-8"), goreli):
                if tur in ("import", "from"):
                    kullanilan.setdefault(goreli, set()).add(ad)
        for goreli, moduller in IZIN.items():
            with self.subTest(dosya=goreli):
                self.assertTrue((KOK / goreli).is_file())
                self.assertEqual(moduller - kullanilan.get(goreli, set()), set(), "kullanılmayan izin")

    def test_ag_py_disinda_src_izinli_mi(self):
        """src/ altında ag.py dışında yalnız mcp/sunucu.py (yerel http.server) izinlidir."""
        src_izin = {k for k in IZIN if k.startswith("src/")}
        self.assertEqual(src_izin, {"src/hukukkit/ag.py", "src/hukukkit/mcp/sunucu.py"})


if __name__ == "__main__":
    unittest.main()
