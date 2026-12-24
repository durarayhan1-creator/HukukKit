"""mcp/ testleri: JSON-RPC protokolü, stdio döngüsü, araçlar, `dosya` yol denetimi, HTTP işleyicisi ve gerçek boru hattı
(alt süreç). AĞ YOK: süreç içinde ve alt süreçte tests/_yol.py ağı engeller; HTTP testleri soket açmaz (sahte rfile/wfile).
Bütün veriler uydurmadır (yıl 2099, kanun 9999)."""
import _yol  # noqa: F401  (ilk iş: src yolu, ayar yalıtımı, ağ engeli)

import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

from test_karar_hizmet import karar_html
from test_karar_aym import AYM_METIN, aym_bb, aym_yaniti
from test_karar_istemci import SahteSaat, SahteTasiyici, arama_yaniti, karar_yaniti, oge, zarf
from test_mevzuat_istemci import Tasiyici, arama_yaniti as m_arama, kayit, metin_yaniti

from hukukkit import ayar, cli
from hukukkit.hatalar import AgHatasi
from hukukkit.karar.atif import BASLIK_EK, BASLIK_KAYNAK
from hukukkit.mcp import araclar as ar
from hukukkit.mcp import komut, protokol, sunucu
from hukukkit.mcp.araclar import UYARI, Araclar, guvenli_dosya, mevzuat_dizini
from hukukkit.mcp.protokol import Isleyici
from hukukkit.mevzuat import yerel
import datetime

# Uydurma künyeler 2099 yılındadır: gelecek tarih denetiminin dayanağı testte 2100'e çekilir.
_BUGUN = mock.patch("hukukkit.karar.kart.bugun", return_value=datetime.date(2100, 1, 1))


_TEK_PENCERE = mock.patch.dict(os.environ, {"HUKUKKIT_PENCERE_SAYISI": "1"})


def setUpModule():
    _BUGUN.start()
    _TEK_PENCERE.start()          # bu modül pencere dışı davranışı sınar; pencereli arama: test_karar_pencere


def tearDownModule():
    _TEK_PENCERE.stop()
    _BUGUN.stop()


HTML = (_yol.FIXTURES / "mevzuat" / "sentetik-kanun.html").read_bytes()


def istek(no, yontem, params=None):
    d = {"jsonrpc": "2.0", "id": no, "method": yontem}
    if params is not None:
        d["params"] = params
    return d


def cagri(no, ad, argumanlar=None):
    return istek(no, "tools/call", {"name": ad, "arguments": argumanlar or {}})



def iki_zaman_asimi(ileti="ağ hatası: zaman aşımı"):
    """Zaman aşımı + yeniden denemenin zaman aşımı (ag.Erisim zaman aşımında bir kez yeniden dener)."""
    return (AgHatasi(ileti), AgHatasi(ileti))

class Taban(unittest.TestCase):
    def setUp(self):
        g = tempfile.TemporaryDirectory()
        self.addCleanup(g.cleanup)
        self.gecici = Path(g.name)
        self.saat = SahteSaat()
        self.gunluk: list[str] = []

    def kur(self, karar=(), mevzuat=(), dizin=None, aym=()):
        self.kt, self.mt, self.at = SahteTasiyici(*karar), Tasiyici(*mevzuat), SahteTasiyici(*aym)
        self.araclar = Araclar(onbellek=self.gecici / "o", mevzuat_dizin=dizin, dizin_ayardan=False,
                               karar_tasiyici=self.kt, aym_tasiyici=self.at, mevzuat_tasiyici=self.mt, saat=self.saat.simdi,
                               uyu=self.saat.uyu, gunluk=self.gunluk.append)
        self.isleyici = Isleyici(self.araclar)
        return self.isleyici

    def cagir(self, ad, argumanlar=None):
        if ad == "karar_ara" and isinstance(argumanlar, dict) and not {"mahkeme", "kol", "dosya"} & set(argumanlar):
            # kol seçimi öncesi varsayılan kaynak: Bedesten türleri
            argumanlar = {**argumanlar, "mahkeme": ["yargitay", "danistay", "istinaf", "yerel", "kyb"]}
        if ad == "karar_ara" and isinstance(argumanlar, dict) and "dosya" not in argumanlar:
            # varsayılan çıktı DOĞRULANMADI kartları listelemez; bu sınıftaki testler kart alanlarını sınar
            # (sahte metinsiz kartlar DOĞRULANMADI). Varsayılan süzme tests/test_cikti_ozeti.py'de sınanır.
            argumanlar = {"dogrulanmadi": True, **argumanlar}
        yanit = self.isleyici.isle(cagri(1, ad, argumanlar))
        self.assertNotIn("error", yanit)
        sonuc = yanit["result"]
        self.assertEqual(json.loads(sonuc["content"][0]["text"]) if not sonuc["isError"] else None,
                         None if sonuc["isError"] else sonuc["structuredContent"])
        return sonuc


# ------------------------------------------------------------------ protokol
class Protokol(Taban):
    def setUp(self):
        super().setUp()
        self.kur()

    def test_initialize_surum_pazarligi(self):
        for istenen, beklenen in (("2025-03-26", "2025-03-26"), ("1999-01-01", protokol.SURUMLER[0]),
                                  (None, protokol.SURUMLER[0])):
            with self.subTest(istenen=istenen):
                y = self.isleyici.isle(istek(1, "initialize", {"protocolVersion": istenen, "capabilities": {}}))
                r = y["result"]
                self.assertEqual(r["protocolVersion"], beklenen)
                self.assertEqual(r["serverInfo"]["name"], "hukukkit")
                self.assertIn("tools", r["capabilities"])
                self.assertIn("siz doğrulayın", r["instructions"])

    def test_ping_ve_kimlik_turleri(self):
        self.assertEqual(self.isleyici.isle(istek("a", "ping")), {"jsonrpc": "2.0", "id": "a", "result": {}})
        self.assertEqual(self.isleyici.isle(istek(7, "ping"))["id"], 7)
        y = self.isleyici.isle({"jsonrpc": "2.0", "id": True, "method": "ping"})
        self.assertEqual(y["error"]["code"], protokol.GECERSIZ_ISTEK)

    def test_hata_kodlari(self):
        self.assertEqual(self.isleyici.metin_isle(b"{bozuk")["error"]["code"], -32700)
        self.assertEqual(self.isleyici.metin_isle(b"\xff\xfe")["error"]["code"], -32700)
        self.assertEqual(self.isleyici.isle([istek(1, "ping")])["error"]["code"], -32600)
        self.assertEqual(self.isleyici.isle({"id": 1, "method": "ping"})["error"]["code"], -32600)
        self.assertEqual(self.isleyici.isle(istek(1, "yok/boyle"))["error"]["code"], -32601)
        self.assertEqual(self.isleyici.isle(istek(1, "tools/list", [1]))["error"]["code"], -32602)
        self.assertEqual(self.isleyici.isle(cagri(1, "bilinmeyen"))["error"]["code"], -32602)
        y = self.isleyici.isle(istek(1, "tools/call", {"name": "karar_ara", "arguments": "x"}))
        self.assertEqual(y["error"]["code"], -32602)

    def test_bildirim_ve_istemci_yaniti_yanitsiz(self):
        self.assertIsNone(self.isleyici.isle({"jsonrpc": "2.0", "method": "notifications/initialized"}))
        self.assertIsNone(self.isleyici.isle({"jsonrpc": "2.0", "method": "tools/call", "params": {"name": "karar_ara"}}))
        self.assertIsNone(self.isleyici.isle({"jsonrpc": "2.0", "id": 5, "result": {}}))
        self.assertEqual(self.kt.cagrilar, [])

    def test_arac_listesi(self):
        araclar = self.isleyici.isle(istek(1, "tools/list"))["result"]["tools"]
        self.assertEqual([a["name"] for a in araclar],
                         ["karar_ara", "karar_getir", "mevzuat_madde", "mevzuat_kart", "degisiklik_koprusu", "dogrula",
                          "atif_listesi"])
        for a in araclar:
            self.assertEqual(a["inputSchema"]["type"], "object")
            self.assertFalse(a["inputSchema"]["additionalProperties"])
            # mevzuat araçlarının açıklamasında UYARI yok (sade mevzuat kartı); öteki araçlarda var
            if a["name"] in ("mevzuat_madde", "mevzuat_kart", "degisiklik_koprusu"):
                self.assertNotIn(UYARI, a["description"])
            else:
                self.assertIn(UYARI, a["description"])
            self.assertNotIn("dosya", a["inputSchema"]["properties"])       # ayar yok: dosya yayımlanmaz


