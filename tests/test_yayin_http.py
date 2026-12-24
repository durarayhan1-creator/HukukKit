"""MCP HTTP kipi: erişim anahtarı, Host/Origin, gövde ve hız sınırları, protokol başlıkları; komut satırı seçenekleri.
AĞ YOK, soket açılmaz: istek işleyicisi sahte rfile/wfile ile çağrılır. Bütün değerler uydurmadır."""
import _yol  # noqa: F401  (ilk iş: src yolu, ayar yalıtımı, ağ engeli)

import io
import json
import os
import tempfile
import threading
import unittest
from contextlib import redirect_stderr, redirect_stdout
from unittest import mock

from hukukkit.mcp import komut, sunucu
from hukukkit.mcp.protokol import META_SURUM, META_YETENEK, OTURUMSUZ, TUM_SURUMLER, Isleyici

ANAHTAR = "Uydurma-Anahtar_0123456789-abcdefXYZ"
ALAN = "tunel.example.com"


class SahteAraclar:
    sunucu_adi = "hukukkit"

    def tanimlar(self):
        return [{"name": "yanki", "description": "", "inputSchema": {"type": "object"}}]

    def cagir(self, ad, argumanlar):
        return {"content": [{"type": "text", "text": ad}], "isError": False}


def ileti(yontem="ping", no=1, **params):
    return {"jsonrpc": "2.0", "id": no, "method": yontem, **({"params": params} if params else {})}


def modern(yontem, no=1, **params):
    return ileti(yontem, no, _meta={META_SURUM: OTURUMSUZ, META_YETENEK: {}}, **params)


class HttpTemel(unittest.TestCase):
    def sinif(self, *, sinir=1000, isleyici=None, **ayar):
        return sunucu.istek_isleyici_sinifi(isleyici or Isleyici(SahteAraclar()), sinir=sinir,
                                            ayar=sunucu.http_ayari(8765, **ayar))

    def cagir(self, sinif, ham: bytes):
        h = sinif.__new__(sinif)
        h.rfile, h.wfile = io.BytesIO(ham), io.BytesIO()
        h.client_address, h.server, h.request, h.close_connection = ("127.0.0.1", 0), None, None, True
        self.gunluk = io.StringIO()
        with redirect_stderr(self.gunluk):
            h.handle_one_request()
        bas, _, govde = h.wfile.getvalue().partition(b"\r\n\r\n")
        return int(bas.split(b" ")[1]), bas.decode("latin-1"), govde

    def istek(self, sinif, mesaj=None, *, yol="/mcp", yontem="POST", host="127.0.0.1:8765", govde=None, **basliklar):
        govde = json.dumps(ileti() if mesaj is None else mesaj).encode() if govde is None else govde
        b = {"Host": host, "Content-Type": "application/json", "Content-Length": str(len(govde))}
        b.update({k.replace("_", "-"): v for k, v in basliklar.items()})
        ham = f"{yontem} {yol} HTTP/1.1\r\n" + "".join(f"{k}: {v}\r\n" for k, v in b.items() if v is not None) + "\r\n"
        return self.cagir(sinif, ham.encode("latin-1") + govde)


