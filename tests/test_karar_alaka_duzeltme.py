"""Alaka-sıra uç durumları: Türkçe ek/ünsüz yumuşaması, kısa kök ek kümesi, tırnaklı ifade,
işleçler (NOT/-, OR grubu, numara ve kısaltma+sayı), ASCII büyük I, metin çekmede ilk ağ/kaynak hatasında durma, alaka
metninden OKUNDU kart nedeni, çıktı sayfalama uç durumları. Ağsız; bütün metinler ve künyeler uydurmadır (2099)."""
import _yol  # noqa: F401  (ilk iş: src yolu, ayar yalıtımı, ağ engeli)

import dataclasses
import io
import unittest

from test_karar_alaka import _BUGUN, ILGILI, SahteSite, Taban, so, uzun_kart

from hukukkit.hatalar import AgHatasi, KaynakHatasi, ZamanAsimiHatasi
from hukukkit.karar import komut
from hukukkit.karar.cikti import CIKTI_SINIRI, sayfalara_bol
from hukukkit.karar.hizmet import kartlar_uret
from hukukkit.karar.siralama import ALAKALI, DOGRULANMADI, KISMEN, alaka_olc
from hukukkit.karar.tipler import Durum, KararMetni
from hukukkit.mcp.araclar import AracHatasi, Araclar


def setUpModule():
    _BUGUN.start()


def tearDownModule():
    _BUGUN.stop()


def sinif(sorgu, metin):
    return alaka_olc(sorgu, metin).sinif


# ------------------------------------------------------------------ 1. yumuşama ve hece düşmesi
class Yumusama(unittest.TestCase):
    def test_unsuz_yumusamasi_ve_hece_dusmesi_alakali(self):
        for sorgu, metin in (("alacak", "Davacının alacağı ödenmemiştir."),
                             ("borç", "Davalının borcu sabittir."),
                             ("sebep", "Kusur sebebiyle sorumluluk doğar."),
                             ("ihtiyaç", "Konut ihtiyacı kanıtlanmıştır."),
                             ("fesih", "Sözleşmenin feshi haklıdır."),
                             ("kira", "Kiranın ödenmediği anlaşılmıştır."),
                             ("tespit", "Bedelin tespiti istenmiştir."),
                             ("akıl", "Kişinin aklı yerindedir."),
                             ("hüküm", "Mahkemenin hükmü bozulmuştur."),
                             ("şehir", "Şehri terk etmiştir."),
                             ("hak", "Davacının hakkı saklıdır."),
                             ("alacak", "Alacağın tahsili istenmiştir."),
                             ("dava", "Davasının reddine karar verilmiştir.")):
            self.assertEqual(sinif(sorgu, metin), ALAKALI, (sorgu, metin))

    def test_cok_sozcuklu_yumusama(self):
        m = alaka_olc("kira alacak", "Kiranın ödenmemesi sebebiyle doğan alacağın tahsili.")
        self.assertEqual(m.sinif, ALAKALI)

    def test_sorgu_ekli_yazilmissa_yalin_bicim_de_eslesir(self):
        self.assertEqual(sinif("alacağı", "Kalan alacak ödenmiştir."), ALAKALI)
        self.assertEqual(sinif("hükmü", "Hüküm kesinleşmiştir."), ALAKALI)


# ------------------------------------------------------------------ 2. ek kümesi sınırlı
class EkKumesi(unittest.TestCase):
    def test_ek_serbest_turetme_de_eslesir(self):
        # kökten sonra ek serbest; türetme eki ayrılmaz (bilinen gevşeklik)
        for sorgu, metin in (("hak", "Uyuşmazlık hakem heyetine gitmiştir."),
                             ("dava", "Davacı vekili duruşmaya gelmiştir."),
                             ("dava", "Davalı şirket itiraz etmiştir."),
                             ("yan", "Hesap yanlış yapılmıştır."),
                             ("ücret", "Hizmet ücretsiz verilmiştir."),
                             ("kira", "Kiracı taşınmıştır.")):
            self.assertEqual(sinif(sorgu, metin), ALAKALI, (sorgu, metin))
        self.assertEqual(sinif("kira", "Bakiraz."), DOGRULANMADI)          # sözcük başı sınırı korunur

    def test_cekim_ekleri_kabul_edilir(self):
        for metin in ("Davası reddedildi.", "Davanın kabulü.", "Davada süre.", "Davalar birleşti.", "Davaya katılma.",
                      "Davadan feragat.", "Davaların ayrılması.", "Davalarında ıslah.", "Davayla ilgili.",
                      "Davasında haklıdır.", "Davadaki deliller."):
            self.assertEqual(sinif("dava", metin), ALAKALI, metin)
        for sorgu, metin in (("hak", "Hakları saklıdır."), ("yan", "Yanına aldı."), ("ücret", "Ücretin ödenmesi."),
                             ("ücret", "Ücreti ödenmiştir."), ("kira", "Kiraları ödenmemiştir.")):
            self.assertEqual(sinif(sorgu, metin), ALAKALI, (sorgu, metin))

    def test_gecis_sayisi_turetmeyi_saymaz(self):
        self.assertEqual(alaka_olc("kira", "kiracı ve kiraya veren").gecis, 2)     # ek serbest