# ------------------------------------------------------------------ stdio döngüsü
class Stdio(Taban):
    def calistir(self, *satirlar: bytes, sinir=sunucu.EN_COK_ILETI):
        girdi, cikti, err = io.BytesIO(b"".join(satirlar)), io.BytesIO(), io.StringIO()
        with redirect_stderr(err):
            kod = sunucu.stdio_calistir(self.isleyici, girdi, cikti, sinir=sinir)
        satirlar = cikti.getvalue().decode("utf-8").splitlines()
        return kod, [json.loads(s) for s in satirlar], err.getvalue()

    def satir(self, d) -> bytes:
        return json.dumps(d).encode("utf-8") + b"\n"

    def test_sirali_yanitlar_bos_satir_ve_bitis(self):
        self.kur()
        kod, yanitlar, _ = self.calistir(self.satir(istek(1, "initialize", {})), b"\n",
                                         self.satir({"jsonrpc": "2.0", "method": "notifications/initialized"}),
                                         self.satir(istek(2, "ping")), self.satir(istek(3, "tools/list")))
        self.assertEqual(kod, 0)
        self.assertEqual([y["id"] for y in yanitlar], [1, 2, 3])

    def test_cok_buyuk_satir_atlanir_dongu_surer(self):
        self.kur()
        kod, yanitlar, _ = self.calistir(b'{"x":"' + b"a" * 300 + b'"}\n', self.satir(istek(2, "ping")), sinir=100)
        self.assertEqual(yanitlar[0]["error"]["code"], -32600)
        self.assertEqual(yanitlar[1], {"jsonrpc": "2.0", "id": 2, "result": {}})

    def test_son_satir_sonu_olmadan(self):
        self.kur()
        _, yanitlar, _ = self.calistir(json.dumps(istek(9, "ping")).encode())
        self.assertEqual(yanitlar[0]["id"], 9)

    def test_vekil_karakter_bozuk_utf8_crlf_bom_dongu_surer(self):
        self.kur()
        kod, yanitlar, _ = self.calistir(b'{"jsonrpc":"2.0","id":"\\ud800","method":"ping"}\n', b"\xff\xfe\x00\n",
                                         b'{"jsonrpc":"2.0","id":2,"method":"ping"}\r\n',
                                         b'\xef\xbb\xbf{"jsonrpc":"2.0","id":3,"method":"ping"}\n')
        self.assertEqual(kod, 0)
        self.assertEqual(yanitlar[0]["id"], "\ud800")
        self.assertEqual(yanitlar[1]["error"]["code"], -32700)
        self.assertEqual([y.get("id") for y in yanitlar[2:]], [2, 3])

    def test_sinirdaki_satir_kabul_bir_fazlasi_ret(self):
        self.kur()
        ileti = json.dumps(istek(1, "ping")).encode()
        dolgu = lambda n: ileti[:-1] + b' ' * (n - len(ileti)) + b"}"
        _, y, _ = self.calistir(dolgu(100) + b"\n", dolgu(101) + b"\n", sinir=101)
        self.assertEqual(y[0]["id"], 1)
        self.assertEqual(y[1]["id"], 1)
        _, y, _ = self.calistir(dolgu(102) + b"\n", sinir=101)
        self.assertEqual(y[0]["error"]["code"], -32600)

    def test_kirik_boru_temiz_cikis(self):
        self.kur()

        class Kirik(io.BytesIO):
            def write(self, b):
                raise BrokenPipeError
        with redirect_stderr(io.StringIO()):
            kod = sunucu.stdio_calistir(self.isleyici, io.BytesIO(self.satir(istek(1, "ping")) * 2), Kirik())
        self.assertEqual(kod, 0)

    def test_aracin_stdout_yazisi_protokole_karismaz(self):
        self.kur()

        def gurultulu(a):
            print("KAZARA STDOUT")
            return {"kartlar": []}
        self.araclar.atif_listesi = gurultulu
        kod, yanitlar, err = self.calistir(self.satir(cagri(1, "atif_listesi")))
        self.assertEqual(len(yanitlar), 1)
        self.assertIn("KAZARA STDOUT", err)
        self.assertIn("atif_listesi", self.gunluk[-1])

    def test_beklenmeyen_istisna_isError_ayrinti_yok(self):
        self.kur()

        def patlayan(a):
            raise KeyError("GİZLİ-AYRINTI")
        self.araclar.atif_listesi = patlayan
        _, yanitlar, err = self.calistir(self.satir(cagri(1, "atif_listesi")), self.satir(istek(2, "ping")))
        yanitlar.sort(key=lambda y: y["id"])        # ping bekleyen araç çağrısının önüne geçebilir (sunucu.oncelik)
        r = yanitlar[0]["result"]
        self.assertTrue(r["isError"])
        self.assertIn("iç hata (KeyError: anahtar alan adı biçiminde değil, yazılmadı)", r["content"][0]["text"])
        self.assertNotIn("GİZLİ", json.dumps(yanitlar, ensure_ascii=False) + err)
        self.assertEqual([y["id"] for y in yanitlar], [1, 2])


# ------------------------------------------------------------------ karar araçları
# kol çözülünce ana listelerden sonra kademe 1 için TEK genel kurul isteği (karar.arama adım 8).
GK_BOS = arama_yaniti()

