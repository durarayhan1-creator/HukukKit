"""Temyiz/istinaf dilekçesinin usulden (miktar, süre, kesinlik) reddi esasa ret sayılmaz: etiket "USUL RETİ", yön usul.
Esastan ret ("istinaf başvurusunun esastan reddi") RET kalır. YALNIZ UYDURMA HÜKÜM METNİ; ağ yok."""
import _yol  # noqa: F401

import unittest

from hukukkit.karar.kademe import ilk_sonuc, sonuc_coz, sonuc_yonu, YON_RET, YON_USUL


def hukum(satirlar: str) -> str:
    return "Uydurma gerekçe metni.\nKARAR\nAçıklanan sebeple;\n" + satirlar


class UsulReti(unittest.TestCase):
    def test_miktar_itibariyle_temyiz_reti_usul_retidir(self):
        ana, ayrinti = sonuc_coz(hukum("Davacı vekilinin temyiz dilekçesinin miktar itibariyle REDDİNE,\n"
                                        "Peşin alınan harcın iadesine,\nDosyanın gönderilmesine,\n"))
        self.assertEqual(ana, "USUL RETİ")
        self.assertEqual(ayrinti, "İADE + GÖNDERME")
        self.assertEqual(sonuc_yonu(ana), YON_USUL)

    def test_sure_ve_usulden_ret_de_usuldur(self):
        for ifade in ("temyiz dilekçesinin süre yönünden reddine", "istinaf başvurusunun usulden reddine",
                      "istinaf dilekçesinin kesinlik nedeniyle reddine"):
            with self.subTest(ifade=ifade):
                self.assertEqual(sonuc_coz(hukum(f"Davalı vekilinin {ifade},\n"))[0], "USUL RETİ")

    def test_esastan_ret_ret_kalir(self):
        for ifade in ("istinaf başvurusunun esastan reddine", "temyiz itirazlarının reddiyle hükmün onanmasına",
                      "davanın reddine"):
            with self.subTest(ifade=ifade):
                ana, _ = sonuc_coz(hukum(f"Davalı vekilinin {ifade},\n"))
                self.assertNotEqual(ana, "USUL RETİ")
        self.assertEqual(sonuc_yonu(sonuc_coz(hukum("Davanın reddine,\n"))[0]), YON_RET)

    def test_ilk_sonuc_etiketi(self):
        self.assertEqual(ilk_sonuc("USUL RETİ + İADE"), "USUL RETİ")


if __name__ == "__main__":
    unittest.main()