# ------------------------------------------------------------------ 3. tırnaklı ifade
class TirnakliIfade(unittest.TestCase):
    def test_tirnakli_ifade_yoksa_kismen(self):
        # sözcükler sırasız ya da 4 sözcükten uzak: ölçütle geçiş yok
        m = alaka_olc('"haksız fiil"', "Fiil haksız değildir; haksız olan başka türden bir eylem ya da fiil.")
        self.assertEqual(m.sinif, DOGRULANMADI)
        self.assertIn("ölçütle geçiş yok", m.not_)

    def test_tirnakli_ifade_varsa_alakali(self):
        m = alaka_olc('"haksız fiil"', "Haksız fiilden doğan tazminat.")
        self.assertEqual(m.sinif, ALAKALI)
        self.assertTrue(m.not_.startswith("ifade doğrulandı"))

    def test_tirnaksiz_cok_sozcuk_eski_davranis(self):
        # tırnaksız sorgu da sıralı ifade olarak ölçülür
        m = alaka_olc("haksız fiil", "Fiil haksız değildir.")
        self.assertEqual(m.sinif, DOGRULANMADI)
        self.assertTrue(alaka_olc("haksız fiil", "haksız fiil").not_.startswith("ifade doğrulandı"))


# ------------------------------------------------------------------ 4. işleçler
class Islecler(unittest.TestCase):
    def test_not_haric_zorunlu_sayilmaz(self):
        for sorgu in ("kira NOT tapu", "kira -tapu"):
            m = alaka_olc(sorgu, "Kira bedeli ödenmiştir.")
            self.assertEqual(m.sinif, ALAKALI, sorgu)
            m = alaka_olc(sorgu, "Kira bedeli ödenmiş, tapu devri yapılmıştır.")
            self.assertIn(m.sinif, (KISMEN, DOGRULANMADI), sorgu)
            self.assertIn("hariç", m.not_)
            self.assertIn("tapu", m.not_)

    def test_or_grubu(self):
        sorgu = "(kira OR tapu) iptal"
        self.assertEqual(sinif(sorgu, "Tapu kaydının iptali istenmiştir."), ALAKALI)
        self.assertEqual(sinif(sorgu, "Kira sözleşmesinin iptali."), ALAKALI)
        self.assertEqual(sinif(sorgu, "Kira ve tapu."), KISMEN)
        self.assertEqual(sinif(sorgu, "Başka bir konu."), DOGRULANMADI)

    def test_numara_bitisik_tek_terim(self):
        self.assertEqual(sinif("2099/10", "Dairenin 2099/10 esas sayılı dosyası."), ALAKALI)
        self.assertEqual(sinif("2099/10", "2099 yılında 10 dosya incelendi."), DOGRULANMADI)
        m = alaka_olc("2099/10", "2099/10 E.")
        self.assertEqual(list(m.sayilar), ["2099 10"])

    def test_kisaltma_ve_sayi_tek_terim(self):
        self.assertEqual(sinif("TBK 49", "Olayda TBK 49. madde uygulanır."), ALAKALI)
        self.assertEqual(sinif("TBK 49", "TBK m. 49 uyarınca tazminat."), ALAKALI)
        self.assertEqual(sinif("TBK 49", "TBK hükümleri; 49 gün süre."), DOGRULANMADI)
        self.assertEqual(sinif("TBK 49 tazminat", "TBK 49 tazminat"), ALAKALI)