class AnahtarTesti(HttpTemel):
    def setUp(self):
        self.s = self.sinif(anahtar=ANAHTAR, hostlar=[ALAN])

    def test_yoldaki_anahtar(self):
        for yol in (f"/mcp/{ANAHTAR}", f"/mcp/{ANAHTAR}/"):
            kod, _, govde = self.istek(self.s, yol=yol, host=ALAN)
            self.assertEqual((kod, json.loads(govde)["result"]), (200, {}))

    def test_yanlis_anahtar_404_ve_hicbir_yerde_gorunmez(self):
        yanlis = ANAHTAR[:-1] + "Q"
        for yontem in ("POST", "GET", "OPTIONS", "YANLIS-" + ANAHTAR):
            for yol in (f"/mcp/{yanlis}", f"/mcp/{ANAHTAR}/x", "/baska"):
                kod, bas, govde = self.istek(self.s, yol=yol, yontem=yontem, host=ALAN)
                self.assertEqual(kod, 501 if yontem.startswith("YANLIS") else 404)
                for metin in (bas, govde.decode(), self.gunluk.getvalue()):
                    self.assertNotIn(yanlis, metin)
                    self.assertNotIn(ANAHTAR, metin)

    def test_dogru_anahtar_gunlukte_yok_get_405(self):
        kod, bas, _ = self.istek(self.s, yol=f"/mcp/{ANAHTAR}", yontem="GET", host=ALAN)
        self.assertEqual(kod, 405)
        self.assertIn("Allow: POST", bas)
        self.assertNotIn(ANAHTAR, self.gunluk.getvalue())
        self.assertNotIn("/mcp", self.gunluk.getvalue())

    def test_bozuk_istek_satiri_yolu_yansitmaz(self):
        kod, bas, govde = self.cagir(self.s, f"POST /mcp/{ANAHTAR} fazla HTTP/1.1\r\n\r\n".encode())
        self.assertEqual(kod, 400)
        self.assertNotIn(ANAHTAR, bas + govde.decode() + self.gunluk.getvalue())

    def test_bearer(self):
        self.assertEqual(self.istek(self.s, host=ALAN, Authorization=f"Bearer {ANAHTAR}")[0], 200)
        self.assertEqual(self.istek(self.s, host=ALAN, Authorization=f"bearer {ANAHTAR}")[0], 200)
        for deger in (None, "", "Bearer", f"Basic {ANAHTAR}", "Bearer " + ANAHTAR[:-1], "Bearer şüphe".encode().decode("latin-1")):
            kod, bas, _ = self.istek(self.s, host=ALAN, Authorization=deger)
            self.assertEqual(kod, 401, deger)
            self.assertIn("WWW-Authenticate: Bearer", bas)

    def test_yerel_istemci_de_anahtar_verir(self):
        self.assertEqual(self.istek(self.s)[0], 401)

    def test_host_ve_origin_izin_listesi(self):
        yol = f"/mcp/{ANAHTAR}"
        self.assertEqual(self.istek(self.s, yol=yol, host="kotu.example.com")[0], 403)
        self.assertEqual(self.istek(self.s, yol=yol, host=ALAN, Origin=f"https://{ALAN}")[0], 200)
        for o in ("https://kotu.example.com", f"http://{ALAN}", f"https://{ALAN}.kotu.example.com", "null", "http://["):
            self.assertEqual(self.istek(self.s, yol=yol, host=ALAN, Origin=o)[0], 403, o)
        s = self.sinif(anahtar=ANAHTAR, hostlar=[ALAN], originler=["https://istemci.example.com"])
        self.assertEqual(self.istek(s, yol=yol, host=ALAN, Origin="https://istemci.example.com")[0], 200)

    def test_vekil_basligi_anahtarla_kabul(self):
        self.assertEqual(self.istek(self.s, yol=f"/mcp/{ANAHTAR}", host=ALAN, X_Forwarded_For="192.0.2.1")[0], 200)


class AnahtarsizTesti(HttpTemel):
    def test_yalniz_yerel(self):
        s = self.sinif()
        self.assertEqual(self.istek(s)[0], 200)
        self.assertEqual(self.istek(s, host="localhost")[0], 200)
        self.assertEqual(self.istek(s, host=ALAN)[0], 403)
        self.assertEqual(self.istek(s, yol=f"/mcp/{ANAHTAR}")[0], 404)

    def test_tunel_basligi_reddedilir(self):
        s = self.sinif()
        for ad in sunucu.VEKIL_BASLIKLARI:
            self.assertEqual(self.istek(s, **{ad.replace("-", "_"): "192.0.2.1"})[0], 403, ad)

    def test_cift_host_reddedilir(self):
        ham = b"POST /mcp HTTP/1.1\r\nHost: localhost\r\nHost: kotu.example.com\r\nContent-Length: 2\r\n\r\n{}"
        self.assertEqual(self.cagir(self.sinif(), ham)[0], 403)


