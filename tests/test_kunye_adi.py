"""Künye adı (daire.kunye_adi). Yargıtay Karar Arama (yargitay_site) ve Bedesten Yargıtay kartlarında
"Yargıtay 7. HD", "Yargıtay HGK" gösterimi; çift önek yok; ham künye alanı ve eşleştirme (daire_norm, kunye_anahtari)
değişmez. Ağsız: sahte taşıyıcı; kayıtlar uydurma (2099)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _yol  # noqa: E402,F401

import unittest  # noqa: E402

from test_karar_yargitay_site import _BUGUN, METIN, JSON, U1, Taban, sayfa, soge  # noqa: E402

import json  # noqa: E402

from hukukkit.daire import daire_norm, kunye_adi, kunye_anahtari  # noqa: E402
from hukukkit.karar.hizmet import kart_getir  # noqa: E402
from hukukkit.karar.kart import kart_kunyeden, kunye_metni  # noqa: E402
from hukukkit.karar.komut import kart_satirlari  # noqa: E402
from hukukkit.karar.tipler import Durum, Kunye  # noqa: E402
from hukukkit.mcp.araclar import Araclar  # noqa: E402


def setUpModule():
    _BUGUN.start()


def tearDownModule():
    _BUGUN.stop()


class KunyeAdi(unittest.TestCase):
    def test_yargitay_daire_kisa_ve_onekli(self):
        for tur in ("yargitay_site", "yargitay"):
            for ad in ("7. Hukuk Dairesi", "7.HD", "7. HD", "Yargıtay 7. Hukuk Dairesi", "YARGITAY 7.HD",
                       "Yedinci Hukuk Dairesi", "7. Hukuk Dairesi Başkanlığı"):
                with self.subTest(tur=tur, ad=ad):
                    self.assertEqual(kunye_adi(tur, ad), "Yargıtay 7. HD")
        self.assertEqual(kunye_adi("yargitay_site", "12. Ceza Dairesi"), "Yargıtay 12. CD")
        self.assertEqual(kunye_adi("yargitay_site", "12.CD"), "Yargıtay 12. CD")

    def test_kurullar(self):
        for ad, beklenen in (("Hukuk Genel Kurulu", "Yargıtay HGK"), ("HGK", "Yargıtay HGK"),
                             ("YARGITAY Hukuk Genel Kurulu", "Yargıtay HGK"), ("Ceza Genel Kurulu", "Yargıtay CGK"),
                             ("CGK", "Yargıtay CGK"), ("Büyük Genel Kurulu", "Yargıtay Büyük Genel Kurulu"),
                             ("İçtihadı Birleştirme Büyük Genel Kurulu", "Yargıtay İBBGK")):
            with self.subTest(ad=ad):
                self.assertEqual(kunye_adi("yargitay_site", ad), beklenen)

    def test_cift_onek_yok_ve_taninmayan_ad(self):
        self.assertEqual(kunye_adi("yargitay_site", "Hukuk Daireleri Başkanlar Kurulu"),
                         "Yargıtay Hukuk Daireleri Başkanlar Kurulu")
        self.assertEqual(kunye_adi("yargitay_site", "Yargıtay Hukuk Daireleri Başkanlar Kurulu"),
                         "Yargıtay Hukuk Daireleri Başkanlar Kurulu")
        self.assertFalse(kunye_adi("yargitay", "Yargıtay 3. HD").startswith("Yargıtay Yargıtay"))

    def test_obur_turler_degismez(self):
        self.assertEqual(kunye_adi("danistay", "4. Daire"), "Danıştay 4. Daire")
        self.assertEqual(kunye_adi("danistay_ka", "DANIŞTAY 4. Daire"), "DANIŞTAY 4. Daire")
        self.assertEqual(kunye_adi("istinaf", "Uydurma BAM 3. Hukuk Dairesi"), "Uydurma BAM 3. Hukuk Dairesi")
        self.assertEqual(kunye_adi(None, "3. Hukuk Dairesi"), "3. Hukuk Dairesi")
        self.assertIsNone(kunye_adi("yargitay", "  "))
        self.assertIsNone(kunye_adi("yargitay", None))

    def test_eslestirme_etkilenmez(self):
        """Gösterim adı ile ham ad aynı daire anahtarını verir; dogrula'nın kullandığı anahtar değişmez."""
        for ham in ("7. Hukuk Dairesi", "7.HD", "Hukuk Genel Kurulu", "Ceza Genel Kurulu", "12. Ceza Dairesi"):
            with self.subTest(ham=ham):
                self.assertEqual(daire_norm(kunye_adi("yargitay_site", ham)), daire_norm(ham))
                self.assertEqual(kunye_anahtari("yargitay_site", kunye_adi("yargitay_site", ham), "2099/1", "2099/2",
                                                "01.02.2099"),
                                 kunye_anahtari("yargitay", ham, "2099/1", "2099/2", "01.02.2099"))


