"""karar/sorgu.py testleri: ifade (ilk kademe) ve VE çevirici; VEYA kademesi yok. Ağ yok, uydurma sorgular."""
import _yol  # noqa: F401

import unittest

from hukukkit.karar.sorgu import ayristir, kademeler, terim_listesi


def sozluk(sorgu):
    return dict(kademeler(sorgu))


class CeviriciTestleri(unittest.TestCase):
    def test_duz_sozcukler_once_ifade_sonra_ve(self):
        k = kademeler("kira tespit davası")
        self.assertEqual(k, [("ifade", '+"kira tespit davası"'), ("VE", "+kira +tespit +davası")])

    def test_veya_uretilmez(self):
        for q in ("kira tespit davası", '"ihtiyati tedbir" itiraz', "haksız fesih -ihbar", "kira ve tahliye ile"):
            self.assertNotIn("VEYA", sozluk(q), q)

    def test_tirnakli_ifade_once(self):
        k = sozluk('"ihtiyati tedbir" itiraz')
        self.assertEqual(k["ifade"], '+"ihtiyati tedbir" +itiraz')
        self.assertEqual(k["VE"], "+ihtiyati +tedbir +itiraz")
        self.assertEqual([a for a, _ in kademeler('"ihtiyati tedbir" itiraz')], ["ifade", "VE"])

    def test_haric_her_kademede(self):
        k = sozluk("haksız fesih -ihbar")
        self.assertEqual(k["VE"], "+haksız +fesih -ihbar")
        self.assertEqual(k["ifade"], '+"haksız fesih" -ihbar')

    def test_haric_ifade(self):
        self.assertEqual(sozluk('tazminat -"manevi tazminat"')["ifade"], '+tazminat -"manevi tazminat"')

    def test_zorunlu_isaret_korunur(self):
        self.assertEqual(sozluk("+tebligat usulsüzlük")["VE"], "+tebligat +usulsüzlük")

    def test_kesme_eki_atilir(self):
        self.assertEqual(sozluk("Yargıtay'ın TMK’nın yorumu")["VE"], "+Yargıtay +TMK +yorumu")

    def test_noktalama_temizlenir(self):
        self.assertEqual(sozluk("imar, planı; (iptal)!")["VE"], "+imar +planı +iptal")
        self.assertEqual(sozluk("iş-güç")["VE"], "+iş +güç")

    def test_baglac_zorunlu_olmaz(self):
        self.assertEqual(sozluk("kira ve tahliye ile")["VE"], "+kira +tahliye")
        self.assertEqual(sozluk("kira ve tahliye ile")["ifade"], '+"kira ve tahliye"')   # kenardaki bağlaç atılır

    def test_tek_harf_atilir_rakam_kalir(self):
        self.assertEqual(sozluk("m. 49 tazminat")["VE"], "+49 +tazminat")

    def test_eslenmemis_tirnak(self):
        self.assertEqual(sozluk('"kira tespit')["VE"], "+kira +tespit")
        self.assertEqual(sozluk('"kira tespit')["ifade"], '+"kira tespit"')       # tırnak yok sayılır: örtük ifade

    def test_akilli_tirnak(self):
        self.assertIn("ifade", sozluk("“kira tespiti” davası"))

    def test_bos_ve_noktalama(self):
        self.assertEqual(kademeler(""), [])
        self.assertEqual(kademeler("  ,;.  "), [])
        self.assertEqual(kademeler("-ihbar"), [])

    def test_yalniz_baglac(self):
        self.assertEqual(kademeler("ve ile"), [("ifade", "ve ile")])

    def test_tek_sozcuk(self):
        self.assertEqual(kademeler("tebligat"), [("ifade", "+tebligat")])   # tek sözcükte ifade = sözcük

    def test_yinelenen_atilir(self):
        self.assertEqual(sozluk("kira Kira kira")["ifade"], "+kira")

    def test_turkce_buyuk_harf(self):
        self.assertEqual(sozluk("İHTİYATİ TEDBİR")["VE"], "+İHTİYATİ +TEDBİR")

    def test_tirnak_ici_tek_sozcuk(self):
        p = ayristir('"tebligat"')
        self.assertEqual(p[0].tur, "sozcuk")

    def test_terim_listesi(self):
        self.assertEqual(terim_listesi('"İhtiyati tedbir" ve itiraz -red'), ["ihtiyati tedbir", "itiraz"])

    def test_esas_numarasi_ve_cevirisi(self):
        # Belgelenen davranış: "/" ayırıcıdır; "2024/123" iki zorunlu rakam sözcüğüne bölünür (tümcecik araması değil).
        self.assertEqual(kademeler("2099/123"), [("ifade", '+"2099 123"'), ("VE", "+2099 +123")])
        self.assertEqual(kademeler("karar 2099/123"), [("ifade", '+"karar 2099 123"'), ("VE", "+karar +2099 +123")])

    def test_islec_kipinde_tek_kademe(self):
        self.assertEqual(kademeler("kira OR tahliye"), [("işleç", "kira OR tahliye")])

    def test_tirnakli_tek_sozcuk_ifadeyi_bolmez(self):
        # karşı görüş: tek sözcüklü tırnak da kullanıcı tırnağıdır; sözcükler tek ifadeye birleşmez
        self.assertEqual(sozluk('+ecrimisil +"bozulmasına"')["ifade"], "+ecrimisil +bozulmasına")
        self.assertEqual(sozluk('+"kira tespit davası" +"davanın reddine"')["ifade"],
                         '+"kira tespit davası" +"davanın reddine"')

    def test_tur_hatasi(self):
        with self.assertRaises(TypeError):
            ayristir(None)


if __name__ == "__main__":
    unittest.main()