class AyarTesti(unittest.TestCase):
    def test_disari_acilan_anahtarsiz_reddedilir(self):
        for kw in ({"adres": "0.0.0.0"}, {"adres": "192.0.2.5"}, {"hostlar": [ALAN]}, {"originler": ["https://a.example.com"]}):
            with self.assertRaises(ValueError):
                sunucu.http_ayari(8765, **kw)
            self.assertTrue(sunucu.http_ayari(8765, anahtar=ANAHTAR, **kw))

    def test_zayif_anahtar(self):
        for a in ("", "kisa", "a" * 40, ANAHTAR[:31], ANAHTAR + "/", ANAHTAR + " ", ANAHTAR + "ş", ANAHTAR + "\n"):
            with self.assertRaises(ValueError) as c:
                sunucu.http_ayari(8765, anahtar=a)
            if len(a) > 5:
                self.assertNotIn(a, str(c.exception))

    def test_gecersiz_alan_adi(self):
        for h in ("https://a.example.com", "a.example.com:443", "*", "", "a/b", "a..b", ".a"):
            with self.assertRaises(ValueError, msg=h):
                sunucu.http_ayari(8765, anahtar=ANAHTAR, hostlar=[h])
        for o in ("a.example.com", "https://*", "https://a.example.com/yol", "null"):
            with self.assertRaises(ValueError, msg=o):
                sunucu.http_ayari(8765, anahtar=ANAHTAR, originler=[o])

    def test_anahtar_gosterimde_yok(self):
        self.assertNotIn(ANAHTAR, repr(sunucu.http_ayari(8765, anahtar=ANAHTAR)))


class GovdeVeSinirTesti(HttpTemel):
    def test_parcali_govde(self):
        govde = json.dumps(ileti()).encode()
        parcali = b"%x\r\n" % 10 + govde[:10] + b"\r\n" + b"%x;ek=1\r\n" % len(govde[10:]) + govde[10:] + b"\r\n0\r\n\r\n"
        s = self.sinif()
        self.assertEqual(self.istek(s, govde=parcali, Content_Length=None, Transfer_Encoding="chunked")[0], 200)
        self.assertEqual(self.istek(s, govde=parcali, Transfer_Encoding="chunked")[0], 400)       # ikisi birlikte
        self.assertEqual(self.istek(s, govde=parcali[:-20], Content_Length=None, Transfer_Encoding="chunked")[0], 400)
        self.assertEqual(self.istek(s, govde=b"FFFFFFFF\r\n", Content_Length=None, Transfer_Encoding="chunked")[0], 413)
        self.assertEqual(self.istek(s, govde=parcali, Content_Length=None, Transfer_Encoding="gzip")[0], 400)

    def test_uzunluk(self):
        s = self.sinif()
        self.assertEqual(self.istek(s, Content_Length="9" * 5000)[0], 413)
        self.assertEqual(self.istek(s, Content_Length=None)[0], 411)
        self.assertEqual(self.istek(s, Content_Length="+5")[0], 411)

    def test_icerik_turu(self):
        s = self.sinif()
        self.assertEqual(self.istek(s, Content_Type="text/plain")[0], 415)
        self.assertEqual(self.istek(s, Content_Type="application/json; charset=utf-8")[0], 200)

    def test_bozuk_ve_derin_json(self):
        for govde in (b"{", b"[" * 100_000, b"\xff"):
            kod, _, yanit = self.istek(self.sinif(sinir=200_000), govde=govde)
            self.assertEqual((kod, json.loads(yanit)["error"]["code"]), (400, -32700))

    def test_hiz_siniri(self):
        s = self.sinif(dakikada=2)
        self.assertEqual([self.istek(s)[0] for _ in range(3)], [200, 200, 429])
        self.assertIn("Retry-After:", self.istek(s)[1])

    def test_yetkisiz_istek_hiz_hakkini_harcamaz(self):
        s = self.sinif(anahtar=ANAHTAR, dakikada=1)
        self.assertEqual([self.istek(s)[0] for _ in range(3)], [401] * 3)
        self.assertEqual(self.istek(s, Authorization=f"Bearer {ANAHTAR}")[0], 200)

    def test_hiz_penceresi_kayar(self):
        t = [0.0]
        h = sunucu.HizSiniri(1, saat=lambda: t[0])
        self.assertEqual((h.al(), h.al() > 0), (0, True))
        t[0] = 60.0
        self.assertEqual(h.al(), 0)

    def test_arac_cagrilari_tek_tek_ve_kuyruk_sinirli(self):
        giris, birak, ayni_anda, en_cok = threading.Event(), threading.Event(), [0], [0]

        class Yavas(SahteAraclar):
            def cagir(self, ad, argumanlar):
                ayni_anda[0] += 1
                en_cok[0] = max(en_cok[0], ayni_anda[0])
                giris.set()
                birak.wait(10)
                ayni_anda[0] -= 1
                return super().cagir(ad, argumanlar)

        with mock.patch.object(sunucu, "EN_COK_BEKLEYEN", 2):
            s = self.sinif(isleyici=Isleyici(Yavas()))
        kodlar = []

        def cagri():
            govde = json.dumps(ileti("tools/call", name="yanki")).encode()
            h = s.__new__(s)
            h.rfile = io.BytesIO(b"POST /mcp HTTP/1.1\r\nHost: localhost\r\nContent-Length: %d\r\n\r\n" % len(govde) + govde)
            h.wfile, h.client_address, h.server, h.request = io.BytesIO(), ("127.0.0.1", 0), None, None
            h.close_connection = True
            h.handle_one_request()
            kodlar.append(int(h.wfile.getvalue().split(b" ")[1]))
        with redirect_stderr(io.StringIO()):
            ipler = [threading.Thread(target=cagri) for _ in range(2)]
            ipler[0].start()
            self.assertTrue(giris.wait(10))
            ipler[1].start()
            for _ in range(1000):                       # ikinci çağrı sıraya girene kadar
                cagri()
                if kodlar and kodlar[-1] == 503:
                    break
            cagri_ping = self.istek(s)[0]               # araç çalışırken ping beklemez
            birak.set()
            for ip in ipler:
                ip.join(10)
        self.assertEqual(cagri_ping, 200)
        self.assertEqual(en_cok[0], 1)
        self.assertEqual(sorted(k for k in kodlar if k != 503), [200, 200])