@mock.patch.dict(os.environ, _yol.ESKI_ARAMA)   # alaka-sıra öncesi akış (bkz. _yol)
class KararAraclari(Taban):
    def test_ara_kartlar_durum_baglanti_kademe_ve_ek(self):
        self.kur(karar=[arama_yaniti(oge("k1", tarih="05.02.2099"), oge("k2", tarih="01.02.2099")), GK_BOS,
                        karar_yaniti(karar_html(tarih="05.02.2099"))])
        r = self.cagir("karar_ara", {"sorgu": "tahliye", "oku": 1})
        self.assertFalse(r["isError"])
        s = r["structuredContent"]
        k1, k2 = s["kartlar"]
        self.assertEqual((k1["durum"], k2["durum"]), ("OKUNDU", "YALNIZ_KÜNYE"))
        self.assertEqual(k1["resmi_baglanti"], "https://mevzuat.adalet.gov.tr/ictihat/k1")
        self.assertNotIn("guncellik", json.dumps(s, ensure_ascii=False))
        self.assertNotIn("DOĞRULANAMADI", json.dumps(s, ensure_ascii=False))
        self.assertEqual((k1["bulma_kademesi"], k1["gonderilen_sorgu"], k1["alaka_sirasi"], k1["karar_tarihi"], k1["kaynak"]),
                         ("ifade", "+tahliye", 1, "05.02.2099", "bedesten.adalet.gov.tr/emsal-karar"))
        self.assertIsNone(k1["kunye_uyarisi"])
        self.assertIn("bulma kademesi: ifade", k1["kart"]["neden_bu_sonuc"])
        self.assertEqual(s["arama"]["listeler"][0]["kademe"], "ifade")
        self.assertEqual([k1["kart_no"], k2["kart_no"]], [1, 2])
        self.assertTrue(s["kaynak_linkleri"].startswith(BASLIK_KAYNAK))
        self.assertTrue(s["ek"].startswith(BASLIK_EK))
        self.assertIn("k2", s["ek"])
        self.assertNotIn("ictihat/k1", s["ek"])
        self.assertEqual(s["uyari"], UYARI)
        self.assertIn(UYARI, r["content"][0]["text"])
        self.assertNotIn("tahliye", " ".join(self.gunluk))                 # günlükte sorgu yok
        self.assertIn("karar_ara durum=OKUNDU:1,YALNIZ_KÜNYE:1", self.gunluk[-1])

    def test_erisim_siniri_erisilemedi_yineleme_yok(self):
        self.kur(karar=[zarf({}, durum=403)])
        s = self.cagir("karar_ara", {"sorgu": "tahliye"})["structuredContent"]
        self.assertEqual((s["durum"], s["kartlar"]), ("ERİŞİLEMEDİ", []))
        self.assertIn("ERİŞİLEMEDİ", s["ek"])
        self.assertIn("yinelemeyin", s["yonerge"])
        self.assertEqual(len(self.kt.cagrilar), 1)
        s = self.cagir("karar_ara", {"sorgu": "tahliye"})["structuredContent"]   # engel diskte: ağa gitmez
        self.assertEqual(s["durum"], "ERİŞİLEMEDİ")
        self.assertEqual(len(self.kt.cagrilar), 1)

    def test_zaman_asimi_erisilemedi(self):
        self.kur(karar=[*iki_zaman_asimi("ağ hatası: zaman aşımı (TimeoutError)")])
        r = self.cagir("karar_ara", {"sorgu": "tahliye"})
        self.assertFalse(r["isError"])
        self.assertIn("zaman aşımı", r["structuredContent"]["durum_nedeni"])
        self.assertIn("ERİŞİLEMEDİ", r["structuredContent"]["ek"])

    def test_oku_sirasinda_zaman_asimi_kart_erisilemedi(self):
        self.kur(karar=[arama_yaniti(oge("k1")), GK_BOS, *iki_zaman_asimi("ağ hatası: zaman aşımı (TimeoutError)")])
        s = self.cagir("karar_ara", {"sorgu": "tahliye", "oku": 1})["structuredContent"]
        self.assertEqual(s["kartlar"][0]["durum"], "ERİŞİLEMEDİ")
        self.assertIn("yinelemeyin", s["yonerge"])
        self.assertIn("durum: ERİŞİLEMEDİ", s["ek"])

    def test_getir_aramadaki_kunyeyle_okundu_ve_metin(self):
        self.kur(karar=[arama_yaniti(oge("k1")), karar_yaniti(karar_html()), karar_yaniti(karar_html())])
        self.cagir("karar_ara", {"sorgu": "tahliye"})
        s = self.cagir("karar_getir", {"kimlik": "k1"})["structuredContent"]
        self.assertEqual(s["kartlar"][0]["durum"], "OKUNDU")
        self.assertEqual(s["kartlar"][0]["kart_no"], 2)
        self.assertNotIn("metin", s)
        s = self.cagir("karar_getir", {"kimlik": "k1", "metin": True})["structuredContent"]
        self.assertIn("Uydurma", s["metin"])

    def test_getir_kunye_alanlari_ve_gecersiz_kimlik(self):
        self.kur(karar=[karar_yaniti(karar_html())])
        s = self.cagir("karar_getir", {"kimlik": "k1", "esas": "2099/77", "karar": "2099/2"})["structuredContent"]
        self.assertEqual(s["kartlar"][0]["durum"], "YALNIZ_KÜNYE")
        r = self.cagir("karar_getir", {"kimlik": "../x"})
        self.assertTrue(r["isError"])
        self.assertEqual(len(self.kt.cagrilar), 1)

    def test_mahkeme_tur_listesi_disi_reddedilir(self):
        self.kur()
        r = self.cagir("karar_ara", {"sorgu": "tahliye", "mahkeme": ["xyz"]})    # mahkeme: tür listesiyle sınırlı
        self.assertTrue(r["isError"])
        self.assertEqual((self.kt.cagrilar, self.mt.cagrilar), ([], []))

    def test_veri_tanimi_disi_degerler_reddedilmez(self):
        """Sorgu kalıp denetimi yok: ad-soyad, e-posta, IBAN, 11 hane, telefon, adres reddedilmez."""
        self.kur()
        for sorgu in ("Ahmet Yılmaz kira tespiti", "kira a@ornek.test", "kira TR00 0000 0000 0000 0000 0000 00",
                      "kira 12345678901", "2024/123 esas kira", "kira 0500 000 00 00",
                      "Örnek Mah. Deneme Sok. No: 0"):
            with self.subTest(sorgu=sorgu):
                r = self.cagir("karar_ara", {"sorgu": sorgu})
                metin = json.dumps(r, ensure_ascii=False)
                self.assertNotIn("kişisel veri", metin)
        self.assertGreater(len(self.kt.cagrilar), 0)

    def test_arguman_denetimi(self):
        self.kur()
        for ad, arg in (("karar_ara", {}), ("karar_ara", {"sorgu": 5}), ("karar_ara", {"sorgu": "x", "oku": 9}),
                        ("karar_ara", {"sorgu": "x", "oku": True}), ("karar_ara", {"sorgu": "x", "fazla": 1}),
                        ("karar_ara", {"sorgu": "x", "sirala": "tarih"}), ("karar_ara", {"sorgu": "x", "siralama": "rastgele"}),
                        ("karar_ara", {"sorgu": "x" * 2000}), ("karar_ara", {"sorgu": "x", "mahkeme": 5}),
                        ("karar_ara", {"sorgu": "x", "mahkeme": ["sayistay"]}), ("karar_ara", {"sorgu": "x", "adet": 101}),
                        ("karar_ara", {"sorgu": "x", "adet": 0}), ("karar_ara", {"sorgular": "tek dize"}),
                        ("karar_ara", {"sorgular": []}), ("karar_ara", {"sorgu": "!!! ???"}),
                        ("karar_ara", {"sorgular": ["kira", "..."]}), ("karar_ara", {"sorgu": "  "}),
                        ("karar_getir", {"kimlik": "aym-bb:yanlis"}),
                        ("karar_getir", {"kimlik": "k1", "metin": "evet"}),
                        ("mevzuat_kart", {"kanun": "1.5.9999", "maddeler": []}),
                        ("mevzuat_kart", {"kanun": "1.5.9999", "maddeler": ["1"] * 21}),
                        ("atif_listesi", {"kartlar": [{"tur": "karar"}]})):
            with self.subTest(ad=ad, arg=str(arg)[:40]):
                self.assertTrue(self.cagir(ad, arg)["isError"])
        self.assertEqual((self.kt.cagrilar, self.mt.cagrilar, self.at.cagrilar), ([], [], []))

    def test_sema_turler_ve_aciklamalar(self):
        self.kur()
        tanim = {a["name"]: a for a in self.araclar.tanimlar()}
        ara = tanim["karar_ara"]["inputSchema"]["properties"]
        self.assertEqual(set(ara), {"sorgu", "sorgular", "mahkeme", "adet", "siralama", "oku", "daire", "esas", "karar",
                                    "tarih_bas", "tarih_bit", "sayfa", "kaynak_baslangic", "pencere_sayisi",
                                    "pencere_k", "kaynak_sayfa_sayisi", "alaka_metin_sayisi", "aym_metin_sayisi",
                                    "sure_butcesi", "devam", "metin_kotasi", "dogrulanmadi", "kademe_adet",
                                    "istek_butcesi", "kol", "yerel", "zenginlestir", "karsi_gorus",
                                    "alaka_denetimi"})
        self.assertEqual(ara["kol"]["enum"], ["hukuk", "ceza", "idare", "vergi", "otomatik"])
        self.assertEqual(tanim["karar_ara"]["inputSchema"]["required"], [])
        self.assertEqual(ara["siralama"]["enum"], ["alaka_tarih", "alaka", "tarih"])
        self.assertEqual((ara["adet"]["minimum"], ara["adet"]["maximum"]), (1, 100))
        for kod in ("yargitay", "danistay", "istinaf", "yerel", "kyb", "aym_bb", "aym_norm", "emsal", "aym", "bireysel",
                    "norm"):
            self.assertIn(kod, ara["mahkeme"]["items"]["enum"])
        tum = json.dumps(list(tanim.values()), ensure_ascii=False)
        for yasak in ("kapsam dışı", "güncellik", "DOĞRULANAMADI"):
            self.assertNotIn(yasak, tum)
        self.assertIn("aym-bb:", tanim["karar_getir"]["inputSchema"]["properties"]["kimlik"]["description"])
        kimlik_aciklamasi = tanim["karar_getir"]["inputSchema"]["properties"]["kimlik"]["description"]
        for onek in ("emsal:<id>", "danistay-ka:<id>"):
            self.assertIn(onek, kimlik_aciklamasi)
        for kod in ("uyap_emsal", "danistay_ka", "uyap", "karararama"):
            self.assertIn(kod, ara["mahkeme"]["items"]["enum"])
            self.assertIn(kod, ara["mahkeme"]["description"])
        self.assertIn("uyap_emsal", tanim["karar_ara"]["description"])
        self.assertIn("danistay_ka", tanim["karar_ara"]["description"])
        self.assertNotIn("kişisel veri kalıbı", tum)
        self.assertNotIn("T.C. kimlik no", tum)
        for ad in ("mevzuat_madde", "mevzuat_kart"):
            self.assertNotIn("pdf", tanim[ad]["inputSchema"]["properties"])
            self.assertNotIn("değişiklik", tanim[ad]["description"].lower())
        self.assertNotIn("güncellik", ar.__doc__)

    def test_aym_arama_ve_getir(self):
        self.kur(aym=[aym_yaniti(aym_bb()), aym_yaniti(aym_bb(icerik=AYM_METIN))])
        s = self.cagir("karar_ara", {"sorgu": "adil yargılanma", "mahkeme": ["aym"], "adet": 1})["structuredContent"]
        (k,) = s["kartlar"]
        self.assertEqual(k["atif"], "Anayasa Mahkemesi İkinci Bölüm, B. No: 2099/77, 21.12.2099")
        self.assertEqual(k["kaynak"], "kararlarbilgibankasi.anayasa.gov.tr")
        self.assertTrue(k["resmi_baglanti"].startswith(
            "https://kararlarbilgibankasi.anayasa.gov.tr/kbb/pages/search/BireyselBasvuru?id="))
        self.assertEqual(self.at.cagrilar[0][1], {"kararTipi": "BireyselBasvuru", "query": '+"adil yargılanma"', "page": 1,
                                                  "size": 1})
        self.assertEqual(self.kt.cagrilar, [])
        tum = json.dumps(s, ensure_ascii=False)
        for ad in ("UYDURMA BAŞVURUCU", "ÜYE ADI", "RAPORTÖR ADI", "KONU METNİ"):
            self.assertNotIn(ad, tum)
        s = self.cagir("karar_getir", {"kimlik": k["kart"]["kimlik"]})["structuredContent"]
        self.assertEqual(s["kartlar"][0]["durum"], "OKUNDU", s["kartlar"][0]["durum_nedeni"])
        self.assertNotIn("UYDURMA BAŞVURUCU", json.dumps(s, ensure_ascii=False))
        self.assertNotIn("UYDURMA BAŞVURUCU", " ".join(self.gunluk))

    def test_karisik_aramada_aym_erisilemezse_bedesten_doner_ek_satiri(self):
        self.kur(karar=[arama_yaniti(oge("k1")), GK_BOS], aym=[zarf({}, durum=503)])
        s = self.cagir("karar_ara", {"sorgu": "tahliye", "mahkeme": ["yargitay", "aym"]})["structuredContent"]
        self.assertEqual([k["kart"]["kimlik"] for k in s["kartlar"]], ["k1"])
        self.assertIn("Anayasa Mahkemesi bireysel başvuru araması (ifade kademesi) — durum: ERİŞİLEMEDİ", s["ek"])
        self.assertNotIn("(kayıt yok)", s["ek"])
        self.assertIn("yinelemeyin", s["yonerge"])
        self.assertEqual(len(self.at.cagrilar), 1)                        # sonraki kademe denenmedi