# ------------------------------------------------------------------ 5. ASCII büyük I
class AsciiBuyukI(unittest.TestCase):
    def test_noktasiz_buyuk_i(self):
        self.assertEqual(sinif("kira", "KIRA BEDELININ TESPITI"), ALAKALI)
        self.assertEqual(sinif("istanbul", "ISTANBUL 99. ASLIYE HUKUK"), ALAKALI)
        self.assertEqual(sinif("kira tespit", "KIRA TESPITI DAVASI"), ALAKALI)
        self.assertEqual(sinif("ılık", "ILIK"), ALAKALI)


# ------------------------------------------------------------------ 6. metin çekmede hata
class CekHatasi(Taban):
    def _ara(self, hata):
        sayfa = [so(f"yargitay-site:a{i}", f"0{i + 1}.01.2099", i + 1) for i in range(6)]
        site = SahteSite(sayfalar=[sayfa], metinler={o.kimlik: ILGILI for o in sayfa},
                         hatalar={"yargitay-site:a4": hata})
        ki = self.kur(site=site)
        return site, ki.ara("kira tespit davası", mahkeme=["yargitay_site"], kaynak_sayfa_sayisi=1)

    def test_ilk_ag_ya_da_kaynak_hatasinda_durur(self):
        for hata in (AgHatasi("bağlantı kurulamadı"), ZamanAsimiHatasi("zaman aşımı"), KaynakHatasi("işlem başarısız")):
            with self.subTest(hata=type(hata).__name__):
                self.setUp()
                site, s = self._ara(hata)
                # sunucu sırası a0..a3, a4 hata verir; sonra dur (a5 çekilmez)
                self.assertEqual(site.getirilen[-1], "yargitay-site:a4")
                self.assertEqual(len(site.getirilen), 5)
                sinif_ = {o.kimlik: o.alaka_sinifi for o in s.ogeler}
                self.assertEqual(sinif_["yargitay-site:a0"], ALAKALI)            # alınanlar korunur
                self.assertEqual(sinif_["yargitay-site:a4"], DOGRULANMADI)
                self.assertTrue(any("alaka denetimi: ERİŞİLEMEDİ" in u for u in s.uyarilar), s.uyarilar)
                self.assertTrue(s.alaka["metin_denetimi"][0]["durum"].startswith("ERİŞİLEMEDİ"))

    def test_hatadan_sonra_istek_atilmaz(self):
        sayfa = [so(f"yargitay-site:a{i}", "01.01.2099", i + 1) for i in range(10)]
        site = SahteSite(sayfalar=[sayfa], metinler={o.kimlik: ILGILI for o in sayfa},
                         hatalar={"yargitay-site:a0": AgHatasi("bağlantı kurulamadı")})
        ki = self.kur(site=site)
        s = ki.ara("kira tespit davası", mahkeme=["yargitay_site"], kaynak_sayfa_sayisi=1)
        self.assertEqual(site.getirilen, ["yargitay-site:a0"])
        rest = [o for o in s.ogeler if o.kimlik != "yargitay-site:a0"]
        self.assertTrue(all("kaynak erişilemedi" in o.alaka_notu for o in rest))

    def test_bos_metin_okunamadi(self):
        site = SahteSite(sayfalar=[[so("yargitay-site:b1", "01.01.2099")]], metinler={"yargitay-site:b1": ""})
        ki = self.kur(site=site)
        s = ki.ara("kira tespit davası", mahkeme=["yargitay_site"])
        o = s.ogeler[0]
        self.assertEqual(o.alaka_sinifi, DOGRULANMADI)
        self.assertTrue(o.alaka_notu.startswith("metin okunamadı"), o.alaka_notu)
        m = alaka_olc("kira", "   ")
        self.assertEqual((m.sinif, m.not_), (DOGRULANMADI, "metin okunamadı"))


# ------------------------------------------------------------------ 7. alaka metninden OKUNDU
class ZamanliSite(SahteSite):
    def getir(self, kimlik):
        k = super().getir(kimlik)
        return dataclasses.replace(k, alinma_zamani="2099-06-15T10:00:00Z")


