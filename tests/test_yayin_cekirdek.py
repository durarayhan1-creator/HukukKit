"""Çekirdek dayanıklılık testleri: MCP protokolü ve stdio, ağ yanıt sınırı, ayar dosyası, komut satırı.
AĞ YOK. Bütün kişiler, sayılar ve belgeler uydurmadır."""
import _yol  # noqa: F401  (ilk iş: src yolu, ayar yalıtımı, ağ engeli)

import io
import json
import os
import re
import shutil
import tempfile
import threading
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

from hukukkit import ag, arg, ayar, cli
from hukukkit.hatalar import AgHatasi
from hukukkit.mcp import araclar, sunucu
from hukukkit.mcp.protokol import META_SUNUCU, META_SURUM, META_YETENEK, OTURUMSUZ, SURUMLER, Isleyici


class SahteAraclar:
    sunucu_adi = "hukukkit"

    def __init__(self):
        self.cagrilar = []

    def tanimlar(self):
        return [{"name": "yanki", "description": "", "inputSchema": {"type": "object"}}]

    def cagir(self, ad, argumanlar):
        self.cagrilar.append(argumanlar)
        if argumanlar.get("patla"):
            raise RuntimeError("gizli ayrıntı")
        return {"content": [], "isError": False}


def ileti(yontem, no=1, **params):
    return {"jsonrpc": "2.0", "id": no, "method": yontem, **({"params": params} if params else {})}


META = {META_SURUM: OTURUMSUZ, META_YETENEK: {}}


class ProtokolTesti(unittest.TestCase):
    def setUp(self):
        self.i = Isleyici(SahteAraclar())

    def kod(self, mesaj):
        return self.i.isle(mesaj)["error"]["code"]

    def test_el_sikisma_surumleri(self):
        for s in SURUMLER:
            self.assertEqual(self.i.isle(ileti("initialize", protocolVersion=s))["result"]["protocolVersion"], s)
        for s in (OTURUMSUZ, "2099-01-01", None):
            self.assertEqual(self.i.isle(ileti("initialize", protocolVersion=s))["result"]["protocolVersion"], SURUMLER[0])

    def test_oturumsuz_kesif_ve_liste(self):
        k = self.i.isle(ileti("server/discover", _meta=META))["result"]
        self.assertEqual((k["resultType"], k["supportedVersions"][0]), ("complete", OTURUMSUZ))
        self.assertEqual(k["_meta"][META_SUNUCU]["name"], "hukukkit")
        t = self.i.isle(ileti("tools/list", _meta=META))["result"]
        self.assertEqual((t["resultType"], t["cacheScope"], len(t["tools"])), ("complete", "private", 1))
        self.assertGreater(t["ttlMs"], 0)

    def test_oturumsuz_eksik_meta_ve_kalkan_yontem(self):
        self.assertEqual(self.kod(ileti("server/discover")), -32602)
        self.assertEqual(self.kod(ileti("tools/list", _meta={META_SURUM: OTURUMSUZ})), -32602)
        self.assertEqual(self.kod(ileti("ping", _meta=META)), -32601)
        self.assertEqual(self.kod(ileti("tools/list", _meta={META_SURUM: "2099-01-01"})), -32022)

    def test_eski_donem_yaniti_degismedi(self):
        self.assertEqual(set(self.i.isle(ileti("tools/list"))["result"]), {"tools"})
        self.assertEqual(self.i.isle(ileti("tools/list", _meta={"progressToken": 1}))["result"].keys(), {"tools"})

    def test_beklenmeyen_hata_ayrintisiz(self):
        err = io.StringIO()
        with redirect_stderr(err):
            y = self.i.isle(ileti("tools/call", name="yanki", arguments={"patla": True}))
        self.assertEqual(y["error"]["code"], -32603)
        self.assertNotIn("gizli", json.dumps(y, ensure_ascii=False) + err.getvalue())

    def test_gecersiz_kimlik_ve_derin_json(self):
        for no in (None, True, [1], 1.5):
            self.assertEqual(self.kod({"jsonrpc": "2.0", "id": no, "method": "ping"}), -32600)
        self.assertEqual(self.i.metin_isle(b"[" * 200_000)["error"]["code"], -32700)


