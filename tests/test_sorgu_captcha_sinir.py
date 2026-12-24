"""sorgu.py, captcha.py, emsal.py ve anayasa.py sınır durumları: şartname örnekleri ve düzeltilen kusurlar. Ağsız;
bütün kayıtlar uydurmadır (yıl 2099)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _yol  # noqa: E402,F401  (ilk iş: src yolu, ayar yalıtımı, ağ engeli)

import datetime  # noqa: E402
import json  # noqa: E402
import tempfile  # noqa: E402
import unittest  # noqa: E402

from test_karar_aym import AYM_METIN, UUID, aym_bb, aym_yaniti  # noqa: E402
from test_karar_istemci import SahteSaat, SahteTasiyici  # noqa: E402

from hukukkit.karar.anayasa import AnayasaIstemcisi, haric_ayir  # noqa: E402
from hukukkit.karar.captcha import bayt_metin, captcha_json_mi, captcha_izi_var  # noqa: E402
from hukukkit.karar.emsal import kelime_listeleri  # noqa: E402
from hukukkit.karar.onbellek import Onbellek  # noqa: E402
from hukukkit.karar.sorgu import (_R_ISLEC_PARCA, _anlamli, _islec_sozcugu, _kesme_eki_at, _on_isle, _temizle,  # noqa: E402
                                  ayristir, islec_kipi, islec_sorgusu, kademeler, kullanici_tirnagi, ortuk_ifade)

KIMLIK = f"aym-bb:{UUID}"


class Captcha(unittest.TestCase):
    def test_sayfa_izleri(self):
        for sayfa in ('<div class="x h-captcha">', '<div title="a > b" class="g-recaptcha"></div>',   # öznitelikte ">"
                      "<DIV CLASS=CAPTCHA>", "<div data-sitekey=abc>", "<p id=isDisplayCaptcha> TRUE </p>",
                      "<p id='isDisplayCaptcha'><b>true</b></p>", "x {'isDisplayCaptcha': true}",
                      "<![bozuk <div class='cf-turnstile'></div>",
                      "<script>if (a < b) { grecaptcha\n.execute('x') }</script>"):
            with self.subTest(sayfa=sayfa):
                self.assertTrue(captcha_izi_var(sayfa))

    def test_sayfa_izi_olmayanlar(self):
        for sayfa in ("<p>Bu kararda captcha tartışıldı</p>", '<div data-class="captcha">', "<p>grecaptcha.render(x)</p>",
                      '<script>var m="reCaptchaTimeout"</script>', '<div class="captcha-notu">', None, b"captcha", 5,
                      '<input id="isDisplayCaptcha"> true', '<p id="isDisplayCaptcha"></p>true',
                      "<p title='class=\"captcha\"'>x</p>"):
            with self.subTest(sayfa=sayfa):
                self.assertFalse(captcha_izi_var(sayfa))

    def test_json_ve_bayt(self):
        self.assertTrue(captcha_json_mi('{"hata":"reCaptchaTimeout"}'))
        self.assertFalse(captcha_json_mi('{"isDisplayCaptcha":false,"q":"captcha"}'))
        self.assertFalse(captcha_json_mi('{"FMTE":"başka","q":"DisplayCaptcha"}'))
        self.assertFalse(captcha_json_mi(None))
        self.assertEqual([bayt_metin(b) for b in (None, b"", bytearray("ş".encode()), b"a\xff")], ["", "", "ş", "a\ufffd"])


class SorguYardimcilari(unittest.TestCase):
    def test_parca_deseni(self):
        self.assertEqual(_R_ISLEC_PARCA.findall('x -"y z" +w'), [("", "x"), ("-", '"y z"'), ("+", "w")])
        self.assertEqual(_R_ISLEC_PARCA.findall("- --"), [("", "-"), ("-", "-")])

    def test_on_isle_ve_islec(self):
        self.assertEqual((_on_isle("“a” «b»"), _on_isle('a "b')), ('"a" "b"', "a  b"))
        self.assertEqual([_islec_sozcugu("", "and"), _islec_sozcugu("", "NOT"), _islec_sozcugu("", "not"), _islec_sozcugu("+", "AND")],
                         ["AND", "NOT", None, None])

    def test_kesme(self):
        for ham, beklenen in (("Kanun'un", "Kanun"), ("Kanun’un", "Kanun"), ("'ihtar", "ihtar"), ("'ihtar'ın", "ihtar"),
                              ("‘ihtar’ın", "ihtar"), ("'", "")):
            with self.subTest(ham=ham):
                self.assertEqual(_kesme_eki_at(ham), beklenen)
        self.assertEqual(_temizle("TBK'nın m.12/a_b"), ["TBK", "m", "12", "a", "b"])
        self.assertEqual(_temizle("('ihtar'ın)"), ["ihtar"])
        self.assertEqual(kademeler("'ihtar'ın"), [("ifade", "+ihtar")])

    def test_anlamli(self):
        self.assertEqual([_anlamli(s) for s in ("5", "a", "VE", "İLE", "dava")], [True, False, False, False, True])


class SorguCevirisi(unittest.TestCase):
    def test_ayristir_isaret_ve_yineleme(self):
        self.assertEqual([(p.tur, p.metin, p.isaret) for p in ayristir('-a-b "Kira tespit" +kira KİRA -kira')],
                         [("sozcuk", "a", "-"), ("sozcuk", "b", ""), ("ifade", "Kira tespit", ""), ("sozcuk", "kira", "+"),
                          ("sozcuk", "kira", "-")])

    def test_and_not_korunur(self):
        for sorgu, beklenen in (("a AND NOT b", "a AND NOT b"), ("a or NOT b", "a OR NOT b"), ("a NOT b", "a NOT b"),
                                ("a AND OR b", "a AND b"), ("a AND NOT", "a"), ("a NOT NOT b", "a NOT b"),
                                ('or (nafaka) and "velayet" OR', "nafaka AND velayet")):
            with self.subTest(sorgu=sorgu):
                self.assertEqual(islec_sorgusu(sorgu), beklenen)
        self.assertEqual(kademeler("nafaka AND NOT velayet"), [("işleç", "nafaka AND NOT velayet")])
        self.assertEqual(kademeler("AND OR"), [])

    def test_bastaki_not_korunur(self):
        for sorgu, beklenen in (("NOT a AND b", "NOT a AND b"), ("AND NOT a OR b", "NOT a OR b"), ("OR a AND b", "a AND b")):
            with self.subTest(sorgu=sorgu):
                self.assertEqual(islec_sorgusu(sorgu), beklenen)
        self.assertEqual(kelime_listeleri("NOT a AND b"), {"andKelimeler": ["b"], "orKelimeler": [], "notKelimeler": ["a"]})
        self.assertEqual(kademeler("NOT nafaka"), [])                      # yalnız hariç terim: "-nafaka" gibi

    def test_kipler(self):
        self.assertTrue(islec_kipi("a and b"))
        self.assertFalse(islec_kipi('"a AND b" not'))
        self.assertFalse(islec_kipi(None))
        self.assertEqual([kullanici_tirnagi(s) for s in ('"a" b', '"a b', None)], [True, False, False])

    def test_ortuk_ifade(self):
        for sorgu, beklenen in (("ve nafaka artırım davası -velayet", '+"nafaka artırım davası" -velayet'),
                                ("nafaka ile velayet", '+"nafaka ile velayet"'), ("nafaka ile", None), ("a AND b", None),
                                ('nafaka artırım -"ek ders"', None), (None, None)):
            with self.subTest(sorgu=sorgu):
                self.assertEqual(ortuk_ifade(sorgu), beklenen)

    def test_kademeler(self):
        for sorgu, beklenen in (
                ("nafaka artırım", [("ifade", '+"nafaka artırım"'), ("VE", "+nafaka +artırım")]),
                ('"ortak velayet" değişiklik', [("ifade", '+"ortak velayet" +değişiklik'),
                                                ("VE", "+ortak +velayet +değişiklik")]),
                ("nafaka", [("ifade", "+nafaka")]), ("de ki", [("ifade", "de ki")]), ("-nafaka", []),
                ("2098/45", [("ifade", '+"2098 45"'), ("VE", "+2098 +45")]), ('o "bu"', [("VE", "o bu")])):
            with self.subTest(sorgu=sorgu):
                self.assertEqual(kademeler(sorgu), beklenen)


class KelimeListeleri(unittest.TestCase):
    def dogrula(self, sorgu, ve=(), veya=(), haric=()):
        with self.subTest(sorgu=sorgu):
            self.assertEqual(kelime_listeleri(sorgu),
                             {"andKelimeler": list(ve), "orKelimeler": list(veya), "notKelimeler": list(haric)})

    def test_dagitim(self):
        self.dogrula('+nafaka artırım -"ek ders"', ["nafaka"], ["artırım"], ['"ek ders"'])
        self.dogrula("nafaka AND velayet NOT tazminat", ["nafaka", "velayet"], haric=["tazminat"])
        self.dogrula("nafaka OR velayet", veya=["nafaka", "velayet"])
        self.dogrula(None)

    def test_duzeltilenler(self):
        self.dogrula("nafaka AND NOT velayet", ["nafaka"], haric=["velayet"])
        self.dogrula("nafaka and velayet", ["nafaka", "velayet"])          # küçük harfli işleç
        self.dogrula("nafaka or velayet", veya=["nafaka", "velayet"])
        self.dogrula("nafaka not velayet", veya=["nafaka", "not", "velayet"])
        self.dogrula("nafaka - + velayet", veya=["nafaka", "velayet"])     # tek başına işaret terim değil
        self.dogrula("nafaka Nafaka -x -x", veya=["nafaka"], haric=["x"])  # yinelenen atılır


class Aym(unittest.TestCase):
    def setUp(self):
        g = tempfile.TemporaryDirectory()
        self.addCleanup(g.cleanup)
        self.kok, self.saat = Path(g.name) / "o", SahteSaat()

    def kur(self, *yanitlar):
        t = SahteTasiyici(*yanitlar)
        return AnayasaIstemcisi(Onbellek(self.kok, saat=self.saat.simdi), tasiyici=t, saat=self.saat.simdi,
                                uyu=self.saat.uyu), t

    def test_haric_ayir(self):
        self.assertEqual(haric_ayir('+"ifade özgürlüğü" -basın -"özel  hayat" -basın -'),
                         ('+"ifade özgürlüğü"', ("basın", "özel hayat")))
        self.assertEqual(haric_ayir(None), ("", ()))

    def test_getir_kunyesi_yeni_surecte_de_bilinir(self):
        i, _ = self.kur(aym_yaniti(aym_bb(icerik=AYM_METIN)))
        self.assertFalse(i.metin_onbellekte(KIMLIK))
        i.getir(KIMLIK)
        yeni, t = self.kur()
        self.assertTrue(yeni.metin_onbellekte(KIMLIK))
        self.assertTrue(yeni.getir(KIMLIK).onbellekten)
        self.assertEqual(yeni.kunye(KIMLIK).basvuru_no, "2099/77")
        self.assertEqual(t.cagrilar, [])
        disk = "".join(p.read_text(encoding="utf-8") for p in (self.kok / "kunye").glob("*.json"))
        self.assertNotIn("UYDURMA", disk)

    def test_onbellekte_bozuk_tarih_tutulur(self):
        i, _ = self.kur(aym_yaniti(aym_bb()))
        i.arama("adil", "aym_bb")
        (yol,) = (self.kok / "arama").glob("*.json")
        zarf = json.loads(yol.read_text(encoding="utf-8"))
        zarf["veri"]["ogeler"][0]["karar_tarihi"] = "99.99.2099"
        yol.write_text(json.dumps(zarf), encoding="utf-8")
        s = i.arama("adil", "aym_bb", tarih_bas=datetime.date(2099, 1, 1))
        self.assertEqual((s.onbellekten, len(s.ogeler)), (True, 1))

    def test_cozulemeyen_tarih_ve_atlanan_kayit_sirasi(self):
        i, _ = self.kur(aym_yaniti("bozuk", aym_bb(tarih="2099-02-30", basvuru="99/1"), total=-1))
        s = i.arama("adil", "aym_bb", 2, sayfa_boyu=10)
        (o,) = s.ogeler
        self.assertEqual((o.sunucu_sirasi, o.karar_tarihi, o.basvuru_no, s.toplam_bildirilen), (12, None, None, None))
        self.assertIn("karar tarihi çözülemedi", o.kunye_uyarisi)

    def test_kisa_metin_onbellege_yazilir(self):
        i, t = self.kur(aym_yaniti(aym_bb(icerik="<p>kısa</p>")))
        self.assertIn("çok kısa", i.getir(KIMLIK).neden)
        k = i.getir(KIMLIK)
        self.assertEqual((k.metin, k.mime, k.onbellekten, len(t.cagrilar)), (None, "text/html", True, 1))


if __name__ == "__main__":
    unittest.main()
