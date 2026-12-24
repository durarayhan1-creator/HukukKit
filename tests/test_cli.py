"""cli.py testleri: yönlendirme ve Türkçe yardım. YALNIZ UYDURMA VERİ."""
import _yol  # noqa: F401

import contextlib
import io
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from hukukkit import cli

MD = "---\nsablon: serbest\n---\n# SAHTE BAŞLIK\n\n## AÇIKLAMALAR\nKısa bir sahte metin.\n"


def yakala(argv):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            rc = cli.main(argv)
        except SystemExit as e:
            rc = e.code
    return rc, out.getvalue(), err.getvalue()


class CliTestleri(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.d, ignore_errors=True)

    def test_yardim_turkce(self):
        for argv in ([], ["--help"], ["-h"]):
            rc, out, err = yakala(argv)
            self.assertEqual(rc, 0)
            self.assertIn("kullanım:", out)
            self.assertNotIn("usage", out.lower())
            self.assertIn("mevzuat madde", out)
            self.assertNotIn("maskele", out)

    def test_alt_komut_yardimlari_turkce(self):
        for argv in (["karar", "--help"], ["karar", "ara", "--help"], ["mevzuat", "--help"],
                     ["mevzuat", "kart", "--help"], ["dogrula", "--help"]):
            rc, out, err = yakala(argv)
            self.assertEqual(rc, 0, argv)
            self.assertIn("kullanım:", out, argv)
            self.assertNotIn("usage", out.lower(), argv)
            self.assertNotIn("positional arguments", out)
            self.assertNotIn("show this help", out)
            self.assertIn("bu yardımı göster ve çık", out, argv)

    def test_surum(self):
        rc, out, _ = yakala(["--version"])
        self.assertEqual(rc, 0)
        self.assertRegex(out.strip(), r"^\d+\.\d+")

    def test_bilinmeyen_komut(self):
        rc, out, err = yakala(["yok"])
        self.assertEqual(rc, 2)
        self.assertIn("hata: bilinmeyen komut", err)
        self.assertIn("hukukkit --help", err)

    def test_ayrilan_komutlar_yok(self):
        for ad in ("maskele", "udf"):
            self.assertEqual(yakala([ad])[0], 2, ad)

    def test_arguman_hatasi_turkce(self):
        rc, out, err = yakala(["mevzuat", "madde"])               # zorunlu konumsal argüman yok
        self.assertEqual(rc, 2)
        self.assertIn("kullanım:", err)
        self.assertIn("şu argümanlar gerekli", err)
        self.assertNotIn("usage", err.lower())
        rc, out, err = yakala(["mevzuat", "ara", "kira", "--yok-boyle-secenek"])
        self.assertEqual(rc, 2)
        self.assertIn("tanınmayan argümanlar", err)


class _DogrulaSahteKaynak:
    """dogrula komutu için sahte kaynak (ağ yok). Numaralar uydurmadır."""
    istek_sayisi = 0

    def karar_ara(self, atif):
        return {"adaylar": [{"kimlik": "1", "mahkeme": "Yargıtay 3. Hukuk Dairesi", "daire": "3. Hukuk Dairesi",
                             "esas": "2099/1", "karar": "2099/2", "tarih": None,
                             "link": "https://mevzuat.adalet.gov.tr/ictihat/1", "kaynak": "sahte"}], "hata": None}

    def karar_metni(self, aday):
        return "YALNIZ_KÜNYE", "sahte"

    def madde(self, atif):
        return {"hata": "sahte: kaynak yok", "erisilemedi": False}


class DogrulaCliTestleri(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.d, ignore_errors=True)

    def calistir(self, argv, kaynak=None):
        from hukukkit.dogrula import komut
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                rc = komut.main(argv, kaynak=kaynak or _DogrulaSahteKaynak())
            except SystemExit as e:
                rc = e.code
        return rc, out.getvalue(), err.getvalue()

    def test_yardim_ve_yonlendirme(self):
        rc, out, _ = yakala(["--help"])
        self.assertIn("hukukkit dogrula DOSYA", out)
        rc, out, _ = yakala(["dogrula", "--help"])
        self.assertEqual(rc, 0)
        self.assertIn("KAYNAK LİNKLERİ", out)
        rc, _, err = yakala(["dogrula"])
        self.assertEqual(rc, 2)

    def test_metin_raporu(self):
        f = self.d / "taslak.md"
        f.write_text("Yargıtay 3. HD E. 2099/1 K. 2099/2 kararı.", encoding="utf-8")
        rc, out, _ = self.calistir([str(f)])
        self.assertEqual(rc, 0)
        self.assertIn("## KAYNAK LİNKLERİ (doğrulama için)", out)
        self.assertIn("https://mevzuat.adalet.gov.tr/ictihat/1", out)

    def test_json_ve_cikis_kodu(self):
        import json
        f = self.d / "taslak.md"
        f.write_text("Yargıtay 3. HD E. 2099/1 K. 2099/2 ve HMK m.1", encoding="utf-8")
        rc, out, _ = self.calistir([str(f), "--json"])
        self.assertEqual(rc, 1)                         # madde doğrulanamadı
        d = json.loads(out)
        self.assertEqual([k["sonuc"] for k in d["kartlar"]], ["EŞLEŞTİ", "DOĞRULANAMADI"])
        self.assertIn("HMK m.1 — doğrulanamadı", d["kaynak_linkleri"])

    def test_dosya_yok(self):
        rc, _, err = self.calistir([str(self.d / "yok.md")])
        self.assertEqual(rc, 2)
        self.assertIn("dosya bulunamadı", err)

    def test_stdin(self):
        with mock.patch("sys.stdin", io.StringIO("atıf yok")):
            rc, out, _ = self.calistir(["-"])
        self.assertEqual(rc, 0)
        self.assertIn("(atıf bulunamadı)", out)

    def test_veri_kalibi_denetimi_yok(self):
        # Sorgu/veri denetimi yok: telefon, adres, 11 hane içeren taslak da doğrulanır.
        for metin in ("HMK m.1 ve 0500 000 00 00", "TBK m.49 Örnek Mah. Deneme Sok. No: 0", "HMK m.1 " + "1" * 11):
            with self.subTest(metin=metin):
                f = self.d / "taslak.md"
                f.write_text(metin, encoding="utf-8")
                rc, _, err = self.calistir([str(f)])
                self.assertNotEqual(rc, 2)
                self.assertNotIn("doğrulama yapılmadı", err)

    def test_gercek_kaynak_ag_yok(self):
        # gerçek istemciler kurulur; kayıt tablosunda olmayan kısaltma ağa gitmeden doğrulanamadı olur
        from hukukkit.dogrula import komut
        f = self.d / "taslak.md"
        f.write_text("TapuK m.5", encoding="utf-8")
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            rc = komut.main([str(f), "--onbellek", str(self.d / "ob"), "--bekleme", "0.1"])
        self.assertEqual(rc, 1)
        self.assertIn("TapuK m.5 — doğrulanamadı", out.getvalue())
        self.assertIn("altına inemez", err.getvalue())


if __name__ == "__main__":
    unittest.main(verbosity=2)
