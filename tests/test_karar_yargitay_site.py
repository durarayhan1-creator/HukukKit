"""Yargıtay Karar Arama canlı istemcisi (karar/yargitay_site.py): istek biçimi, künye, sayfalama, metin, doğrulama
duvarı, birleşik aramada Bedesten ile künye tekilleştirmesi. Ağsız: sahte taşıyıcı; kayıtlar uydurma (99. daire, 2099)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _yol  # noqa: E402,F401

import datetime  # noqa: E402
import os  # noqa: E402
import json  # noqa: E402
import tempfile  # noqa: E402
import unittest  # noqa: E402
import urllib.parse  # noqa: E402
from unittest import mock  # noqa: E402

from test_karar_istemci import SahteSaat, SahteTasiyici, arama_yaniti, oge  # noqa: E402

from hukukkit import ag  # noqa: E402
from hukukkit.karar.arama import istemci_kur  # noqa: E402
from hukukkit.karar.hatalar import ErisimSiniriHatasi, SorguReddedildi  # noqa: E402
from hukukkit.karar.hizmet import kart_getir, kartlar_uret  # noqa: E402
from hukukkit.karar.istemci import kaynaklari_coz  # noqa: E402
from hukukkit.karar.onbellek import Onbellek  # noqa: E402
from hukukkit.karar.tipler import KAYNAK_YARGITAY_SITE, Durum, kaynak_adi, resmi_link  # noqa: E402
from hukukkit.karar.yargitay_site import (TABAN, YargitaySiteIstemcisi, site_sorgusu, site_sorgusu_coz,  # noqa: E402
                                          varyantlar)

_BUGUN = mock.patch("hukukkit.karar.kart.bugun", return_value=datetime.date(2100, 1, 1))
U1 = "00000000-0000-4000-8000-0000000000a1"
U2 = "00000000-0000-4000-8000-0000000000a2"
JSON = {"Content-Type": "application/json"}


def setUpModule():
    _BUGUN.start()


def tearDownModule():
    _BUGUN.stop()


def soge(uuid=U1, daire="99. Hukuk Dairesi", esas=(2099, 1), karar=(2099, 2), tarih="2099-02-01"):
    return {"id": uuid, "dosyaYil": esas[0], "dosyaSira": esas[1], "kararYil": karar[0], "kararSira": karar[1],
            "kararTarihi": tarih, "daireAdi": daire, "snippet": "uydurma özet", "matchType": "EXACT"}


def sayfa(*ogeler, toplam=None):
    return 200, dict(JSON), json.dumps({"content": list(ogeler), "totalElements": len(ogeler) if toplam is None else toplam,
                                        "number": 0, "size": 50}).encode("utf-8")


METIN = ("<div><p>T.C. YARGITAY 99. Hukuk Dairesi</p><p>ESAS NO: 2099/1 KARAR NO: 2099/2</p><p>"
         + "Uydurma gerekçe metni; kira tespiti uyuşmazlığına ilişkin genel değerlendirme. " * 5
         + "</p><p>01.02.2099 tarihinde oybirliğiyle karar verildi.</p></div>")


class Sahte:
    def __init__(self, *yanitlar):
        self.yanitlar, self.cagrilar = list(yanitlar), []

    def __call__(self, yontem, url, govde, basliklar, zaman_asimi):
        self.cagrilar.append((yontem, url, govde, basliklar))
        y = self.yanitlar.pop(0)
        if isinstance(y, BaseException):
            raise y
        return y


class Taban(unittest.TestCase):
    def setUp(self):
        g = tempfile.TemporaryDirectory()
        self.addCleanup(g.cleanup)
        self.kok = Path(g.name) / "o"
        self.saat = SahteSaat()

    def kur(self, *yanitlar, onbellek=True):
        t = Sahte(*yanitlar)
        depo = Onbellek(self.kok, saat=self.saat.simdi) if onbellek else None
        return YargitaySiteIstemcisi(depo, tasiyici=t, saat=self.saat.simdi, uyu=self.saat.uyu), t


class Istemci(Taban):
    def test_istek_bicimi_kunye_link(self):
        i, t = self.kur(sayfa(soge(), toplam=1234))
        s = i.arama('+kira +"tespit davası" -tahliye', 2, sayfa_boyu=50, siralama="tarih",
                    tarih_bas=datetime.date(2020, 1, 1))
        yontem, url, govde, b = t.cagrilar[0]
        self.assertEqual((yontem, govde), ("GET", None))
        self.assertTrue(url.startswith(TABAN + "?"))
        q = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(url).query))
        self.assertEqual(q, {"page": "1", "size": "50", "searchText": 'kira "tespit davası" -tahliye',
                             "sortOrder": "tarih_desc", "kararTarihiMin": "2020-01-01"})
        self.assertNotIn("Cookie", b)
        self.assertEqual(b["User-Agent"], ag.kullanici_araci("karar istemcisi"))
        self.assertTrue(ag.alan_izinli(url))
        o = s.ogeler[0]
        self.assertEqual((o.kimlik, o.mahkeme, o.esas_no, o.karar_no, o.karar_tarihi, o.sunucu_sirasi, o.kaynak),
                         (f"yargitay-site:{U1}", "99. Hukuk Dairesi", "2099/1", "2099/2", "01.02.2099", 51,
                          KAYNAK_YARGITAY_SITE))
        self.assertEqual(s.toplam_bildirilen, 1234)
        self.assertEqual(resmi_link(o.kimlik), f"https://karararama.yargitay.gov.tr/kararlar/{U1}")
        self.assertEqual(kaynak_adi(o.kimlik), KAYNAK_YARGITAY_SITE)

    def test_alaka_modunda_siralama_gonderilmez(self):
        i, t = self.kur(sayfa(soge()))
        i.arama("kira tespit davası")
        self.assertNotIn("sortOrder", t.cagrilar[0][1])

    def test_site_sorgusu(self):
        self.assertEqual(site_sorgusu("+kira +tespit"), "kira tespit")
        self.assertEqual(site_sorgusu("kira OR tespit"), "kira tespit")
        self.assertEqual(site_sorgusu('+"kira tespit" -ihtiyati'), '"kira tespit" -ihtiyati')

    def test_not_islec_haric_ve_sinirlar(self):
        from hukukkit.karar.yargitay_site import _no_coz, _tarih
        self.assertEqual(site_sorgusu_coz("kira NOT tahliye"), ("kira", ("tahliye",)))     # tırnaksız: hariç yerelde
        self.assertEqual(site_sorgusu('"kira tespit" NOT tahliye'), '"kira tespit" -tahliye')
        self.assertIsNone(_no_coz("0001/5"))
        self.assertIsNone(_tarih("2026-10-26xx"))
        self.assertEqual(_tarih("2026-10-26T00:00:00Z"), "26.10.2026")
        i, t = self.kur()
        with self.assertRaises(SorguReddedildi):
            i.numara_ara("0001/5")
        self.assertEqual(t.cagrilar, [])

    def test_numara_ara_istek_bicimi(self):
        i, t = self.kur(sayfa(soge()))
        s = i.numara_ara("2099/1", "2099/2")
        q = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(t.cagrilar[0][1]).query))
        self.assertEqual(q, {"page": "0", "size": "100", "esasYilMin": "2099", "esasYilMax": "2099", "esasSiraMin": "1",
                             "esasSiraMax": "1", "kararYilMin": "2099", "kararYilMax": "2099", "kararSiraMin": "2",
                             "kararSiraMax": "2"})
        self.assertNotIn("searchText", q)
        self.assertEqual(len(s.ogeler), 1)

    def test_kapatilan_etiketi_atilir(self):
        i, _ = self.kur(sayfa(soge(daire="(Kapatılan)14. Hukuk Dairesi")))
        self.assertEqual(i.arama("kira tespit").ogeler[0].mahkeme, "14. Hukuk Dairesi")

    def test_gecersiz_argumanlar_istek_atmaz(self):
        i, t = self.kur()
        for kw in ({"sorgu": "ab"}, {"sorgu": "kira", "sayfa": 0}, {"sorgu": "kira tespit", "sayfa": 21},
                   {"sorgu": "kira", "sayfa_boyu": 101}, {"sorgu": " ".join(["söz"] * 31)}):
            with self.subTest(kw=kw), self.assertRaises(SorguReddedildi):
                i.arama(**kw)
        self.assertEqual(t.cagrilar, [])

    def test_bozuk_oge_atlanir(self):
        i, _ = self.kur(sayfa(soge(), {"id": "x"}, "metin", soge(U2, tarih="bozuk")))
        s = i.arama("kira tespit")
        self.assertEqual([o.kimlik for o in s.ogeler], [f"yargitay-site:{U1}", f"yargitay-site:{U2}"])
        self.assertIn("karar tarihi çözülemedi", s.ogeler[1].kunye_uyarisi)

    def test_metin_ve_kart_okundu(self):
        i, t = self.kur(sayfa(soge()), (200, dict(JSON), json.dumps({**soge(), "kvtcontent": METIN}).encode()))
        i.arama("kira tespit")
        kart, karar = kart_getir(i, f"yargitay-site:{U1}")
        self.assertEqual(kart.durum, Durum.OKUNDU, kart.durum_nedeni)
        self.assertEqual(t.cagrilar[1][1], f"{TABAN}/karar/{U1}")
        self.assertIn("Uydurma gerekçe", karar.metin)

    def test_baska_kimlik_ve_gecersiz_kimlik(self):
        i, t = self.kur((200, dict(JSON), json.dumps({**soge(U2), "kvtcontent": METIN}).encode()))
        self.assertIsNone(i.getir(f"yargitay-site:{U1}").metin)
        for kotu in ("yargitay-site:123", "emsal:1", "x"):
            with self.subTest(kotu=kotu), self.assertRaises(SorguReddedildi):
                i.getir(kotu)
        self.assertEqual(len(t.cagrilar), 1)

    def test_dogrulama_duvari_ve_html(self):
        for yanit, beklenen in (
                ((200, {"Content-Type": "text/html"}, b'<html><div class="g-recaptcha" data-sitekey="x"></div></html>'),
                 "doğrulama gerekiyor"),
                ((403, {"Content-Type": "text/html"}, b'<html><div class="cf-turnstile"></div></html>'), "doğrulama gerekiyor"),
                ((200, {"Content-Type": "text/html"}, "<html><form>Giriş</form></html>".encode()), "JSON yerine HTML"),
                ((429, {"Retry-After": "30"}, b""), "çok fazla istek"),
                ((302, {"Location": "https://karararama.yargitay.gov.tr/giris"}, b""), "doğrulama gerekiyor"),
                ((401, {}, b""), "doğrulama gerekiyor"),
                ((200, {"Content-Type": "text/html"}, b'<form><input type="password" name="p"></form>'), "doğrulama gerekiyor"),
                ((302, {"Location": "https://karararama.yargitay.gov.tr/bakim"}, b""), "beklenmeyen yönlendirme"),
                ((200, dict(JSON), b'{"isDisplayCaptcha": true}'), "doğrulama gerekiyor")):
            with self.subTest(beklenen=beklenen), tempfile.TemporaryDirectory() as g:
                self.kok = Path(g) / "o"
                yanitlar = (yanit, yanit) if yanit[0] == 429 else (yanit,)  # 429: Erisim bir kez bekleyip yineler (ikinci yanıt da 429)
                i, t = self.kur(*yanitlar)
                with self.assertRaises(ErisimSiniriHatasi) as c:
                    i.arama("kira tespit")
                self.assertIn(beklenen, c.exception.neden)
                with self.assertRaises(ErisimSiniriHatasi):
                    i.arama("başka sorgu")
                self.assertEqual(len(t.cagrilar), len(yanitlar))                       # 429 dışında yineleme yok

    def test_zaman_asimi_bir_yeniden_deneme(self):
        from hukukkit.hatalar import AgHatasi
        i, t = self.kur(AgHatasi("ağ hatası: zaman aşımı"), sayfa(soge()))
        self.assertEqual(len(i.arama("kira tespit").ogeler), 1)
        self.assertEqual(len(t.cagrilar), 2)

    def test_onbellek(self):
        i, t = self.kur(sayfa(soge()))
        i.arama("kira tespit")
        i2, t2 = self.kur()
        self.assertTrue(i2.arama("kira tespit").onbellekten)
        self.assertEqual(t2.cagrilar, [])


@mock.patch.dict(os.environ, _yol.ESKI_ARAMA)   # alaka-sıra öncesi akış (bkz. _yol)
class Birlesik(Taban):
    def test_ayri_secilir_ve_bedesten_ile_kunye_tekillesir(self):
        self.assertEqual(kaynaklari_coz(["yargitay_site"]), ([], [], ["yargitay_site"]))
        self.assertEqual(kaynaklari_coz("yargitay-site"), ([], [], ["yargitay_site"]))
        self.assertEqual(kaynaklari_coz(None)[2], [])                                   # varsayılanda yok
        bt = SahteTasiyici(arama_yaniti(oge("b1", tarih="01.02.2099", daire="99. Hukuk Dairesi")),
                           arama_yaniti(oge("b1", tarih="01.02.2099", daire="99. Hukuk Dairesi")))
        yt = Sahte(sayfa(soge(), soge(U2, esas=(2099, 7), karar=(2099, 8), tarih="2099-03-01"), toplam=2),
                   sayfa(), sayfa(), sayfa())             # tırnaklı ilk sorgu 10'dan az: iki varyant; + VE dolgusu
        ki = istemci_kur(Onbellek(self.kok, saat=self.saat.simdi), tasiyici=bt, ysite_tasiyici=yt,
                         saat=self.saat.simdi, uyu=self.saat.uyu)
        with mock.patch.dict("os.environ", {"HUKUKKIT_PENCERE_SAYISI": "1"}):
            s = ki.ara("kira tespit", mahkeme=["yargitay", "yargitay_site"])
        kimlikler = [o.kimlik for o in s.ogeler]
        self.assertEqual(sorted(kimlikler), sorted(["b1", f"yargitay-site:{U2}"]))     # U1 = b1 (aynı künye)
        self.assertEqual(len(yt.cagrilar), 4)                     # ifade + 2 varyant (istemci) + VE dolgusu (arama)
        kartlar = kartlar_uret(ki, s, "kira tespit")
        self.assertEqual({k.kaynak for k in kartlar}, {KAYNAK_YARGITAY_SITE, "bedesten.adalet.gov.tr/emsal-karar"})


class SorguBicimi(Taban):
    """Tırnaklı ifade, işleç/önek atma, tarih sıralaması, varyant, matchType."""

    def q(self, t, n=0):
        return dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(t.cagrilar[n][1]).query))

    def test_onek_ve_islec_gonderilmez(self):
        self.assertEqual(site_sorgusu('+"kira tespit davası"'), '"kira tespit davası"')
        self.assertEqual(site_sorgusu("+kira +tespit +davası"), "kira tespit davası")
        self.assertEqual(site_sorgusu("kira AND tespit OR tahliye"), "kira tespit tahliye")
        self.assertEqual(site_sorgusu_coz('+"kira tespit" -tahliye'), ('"kira tespit" -tahliye', ()))
        self.assertEqual(site_sorgusu_coz('kira -tahliye -"ihtiyati tedbir"'), ("kira", ("tahliye", "ihtiyati tedbir")))

    def test_tarih_siralamasinda_tirnaksiz_sorgu_tirnakliya_cevrilir(self):
        self.assertEqual(site_sorgusu_coz("+kira +tespit +davası", tarih=True), ('"kira tespit davası"', ()))
        self.assertEqual(site_sorgusu_coz("kira tespit -tahliye", tarih=True), ('"kira tespit" -tahliye', ()))
        i, t = self.kur(sayfa(soge()))
        i.arama("+kira +tespit +davası", siralama="tarih")
        self.assertEqual((self.q(t)["searchText"], self.q(t)["sortOrder"]), ('"kira tespit davası"', "tarih_desc"))
        self.assertEqual(len(t.cagrilar), 1)                  # tarih sıralamasında varyant aranmaz

    def test_tirnaksiz_haric_yerelde(self):
        i, t = self.kur(sayfa(soge()))
        s = i.arama("+kira +tespit -tahliye")
        self.assertEqual(self.q(t)["searchText"], "kira tespit")
        self.assertEqual(s.haric_yerel, ("tahliye",))

    def test_varyantlar(self):
        self.assertEqual(varyantlar("kira tespit"), ["kira tespiti", "kira tesbit"])
        self.assertEqual(varyantlar("kira tespit davası"), ["kira tesbit davası"])         # ekli son sözcük
        self.assertEqual(varyantlar("kira tesbiti"), ["kira tespiti"])
        self.assertEqual(varyantlar("adil yargılanma"), ["adil yargılanması"])
        self.assertEqual(varyantlar("ortaklığın giderilmesi"), [])
        self.assertEqual(varyantlar("imar plan"), ["imar planı"])
        self.assertEqual(varyantlar("ölçülülük ilke"), ["ölçülülük ilkesi"])
        self.assertEqual(varyantlar("Kira Tespit"), ["Kira Tespiti", "Kira tesbit"])

    def test_az_sonucta_varyant_sorgulari_tekillesir_ve_sayilir(self):
        i, t = self.kur(sayfa(soge(), toplam=1), sayfa(soge(), soge(U2), toplam=2), sayfa(toplam=0))
        s = i.arama('"kira tespit"')
        metinler = [self.q(t, n)["searchText"] for n in range(3)]
        self.assertEqual(metinler, ['"kira tespit"', '"kira tespiti"', '"kira tesbit"'])
        self.assertTrue(all("sortOrder" not in self.q(t, n) for n in range(3)))
        self.assertEqual([o.kimlik for o in s.ogeler], [f"yargitay-site:{U1}", f"yargitay-site:{U2}"])
        self.assertEqual(s.ogeler[1].gonderilen_sorgu, '"kira tespiti"')
        self.assertEqual(s.toplam_bildirilen, 3)                                  # üst sınır (toplam)
        self.assertEqual(i.istek_sayisi, 3)
        self.assertEqual([x["durum"] for x in s.listeler], ["ana", "varyant", "varyant"])

    def test_yeterli_sonucta_ve_tirnaksizda_varyant_yok(self):
        i, t = self.kur(sayfa(soge(), toplam=10), sayfa(soge(), toplam=1), sayfa(soge(), toplam=1))
        i.arama('"kira tespit"')
        i.arama("+kira +tespit")
        i.arama('"kira tespit" "tahliye davası"')                               # birden çok ifade
        self.assertEqual(len(t.cagrilar), 3)

    def test_varyant_hatasi_ana_sonucu_dusurmez(self):
        i, t = self.kur(sayfa(soge(), toplam=1), (503, {}, b""))
        s = i.arama('"kira tespit"')
        self.assertEqual(len(s.ogeler), 1)
        self.assertEqual(len(t.cagrilar), 2)                                     # hata sonrası öteki varyant yok
        self.assertIn("varyant sorgusu", " ".join(s.uyarilar))

    def test_matchtype_snippet_ve_bulanik_eleme(self):
        a = dict(soge(), matchType="PHRASE", snippet="AAÜT <em>kira tespiti</em> ve &quot;tahliye&quot;  davaları")
        b = dict(soge(U2, esas=(2099, 7)), matchType="FUZZY_ONLY")
        i, _ = self.kur(sayfa(a, b, toplam=40))
        s = i.arama('"kira tespiti"')
        self.assertEqual([o.kimlik for o in s.ogeler], [f"yargitay-site:{U1}"])
        self.assertEqual(s.elenen, 1)
        o = s.ogeler[0]
        self.assertEqual((o.eslesme_turu, o.ozet_parca), ("PHRASE", 'AAÜT kira tespiti ve "tahliye" davaları'))
        i2, t2 = self.kur()
        s2 = i2.arama('"kira tespiti"')                                          # önbellekten: eleme yine uygulanır
        self.assertEqual((s2.onbellekten, s2.elenen, len(s2.ogeler), t2.cagrilar), (True, 1, 1, []))


if __name__ == "__main__":
    unittest.main()