class ProtokolBasligiTesti(HttpTemel):
    def test_bildirim_202(self):
        kod, bas, govde = self.istek(self.sinif(), {"jsonrpc": "2.0", "method": "notifications/initialized"})
        self.assertEqual((kod, govde), (202, b""))
        self.assertIn("Content-Length: 0", bas)

    def test_el_sikismali_surum_basligi(self):
        s = self.sinif()
        self.assertEqual(self.istek(s, MCP_Protocol_Version="2025-06-18", Mcp_Session_Id="uydurma")[0], 200)
        kod, _, govde = self.istek(s, MCP_Protocol_Version="1999-01-01")
        self.assertEqual((kod, json.loads(govde)["error"]["code"]), (400, -32022))
        self.assertEqual(self.istek(s, ileti("initialize", protocolVersion="2099-01-01"), MCP_Protocol_Version="2099-01-01")[0], 200)

    def test_oturumsuz_basarili(self):
        kod, _, govde = self.istek(self.sinif(), modern("tools/call", name="yanki", arguments={}),
                                   MCP_Protocol_Version=OTURUMSUZ, Mcp_Method="tools/call", Mcp_Name="=?base64?eWFua2k=?=")
        self.assertEqual((kod, json.loads(govde)["result"]["resultType"]), (200, "complete"))

    def test_oturumsuz_baslik_uyusmazligi(self):
        s, m = self.sinif(), modern("tools/call", name="yanki")
        tam = {"MCP_Protocol_Version": OTURUMSUZ, "Mcp_Method": "tools/call", "Mcp_Name": "yanki"}
        self.assertEqual(self.istek(s, m, **tam)[0], 200)
        for ad, deger in (("MCP_Protocol_Version", None), ("MCP_Protocol_Version", "2025-11-25"), ("Mcp_Method", None),
                          ("Mcp_Method", "tools/list"), ("Mcp_Name", None), ("Mcp_Name", "baska"), ("Mcp_Name", "=?base64?!?=")):
            kod, _, govde = self.istek(s, m, **{**tam, ad: deger})
            self.assertEqual((kod, json.loads(govde)["error"]["code"]), (400, -32020), (ad, deger))

    def test_oturumsuz_hata_durumlari(self):
        s = self.sinif()
        kod, _, govde = self.istek(s, modern("ping"), MCP_Protocol_Version=OTURUMSUZ, Mcp_Method="ping")
        self.assertEqual((kod, json.loads(govde)["error"]["code"]), (404, -32601))
        m = ileti("tools/list", _meta={META_SURUM: "2099-01-01", META_YETENEK: {}})
        kod, _, govde = self.istek(s, m, MCP_Protocol_Version="2099-01-01")
        hata = json.loads(govde)["error"]
        self.assertEqual((kod, hata["code"], hata["data"]), (400, -32022, {"supported": list(TUM_SURUMLER), "requested": "2099-01-01"}))
        self.assertEqual(self.istek(s, ileti("tools/list"), MCP_Protocol_Version=OTURUMSUZ)[0], 400)