# ------------------------------------------------------------------ mevzuat araçları
class MevzuatAraclari(Taban):
    def test_kart_dogrulandi_ve_baglantilar(self):
        self.kur(mevzuat=[metin_yaniti()])
        s = self.cagir("mevzuat_kart", {"kanun": "1.5.9999", "maddeler": ["1"]})["structuredContent"]
        k = s["kartlar"][0]
        self.assertEqual((k["tur"], k["durum"]), ("mevzuat", "OKUNDU"))
        self.assertNotIn("guncellik", k)
        self.assertTrue(k["resmi_baglanti"].startswith("https://www.mevzuat.gov.tr/mevzuat?MevzuatNo=9999"))
        self.assertTrue(k["pdf_baglantisi"].endswith("1.5.9999.pdf"))
        self.assertTrue(k["rg_baglantisi"].startswith("https://www.resmigazete.gov.tr/"))
        self.assertTrue(k["alinma_zamani"])
        self.assertEqual(k["kart"]["tur"], "mevzuat")
        self.assertIn("(kayıt yok)", s["ek"])

    def test_madde_metin_ve_kart_fazladan_istek_yok(self):
        self.kur(mevzuat=[metin_yaniti()])
        s = self.cagir("mevzuat_madde", {"kanun": "1.5.9999", "madde": "1"})["structuredContent"]
        n = len(self.mt.cagrilar)                                         # yalnız metin (pdf varsayılanı false)
        self.assertEqual(n, 1)
        self.assertEqual(self.mt.cagrilar[0][0], "GET")
        self.assertEqual(s["kartlar"][0]["durum"], "OKUNDU")
        self.assertTrue(s["madde"]["bulundu"])
        self.assertIn("uydurma bir deneme", s["madde"]["metin"])
        # ikinci çağrı: yeni istemci, metin disk önbelleğinden; istek gitmez
        sayiyla = self.cagir("mevzuat_madde", {"kanun": "1.5.9999", "madde": 1})["structuredContent"]
        self.assertEqual(sayiyla["madde"], s["madde"])
        s = self.cagir("mevzuat_madde", {"kanun": "1.5.9999", "madde": "2"})["structuredContent"]
        self.assertEqual(len(self.mt.cagrilar), n)                        # madde için yeni istek yok
        self.assertTrue(s["madde"]["bulundu"])

    def test_pdf_parametresi_yok_istek_atilmaz(self):
        self.kur(mevzuat=[metin_yaniti()])
        r = self.cagir("mevzuat_kart", {"kanun": "1.5.9999", "maddeler": ["1"], "pdf": True})
        self.assertTrue(r["isError"])
        self.assertEqual(self.mt.cagrilar, [])

    def test_madde_bulunamadi_yalniz_kunye_ek(self):
        self.kur(mevzuat=[metin_yaniti()])
        s = self.cagir("mevzuat_madde", {"kanun": "1.5.9999", "madde": "77"})["structuredContent"]
        self.assertEqual(s["kartlar"][0]["durum"], "YALNIZ_KÜNYE")
        self.assertFalse(s["madde"]["bulundu"])
        self.assertIn("YALNIZ_KÜNYE", s["ek"])

    def test_zaman_asimi_erisilemedi_yonerge_ve_cagri_basina_bir_yeniden_deneme(self):
        zaman = AgHatasi("ağ hatası: zaman aşımı (TimeoutError)")
        self.kur(mevzuat=[zaman] * 8)
        s = self.cagir("mevzuat_kart", {"kanun": "1.5.9999", "maddeler": ["1", "2"]})["structuredContent"]
        self.assertEqual([k["durum"] for k in s["kartlar"]], ["ERİŞİLEMEDİ", "ERİŞİLEMEDİ"])
        n = len(self.mt.cagrilar)                     # HTML (+ PDF yedeği), her biri bir yeniden deneme; ikinci madde ağa gitmez
        self.assertIn(n, (2, 4))
        self.assertIn("arama_linki", s)
        self.assertIn("--dosya", s["mevzuat_yonergesi"])
        self.assertIn("yinelemeyin", s["yonerge"])
        self.assertEqual(s["ek"].count("durum: ERİŞİLEMEDİ"), 2)
        s = self.cagir("mevzuat_madde", {"kanun": "1.5.9999", "madde": "1"})["structuredContent"]
        self.assertLessEqual(len(self.mt.cagrilar), 2 * n)                # yeni çağrı: yeni istemci, yine bir yeniden deneme
        self.assertIsNone(s["madde"]["metin"])

    def test_engel_kaydi_sonraki_cagri_agsiz(self):
        for yanit in ((403, {}, b""), (429, {"Retry-After": "60"}, b""), (503, {}, b""), (302, {"Location": "/x"}, b"")):
            with self.subTest(kod=yanit[0]):
                self.gecici = Path(tempfile.mkdtemp(dir=self.gecici))
                yanitlar = [yanit, yanit] if yanit[0] == 429 else [yanit]  # 429: Erisim bir kez bekleyip yineler (ikinci yanıt da 429)
                self.kur(mevzuat=yanitlar)
                for _ in range(2):
                    s = self.cagir("mevzuat_madde", {"kanun": "1.5.9999", "madde": "1"})["structuredContent"]
                    self.assertEqual(s["kartlar"][0]["durum"], "ERİŞİLEMEDİ")
                    self.assertIn("yinelemeyin", s["yonerge"])
                self.assertEqual(len(self.mt.cagrilar), len(yanitlar))
                self.assertEqual(self.araclar.mevzuat_istek_sayisi, len(yanitlar))

    def test_cozum_hatasi_adaylarla(self):
        self.kur(mevzuat=[m_arama(kayit(no=9998), kayit(no=9997))])
        r = self.cagir("mevzuat_kart", {"kanun": "DENEME USULÜ KANUNU", "maddeler": ["1"]})
        self.assertTrue(r["isError"])
        self.assertEqual(len(r["structuredContent"]["adaylar"]), 2)


