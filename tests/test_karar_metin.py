"""metin.py birim testleri: Base64 çözme ve HTML'den düz metin. Tüm içerik uydurmadır."""
import _yol  # noqa: F401  (ilk iş: src yolu, ayar yalıtımı, ağ engeli)

import base64
import unicodedata
import unittest

from hukukkit.karar.metin import html_metne, icerik_coz


def b64(metin: str) -> str:
    return base64.b64encode(metin.encode("utf-8")).decode("ascii")


class IcerikCoz(unittest.TestCase):
    def test_duz(self):
        self.assertEqual(icerik_coz(b64("<p>çğıöşü İ</p>")), "<p>çğıöşü İ</p>")

    def test_bosluk_ve_satir_sonu_toleransi(self):
        kod = b64("uydurma içerik " * 20)
        parcali = "\r\n".join(kod[i:i + 16] for i in range(0, len(kod), 16)) + " \n"
        self.assertEqual(icerik_coz(parcali), "uydurma içerik " * 20)

    def test_eksik_dolgu_tamamlanir(self):
        self.assertEqual(icerik_coz(b64("ab").rstrip("=")), "ab")

    def test_bozuk_base64(self):
        for bozuk in ("!!!bu base64 değil!!!", "abcde", "YWJj*GVm"):
            with self.subTest(bozuk=bozuk), self.assertRaises(ValueError) as c:
                icerik_coz(bozuk)
            self.assertIn("içerik çözülemedi", str(c.exception))

    def test_utf8_degil(self):
        with self.assertRaises(ValueError) as c:
            icerik_coz(base64.b64encode(b"\xff\xfe\xfa").decode("ascii"))
        self.assertIn("UTF-8", str(c.exception))

    def test_dize_degil(self):
        with self.assertRaises(ValueError):
            icerik_coz(None)


class HtmlMetne(unittest.TestCase):
    def test_script_style_head_atilir(self):
        html = ("<html><head><title>sekme başlığı</title><style>p{color:red}</style></head>"
                "<body><script>var gizli = 1;</script><p>Görünen metin.</p></body></html>")
        metin = html_metne(html)
        self.assertEqual(metin, "Görünen metin.")

    def test_blok_etiketleri(self):
        html = "<h1>BAŞLIK</h1><p>Birinci.</p><p>İkinci<br>alt satır.</p><div>Üçüncü</div><div>Dördüncü</div>"
        self.assertEqual(html_metne(html), "BAŞLIK\n\nBirinci.\n\nİkinci\nalt satır.\n\nÜçüncü\nDördüncü")

    def test_cift_br_bos_satir(self):
        self.assertEqual(html_metne("a<br><br/><br>b"), "a\n\nb")

    def test_liste_ve_tablo(self):
        html = "<ul><li>bir</li><li>iki</li></ul><table><tr><td>a</td><td>b</td></tr><tr><th>c</th><th>d</th></tr></table>"
        self.assertEqual(html_metne(html), "bir\niki\n\na b\nc d")

    def test_varliklar_ve_ozel_bosluklar(self):
        html = "<p>A&nbsp;&amp;&nbsp;B &lt;C&gt; &#231;&#x131; x​y﻿ z  w</p>"
        self.assertEqual(html_metne(html), "A & B <C> çı xy z w")

    def test_nfc(self):
        ayrik = unicodedata.normalize("NFD", "<p>şüğİ</p>")
        self.assertNotEqual(ayrik, "<p>şüğİ</p>")
        self.assertEqual(html_metne(ayrik), "şüğİ")

    def test_bosluk_tekillesir_ve_kaynak_satir_sonu_bosluktur(self):
        html = "<p>  çok    boşluklu\n   kaynak\tsatırı  </p>\n\n\n<p>\n</p><p>son</p>"
        self.assertEqual(html_metne(html), "çok boşluklu kaynak satırı\n\nson")

    def test_satir_ici_etiket_sozcugu_bolmez(self):
        self.assertEqual(html_metne("<p>ke<b>lim</b>e <i>ve</i> <span>öteki</span></p>"), "kelime ve öteki")

    def test_pre_satirlari_korunur(self):
        self.assertEqual(html_metne("<pre>bir\n  iki</pre>"), "bir\niki")

    def test_bozuk_html_cokmez(self):
        ornekler = ["<p>kapanmamış <b>kalın <div>iç", "</p></div>yalnız kapanış", "<p>a</p><script>bitmeyen betik",
                    "<head><title>t</title><body><p>gövde</p>", "<div <p>>tuhaf</p", "<!-- yorum <p>x</p>", "<",
                    "<p>a &bilinmeyen; b &#9999999999999; c</p>", "<![CDATA[x]]><p>y</p>", ""]
        for html in ornekler:
            with self.subTest(html=html):
                self.assertIsInstance(html_metne(html), str)
        self.assertEqual(html_metne("<p>kapanmamış <b>kalın <div>iç"), "kapanmamış kalın\niç")
        self.assertEqual(html_metne("<head><title>t</title><body><p>gövde</p>"), "gövde")

    def test_duz_metin(self):
        self.assertEqual(html_metne("  Birinci satır  \r\n\r\n\r\n\n İkinci   satır &amp; devamı\n"),
                         "Birinci satır\n\nİkinci satır & devamı")
        self.assertEqual(html_metne(""), "")
        self.assertEqual(html_metne("3 < 5 ve 7 > 2"), "3 < 5 ve 7 > 2")


if __name__ == "__main__":
    unittest.main()
