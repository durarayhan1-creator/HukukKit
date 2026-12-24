"""mevzuat/komut.py testleri (`hukukkit mevzuat ara|madde|kart`) ve ag.py ile karar istemcisi bağlantısı. Ağsız; uydurma veri."""
import _yol  # noqa: F401

import io
import json
import unittest
from contextlib import redirect_stderr, redirect_stdout

from test_mevzuat_istemci import RG_200, Taban, Tasiyici, arama_yaniti, kayit, metin_yaniti

from hukukkit import ag, cli
from hukukkit.karar import komut as karar_komut
from hukukkit.karar.atif import BASLIK_KAYNAK
from hukukkit.karar.istemci import BedestenIstemcisi
from hukukkit.karar.onbellek import Onbellek
from hukukkit.mevzuat import komut


class KomutTaban(Taban):
    def calistir(self, *argv, yanitlar=()):
        t = Tasiyici(*yanitlar)
        argv = list(argv)
        if argv and argv[0] in ("ara", "madde", "kart"):
            argv += ["--onbellek", str(self.kok)]
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            try:
                kod = komut.main(argv, tasiyici=t, saat=self.saat.simdi, uyu=self.saat.uyu)
            except SystemExit as e:
                kod = e.code
        return kod, out.getvalue(), err.getvalue(), t


class Yardim(KomutTaban):
    def test_yardim_turkce_ve_ust_giris(self):
        for argv in (["--help"], ["ara", "--help"], ["madde", "--help"], ["kart", "--help"]):
            with self.subTest(argv=argv):
                kod, out, _, t = self.calistir(*argv)
                self.assertEqual(kod, 0)
                self.assertIn("kullanım:", out)
                self.assertNotIn("usage", out.lower())
                self.assertEqual(t.cagrilar, [])
        out = io.StringIO()
        with redirect_stdout(out):
            self.assertEqual(cli.main(["--help"]), 0)
        self.assertIn("hukukkit mevzuat kart", out.getvalue())
        kod, out, _, _ = self.calistir("--help")
        self.assertIn("YİNELENMEZ", out)
        self.assertIn("Resmî Gazete", out)

    def test_cli_yonlendirme(self):
        out = io.StringIO()
        with redirect_stdout(out), self.assertRaises(SystemExit) as c:
            cli.main(["mevzuat", "--help"])
        self.assertEqual(c.exception.code, 0)
        self.assertIn("hukukkit mevzuat", out.getvalue())