# ------------------------------------------------------------------ atıf listesi
@mock.patch.dict(os.environ, _yol.ESKI_ARAMA)   # alaka-sıra öncesi akış (bkz. _yol)
class AtifListesi(Taban):
    def test_yalniz_oturum_kartlari(self):
        self.kur(karar=[arama_yaniti(oge("k1"), oge("k2")), GK_BOS], mevzuat=[metin_yaniti()])
        self.cagir("karar_ara", {"sorgu": "tahliye"})
        self.cagir("mevzuat_kart", {"kanun": "1.5.9999", "maddeler": ["1"]})
        s = self.cagir("atif_listesi")["structuredContent"]
        self.assertEqual([k["kart_no"] for k in s["kartlar"]], [1, 2, 3])
        self.assertIn("m.1", s["kaynak_linkleri"])
        self.assertEqual(s["ek"].count("YALNIZ_KÜNYE"), 2)
        s = self.cagir("atif_listesi", {"kart_nolari": [3]})["structuredContent"]
        self.assertEqual([k["kart_no"] for k in s["kartlar"]], [3])
        self.assertIn("(kayıt yok)", s["ek"])
        r = self.cagir("atif_listesi", {"kart_nolari": [99]})
        self.assertTrue(r["isError"])
        self.assertTrue(self.cagir("atif_listesi", {"kart_nolari": ["1"]})["isError"])
        self.assertEqual(len(self.kt.cagrilar) + len(self.mt.cagrilar), 3)          # arama + genel kurul + metin; PDF HEAD yok

    def test_kayit_ust_siniri(self):
        self.kur()
        with mock.patch.object(ar, "EN_COK_KART", 2):
            for _ in range(3):
                self.araclar._kaydet(object())
        self.assertEqual(list(self.araclar._kartlar), [2, 3])


