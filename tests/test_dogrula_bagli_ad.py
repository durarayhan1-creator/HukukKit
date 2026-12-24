"""Adında bağlaç ya da virgül geçen kanunlar: ad yarım okunmaz, bağlaçla ayrılmış iki kaynak da birleştirilmez. Ağsız."""
import time
import unittest

from hukukkit.dogrula.ayikla import madde_atiflari
from hukukkit.dogrula.hizmet import madde_dogrula
from hukukkit.dogrula.kaynak import _ad_tutar


def ozet(metin):
    return [(a.kanun, a.madde) for a in madde_atiflari(metin)]


class NumaraliAd(unittest.TestCase):
    def test_bagli_ad_numaraya_baglanir(self):
        for metin, beklenen in (
                ("5846 sayılı Fikir ve Sanat Eserleri Kanunu m.13", ("5846", "13")),
                ("5846 sayılı Fikir ve Sanat Eserleri Kanunu'nun 13. maddesi", ("5846", "13")),
                ("2004 sayılı İcra ve İflas Kanununun 67. maddesi", ("2004", "67")),
                ("5510 sayılı Sosyal Sigortalar ve Genel Sağlık Sigortası Kanunu m.4", ("5510", "4")),
                ("6284 sayılı Ailenin Korunması ve Kadına Karşı Şiddetin Önlenmesine Dair Kanun m.5", ("6284", "5")),
                ("5651 sayılı İnternet Ortamında Yapılan Yayınların Düzenlenmesi ve Bu Yayınlar Yoluyla İşlenen Suçlarla "
                 "Mücadele Edilmesi Hakkında Kanun'un 9. maddesi", ("5651", "9")),
                ("5235 sayılı Adlî Yargı İlk Derece Mahkemeleri ile Bölge Adliye Mahkemelerinin Kuruluş, Görev ve "
                 "Yetkileri Hakkında Kanun m.4", ("5235", "4"))):
            with self.subTest(metin):
                self.assertEqual(ozet(metin), [beklenen])

    def test_komsu_kaynak_numaraya_baglanmaz(self):
        for metin in ("5237 sayılı TCK ve Tebligat Kanunu m.21", "5237 sayılı Kanun ve Tebligat Kanunu m.21",
                      "5237 sayılı Kanun ile Tebligat Kanunu m.21", "5237 sayılı Yasa ve Tebligat Kanunu m.21",
                      "5237 sayılı TCK, Tebligat Kanunu m.21", "5237 sayılı Türk Ceza Kanunu ve Tebligat Kanunu m.21"):
            with self.subTest(metin):
                self.assertEqual(ozet(metin), [("Tebligat Kanunu", "21")])

    def test_uzun_metinde_hizli(self):
        t = time.monotonic()
        madde_atiflari("5846 sayılı " + "Fikir ve Sanat, Eserleri " * 4000)
        self.assertLess(time.monotonic() - t, 5)


class NumarasizAd(unittest.TestCase):
    def test_bagli_ad_butun_okunur(self):
        a, = madde_atiflari("İcra ve İflas Kanunu'nun 67. maddesi")
        self.assertEqual((a.kanun, a.madde, a.kisa_adlar, a.bas), ("İcra ve İflas Kanunu", "67", ("İflas Kanunu",), 0))

    def test_hakkinda_kanun_eki(self):
        for ek in ("Kanun m.105", "Kanun'un 105. maddesi", "Kanunun 105. maddesi"):
            with self.subTest(ek):
                self.assertEqual(ozet("Ceza ve Güvenlik Tedbirlerinin İnfazı Hakkında " + ek),
                                 [("Ceza ve Güvenlik Tedbirlerinin İnfazı Hakkında Kanun", "105")])

    def test_ayri_kaynak_eklenmez(self):
        for metin in ("TBK ve Tebligat Kanunu m.21", "Avukatlık Kanunu ve Tebligat Kanunu m.21",
                      "bu hüküm ve Tebligat Kanunu m.21", "Avukatlık Kanunu'na ve Tebligat Kanunu m.21"):
            with self.subTest(metin):
                a, = madde_atiflari(metin)
                self.assertEqual((a.kanun, a.kisa_adlar), ("Tebligat Kanunu", ()))

    def test_liste_ve_yalin_madde_adlari_tasir(self):
        for metin in ("İcra ve İflas Kanunu m.67 ve 68", "İcra ve İflas Kanunu m.67 uyarınca; ayrıca m. 68"):
            with self.subTest(metin):
                self.assertEqual([(a.kanun, a.madde, a.kisa_adlar) for a in madde_atiflari(metin)],
                                 [("İcra ve İflas Kanunu", m, ("İflas Kanunu",)) for m in ("67", "68")])


