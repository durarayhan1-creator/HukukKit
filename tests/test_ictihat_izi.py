"""İçtihat izi gürültüsü. Sonuç değişimi uyarısı yalnız ana sonuç yönü değişirse; usul sonuçları
karşılaştırılmaz. Ağsız; künyeler uydurmadır."""
import _yol  # noqa: F401

import unittest

from hukukkit.daire import DAIRE
from hukukkit.karar import kademe
from hukukkit.karar.kademe import (ANA_SONUC_YONU, YON_KABUL, YON_ONAMA, YON_RET, YON_USUL, ictihat_izi, sonuc_yonu)
from hukukkit.karar.tipler import Durum, Kart, Kunye


def kart(kimlik, tarih, sonuc):
    return Kart(kunye=Kunye("99. Hukuk Dairesi", "2099/1", "2099/2", tarih, "yargitay"), durum=Durum.YALNIZ_KUNYE,
                durum_nedeni="-", alinma_zamani="2099-12-31T00:00:00Z", kimlik=kimlik, alaka_sinifi="ALAKALI",
                kademe_no=DAIRE, karar_sonucu=sonuc)


def seri(*sonuclar):
    """Ardışık yıllarda birer karar."""
    kartlar = [kart(str(i), f"01.01.{2090 + i}", s) for i, s in enumerate(sonuclar)]
    return ictihat_izi(kartlar)["seriler"][0]


class YonSozlugu(unittest.TestCase):
    def test_yonler(self):
        self.assertEqual(sonuc_yonu("RET"), YON_RET)
        self.assertEqual(sonuc_yonu("ONAMA"), YON_ONAMA)       # onanan kararın yönü bilinmez
        for etiket in ("BOZMA", "KABUL", "KISMEN KABUL", "KALDIRMA"):
            self.assertEqual(sonuc_yonu(etiket), YON_KABUL, etiket)
        for etiket in ("GÖNDERME", "DİRENME", "İADE", "KARAR VERİLMESİNE YER OLMADIĞI"):
            self.assertEqual(sonuc_yonu(etiket), YON_USUL, etiket)

    def test_kunye_eki_ve_belirsiz(self):
        self.assertEqual(sonuc_yonu("BOZMA (künye metinde doğrulanamadı)"), YON_KABUL)
        for deger in (None, "", kademe.SONUC_YOK, "DİĞER: «uydurma ifade»"):
            self.assertIsNone(sonuc_yonu(deger), deger)

    def test_butun_etiketler_sozlukte(self):
        etiketler = {ad for sozluk in (kademe._SONUCLAR, kademe._AYM_BIREYSEL_SONUCLAR, kademe._AYM_NORM_SONUCLAR)
                     for ad, _ in sozluk}
        self.assertEqual(etiketler - set(ANA_SONUC_YONU), set())
        self.assertEqual(set(ANA_SONUC_YONU.values()), {YON_RET, YON_ONAMA, YON_KABUL, YON_USUL})

    def test_karar_verilmesine_yer_olmadigi_ayiklanir(self):
        self.assertEqual(kademe.sonuc_coz("HÜKÜM: temyiz istemi hakkında KARAR VERİLMESİNE YER OLMADIĞINA"),
                         ("KARAR VERİLMESİNE YER OLMADIĞI", None))


class SonucDegisimi(unittest.TestCase):
    def test_onama_onama_ret_uyari_yok(self):
        self.assertEqual(seri("ONAMA", "ONAMA", "RET")["uyarilar"], [])
        k = [kart("a", "01.01.2097", "ONAMA"), kart("b", "01.01.2098", "ONAMA"), kart("c", "01.01.2098", "RET")]
        self.assertEqual(ictihat_izi(k)["seriler"][0]["uyarilar"], [])

    def test_ayni_yon_uyari_yok(self):
        self.assertEqual(seri("BOZMA", "KALDIRMA", "KABUL", "KISMEN KABUL")["uyarilar"], [])

    def test_gonderme_ara_kaydi_uyari_uretmez(self):
        for ara in ("GÖNDERME", "DİRENME", "İADE", "KARAR VERİLMESİNE YER OLMADIĞI"):
            with self.subTest(ara=ara):
                s = seri("ONAMA", ara, "ONAMA")
                self.assertEqual(s["uyarilar"], [])
                self.assertIn(f"{ara} [usul]", s["seri"])
                self.assertEqual(seri("ONAMA", ara)["uyarilar"], [])
                self.assertEqual(seri(ara, "BOZMA")["uyarilar"], [])

    def test_usul_arasindan_gercek_degisim(self):
        s = seri("ONAMA", "GÖNDERME", "BOZMA")
        self.assertEqual(s["uyarilar"], ["aynı dairede sonuç değişimi: 01.01.2090 ONAMA → 01.01.2092 BOZMA "
                                         "(yalnız ana sonuç yönü karşılaştırıldı)"])

    def test_onama_bozma_uyari_verir(self):
        s = seri("ONAMA", "BOZMA")
        self.assertEqual(len(s["uyarilar"]), 1)
        self.assertIn("01.01.2090 ONAMA → 01.01.2091 BOZMA", s["uyarilar"][0])

    def test_ayni_gun_usul_ve_esas(self):
        k = [kart("a", "01.01.2097", "ONAMA"), kart("b", "01.01.2098", "GÖNDERME"), kart("c", "01.01.2098", "ONAMA")]
        s = ictihat_izi(k)["seriler"][0]
        self.assertEqual(s["uyarilar"], [])
        self.assertEqual(s["seri"], "01.01.2097 Yargıtay 99. HD ONAMA → 01.01.2098 aynı gün (2 karar): "
                                    "Yargıtay 99. HD GÖNDERME [usul] | Yargıtay 99. HD ONAMA")
        self.assertEqual(s["satir"], s["seri"])

    def test_yonu_belirsiz_atlanir(self):
        self.assertEqual(seri("ONAMA", "DİĞER: «uydurma ifade»", kademe.SONUC_YOK, "RET")["uyarilar"], [])


if __name__ == "__main__":
    unittest.main()