# ------------------------------------------------------------------ dosya parametresi
@_yol.dosya_ister
class DosyaYolu(Taban):
    def setUp(self):
        super().setUp()
        self.kok = self.gecici / "mevzuat"
        (self.kok / "alt").mkdir(parents=True)
        (self.kok / "alt" / "kanun.html").write_bytes(HTML)
        self.disari = self.gecici / "disari.html"
        self.disari.write_bytes(HTML)

    def test_ayar_yoksa_kapali(self):
        self.kur()
        r = self.cagir("mevzuat_kart", {"kanun": "1.5.9999", "maddeler": ["1"], "dosya": "alt/kanun.html"})
        self.assertTrue(r["isError"])
        self.assertIn("HUKUKKIT_MEVZUAT_DIZIN", r["content"][0]["text"])

    def test_okuma_agsiz_yerel_dosya(self):
        self.kur(dizin=mevzuat_dizini(self.kok))
        props = {a["name"]: a["inputSchema"]["properties"] for a in self.araclar.tanimlar()}
        self.assertIn("dosya", props["mevzuat_madde"])
        self.assertIn("dosya", props["mevzuat_kart"])
        s = self.cagir("mevzuat_madde", {"kanun": "1.5.9999", "madde": "1", "dosya": "alt/kanun.html"})["structuredContent"]
        k = s["kartlar"][0]
        self.assertEqual(k["durum"], "OKUNDU")
        self.assertNotIn("guncellik", k)
        self.assertEqual(k["kart"]["kaynak"], "kullanıcı kaydı, yerel dosya")
        self.assertIn("uydurma bir deneme", s["madde"]["metin"])
        s = self.cagir("mevzuat_kart", {"kanun": "1.5.9999", "maddeler": ["1", "2"], "dosya": "./alt/kanun.html"})
        self.assertEqual(len(s["structuredContent"]["kartlar"]), 2)
        self.assertEqual(self.mt.cagrilar, [])
        self.assertNotIn(str(self.kok), json.dumps(s, ensure_ascii=False) + " ".join(self.gunluk))

    def oku(self, kok, yol):
        """Sözdizimi denetimi + tanıtıcı tabanlı açma (MCP aracının izlediği yol)."""
        return yerel.guvenli_oku(guvenli_dosya(kok, yol))

    def reddedilir(self, kok, yol):
        with self.assertRaises((ar.AracHatasi, yerel.YerelDosyaHatasi)) as c:
            self.oku(kok, yol)
        if len(yol) > 3:
            self.assertNotIn(yol, str(c.exception))
        self.assertNotIn(str(self.gecici), str(c.exception))
        return c.exception

    def test_dis_yollar_reddedilir(self):
        kok = mevzuat_dizini(self.kok)
        os.symlink(self.disari, self.kok / "bag-dis.html")
        os.symlink(self.kok / "alt" / "kanun.html", self.kok / "bag-ic.html")    # içeriyi gösteren bağ da reddedilir
        os.symlink(self.gecici, self.kok / "bag-klasor")
        os.symlink(self.kok / "alt", self.kok / "bag-alt")
        for yol in ("/etc/hosts", str(self.disari), "~/x.html", "../disari.html", "alt/../alt/kanun.html",
                    "alt/../../disari.html", "bag-dis.html", "bag-ic.html", "bag-klasor/disari.html", "bag-alt/kanun.html",
                    "alt", "yok.html", "", ".", "a\x00b", "x" * 2000):
            with self.subTest(yol=yol[:40]):
                self.reddedilir(kok, yol)
        self.assertEqual(self.oku(kok, "alt/kanun.html"), HTML)

    def test_sert_bag_ve_ozel_dosya_reddedilir(self):
        kok = mevzuat_dizini(self.kok)
        os.link(self.disari, self.kok / "sert.html")
        os.mkfifo(self.kok / "boru")                                         # O_NONBLOCK: açılırken beklemez
        for yol in ("sert.html", "boru", "alt\\..\\x"):
            with self.subTest(yol=yol):
                self.reddedilir(kok, yol)
        # sondaki "/" normalleşir; kök içindeki aynı sıradan dosyadır (kabul)
        self.assertEqual(self.oku(kok, "alt/kanun.html/"), HTML)

    def test_kokun_kendisi_bag_olabilir(self):
        bag = self.gecici / "kok-bag"
        os.symlink(self.kok, bag)
        self.assertEqual(self.oku(mevzuat_dizini(bag), "alt/kanun.html"), HTML)

    def test_kokluyol_bilesen_denetimi(self):
        for parcalar in ((), ("..",), (".",), ("",), ("a/b",), ("a\x00",)):
            with self.subTest(parcalar=parcalar):
                with self.assertRaises(yerel.YerelDosyaHatasi):
                    yerel.KokluYol(self.kok, parcalar)

    # --- yarış: denetim ile okuma arası (sahte kanca) ---
    def kanca(self, islev):
        return mock.patch.object(yerel, "_kanca", islev)

    def test_acmadan_once_bagla_degistirilen_dosya_reddedilir(self):
        kok, hedef = mevzuat_dizini(self.kok), self.kok / "alt" / "kanun.html"

        def degistir(asama):
            if asama == "acmadan_once":
                hedef.unlink()
                os.symlink(self.disari, hedef)
        with self.kanca(degistir):
            self.assertIn("sembolik bağ", str(self.reddedilir(kok, "alt/kanun.html")))

    def test_acmadan_once_bagla_degistirilen_ara_klasor_reddedilir(self):
        kok = mevzuat_dizini(self.kok)
        (self.gecici / "dis-alt").mkdir()
        (self.gecici / "dis-alt" / "kanun.html").write_bytes(b"DISARI")

        def degistir(asama):
            if asama == "acmadan_once":
                (self.kok / "alt").rename(self.kok / "eski-alt")
                os.symlink(self.gecici / "dis-alt", self.kok / "alt")
        with self.kanca(degistir):
            self.reddedilir(kok, "alt/kanun.html")

    def test_denetimden_sonra_degistirilen_dosya_tanitcidan_okunur(self):
        kok, hedef = mevzuat_dizini(self.kok), self.kok / "alt" / "kanun.html"
        hedef.write_bytes(b"<p>ICERI</p>")
        self.disari.write_bytes(b"<p>DISARI</p>")

        def degistir(asama):          # açıldıktan sonra: dosya taşınır, yerine dışarıyı gösteren bağ konur
            if asama == "actiktan_sonra":
                hedef.rename(self.kok / "alt" / "tasindi.html")
                os.symlink(self.disari, hedef)
        with self.kanca(degistir):
            self.assertEqual(self.oku(kok, "alt/kanun.html"), b"<p>ICERI</p>")

    def test_acildiktan_sonra_sert_bag_ya_da_silme_reddedilir(self):
        kok, hedef = mevzuat_dizini(self.kok), self.kok / "alt" / "kanun.html"
        for ne, islem in (("sert bağ", lambda: os.link(hedef, self.gecici / "kopya.html")), ("silme", hedef.unlink)):
            with self.subTest(ne=ne):
                hedef.write_bytes(HTML)
                (self.gecici / "kopya.html").unlink(missing_ok=True)
                with self.kanca(lambda asama: islem() if asama == "actiktan_sonra" else None):
                    self.assertIn("ad sayısı", str(self.reddedilir(kok, "alt/kanun.html")))

    def test_iki_tanitici_arasinda_ara_klasor_baga_donerse_iceriden_okunur(self):
        kok = mevzuat_dizini(self.kok)
        (self.kok / "alt" / "kanun.html").write_bytes(b"<p>ICERI</p>")
        (self.gecici / "dis-alt").mkdir()
        (self.gecici / "dis-alt" / "kanun.html").write_bytes(b"<p>DISARI</p>")

        def degistir(asama):          # ara klasör açıldıktan sonra, son bileşenden önce
            if asama == "ara_acildi":
                (self.kok / "alt").rename(self.kok / "eski-alt")
                os.symlink(self.gecici / "dis-alt", self.kok / "alt")
        with self.kanca(degistir):
            self.assertEqual(self.oku(kok, "alt/kanun.html"), b"<p>ICERI</p>")

    def test_actiktan_sonra_ara_klasor_disari_tasinirsa_reddedilir(self):
        kok = mevzuat_dizini(self.kok)
        fd = os.open(kok, os.O_RDONLY)
        try:
            if yerel._tanitici_yolu(fd) is None:
                self.skipTest("platform tanıtıcıdan yol vermiyor")
        finally:
            os.close(fd)

        def tasi(asama):
            if asama == "actiktan_sonra":
                (self.kok / "alt").rename(self.gecici / "tasinan-alt")
        with self.kanca(tasi):
            self.assertIn("dışında", str(self.reddedilir(kok, "alt/kanun.html")))

    def test_kok_harf_farki_yanlis_ret_uretmez(self):
        kok = mevzuat_dizini(self.kok)
        farkli = Path(str(kok).swapcase())
        if not farkli.is_dir() or farkli == kok:
            self.skipTest("dosya sistemi büyük/küçük harf duyarlı")
        self.assertEqual(yerel.guvenli_oku(yerel.KokluYol(farkli, ("alt", "kanun.html"))), HTML)

    def test_tanitici_sizdirmaz(self):
        if not os.path.isdir("/dev/fd"):
            self.skipTest("/dev/fd yok")
        kok = mevzuat_dizini(self.kok)
        os.symlink(self.disari, self.kok / "bag.html")
        os.link(self.disari, self.kok / "sert.html")
        os.mkfifo(self.kok / "boru")
        once = len(os.listdir("/dev/fd"))
        for yol in ("alt/kanun.html", "bag.html", "sert.html", "boru", "alt", "yok.html", "alt/yok/x.html"):
            try:
                self.oku(kok, yol)
            except (ar.AracHatasi, yerel.YerelDosyaHatasi):
                pass
        with mock.patch.object(yerel, "EN_BUYUK_DOSYA", 10), self.assertRaises(yerel.YerelDosyaHatasi):
            self.oku(kok, "alt/kanun.html")
        self.assertEqual(len(os.listdir("/dev/fd")), once)

    def test_acma_hatasi_eslemesi(self):
        import errno
        for kod, beklenen in ((errno.ELOOP, "sembolik bağ"), (errno.EMLINK, "sembolik bağ"), (errno.ENOTDIR, "sembolik bağ"),
                              (errno.ENOENT, "bulunamadı"), (errno.EACCES, "okunamadı")):
            with self.subTest(kod=kod):
                self.assertIn(beklenen, str(yerel._acma_hatasi(OSError(kod, "x"))))

    def test_tanitici_yolu_klasor_disi_hedef_reddedilir(self):
        kok = mevzuat_dizini(self.kok)
        fd = os.open(kok / "alt" / "kanun.html", os.O_RDONLY)
        try:
            gercek = yerel._tanitici_yolu(fd)
        finally:
            os.close(fd)
        if gercek is not None:                                              # macOS ve Linux'ta tanıtıcıdan yol alınır
            self.assertEqual(os.path.realpath(gercek), os.path.realpath(self.kok / "alt" / "kanun.html"))
        # ilk çağrı dosyanın tanıtıcısı (klasör dışını gösterir), ikincisi kökün tanıtıcısı
        with mock.patch.object(yerel, "_tanitici_yolu", side_effect=[str(self.disari), str(kok)]):
            self.assertIn("dışında", str(self.reddedilir(kok, "alt/kanun.html")))
        with mock.patch.object(yerel, "_tanitici_yolu", return_value=None):    # platform desteklemiyorsa yapısal güvence
            self.assertEqual(self.oku(kok, "alt/kanun.html"), HTML)

    def test_boyut_siniri_ve_platform_desteksiz(self):
        kok = mevzuat_dizini(self.kok)
        with mock.patch.object(yerel, "EN_BUYUK_DOSYA", 10):
            self.assertIn("çok büyük", str(self.reddedilir(kok, "alt/kanun.html")))
        with mock.patch.object(yerel, "GUVENLI_ACMA", False):
            self.assertIn("O_NOFOLLOW", str(self.reddedilir(kok, "alt/kanun.html")))
        with mock.patch.object(ar, "GUVENLI_ACMA", False):
            self.kur(dizin=kok)
            props = {a["name"]: a["inputSchema"]["properties"] for a in self.araclar.tanimlar()}
            self.assertNotIn("dosya", props["mevzuat_kart"])
            r = self.cagir("mevzuat_kart", {"kanun": "1.5.9999", "maddeler": ["1"], "dosya": "alt/kanun.html"})
            self.assertTrue(r["isError"])
            self.assertIn("platformda", r["content"][0]["text"])

    def test_arac_duzeyinde_bag_reddi_yol_yansimaz(self):
        os.symlink(self.disari, self.kok / "bag.html")
        self.kur(dizin=mevzuat_dizini(self.kok))
        for ad, arg in (("mevzuat_madde", {"kanun": "1.5.9999", "madde": "1", "dosya": "bag.html"}),
                        ("mevzuat_kart", {"kanun": "1.5.9999", "maddeler": ["1"], "dosya": "bag.html"})):
            with self.subTest(ad=ad):
                r = self.cagir(ad, arg)
                self.assertTrue(r["isError"])
                self.assertIn("sembolik bağ", r["content"][0]["text"])
                self.assertNotIn(str(self.gecici), json.dumps(r, ensure_ascii=False) + " ".join(self.gunluk))
        self.assertEqual(self.mt.cagrilar, [])

    def test_ortam_degiskeni_ve_hatali_ayar(self):
        with mock.patch.dict(os.environ, {"HUKUKKIT_MEVZUAT_DIZIN": str(self.kok)}):
            self.assertEqual(mevzuat_dizini(), self.kok.resolve())
        with mock.patch.dict(os.environ, {"HUKUKKIT_MEVZUAT_DIZIN": str(self.disari)}):
            with self.assertRaises(ayar.AyarHatasi) as c:
                mevzuat_dizini()
            self.assertNotIn(str(self.disari), str(c.exception))
            err = io.StringIO()
            with redirect_stderr(err):
                self.assertEqual(komut.main(["--onbellek", str(self.gecici / "o")], girdi=io.BytesIO(), cikti=io.BytesIO()), 2)
            self.assertIn("klasör değil", err.getvalue())
        self.assertIsNone(mevzuat_dizini())