class Kaynak(unittest.TestCase):
    def kaynak(self, sonuclar):
        from hukukkit.dogrula.kaynak import ResmiKaynak
        k = ResmiKaynak.__new__(ResmiKaynak)
        self.sorulan = []

        def oku(atif):
            self.sorulan.append(atif.kanun)
            return dict(sonuclar[atif.kanun])
        k._madde_oku = oku
        return k

    YOK = {"hata": "kanun çözülemedi", "erisilemedi": False, "cozulemedi": True}
    VAR = {"bulundu": True, "kimlik_tutarli": True, "kanun_adi": "HARÇLAR KANUNU", "durum": "OKUNDU", "uyarilar": []}

    def test_uzun_ad_bulunursa_kisa_sorulmaz(self):
        a, = madde_atiflari("Tebligat ve Harçlar Kanunu m.1")
        kart = madde_dogrula(1, a, self.kaynak({"Tebligat ve Harçlar Kanunu": self.VAR}))
        self.assertEqual((kart.sonuc, len(self.sorulan)), ("EŞLEŞTİ", 1))

    def test_kisa_ada_gecis_ve_kartta_gosterim(self):
        a, = madde_atiflari("Tebligat ve Harçlar Kanunu m.1")
        kart = madde_dogrula(1, a, self.kaynak({"Tebligat ve Harçlar Kanunu": self.YOK, "Harçlar Kanunu": self.VAR}))
        self.assertEqual((kart.sonuc, kart.aranan), ("EŞLEŞTİ", "Harçlar Kanunu m.1"))

    def test_hicbiri_bulunamazsa_ve_erisim_hatasinda(self):
        a, = madde_atiflari("Tebligat ve Harçlar Kanunu m.1")
        kart = madde_dogrula(1, a, self.kaynak({"Tebligat ve Harçlar Kanunu": self.YOK, "Harçlar Kanunu": self.YOK}))
        self.assertEqual((kart.sonuc, len(self.sorulan)), ("DOĞRULANAMADI", 2))
        madde_dogrula(1, a, self.kaynak({"Tebligat ve Harçlar Kanunu": {"hata": "403", "erisilemedi": True}}))
        self.assertEqual(len(self.sorulan), 1)

    def test_numarayla_tutmayan_ad_uyarilir(self):
        a, = madde_atiflari("9999 sayılı Tebligat ve Harçlar Kanunu m.1")
        kart = madde_dogrula(1, a, self.kaynak({"9999": self.VAR}))
        self.assertTrue(any("tam tutmuyor" in u for u in kart.uyarilar))
        self.assertTrue(_ad_tutar("Ailenin Korunması ve Kadına Karşı Şiddetin Önlenmesi Dair",
                                  "AİLENİN KORUNMASI VE KADINA KARŞI ŞİDDETİN ÖNLENMESİNE DAİR KANUN"))
        self.assertTrue(_ad_tutar("Ailenin Korunması ve Kadına Karşı Şiddetin Önlenmesine Dair",
                                  "AİLENİN KORUNMASI VE KADINA KARŞI ŞİDDETİN"))      # sayfadaki ad kısalmış
        self.assertFalse(_ad_tutar("Fikir ve Sanat Eserleri", "HUKUK MUHAKEMELERİ KANUNU"))


class SayfaAdi(unittest.TestCase):
    def test_satirlara_bolunen_ad_butun_okunur(self):
        from hukukkit.mevzuat.ayristir import ayristir
        govde = "<p>Kanun Numarası : 9999</p><p>BİRİNCİ BÖLÜM</p><p><b>MADDE 1-</b> (1) Uydurma.</p>"
        self.assertEqual(ayristir("<p>UYDURMA İŞLERİN VE</p><p>DÜZENİN KORUNMASI</p><p>HAKKINDA KANUN</p>" + govde).kunye.ad,
                         "UYDURMA İŞLERİN VE DÜZENİN KORUNMASI HAKKINDA KANUN")
        self.assertEqual(ayristir("<p>UYDURMA KANUN</p>" + govde).kunye.ad, "UYDURMA KANUN")


if __name__ == "__main__":
    unittest.main()