class AlakaMetniKart(Taban):
    def test_durum_nedeni_ve_alinma_zamani(self):
        metin = ("T.C. YARGITAY Uydurma 99. Hukuk Dairesi ESAS NO: 2099/3 KARAR NO: 2099/4 " + ILGILI * 3
                 + " 01.02.2099 tarihinde oybirliğiyle karar verildi.")
        site = ZamanliSite(sayfalar=[[so("yargitay-site:y1", "01.02.2099", no=3)]], metinler={"yargitay-site:y1": metin})
        ki = self.kur(site=site)
        s = ki.ara("kira tespit davası", mahkeme=["yargitay_site"])
        for oku in (0, 1):
            kart = kartlar_uret(ki, s, "kira tespit davası", oku=oku)[0]
            self.assertEqual(kart.durum, Durum.OKUNDU)
            self.assertIn("alaka denetiminde çekilen metinden", kart.durum_nedeni)
            self.assertEqual(kart.alinma_zamani, "2099-06-15T10:00:00Z")

    def test_oku_ile_alinan_metinde_not_yok(self):
        class Ist:
            metin_bellek = {}

            def getir(self, kimlik):
                return KararMetni(kimlik, ILGILI, "text/html", "2099-06-15T10:00:00Z", False, kaynak="x")

            def saat(self):
                return 0

        from hukukkit.karar.tipler import AramaSonucu
        sonuc = AramaSonucu((so("yargitay-site:y1", "01.02.2099"),), None, 1, 10, "alaka_tarih", "2099-12-31T00:00:00Z",
                            False)
        kart = kartlar_uret(Ist(), sonuc, "kira", oku=1)[0]
        self.assertNotIn("alaka denetiminde", kart.durum_nedeni)


# ------------------------------------------------------------------ 9. sayfalama
class Sayfalama(Taban):
    def _dev_kart(self):
        k = uzun_kart(0)
        return dataclasses.replace(k, kunye=dataclasses.replace(k.kunye, mahkeme="Uydurma 99. Hukuk Dairesi " + "x" * 40_000))

    def test_sayfalara_bol_tek_kart_siniri_asar(self):
        self.assertEqual(sayfalara_bol(3, lambda b, s: 10 if s - b == 1 and b != 1 else 99, 20),
                         [(0, 1), (1, 2), (2, 3)])
        self.assertEqual(sayfalara_bol(1, lambda b, s: 10 ** 9), [(0, 1)])

    def test_mcp_tek_dev_kart_sinira_sigar(self):
        a = Araclar(onbellek=self.kok, dizin_ayardan=False)
        kartlar = [uzun_kart(1), self._dev_kart(), uzun_kart(2)]
        no, adet = 1, 0
        while True:
            r = a._sinirli(kartlar, None, no, {})
            self.assertLessEqual(a.metin_uzunlugu(r), CIKTI_SINIRI, f"sayfa {no}")
            adet += len(r["kartlar"])
            if no >= r["cikti"]["toplam_sayfa"]:
                break
            no += 1
        self.assertEqual(adet, 3)
        self.assertTrue(any("kısaltıldı" in k["atif"] for k in a._sinirli(kartlar, None, 1, {})["kartlar"]
                            + (a._sinirli(kartlar, None, 2, {})["kartlar"] if no >= 2 else [])))

    def test_mcp_sayfa_toplami_asarsa_anlasilir_hata(self):
        a = Araclar(onbellek=self.kok, dizin_ayardan=False)
        with self.assertRaises(AracHatasi) as h:
            a._sinirli([uzun_kart(i) for i in range(2)], None, 5, {})
        self.assertIn("en çok 1", str(h.exception))
        with self.assertRaises(AracHatasi) as h:
            a._sinirli([], None, 2, {})
        self.assertIn("sonuç yok", str(h.exception))

    def test_cli_tek_dev_kart_ve_hatalar(self):
        metin = komut.metin_sayfasi(["kaynak: sentetik"], [uzun_kart(1), self._dev_kart()], 1)
        self.assertLessEqual(len(metin), CIKTI_SINIRI)
        toplam_metin = metin
        no = 2
        while "devamı: --sayfa" in metin:
            metin = komut.metin_sayfasi(["kaynak: sentetik"], [uzun_kart(1), self._dev_kart()], no)
            self.assertLessEqual(len(metin), CIKTI_SINIRI)
            toplam_metin += metin
            no += 1
        self.assertIn("kısaltıldı", toplam_metin)
        with self.assertRaises(komut._KullanimHatasi) as h:
            komut.metin_sayfasi(["kaynak: sentetik"], [], 2)
        self.assertIn("sonuç yok", str(h.exception))
        with self.assertRaises(komut._KullanimHatasi) as h:
            komut.metin_sayfasi(["kaynak: sentetik"], [uzun_kart(0)], 3)
        self.assertIn("en çok 1", str(h.exception))


if __name__ == "__main__":
    unittest.main()