# ------------------------------------------------------------------ HTTP (soket açılmaz)
class SahteSunucu:
    pass


class Http(Taban):
    def setUp(self):
        super().setUp()
        self.kur()
        self.sinif = sunucu.istek_isleyici_sinifi(self.isleyici, sinir=1000)

    def gonder(self, yontem="POST", yol="/mcp", govde=b"", basliklar=None):
        basliklar = {"Host": "127.0.0.1:8765", **({} if basliklar is None else basliklar)}
        if yontem == "POST" and "Content-Length" not in basliklar and govde is not None:
            basliklar["Content-Length"] = str(len(govde))
        bas = "".join(f"{k}: {v}\r\n" for k, v in basliklar.items() if v is not None)
        ham = f"{yontem} {yol} HTTP/1.1\r\n{bas}\r\n".encode() + (govde or b"")
        h = self.sinif.__new__(self.sinif)
        h.rfile, h.wfile = io.BytesIO(ham), io.BytesIO()
        h.client_address, h.server, h.request, h.close_connection = ("127.0.0.1", 0), SahteSunucu(), None, True
        with redirect_stderr(io.StringIO()):
            h.handle_one_request()
        yanit = h.wfile.getvalue()
        bas, _, govde = yanit.partition(b"\r\n\r\n")
        kod = int(bas.split(b" ")[1])
        return kod, bas.decode("latin-1"), govde

    def test_adres_her_zaman_yerel(self):
        self.assertEqual(sunucu.http_adresi(8765), ("127.0.0.1", 8765))
        for port in (0, 70000, "80", True, None):
            with self.assertRaises(ValueError):
                sunucu.http_adresi(port)

    def test_gecerli_post(self):
        kod, bas, govde = self.gonder(govde=json.dumps(istek(1, "ping")).encode())
        self.assertEqual(kod, 200)
        self.assertEqual(json.loads(govde), {"jsonrpc": "2.0", "id": 1, "result": {}})
        self.assertNotIn("Access-Control", bas)
        kod, _, govde = self.gonder(govde=json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}).encode())
        self.assertEqual((kod, govde), (202, b""))
        kod, _, _ = self.gonder(govde=b"{}", basliklar={"Host": "localhost:1", "Origin": "http://localhost:3000"})
        self.assertEqual(kod, 200)

    def test_retler(self):
        g = json.dumps(istek(1, "ping")).encode()
        self.assertEqual(self.gonder(govde=g, basliklar={"Host": "kotu.example.com"})[0], 403)
        self.assertEqual(self.gonder(govde=g, basliklar={"Host": "127.0.0.1.kotu.example.com"})[0], 403)
        self.assertEqual(self.gonder(govde=g, basliklar={"Host": None})[0], 403)
        self.assertEqual(self.gonder(govde=g, basliklar={"Origin": "https://kotu.example.com"})[0], 403)
        self.assertEqual(self.gonder(govde=g, basliklar={"Origin": "null"})[0], 403)
        self.assertEqual(self.gonder(yol="/baska", govde=g)[0], 404)
        self.assertEqual(self.gonder(yontem="GET", govde=None)[0], 405)
        self.assertEqual(self.gonder(govde=b"x" * 1001)[0], 413)
        self.assertEqual(self.gonder(govde=g, basliklar={"Content-Length": "abc"})[0], 411)

    def test_host_origin_sinir_degerleri(self):
        g = json.dumps(istek(1, "ping")).encode()
        for host, beklenen in (("LOCALHOST:80", 200), ("127.0.0.1", 200), ("[::1]", 403), ("[::1]:80", 403), ("", 403),
                               ("localhost.", 403), ("127.0.0.1:abc", 403), ("127.0.0.1:0", 403), ("127.0.0.1:²", 403)):
            with self.subTest(host=host):
                self.assertEqual(self.gonder(govde=g, basliklar={"Host": host})[0], beklenen)
        for origin, beklenen in (("", 403), ("http://[::1]", 403), ("http://127.0.0.1:9", 200), ("file://", 403)):
            with self.subTest(origin=origin):
                self.assertEqual(self.gonder(govde=g, basliklar={"Origin": origin})[0], beklenen)

    def test_unicode_rakamli_uzunluk_eksik_govde_vekil_karakter(self):
        g = json.dumps(istek(1, "ping")).encode()
        self.assertEqual(self.gonder(govde=g, basliklar={"Content-Length": "²"})[0], 411)
        self.assertEqual(self.gonder(govde=g[:5], basliklar={"Content-Length": str(len(g))})[0], 400)
        kod, _, govde = self.gonder(govde=b'{"jsonrpc":"2.0","id":"\\ud800","method":"ping"}')
        self.assertEqual((kod, json.loads(govde)["id"]), (200, "\ud800"))

    def test_her_yanitta_baglanti_kapanir(self):
        g = json.dumps(istek(1, "ping")).encode()
        for kw in ({"govde": g}, {"govde": g, "basliklar": {"Host": "kotu.example.com"}}, {"yol": "/x", "govde": g}):
            with self.subTest(kw=str(kw)[:50]):
                _, bas, _ = self.gonder(**kw)
                self.assertIn("Connection: close", bas)

    def test_http_calistir_yalniz_127_0_0_1(self):
        kayit = {}

        class SahteHTTPSunucusu:
            def __init__(self, adres, sinif):
                kayit["adres"] = adres

            def serve_forever(self):
                raise KeyboardInterrupt

            def server_close(self):
                kayit["kapandi"] = True
        with redirect_stderr(io.StringIO()):
            self.assertEqual(sunucu.http_calistir(self.isleyici, 8765, sunucu_sinifi=SahteHTTPSunucusu), 0)
        self.assertEqual(kayit, {"adres": ("127.0.0.1", 8765), "kapandi": True})

    def test_komut_http_bayragi(self):
        err = io.StringIO()
        with redirect_stderr(err):
            self.assertEqual(komut.main(["--http", "0", "--onbellek", str(self.gecici / "o")]), 2)
        with mock.patch.object(sunucu, "http_calistir", return_value=0) as c:
            self.assertEqual(komut.main(["--http", "8765", "--onbellek", str(self.gecici / "o")]), 0)
        self.assertEqual(c.call_args.args[1], 8765)

    def test_varsayilan_kip_stdio(self):
        with mock.patch.object(sunucu, "http_calistir") as h, redirect_stderr(io.StringIO()):
            kod = komut.main(["--onbellek", str(self.gecici / "o")], girdi=io.BytesIO(), cikti=io.BytesIO())
        self.assertEqual(kod, 0)
        h.assert_not_called()


