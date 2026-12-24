"""Ek uç durumlar: Danıştay künyesi Yargıtay metniyle eşleşmez; karma hükümde ayrıntı korunur;
bağlantısız "[N]" dipnot numarası da metne sızmaz. YALNIZ UYDURMA METİN; ağ yok."""
import _yol  # noqa: F401

import unittest

from hukukkit.karar.kademe import sonuc_coz
from hukukkit.karar.kart import kunye_metinle_uyum
from hukukkit.karar.tipler import Kunye
from hukukkit.mevzuat.ayristir import ayristir

GOVDE = ("Uydurma gerekçe metni. " * 30) + "Karar tarihi 08.10.2099."


class DanistayKunyesi(unittest.TestCase):
    def test_danistay_kunyesi_yargitay_hukuk_metniyle_eslesmez(self):
        metin = f"3. HUKUK DAİRESİ\nESAS NO: 2098/1234\nKARAR NO: 2099/567\n{GOVDE}"
        ok, neden = kunye_metinle_uyum(Kunye("Danıştay 3. Daire", "2098/1234", "2099/567", "08.10.2099"), metin)
        self.assertFalse(ok)
        self.assertIn("daire", neden)


class KarmaHukum(unittest.TestCase):
    def test_usul_reti_ve_onama_birlikte(self):
        ana, ayrinti = sonuc_coz("Uydurma gerekçe.\nKARAR\nAçıklanan sebeple;\n"
                                 "Davacının temyiz dilekçesinin miktar itibariyle REDDİNE,\n"
                                 "Davalının temyiz itirazlarının reddiyle hükmün ONANMASINA,\n")
        self.assertEqual(ana, "USUL RETİ")
        self.assertIn("ONAMA", ayrinti or "")


class KoseliBagsizNumara(unittest.TestCase):
    def test_koseli_numara_baslikta_ve_govdede_metne_girmez(self):
        ref = "<span class=MsoFootnoteReference><span style='font-weight:normal'>[7]</span></span>"
        html = ("<html><body><h2><span>I. Birinci başlık</span>" + ref + "</h2>"
                "<p><b>MADDE 1-</b> Uydurma metin" + ref + " devam eder.</p><p>&nbsp;</p>"
                "<h2><span>II. İkinci başlık</span></h2><p><b>MADDE 2-</b> İkinci uydurma metin.</p></body></html>")
        m1, m2 = ayristir(html).maddeler
        self.assertEqual(m1.baslik, "I. Birinci başlık")
        self.assertEqual(m1.fikralar[0].metin, "MADDE 1- Uydurma metin devam eder.")
        self.assertEqual(m2.baslik, "II. İkinci başlık")
        self.assertEqual(m2.fikralar[0].metin, "MADDE 2- İkinci uydurma metin.")
        self.assertIn(7, m1.dipnotlar)


if __name__ == "__main__":
    unittest.main()
