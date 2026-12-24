"""Kenar başlığı sızıntısı: başlıktaki bağlantısız dipnot numarası (MsoFootnoteReference, font-weight:normal) başlığı
'kalın değil' yapıp komşu maddenin metnine katıyordu. YALNIZ UYDURMA HTML; ağ yok."""
import _yol  # noqa: F401

import unittest

from hukukkit.mevzuat.ayristir import ayristir

REF = "<span class=MsoFootnoteReference><span style='font-weight:normal;font-style:normal'>{}</span></span>"
BAGLI = ('<a href="#_ftn{n}" name="_ftnref{n}" title=""><span class=MsoFootnoteReference>'
         '<span style="font-weight:normal">[{n}]</span></span></a>')


def h2(metin, *, ref=None, bagli=()):
    ic = f"<span style='font-size:12.0pt;font-style:normal'>{metin}</span>"
    if ref is not None:
        ic += REF.format(ref)
    ic += "".join(BAGLI.format(n=n) for n in bagli)
    return f"<h2 style='margin:0cm'>{ic}</h2>"


HTML = ("<html><body>"
        + h2("A. Uydurma bölüm") + h2("I. Birinci başlık", ref=2)
        + "<p class=MsoNormal><b>MADDE 1-</b> Birinci madde uydurma metindir.</p><p>&nbsp;</p>"
        + h2("II. İkinci başlık", ref=2, bagli=(3, 4))
        + "<p class=MsoNormal><b>MADDE 2 -</b> İkinci madde uydurma metindir.</p><p>&nbsp;</p>"
        + h2("III. Üçüncü başlık")
        + "<p class=MsoNormal><b>MADDE 3-</b> Üçüncü madde uydurma metindir.</p>"
        + "</body></html>")


class BaslikSizintisi(unittest.TestCase):
    def setUp(self):
        self.m = {x.anahtar.no: x for x in ayristir(HTML).maddeler}

    def metin(self, no):
        return " ".join(f.metin for f in self.m[no].fikralar)

    def test_baslik_komsu_maddeye_karismaz(self):
        self.assertEqual(self.metin(1), "MADDE 1- Birinci madde uydurma metindir.")
        self.assertEqual(self.metin(2), "MADDE 2 - İkinci madde uydurma metindir.")
        for no in (1, 2, 3):
            self.assertNotIn("başlık", self.metin(no))

    def test_kenar_basligi_dogru_maddeye_baglanir(self):
        self.assertEqual(self.m[1].baslik, "I. Birinci başlık")
        self.assertEqual(self.m[2].baslik, "II. İkinci başlık")
        self.assertEqual(self.m[3].baslik, "III. Üçüncü başlık")

    def test_baglantisiz_dipnot_numarasi_metne_karismaz_dipnot_olur(self):
        self.assertNotRegex(self.m[1].baslik, r"\d$")
        self.assertIn(2, self.m[1].dipnotlar)
        self.assertEqual(set(self.m[2].dipnotlar), {2, 3, 4})
        self.assertEqual(self.m[3].dipnotlar, ())

    def test_govde_icindeki_bagsiz_numara_metne_girmez(self):
        html = ("<html><body><p class=MsoNormal><b>MADDE 1-</b> Uydurma metin" + REF.format(5) + " devam eder.</p>"
                "</body></html>")
        m = ayristir(html).maddeler[0]
        self.assertEqual(m.fikralar[0].metin, "MADDE 1- Uydurma metin devam eder.")
        self.assertIn(5, m.dipnotlar)


if __name__ == "__main__":
    unittest.main()