class StdioTesti(unittest.TestCase):
    def kos(self, *satirlar, isleyici=None):
        cikti = io.BytesIO()
        ham = b"".join(s if isinstance(s, bytes) else json.dumps(s).encode() + b"\n" for s in satirlar)
        with redirect_stderr(io.StringIO()):
            self.assertEqual(sunucu.stdio_calistir(isleyici or Isleyici(SahteAraclar()), io.BytesIO(ham), cikti), 0)
        return [json.loads(s) for s in cikti.getvalue().splitlines()]

    def test_derin_json_donguyu_durdurmaz(self):
        y = self.kos(b"[" * 200_000 + b"\n", ileti("ping", 7))
        self.assertEqual({x["id"] for x in y}, {None, 7})

    def test_vekil_karakterli_kimlik(self):
        self.assertEqual(self.kos(b'{"jsonrpc":"2.0","id":"\\ud800","method":"ping"}\n')[0]["id"], "\ud800")

    def test_calisan_istek_iptalinde_yanit_yok(self):
        """İlk çağrı çalışırken iki çağrı da iptal edilir: ilkinin yanıtı bastırılır, ikincisi hiç çalıştırılmaz."""
        basladi, okundu = threading.Event(), threading.Event()

        class Bekleyen(SahteAraclar):
            def cagir(self, ad, argumanlar):
                basladi.set()
                okundu.wait(10)
                return super().cagir(ad, argumanlar)

        class Girdi:
            satirlar = [ileti("tools/call", 1, name="yanki", arguments={"n": 1}),
                        ileti("tools/call", 2, name="yanki", arguments={"n": 2}),
                        {"jsonrpc": "2.0", "method": "notifications/cancelled", "params": {"requestId": 1}},
                        {"jsonrpc": "2.0", "method": "notifications/cancelled", "params": {"requestId": 2}},
                        ileti("ping", 3)]
            no = 0

            def readline(self, _n):
                if self.no == 1:
                    basladi.wait(10)
                if self.no >= len(self.satirlar):
                    okundu.set()
                    return b""
                self.no += 1
                return json.dumps(self.satirlar[self.no - 1]).encode() + b"\n"
        a, cikti = Bekleyen(), io.BytesIO()
        with redirect_stderr(io.StringIO()):
            sunucu.stdio_calistir(Isleyici(a), Girdi(), cikti)
        self.assertEqual([json.loads(s)["id"] for s in cikti.getvalue().splitlines()], [3])
        self.assertEqual(a.cagrilar, [{"n": 1}])

    def test_bilinmeyen_ya_da_bitmis_istegin_iptali_etkisiz(self):
        iptal = {"jsonrpc": "2.0", "method": "notifications/cancelled", "params": {"requestId": 1}}
        self.assertEqual([x["id"] for x in self.kos(iptal, ileti("ping", 1))], [1])


class AgVeAyarTesti(unittest.TestCase):
    def setUp(self):
        self.k = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.k, True)

    def test_buyuk_yanit_kesilmez_hata_verir(self):
        with mock.patch.object(ag, "EN_COK_YANIT", 10):
            self.assertEqual(ag._sinirli_oku(io.BytesIO(b"x" * 10)), b"x" * 10)
            with self.assertRaises(AgHatasi):
                ag._sinirli_oku(io.BytesIO(b"x" * 11))

    def test_retry_after_tasma(self):
        self.assertIsNone(ag.retry_after("Mon, 01 Jan 99999999999999999999 00:00:00 GMT", 0))

    def ayar_oku(self, ham: bytes):
        (self.k / "ayar.toml").write_bytes(ham)
        with mock.patch.dict(os.environ, {"HUKUKKIT_AYAR": str(self.k / "ayar.toml")}):
            return ayar.coz("mevzuat_dizin", zorunlu=False)

    def test_ayar_bom_ve_kodlama(self):
        self.assertEqual(self.ayar_oku(b"\xef\xbb\xbf" + b'mevzuat_dizin = "/uydurma/a.html"\n'), Path("/uydurma/a.html"))
        for ham in ('mevzuat_dizin = "/ö.html"'.encode("cp1254"), b'mevzuat_dizin = "C:\\Uydurma"'):
            with self.assertRaises(ayar.AyarHatasi):
                self.ayar_oku(ham)

    def test_ev_klasoru_yok(self):
        with mock.patch.object(Path, "expanduser", side_effect=RuntimeError):
            with self.assertRaises(ayar.AyarHatasi):
                ayar.coz("mevzuat_dizin", "~/a.html")

    def test_karar_dizini_varsayilani_yok_ve_hatali_ayar_bildirilir(self):
        self.assertIsNone(araclar.karar_dizini())
        err = io.StringIO()
        with mock.patch.dict(os.environ, {"HUKUKKIT_KARAR_DIZIN": str(self.k / "yok-klasor")}), redirect_stderr(err):
            self.assertIsNone(araclar.Araclar(onbellek=self.k / "o").karar_dizin)
        self.assertIn("HUKUKKIT_KARAR_DIZIN", err.getvalue())
        self.assertNotIn("yok-klasor", err.getvalue())


class KomutSatiriTesti(unittest.TestCase):
    def test_akis_utf8(self):
        ham = io.BytesIO()
        akis = io.TextIOWrapper(ham, encoding="ascii")
        with mock.patch("sys.stdout", akis):
            arg.akislari_hazirla()
            print("✘ şğı \ud800")
            akis.flush()
        self.assertTrue(ham.getvalue().startswith("✘ şğı \\ud800".encode()))

    def test_ctrl_c_ve_kapanan_boru(self):
        for hata, kod in ((KeyboardInterrupt, 130), (BrokenPipeError, 1)):
            with mock.patch.object(cli, "_calistir", side_effect=hata), redirect_stderr(io.StringIO()), \
                    redirect_stdout(io.StringIO()):
                self.assertEqual(cli.main([]), kod)


class YayinMetniTesti(unittest.TestCase):
    def test_ic_belge_gondermesi_yok(self):
        """Yayında olmayan iç belgelere (docs/...) ve kişisel klasörlere gönderme kalmasın."""
        kok = _yol.SRC / "hukukkit"
        dosyalar = [*kok.glob("*.py"), *(p for k in ("mcp", "karar", "mevzuat", "dogrula") for p in (kok / k).rglob("*.py"))]
        for p in dosyalar:
            self.assertIsNone(re.search(r"docs/|_canli-govde|/Users/", p.read_text(encoding="utf-8")), p.name)


if __name__ == "__main__":
    unittest.main()