class KomutTesti(unittest.TestCase):
    def kos(self, *argv, anahtar=None):
        out, err = io.StringIO(), io.StringIO()
        ortam = {} if anahtar is None else {sunucu.ANAHTAR_DEGISKENI: anahtar}
        with mock.patch.dict(os.environ, ortam), mock.patch.object(sunucu, "http_calistir", return_value=0) as c, \
                redirect_stdout(out), redirect_stderr(err):
            try:
                kod = komut.main(list(argv))
            except SystemExit as e:
                kod = e.code
        return kod, c, out.getvalue(), err.getvalue()

    def test_anahtar_uretimi_gecerli_ve_her_seferinde_baska(self):
        a, b = (self.kos("anahtar")[2].strip() for _ in range(2))
        self.assertNotEqual(a, b)
        self.assertEqual(sunucu.anahtar_denetle(a), a)

    def test_tunel_anahtarsiz_baslamaz(self):
        kod, c, _, err = self.kos("--http", "8765", "--http-host", ALAN)
        self.assertEqual((kod, c.called), (2, False))
        self.assertIn(sunucu.ANAHTAR_DEGISKENI, err)

    def test_tunel_anahtarla(self):
        kod, c, out, err = self.kos("--http", "8765", "--http-host", ALAN, "--http-dakikada", "30", anahtar=ANAHTAR)
        ayar = c.call_args.kwargs["ayar"]
        self.assertEqual((kod, ayar.anahtar, ayar.hostlar, ayar.dakikada), (0, ANAHTAR, frozenset({ALAN}), 30))
        self.assertNotIn(ANAHTAR, out + err)

    def test_bos_anahtar_anahtarsiz_sayilmaz(self):
        self.assertEqual(self.kos("--http", "8765", anahtar="")[0], 2)

    def test_http_secenekleri_http_ister(self):
        self.assertEqual(self.kos("--http-host", ALAN)[0], 2)

    def test_baslangic_iletisinde_anahtar_yok(self):
        class Sahte:
            def __init__(self, adres, sinif):
                pass

            def serve_forever(self):
                raise KeyboardInterrupt

            def server_close(self):
                pass
        err = io.StringIO()
        with redirect_stderr(err):
            kod = sunucu.http_calistir(Isleyici(SahteAraclar()), 8765, sunucu_sinifi=Sahte,
                                       ayar=sunucu.http_ayari(8765, "0.0.0.0", anahtar=ANAHTAR, hostlar=[ALAN]))
        self.assertEqual(kod, 0)
        self.assertNotIn(ANAHTAR, err.getvalue())
        self.assertIn("şifrelenmez", err.getvalue())

    def test_httpde_yerel_dosya_parametresi_kapali(self):
        with tempfile.TemporaryDirectory() as dizin, \
                mock.patch.dict(os.environ, {"HUKUKKIT_MEVZUAT_DIZIN": dizin, "HUKUKKIT_KARAR_DIZIN": dizin}), \
                mock.patch.object(sunucu, "http_calistir", return_value=0) as calistir:
            self.assertEqual(komut.main(["--http", "8765"]), 0)
        for tanim in calistir.call_args.args[0].araclar.tanimlar():
            self.assertNotIn("dosya", tanim["inputSchema"]["properties"], tanim["name"])

    def test_port_dolu(self):
        def dolu(*_a):
            raise OSError(48, "Address already in use")
        err = io.StringIO()
        with redirect_stderr(err):
            self.assertEqual(sunucu.http_calistir(Isleyici(SahteAraclar()), 8765, sunucu_sinifi=dolu), 2)
        self.assertIn("dinlenemedi", err.getvalue())


if __name__ == "__main__":
    unittest.main()
