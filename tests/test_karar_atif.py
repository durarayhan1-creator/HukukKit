"""karar/atif.py testleri: kaynak linkleri bloğu ve okunamayan kayıtlar eki. YALNIZ UYDURMA VERİ, ağ yok."""
import _yol  # noqa: F401

import unittest

from hukukkit.karar.atif import BASLIK_EK, BASLIK_KAYNAK, AtifListesi, atif_listesi
from hukukkit.karar.tipler import Durum, Kart, Kunye, resmi_link
import datetime
from unittest import mock

# Uydurma künyeler 2099 yılındadır: gelecek tarih denetiminin dayanağı testte 2100'e çekilir.
_BUGUN = mock.patch("hukukkit.karar.kart.bugun", return_value=datetime.date(2100, 1, 1))


def setUpModule():
    _BUGUN.start()


def tearDownModule():
    _BUGUN.stop()


ZAMAN = "2099-03-04T05:06:07Z"
ESAS, KARAR, TARIH = "2099/1", "2099/2", "01.02.2099"
KUNYE = Kunye("3. Hukuk Dairesi", ESAS, KARAR, TARIH, "yargitay")
KUNYE_YAZI = f"Yargıtay 3. HD, E. {ESAS}, K. {KARAR}, {TARIH}"


def kart(kimlik, durum=Durum.OKUNDU, neden="tam metin alındı", kunye=KUNYE, linkli=True) -> Kart:
    return Kart(kunye=kunye, durum=durum, durum_nedeni=neden, alinma_zamani=ZAMAN, kimlik=kimlik,
                resmi_link=resmi_link(kimlik) if linkli else None)


class AtifTestleri(unittest.TestCase):
    def test_basliklar_birebir(self):
        self.assertEqual(BASLIK_KAYNAK, "## KAYNAK LİNKLERİ (doğrulama için)")
        self.assertEqual(BASLIK_EK, "## EK: OKUNAMAYAN VEYA DOĞRULANAMAYAN KAYITLAR")

    def test_bos_giris(self):
        liste = atif_listesi([])
        self.assertIsInstance(liste, AtifListesi)
        self.assertEqual(liste.kaynak_linkleri, BASLIK_KAYNAK + "\n- (kayıt yok)")
        self.assertEqual(liste.ek, BASLIK_EK + "\n- (kayıt yok)")

    def test_okundu_yalniz_birinci_blokta(self):
        liste = atif_listesi([kart("k1")])
        self.assertEqual(liste.kaynak_linkleri, f"{BASLIK_KAYNAK}\n- {KUNYE_YAZI} — {resmi_link('k1')}")
        self.assertEqual(liste.ek, BASLIK_EK + "\n- (kayıt yok)")

    def test_okunmayanlar_iki_blokta(self):
        kartlar = [kart("k1"),
                   kart("k2", Durum.YALNIZ_KUNYE, "tam metin istenmedi"),
                   kart("k3", Durum.ERISILEMEDI, "erişim sınırı: engel")]
        liste = atif_listesi(kartlar)
        self.assertEqual(liste.kaynak_linkleri.split("\n"), [
            BASLIK_KAYNAK,
            f"- {KUNYE_YAZI} — {resmi_link('k1')}",
            f"- {KUNYE_YAZI} — {resmi_link('k2')} (durum: YALNIZ_KÜNYE; bkz. EK)",
            f"- {KUNYE_YAZI} — {resmi_link('k3')} (durum: ERİŞİLEMEDİ; bkz. EK)",
        ])
        self.assertEqual(liste.ek.split("\n"), [
            BASLIK_EK,
            f"- {KUNYE_YAZI} — durum: YALNIZ_KÜNYE — neden: tam metin istenmedi — {resmi_link('k2')}",
            f"- {KUNYE_YAZI} — durum: ERİŞİLEMEDİ — neden: erişim sınırı: engel — {resmi_link('k3')}",
        ])

    def test_linksiz_kart(self):
        liste = atif_listesi([kart("k1", linkli=False),
                              kart(None, Durum.ERISILEMEDI, "ağ hatası", Kunye(None, None, None, None))])
        satirlar = liste.kaynak_linkleri.split("\n")
        self.assertEqual(satirlar[1], f"- {KUNYE_YAZI} — doğrulanamadı")
        self.assertEqual(satirlar[2], "- künye bilinmiyor — doğrulanamadı (durum: ERİŞİLEMEDİ; bkz. EK)")
        self.assertEqual(liste.ek.split("\n")[1],
                         "- künye bilinmiyor — durum: ERİŞİLEMEDİ — neden: ağ hatası — bağlantı yok")

    def test_yinelenen_kimlik(self):
        kartlar = [kart("k2", Durum.YALNIZ_KUNYE, "ilk"), kart("k1"), kart("k2", Durum.OKUNDU, "sonraki"),
                   kart(None, Durum.YALNIZ_KUNYE, "kimliksiz a"), kart(None, Durum.YALNIZ_KUNYE, "kimliksiz b")]
        liste = atif_listesi(kartlar)
        kaynak, ek = liste.kaynak_linkleri.split("\n"), liste.ek.split("\n")
        self.assertEqual(len(kaynak), 1 + 4)
        self.assertEqual(len(ek), 1 + 3)
        self.assertIn(resmi_link("k2"), kaynak[1])        # giriş sırası korunur, ilk kayıt kalır
        self.assertIn("(durum: YALNIZ_KÜNYE; bkz. EK)", kaynak[1])
        self.assertIn(resmi_link("k1"), kaynak[2])
        self.assertIn("neden: ilk", ek[1])
        self.assertIn("neden: kimliksiz a", ek[2])
        self.assertIn("neden: kimliksiz b", ek[3])

    def test_cok_satirli_neden_tek_satir(self):
        liste = atif_listesi([kart("k1", Durum.ERISILEMEDI, "birinci satır\r\nikinci satır\n\nüçüncü")])
        ek = liste.ek.split("\n")
        self.assertEqual(len(ek), 2)
        self.assertIn("neden: birinci satır ikinci satır üçüncü — ", ek[1])

    def test_metin_bicimi(self):
        liste = atif_listesi([kart("k1"), kart("k2", Durum.YALNIZ_KUNYE, "neden")])
        self.assertEqual(liste.metin(), liste.kaynak_linkleri + "\n\n" + liste.ek + "\n")
        self.assertTrue(liste.metin().startswith(BASLIK_KAYNAK + "\n- "))
        self.assertIn("\n\n" + BASLIK_EK + "\n- ", liste.metin())
        self.assertFalse(liste.metin().endswith("\n\n"))

    def test_uretec_girdi(self):
        self.assertEqual(atif_listesi(k for k in [kart("k1")]), atif_listesi([kart("k1")]))

    def test_kart_olmayan_oge(self):
        for kotu in ({"kimlik": "k1"}, None, "k1"):
            with self.assertRaises(TypeError) as c:
                atif_listesi([kart("k1"), kotu])
            self.assertIn("yalnız Kart", str(c.exception))


if __name__ == "__main__":
    unittest.main()
