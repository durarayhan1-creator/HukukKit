"""Kaydedilmiş Yargıtay Karar Arama sayfalarının bağlanması: CLI `karar ara|getir --dosya`, MCP `dosya` parametresi
(HUKUKKIT_KARAR_DIZIN), `dogrula --yargitay-kayit` ve `--yargitay-site`. Ağsız: ağa çıkan her taşıyıcı hata verir.
Örnekler tests/ornekler/yargitay/ altındaki uydurma künyeli sentetik dosyalardır (99./98. daire, 2097-2099)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _yol  # noqa: E402,F401

import contextlib  # noqa: E402
import io  # noqa: E402
import json  # noqa: E402
import os  # noqa: E402
import shutil  # noqa: E402
import tempfile  # noqa: E402
import unittest  # noqa: E402
from unittest import mock  # noqa: E402

from test_dogrula_kaynak import SahteKararIstemcisi, oge, sonuc  # noqa: E402

from hukukkit.dogrula import kaynak as dk  # noqa: E402
from hukukkit.dogrula.hizmet import dogrula  # noqa: E402
from hukukkit.dogrula.kaynak import ResmiKaynak, kayit_dosyalari  # noqa: E402
from hukukkit.karar import komut as karar_komut  # noqa: E402
from hukukkit.karar.kayit import KAYNAK_KAYIT  # noqa: E402
from hukukkit.mcp.araclar import AracHatasi, Araclar, karar_dizini  # noqa: E402

ORNEK = Path(__file__).resolve().parent / "ornekler" / "yargitay"


def yasak_tasiyici(*_a, **_k):
    raise AssertionError("ağa istek atılmamalıydı")


def calistir(argv):
    cikti, hata = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(cikti), contextlib.redirect_stderr(hata):
        kod = karar_komut.main(argv, tasiyici=yasak_tasiyici, aym_tasiyici=yasak_tasiyici)
    return kod, cikti.getvalue(), hata.getvalue()


class Cli(unittest.TestCase):
    def test_ara_dosya_json(self):
        kod, cikti, _ = calistir(["ara", "--dosya", str(ORNEK / "arama.html"), "--json"])
        self.assertEqual(kod, 0)
        veri = json.loads(cikti)
        self.assertEqual((veri["kaynak"], veri["arama_istek_sayisi"], veri["toplam_bildirilen"]), (KAYNAK_KAYIT, 0, 1234))
        k = veri["kartlar"][0]
        self.assertEqual((k["durum"], k["kaynak"], k["kunye"]["esas_no"]), ("YALNIZ_KÜNYE", KAYNAK_KAYIT, "2099/1"))
        self.assertEqual(k["resmi_link"], "https://karararama.yargitay.gov.tr/kararlar/00000000-0000-4000-8000-000000000001")
        self.assertNotIn(str(ORNEK), cikti)                                       # dosya yolu çıktıya yazılmaz

    def test_ara_dosya_metin_ve_dogrulama_sayfasi(self):
        kod, cikti, _ = calistir(["ara", "--dosya", str(ORNEK / "arama.html")])
        self.assertEqual(kod, 0)
        self.assertIn("istek sayısı: 0", cikti)
        kod, _, hata = calistir(["ara", "--dosya", str(ORNEK / "dogrulama.html")])
        self.assertEqual(kod, 1)
        self.assertIn("ERİŞİLEMEDİ: doğrulama sayfası kaydedilmiş", hata)

    def test_getir_dosya(self):
        kod, cikti, _ = calistir(["getir", "--dosya", str(ORNEK / "karar.html"), "--json", "--metin"])
        veri = json.loads(cikti)
        self.assertEqual(veri["kart"]["kaynak"], KAYNAK_KAYIT)
        self.assertIn(veri["kart"]["durum"], ("OKUNDU", "YALNIZ_KÜNYE"))
        self.assertTrue(veri["metin"])
        self.assertEqual(kod, 0)
        kod, _, hata = calistir(["getir", "--dosya", str(ORNEK / "dogrulama.html")])
        self.assertEqual(kod, 1)

    def test_kullanim_hatalari(self):
        self.assertEqual(calistir(["ara", "kira", "--dosya", str(ORNEK / "arama.html")])[0], 2)
        self.assertEqual(calistir(["getir", "123", "--dosya", str(ORNEK / "karar.html")])[0], 2)
        self.assertEqual(calistir(["getir"])[0], 2)
        kod, _, hata = calistir(["ara", "--dosya", str(ORNEK / "yok.html")])
        self.assertEqual(kod, 2)
        self.assertIn("--dosya", hata)


class Mcp(unittest.TestCase):
    def setUp(self):
        g = tempfile.TemporaryDirectory()
        self.addCleanup(g.cleanup)
        self.gecici = Path(g.name)

    def kur(self, dizin=ORNEK):
        return Araclar(onbellek=self.gecici / "o", dizin_ayardan=False, karar_dizin=dizin,
                       karar_tasiyici=yasak_tasiyici, aym_tasiyici=yasak_tasiyici, ysite_tasiyici=yasak_tasiyici)

    @_yol.dosya_ister
    def test_sema_ve_kapali(self):
        a = self.kur()
        from hukukkit.mcp.araclar import arac_tanimlari
        sema = {t["name"]: t["inputSchema"] for t in arac_tanimlari(False, True)}
        self.assertIn("dosya", sema["karar_ara"]["properties"])
        self.assertIn("dosya", sema["karar_getir"]["properties"])
        self.assertEqual(sema["karar_getir"]["required"], [])
        self.assertIn("yargitay_kayit", sema["dogrula"]["properties"])
        kapali = {t["name"]: t["inputSchema"] for t in arac_tanimlari(False, False)}
        self.assertNotIn("dosya", kapali["karar_ara"]["properties"])
        self.assertEqual(kapali["karar_getir"]["required"], ["kimlik"])
        self.assertTrue(a.karar_dosya_acik)
        b = self.kur(dizin=None)
        with self.assertRaises(AracHatasi):
            b.karar_ara({"dosya": "arama.html"})

    @_yol.dosya_ister
    def test_karar_ara_ve_getir_dosya(self):
        a = self.kur()
        s = a.karar_ara({"dosya": "arama.html"})
        self.assertEqual(len(s["kartlar"]), 3)
        self.assertEqual(s["arama"]["arama_istek_sayisi"], 0)
        self.assertIn("KAYNAK LİNKLERİ", s["kaynak_linkleri"])
        g = a.karar_getir({"dosya": "karar.html", "metin": True})
        self.assertEqual(g["kartlar"][0]["kaynak"], KAYNAK_KAYIT)
        self.assertTrue(g["metin"])
        d = a.karar_ara({"dosya": "dogrulama.html"})
        self.assertIn("doğrulama sayfası kaydedilmiş", d["ek"])

    def test_yol_kacisi_ve_fazla_parametre(self):
        a = self.kur()
        for kotu in ("/etc/passwd", "../arama.html", "~/x.html", "", "a\x00b"):
            with self.subTest(kotu=kotu), self.assertRaises(AracHatasi):
                a.karar_ara({"dosya": kotu})
        with self.assertRaises(AracHatasi):
            a.karar_ara({"dosya": "arama.html", "sorgu": "kira"})
        with self.assertRaises(AracHatasi):
            a.karar_getir({"dosya": "karar.html", "kimlik": "1"})

    def test_karar_dizini_varsayilan_ve_ortam(self):
        with mock.patch.dict(os.environ, {"HUKUKKIT_KARAR_DIZIN": str(ORNEK)}):
            self.assertEqual(karar_dizini(), ORNEK.resolve())
        with mock.patch.dict(os.environ, {"HUKUKKIT_KARAR_DIZIN": str(self.gecici / "yok")}):
            from hukukkit.ayar import AyarHatasi
            with self.assertRaises(AyarHatasi):
                karar_dizini()
        with mock.patch("hukukkit.mcp.araclar.VARSAYILAN_KARAR_DIZIN", self.gecici / "yok"):
            self.assertIsNone(karar_dizini())


class SahteSite:
    def __init__(self, *sonuclar, hata=None):
        self.sonuclar, self.hata, self.cagrilar = list(sonuclar), hata, []

    def numara_ara(self, esas=None, karar=None, **_):
        self.cagrilar.append((esas, karar))
        if self.hata:
            raise self.hata
        return self.sonuclar.pop(0) if self.sonuclar else sonuc()


class Dogrula(unittest.TestCase):
    ATIF = "Yargıtay 99. Hukuk Dairesi E. 2099/1 K. 2099/11 T. 01.02.2099"

    def test_kayitta_bulunur_ag_yok(self):
        ist = SahteKararIstemcisi([sonuc(), sonuc(), sonuc()])
        k = dogrula(self.ATIF, ResmiKaynak(ist, yargitay_kayit=ORNEK))[0]
        self.assertEqual(k.sonuc, "EŞLEŞTİ", k.neden)
        self.assertEqual(k.kaynak_adi, KAYNAK_KAYIT)
        self.assertEqual(ist.getirilen, [])                                       # kayıttaki metin: ağa gidilmez
        self.assertTrue(any("kullanıcı kaydı" in a for a in k.aramalar))

    def test_site_ve_bedesten_ayni_karar_tekillesir(self):
        b = oge(kimlik="b1", mahkeme="99. Hukuk Dairesi", esas="2099/1", karar="2099/11", tarih="01.02.2099")
        s = oge(kimlik="yargitay-site:00000000-0000-4000-8000-0000000000a1", mahkeme="99. Hukuk Dairesi", esas="2099/1",
                karar="2099/11", tarih="01.02.2099", kaynak="karararama.yargitay.gov.tr (Yargıtay Karar Arama)")
        ist = SahteKararIstemcisi([sonuc(b)])
        ist.yargitay_site = SahteSite(sonuc(s))
        k = dogrula(self.ATIF, ResmiKaynak(ist, yargitay_site=True, yargitay_kayit=ORNEK), oku=False)[0]
        self.assertEqual(k.sonuc, "EŞLEŞTİ", k.neden)                            # BELİRSİZ değil
        self.assertEqual(ist.yargitay_site.cagrilar, [("2099/1", "2099/11")])
        self.assertEqual(sum("aynı karar ayrıca" in u for u in k.uyarilar), 3)   # site + kayıt listesi + kayıt karar sayfası

    def test_site_kapali_varsayilan_ve_bulunamayan_link_yok(self):
        ist = SahteKararIstemcisi([sonuc(), sonuc(), sonuc()])
        ist.yargitay_site = SahteSite()
        k = dogrula("Yargıtay 97. Hukuk Dairesi E. 2099/77 K. 2099/78", ResmiKaynak(ist))[0]
        self.assertEqual(ist.yargitay_site.cagrilar, [])
        self.assertEqual(k.sonuc, "EŞLEŞMEDİ")
        self.assertFalse(k.resmi_link)
        k2 = dogrula("Yargıtay 97. Hukuk Dairesi E. 2099/77 K. 2099/78",
                     ResmiKaynak(SahteKararIstemcisi([sonuc(), sonuc(), sonuc()]), yargitay_kayit=ORNEK))[0]
        self.assertEqual(k2.sonuc, "EŞLEŞMEDİ")
        self.assertFalse(k2.resmi_link)

    def test_site_erisilemedi_eslesmedi_denmez(self):
        from hukukkit.hatalar import ErisimSiniriHatasi
        ist = SahteKararIstemcisi([sonuc(), sonuc(), sonuc()])
        ist.yargitay_site = SahteSite(hata=ErisimSiniriHatasi("doğrulama gerekiyor", 200, 300))
        k = dogrula(self.ATIF, ResmiKaynak(ist, yargitay_site=True))[0]
        self.assertNotEqual(k.sonuc, "EŞLEŞMEDİ")
        self.assertTrue(any("ERİŞİLEMEDİ" in a for a in k.aramalar))

    def test_hukuk_ve_ceza_ayni_numara_ayri_kalir(self):
        h = oge(kimlik="h1", mahkeme="1. Hukuk Dairesi", esas="2099/5", karar="2099/6", tarih="01.01.2099")
        c = oge(kimlik="yargitay-site:00000000-0000-4000-8000-0000000000c1", mahkeme="1. Ceza Dairesi", esas="2099/5",
                karar="2099/6", tarih="01.01.2099")
        ist = SahteKararIstemcisi([sonuc(h)])
        ist.yargitay_site = SahteSite(sonuc(c))
        r = ResmiKaynak(ist, yargitay_site=True).karar_ara(dk.KararAtfi(metin="x", bas=0, son=1, mahkeme_turu="yargitay", daire=None,
                                                                         esas="2099/5", karar="2099/6", tarih=None))
        self.assertEqual(len(r["adaylar"]), 2)

    def test_bedesten_hatasi_uyarida_kalir_site_bulsa_da(self):
        from hukukkit.hatalar import ErisimSiniriHatasi
        s = oge(kimlik="yargitay-site:00000000-0000-4000-8000-0000000000a1", mahkeme="99. Hukuk Dairesi", esas="2099/1",
                karar="2099/11", tarih="01.02.2099")
        ist = SahteKararIstemcisi(hata=ErisimSiniriHatasi("çok fazla istek", 429, 120))
        ist.yargitay_site = SahteSite(sonuc(s))
        k = dogrula(self.ATIF, ResmiKaynak(ist, yargitay_site=True), oku=False)[0]
        self.assertEqual(k.sonuc, "EŞLEŞTİ")
        self.assertTrue(any("Bedesten araması: ERİŞİLEMEDİ" in u for u in k.uyarilar))

    def test_yerel_kayit_uyarisi_ve_bos_yol(self):
        k = dogrula(self.ATIF, ResmiKaynak(SahteKararIstemcisi([sonuc(), sonuc(), sonuc()]), yargitay_kayit=ORNEK))[0]
        self.assertTrue(any("resmî kaynak doğrulaması değildir" in u for u in k.uyarilar))
        with self.assertRaises(ValueError):
            kayit_dosyalari("")

    def test_kayit_dosyalari_sinirlar(self):
        with tempfile.TemporaryDirectory() as g:
            kok = Path(g)
            shutil.copy(ORNEK / "arama.html", kok / "a.html")
            (kok / "not.txt").write_text("x", encoding="utf-8")
            (kok / ".gizli.html").write_text("x", encoding="utf-8")
            (kok / "bag.html").symlink_to(kok / "a.html")
            alt = kok / "1" / "2" / "3" / "4"
            alt.mkdir(parents=True)
            shutil.copy(ORNEK / "karar.html", kok / "1" / "k.html")
            shutil.copy(ORNEK / "karar.html", alt / "derin.html")                  # 4. düzey: okunmaz
            self.assertEqual(sorted(p.name for p in kayit_dosyalari(kok)), ["a.html", "k.html"])
            with mock.patch.object(dk, "EN_COK_KAYIT_DOSYASI", 1):
                self.assertEqual(len(kayit_dosyalari(kok)), 1)
        with self.assertRaises(ValueError):
            kayit_dosyalari(ORNEK / "arama.html")

    def test_cli_kayit_klasor_degil(self):
        from hukukkit.dogrula import komut
        hata = io.StringIO()
        with contextlib.redirect_stderr(hata):
            kod = komut.main(["-", "--yargitay-kayit", str(ORNEK / "yok")], kaynak=object())
        self.assertEqual(kod, 2)
        self.assertIn("klasör", hata.getvalue())


if __name__ == "__main__":
    unittest.main()