# ------------------------------------------------------------------ gerçek boru hattı (alt süreç, ağ engelli)
# _yol, HUKUKKIT_* değişkenlerini siler; testin istediği değişkenler (argv[2], JSON) ondan SONRA kurulur.
ONYUKLEYICI = ("import sys, os, json; sys.path.insert(0, sys.argv[1]); import _yol; import socket; "
               "assert socket.getaddrinfo is _yol._ag_yasak; os.environ.update(json.loads(sys.argv[2])); "
               "from hukukkit.cli import main; sys.exit(main(['mcp']))")


class BoruHatti(unittest.TestCase):
    def setUp(self):
        g = tempfile.TemporaryDirectory()
        self.addCleanup(g.cleanup)
        self.gecici = Path(g.name)
        (self.gecici / "mevzuat").mkdir()
        shutil.copy(_yol.FIXTURES / "mevzuat" / "sentetik-kanun.html", self.gecici / "mevzuat" / "k.html")

    def calistir(self, iletiler, ortam_ek=None, zaman=60):
        ortam = {k: v for k, v in os.environ.items() if not k.startswith("HUKUKKIT_") and k in ("PATH", "LANG", "LC_ALL", "TMPDIR")}
        ortam.update({"HOME": str(self.gecici), "XDG_CONFIG_HOME": str(self.gecici / "cfg"), "PYTHONIOENCODING": "utf-8"})
        girdi = b"".join(json.dumps(m, ensure_ascii=False).encode("utf-8") + b"\n" for m in iletiler)
        p = subprocess.run([sys.executable, "-I", "-c", ONYUKLEYICI, str(Path(_yol.__file__).parent),
                            json.dumps(ortam_ek or {})], input=girdi,
                           capture_output=True, timeout=zaman, env=ortam)
        satirlar = p.stdout.decode("utf-8").splitlines()
        yanitlar = [json.loads(s) for s in satirlar]           # stdout'taki her satır geçerli JSON olmalı
        for y in yanitlar:
            self.assertEqual(y["jsonrpc"], "2.0")
        return p.returncode, yanitlar, p.stderr.decode("utf-8")

    @_yol.dosya_ister
    def test_tam_oturum(self):
        iletiler = [istek(1, "initialize", {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "t"}}),
                    {"jsonrpc": "2.0", "method": "notifications/initialized"},
                    istek(2, "tools/list"),
                    cagri(3, "mevzuat_kart", {"kanun": "1.5.9999", "maddeler": ["1"], "dosya": "k.html"}),
                    cagri(4, "atif_listesi"),
                    cagri(5, "karar_ara", {"sorgu": "kira 0500 000 00 00"}),  # belirgin sahte telefon
                    cagri(6, "karar_ara", {"sorgu": "tahliye"}),          # ağ engelli: çökmeden yanıt döner
                    istek(7, "ping")]
        kod, yanitlar, err = self.calistir(iletiler, {"HUKUKKIT_MEVZUAT_DIZIN": str(self.gecici / "mevzuat")})
        self.assertEqual(kod, 0, err[-500:])
        self.assertEqual([y["id"] for y in yanitlar if y["id"] != 7], [1, 2, 3, 4, 5, 6])   # ping (7) öne geçebilir
        yanitlar.sort(key=lambda y: y["id"])
        self.assertEqual([y["id"] for y in yanitlar], [1, 2, 3, 4, 5, 6, 7])
        self.assertEqual(yanitlar[0]["result"]["protocolVersion"], "2025-06-18")
        self.assertIn("dosya", yanitlar[1]["result"]["tools"][3]["inputSchema"]["properties"])
        k = yanitlar[2]["result"]["structuredContent"]["kartlar"][0]
        self.assertEqual(k["durum"], "OKUNDU")
        self.assertNotIn("guncellik", k)
        self.assertEqual(len(yanitlar[3]["result"]["structuredContent"]["kartlar"]), 1)
        self.assertTrue(yanitlar[4]["result"]["isError"])
        r6 = yanitlar[5]["result"]
        self.assertTrue(r6["isError"] or r6["structuredContent"].get("durum") == "ERİŞİLEMEDİ")
        self.assertEqual(yanitlar[6]["result"], {})
        self.assertIn("stdio hazır", err)
        self.assertNotIn("tahliye", err)
        self.assertNotIn(str(self.gecici), err)

    def test_dosya_ayarsiz_ve_bozuk_girdi(self):
        kod, yanitlar, _ = self.calistir([cagri(1, "mevzuat_madde", {"kanun": "1.5.9999", "madde": "1", "dosya": "k.html"})])
        self.assertTrue(yanitlar[0]["result"]["isError"])
        ortam = {k: v for k, v in os.environ.items() if k in ("PATH",)}
        ortam.update({"HOME": str(self.gecici)})
        p = subprocess.run([sys.executable, "-I", "-c", ONYUKLEYICI, str(Path(_yol.__file__).parent), "{}"],
                           input=b"bozuk\n\n{\"jsonrpc\":\"2.0\",\"id\":1,\"method\":\"ping\"}\n", capture_output=True,
                           timeout=60, env=ortam)
        self.assertEqual([json.loads(s).get("id") for s in p.stdout.decode().splitlines()], [None, 1])

    def test_girdi_kapanmazsa_zaman_asimi_ve_temiz_kapanis(self):
        ortam = {k: v for k, v in os.environ.items() if k in ("PATH",)}
        ortam.update({"HOME": str(self.gecici)})
        p = subprocess.Popen([sys.executable, "-I", "-c", ONYUKLEYICI, str(Path(_yol.__file__).parent), "{}"],
                             stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=ortam)
        try:
            p.stdin.write(json.dumps(istek(1, "ping")).encode() + b"\n")
            p.stdin.flush()
            self.assertEqual(json.loads(p.stdout.readline()), {"jsonrpc": "2.0", "id": 1, "result": {}})
            with self.assertRaises(subprocess.TimeoutExpired):      # girdi açık: sunucu beklemede kalır, kendiliğinden çıkmaz
                p.wait(timeout=1)
            p.stdin.close()                                          # girdi kapanınca temiz çıkış
            self.assertEqual(p.wait(timeout=30), 0)
            self.assertEqual(p.stdout.read(), b"")
        finally:
            if p.poll() is None:
                p.kill()
                p.wait()
            for akis in (p.stdout, p.stderr):
                akis.close()


class UstGiris(unittest.TestCase):
    def test_yardim(self):
        out = io.StringIO()
        with redirect_stdout(out):
            self.assertEqual(cli.main(["--help"]), 0)
        self.assertIn("hukukkit mcp", out.getvalue())
        out = io.StringIO()
        with redirect_stdout(out), self.assertRaises(SystemExit) as c:
            cli.main(["mcp", "--help"])
        self.assertEqual(c.exception.code, 0)
        self.assertIn("siz doğrulayın", out.getvalue())
        self.assertIn("127.0.0.1", out.getvalue())


if __name__ == "__main__":
    unittest.main()