class SiteKarti(Taban):
    def test_sentetik_oge_kart_kunye_adi(self):
        i, _ = self.kur(sayfa(soge(daire="7. Hukuk Dairesi")))
        o = i.arama("kira tespit").ogeler[0]
        self.assertEqual(o.mahkeme, "7. Hukuk Dairesi")                    # ham alan değişmez
        kart = kart_kunyeden(o, "2099-02-01T00:00:00+03:00")
        self.assertEqual(kart.kunye.mahkeme, "7. Hukuk Dairesi")
        self.assertEqual(kunye_metni(kart.kunye), "Yargıtay 7. HD, E. 2099/1, K. 2099/2, 01.02.2099")
        self.assertTrue(kart_satirlari(kart, 1)[0].startswith("1. Yargıtay 7. HD, E. 2099/1"))
        self.assertTrue(Araclar.kart_ozeti(1, kart)["atif"].startswith("Yargıtay 7. HD, "))
        self.assertTrue(Araclar.kisa_kart_ozeti(1, kart)["atif"].startswith("Yargıtay 7. HD, "))

    def test_kisa_yazim_ve_hgk(self):
        i, _ = self.kur(sayfa(soge(daire="7.HD")))
        o = i.arama("kira tespit").ogeler[0]
        self.assertTrue(kunye_metni(kart_kunyeden(o, "z").kunye).startswith("Yargıtay 7. HD, "))
        i, _ = self.kur(sayfa(soge(daire="Hukuk Genel Kurulu")), onbellek=False)
        o = i.arama("kira tespit").ogeler[0]
        self.assertTrue(kunye_metni(kart_kunyeden(o, "z").kunye).startswith("Yargıtay HGK, E. 2099/1"))

    def test_okundu_kartta_metin_uyumu_bozulmaz(self):
        govde = json.dumps({**soge(), "kvtcontent": METIN}).encode()
        i, _ = self.kur(sayfa(soge()), (200, dict(JSON), govde))
        i.arama("kira tespit")
        kart, _ = kart_getir(i, f"yargitay-site:{U1}")
        self.assertEqual(kart.durum, Durum.OKUNDU, kart.durum_nedeni)
        self.assertEqual(kunye_metni(kart.kunye), "Yargıtay 99. HD, E. 2099/1, K. 2099/2, 01.02.2099")


class BedestenKarti(unittest.TestCase):
    def test_bedesten_ayni_islev(self):
        self.assertEqual(kunye_metni(Kunye("3. Hukuk Dairesi", "2099/1", "2099/2", "01.02.2099", "yargitay")),
                         "Yargıtay 3. HD, E. 2099/1, K. 2099/2, 01.02.2099")
        self.assertTrue(kunye_metni(Kunye("Hukuk Genel Kurulu", "2099/3-1", "2099/2", None, "yargitay"))
                        .startswith("Yargıtay HGK, E. 2099/3-1"))


if __name__ == "__main__":
    unittest.main()