class Komutlar(KomutTaban):
    def test_ara(self):
        kod, out, err, t = self.calistir("ara", "deneme", "--tur", "kanun", yanitlar=[arama_yaniti(kayit())])
        self.assertEqual((kod, err), (0, ""))
        self.assertIn("kimlik: 1.5.9999", out)
        self.assertIn("DENEME USULÜ KANUNU", out)
        kod, out, _, _ = self.calistir("ara", "deneme", "--tur", "kanun", "--json")
        self.assertEqual(json.loads(out)["kayitlar"][0]["kimlik"], "1.5.9999")

    def test_madde_duz_ve_json(self):
        kod, out, _, _ = self.calistir("madde", "1.5.9999", "2", yanitlar=[metin_yaniti()])
        self.assertEqual(kod, 0)
        self.assertIn("DENEME USULÜ KANUNU m.2 (Tanımlar)", out)
        self.assertIn("a) Deneme: Uydurma işlemi,", out)
        # not satırları düz metinde yazılmaz; iptal notu tek satır uyarıya döner, dipnot imi sıyrılır.
        self.assertNotIn("not [", out)
        self.assertIn("UYARI: AYM iptal notu var", out)
        self.assertIn("İkinci fıkra uydurma metindir.\n", out)
        self.assertNotIn("[1]", out)
        self.assertIn("PDF'te \"MADDE 2\" arayın", out)
        self.assertIn("yol: HTML", out)
        kod, out, _, _ = self.calistir("madde", "1.5.9999", "geçici 1", "--json")
        veri = json.loads(out)
        self.assertEqual((veri["madde_etiketi"], veri["bulundu"], veri["kenar_basligi"]), ("GEÇİCİ MADDE 1", True, "Geçiş"))
        self.assertEqual((veri["yol"], veri["ilk_satir"].split("–")[0].split("-")[0]), ("HTML", "GEÇİCİ MADDE 1"))
        self.assertNotIn("guncellik", veri)

    def test_kart_ve_atif_listesine_aktarma(self):
        kod, out, _, t = self.calistir("kart", "1.5.9999", "2", "88", "--json", "--rg-denetle",
                                       yanitlar=[metin_yaniti(), RG_200])
        self.assertEqual(kod, 0)
        veri = json.loads(out)
        self.assertEqual([k["durum"] for k in veri["kartlar"]], ["OKUNDU", "YALNIZ_KÜNYE"])
        self.assertEqual(veri["kartlar"][0]["yol"], "HTML")
        self.assertNotIn("guncellik", veri["kartlar"][0])
        self.assertTrue(veri["kartlar"][0]["rg_linki"].startswith("https://www.resmigazete.gov.tr/eskiler/"))
        self.assertEqual(len(t.cagrilar), 2)                    # metin + tek RG HEAD (bellekten yeniden)
        kod2, out2, _, t2 = self.calistir("kart", "1.5.9999", "2", "--json", "--onbellek-yok", yanitlar=[metin_yaniti()])
        self.assertEqual((kod2, len(t2.cagrilar)), (0, 1))      # varsayılan: ek istek yok, RG bağlantısı künyeden
        self.assertTrue(json.loads(out2)["kartlar"][0]["rg_linki"].endswith("/eskiler/2099/02/20990203.htm"))
        dosya = self.kok.parent / "kartlar.json"
        dosya.write_text(out, encoding="utf-8")
        cikti = io.StringIO()
        with redirect_stdout(cikti):
            self.assertEqual(karar_komut.main(["atif-listesi", str(dosya)]), 0)
        self.assertTrue(cikti.getvalue().startswith(BASLIK_KAYNAK))
        self.assertIn("DENEME USULÜ KANUNU (9999 sayılı) m.2", cikti.getvalue())

    def test_kart_duz_metin(self):
        kod, out, _, t = self.calistir("kart", "1.5.9999", "1", "--rg-yok", yanitlar=[metin_yaniti()])
        self.assertEqual((kod, len(t.cagrilar)), (0, 1))
        self.assertNotIn("güncellik", out)
        self.assertIn("yol: HTML", out)
        self.assertIn("RG: https://www.resmigazete.gov.tr/ (", out)
        self.assertIn("metin:\nMADDE 1", out)
        # dolgu cümleleri ve tarih iddiaları yok; alınma saati GG.AA.YYYY SS:DD.
        self.assertNotIn("son değişiklik", out)
        self.assertNotIn("değişiklik notu", out)
        self.assertNotIn("kanıtlamaz", out)
        self.assertRegex(out, r"alındı: \d{2}\.\d{2}\.\d{4} \d{2}:\d{2} \|")
        # sabit "NOT: Site metninin alındığı andaki hâlidir …" satırı kartta yok
        self.assertNotIn("NOT: Site metninin", out)
        self.assertNotIn("NOT:", out)

    def test_cikis_kodlari(self):
        kod, _, err, t = self.calistir("madde", "1.5.9999", "abc")
        self.assertEqual((kod, t.cagrilar), (2, []))
        self.assertIn("madde numarası geçersiz", err)
        kod, _, err, _ = self.calistir("madde", "Uydurma Tarife", "1", "--tur", "teblig",
                                       yanitlar=[arama_yaniti(kayit("UYDURMA TARİFE", 1, 9), kayit("UYDURMA TARİFE", 2, 9))])
        self.assertEqual(kod, 2)
        self.assertIn("aday: 9.5.1", err)
        self.assertIn("aday: 9.5.2", err)
        kod, _, err, _ = self.calistir("ara", "x", "--tur", "khk")
        self.assertEqual(kod, 2)
        kod, _, err, _ = self.calistir("ara", "deneme", "--bekleme", "abc")
        self.assertEqual(kod, 2)
        kod, out, err, _ = self.calistir("kart", "1.5.9999", "2", "--json", yanitlar=[(429, {}, b"")] * 2)   # engel: en sona; 429 bir kez beklenip yinelenir
        self.assertEqual(kod, 1)
        self.assertEqual(json.loads(out)["kartlar"][0]["durum"], "ERİŞİLEMEDİ")


class AgBaglantisi(unittest.TestCase):
    def test_durum_oneki(self):
        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as g:
            depo = Onbellek(Path(g))
            e = ag.Erisim("mevzuat", depo, durum_oneki="", tasiyici=lambda *a: (200, {}, b""), uyu=lambda s: None)
            e.istek("GET", "https://ornek.test/a")
            self.assertTrue((Path(g) / "durum" / "son_istek.json").exists())
            ag.Erisim("mevzuat", depo, tasiyici=lambda *a: (200, {}, b""), uyu=lambda s: None).istek("GET", "https://ornek.test/a")
            self.assertTrue((Path(g) / "durum" / "mevzuat_son_istek.json").exists())

    def test_karar_istemcisi_ag_uzerinden(self):
        i = BedestenIstemcisi(None)
        self.assertIsInstance(i._erisim, ag.Erisim)
        self.assertEqual((i._erisim.onek, i._erisim.ad), ("", "karar"))


if __name__ == "__main__":
    unittest.main()
