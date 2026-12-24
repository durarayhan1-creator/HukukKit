"""dogrula/ayikla.py testleri: karar ve madde atıfı ayıklama. Ağ yok; bütün numaralar uydurmadır (2099 yılı)."""
import _yol  # noqa: F401

import unittest

from hukukkit.dogrula.ayikla import atiflar, karar_atiflari, madde_atiflari


def k1(metin):
    sonuc = karar_atiflari(metin)
    assert len(sonuc) == 1, sonuc
    return sonuc[0]


class KararAyiklamaTestleri(unittest.TestCase):
    def test_e_k_onde(self):
        a = k1("Yargıtay 3. HD, E. 2099/123 K. 2099/456, 01.02.2099 tarihli kararı")
        self.assertEqual((a.mahkeme_turu, a.daire, a.esas, a.karar, a.tarih),
                         ("yargitay", "3. Hukuk Dairesi", "2099/123", "2099/456", "01.02.2099"))

    def test_e_k_sonda(self):
        a = k1("Yargıtay 11. Hukuk Dairesi'nin 2099/123 E., 2099/456 K. sayılı ve 5.3.2099 tarihli kararı")
        self.assertEqual((a.daire, a.esas, a.karar, a.tarih), ("11. Hukuk Dairesi", "2099/123", "2099/456", "05.03.2099"))

    def test_esas_no_karar_no(self):
        a = k1("Yargıtay 9. Hukuk Dairesi Esas No: 2099/7 Karar No: 2099/8")
        self.assertEqual((a.esas, a.karar), ("2099/7", "2099/8"))

    def test_hgk_daire_ekli(self):
        a = k1("Yargıtay HGK, 2099/3-10 E., 2099/20 K.")
        self.assertEqual((a.mahkeme_turu, a.daire, a.esas, a.karar), ("yargitay", "Hukuk Genel Kurulu", "2099/3-10", "2099/20"))

    def test_cgk(self):
        self.assertEqual(k1("Ceza Genel Kurulu E. 2099/1 K. 2099/2").daire, "Ceza Genel Kurulu")

    def test_ceza_dairesi_kisa(self):
        a = k1("Y. 4. CD, E. 2099/1, K. 2099/2")
        self.assertEqual((a.mahkeme_turu, a.daire), ("yargitay", "4. Ceza Dairesi"))

    def test_danistay(self):
        a = k1("Danıştay 6. Dairesi'nin E. 2099/11 K. 2099/12 sayılı kararı")
        self.assertEqual((a.mahkeme_turu, a.daire), ("danistay", "6. Dairesi"))

    def test_danistay_kurul(self):
        a = k1("Danıştay İDDK, E. 2099/1, K. 2099/2")
        self.assertEqual((a.mahkeme_turu, a.daire), ("danistay", "İdari Dava Daireleri Kurulu"))

    def test_bam(self):
        a = k1("İstanbul Bölge Adliye Mahkemesi 5. Hukuk Dairesi E. 2099/1 K. 2099/2")
        self.assertEqual((a.mahkeme_turu, a.daire), ("istinaf", "İstanbul Bölge Adliye Mahkemesi 5. Hukuk Dairesi"))

    def test_aym_bb(self):
        a = k1("AYM, B. No: 2099/5, 01/02/2099")
        self.assertEqual((a.mahkeme_turu, a.basvuru_no, a.tarih), ("aym_bb", "2099/5", "01.02.2099"))

    def test_aym_norm(self):
        a = k1("Anayasa Mahkemesi'nin 2099/39 E., 2099/134 K. sayılı kararı")
        self.assertEqual((a.mahkeme_turu, a.esas, a.karar), ("aym_norm", "2099/39", "2099/134"))

    def test_yazi_ile_tarih(self):
        self.assertEqual(k1("Yargıtay 3. HD, 12 Mart 2099 tarihli, E. 2099/1 K. 2099/2").tarih, "12.03.2099")

    def test_iki_atif(self):
        metin = ("Yargıtay 3. HD, E. 2099/1 K. 2099/2 kararında ve Yargıtay 4. HD, E. 2099/3 K. 2099/4 kararında "
                 "aynı ilke benimsenmiştir.")
        sonuc = karar_atiflari(metin)
        self.assertEqual([(a.daire, a.esas, a.karar) for a in sonuc],
                         [("3. Hukuk Dairesi", "2099/1", "2099/2"), ("4. Hukuk Dairesi", "2099/3", "2099/4")])

    def test_yinelenen_tek(self):
        metin = "Yargıtay 3. HD E. 2099/1 K. 2099/2. Anılan (E. 2099/1 K. 2099/2) kararda"
        self.assertEqual(len(karar_atiflari(metin)), 1)

    def test_mahkemesiz_uyari(self):
        a = k1("dosyada 2099/1 E., 2099/2 K. sayılı karar")
        self.assertIsNone(a.mahkeme_turu)
        self.assertIn("mahkeme metinden anlaşılamadı", a.uyarilar)

    def test_yalniz_esas(self):
        a = k1("Yargıtay 3. HD, E. 2099/77")
        self.assertEqual((a.esas, a.karar), ("2099/77", None))

    def test_numara_olmayan_metin(self):
        self.assertEqual(karar_atiflari("Davacı 2099 yılında 15 gün içinde başvurdu."), [])

    def test_tur_hatasi(self):
        with self.assertRaises(TypeError):
            karar_atiflari(None)


def m1(metin):
    sonuc = madde_atiflari(metin)
    assert len(sonuc) == 1, sonuc
    return sonuc[0]


class MaddeAyiklamaTestleri(unittest.TestCase):
    def test_m_nokta(self):
        a = m1("HMK m.1 uyarınca")
        self.assertEqual((a.kanun, a.madde, a.atif), ("HMK", "1", "HMK m.1"))

    def test_md(self):
        self.assertEqual(m1("TBK md. 49 gereğince").madde, "49")

    def test_ciplak(self):
        self.assertEqual((m1("TBK 49 kapsamında").kanun, m1("TBK 49 kapsamında").madde), ("TBK", "49"))

    def test_fikra(self):
        a = m1("TBK m. 49/1 hükmü")
        self.assertEqual((a.madde, a.fikra, a.atif), ("49", "1", "TBK m.49/1"))

    def test_fikra_bent(self):
        a = m1("HMK m.119/1-ğ uyarınca")
        self.assertEqual((a.madde, a.fikra, a.bent, a.atif), ("119", "1", "ğ", "HMK m.119/1-ğ"))

    def test_harfli(self):
        self.assertEqual(m1("İİK m.89/A").madde if False else m1("HMK m.183/A").madde, "183/A")

    def test_gecici(self):
        self.assertEqual(m1("HMK geçici m.3 uyarınca").madde, "geçici 3")
        self.assertEqual(m1("HMK geçici madde 3").madde, "geçici 3")

    def test_ek(self):
        self.assertEqual(m1("TMK ek madde 2").madde, "ek 2")

    def test_sirali_yazim(self):
        a = m1("TBK'nın 49. maddesi uyarınca")
        self.assertEqual((a.kanun, a.madde), ("TBK", "49"))

    def test_sirali_fikra(self):
        a = m1("HMK'nın 119. maddesinin 1. fıkrasının (ğ) bendi")
        self.assertEqual((a.madde, a.fikra, a.bent), ("119", "1", "ğ"))

    def test_sayili_kanun(self):
        a = m1("6100 sayılı Kanun'un 1. maddesi")
        self.assertEqual((a.kanun, a.madde), ("6100", "1"))

    def test_sayili_kanun_m(self):
        a = m1("7201 sayılı Tebligat Kanunu m.21")
        self.assertEqual((a.kanun, a.madde), ("7201", "21"))

    def test_adli_kanun(self):
        a = m1("Tebligat Kanunu m.21 uyarınca")
        self.assertEqual((a.kanun, a.madde), ("Tebligat Kanunu", "21"))

    def test_adli_sirali(self):
        a = m1("Harçlar Kanunu'nun 1. maddesi")
        self.assertEqual((a.kanun, a.madde), ("Harçlar Kanunu", "1"))

    def test_bilinmeyen_kisaltma_alinmaz(self):
        self.assertEqual(madde_atiflari("ABC m.5 ve SAYFA 3"), [])

    def test_turkce_kisaltma(self):
        self.assertEqual(m1("İİK m.68 uyarınca").kanun, "İİK")

    def test_cok_atif_sirali(self):
        sonuc = madde_atiflari("HMK m.1, TBK m.49 ve HMK m.1 birlikte")
        self.assertEqual([a.atif for a in sonuc], ["HMK m.1", "TBK m.49"])

    def test_yalin_madde_onceki_kanuna(self):
        sonuc = madde_atiflari("TBK m.49/1 ve m.52 birlikte; ayrıca md. 58")
        self.assertEqual([a.atif for a in sonuc], ["TBK m.49/1", "TBK m.52", "TBK m.58"])

    def test_yalin_madde_kanunsuz_alinmaz(self):
        self.assertEqual(madde_atiflari("Bu konuda m. 49/1 uygulanır."), [])

    def test_yalin_madde_paragraf_siniri(self):
        self.assertEqual([a.atif for a in madde_atiflari("HMK m.1\n\nm. 5 burada")], ["HMK m.1"])

    def test_yil_madde_sayilmaz(self):
        self.assertEqual(madde_atiflari("HMK 2011 yılında yürürlüğe girdi"), [])

    def test_karisik(self):
        metin = "TBK m.49 uyarınca; Yargıtay 3. HD, E. 2099/1 K. 2099/2, 01.02.2099 kararı da aynı yöndedir."
        self.assertEqual([a.tur for a in atiflar(metin)], ["madde", "karar"])


class IstenenYazimlarTestleri(unittest.TestCase):
    """Desteklenen bütün yazımlar (uydurma numaralar, 2099 yılı)."""

    def kunye(self, metin):
        a = k1(metin)
        return (a.mahkeme_turu, a.daire, a.esas, a.karar, a.basvuru_no, a.tarih)

    def test_no_yazimlari(self):
        beklenen = ("yargitay", "3. Hukuk Dairesi", "2099/123", "2099/456", None, None)
        for yazim in ("E. 2099/123 K. 2099/456", "2099/123 E., 2099/456 K.", "Esas No: 2099/123 Karar No: 2099/456",
                      "E.2099/123, K.2099/456", "2099/123 Esas 2099/456 Karar", "E. 2099/123, K. 2099/456",
                      "Esas: 2099/123 Karar: 2099/456", "2099/123 E. 2099/456 K."):
            with self.subTest(yazim=yazim):
                self.assertEqual(self.kunye("Yargıtay 3. HD " + yazim), beklenen)

    def test_tarih_yazimlari(self):
        for yazim in ("12.03.2099", "12/03/2099", "12 Mart 2099", "T. 12.03.2099", "12.3.2099", "12 MART 2099"):
            with self.subTest(yazim=yazim):
                self.assertEqual(k1(f"Yargıtay 3. HD E. 2099/1 K. 2099/2 {yazim}").tarih, "12.03.2099")

    def test_tarih_tarihli_kalibi(self):
        self.assertEqual(k1("Yargıtay 3. HD'nin 12.03.2099 tarihli, 2099/1 E., 2099/2 K. sayılı kararı").tarih,
                         "12.03.2099")

    def test_gecersiz_tarih_alinmaz(self):
        self.assertIsNone(k1("Yargıtay 3. HD E. 2099/1 K. 2099/2, 45.13.2099").tarih)

    def test_daire_yazimlari(self):
        for yazim, beklenen in (("Yargıtay 3. HD", ("yargitay", "3. Hukuk Dairesi")),
                                ("Yargıtay 3. Hukuk Dairesi", ("yargitay", "3. Hukuk Dairesi")),
                                ("Y. 3. HD", ("yargitay", "3. Hukuk Dairesi")),
                                ("Yargıtay 12. CD", ("yargitay", "12. Ceza Dairesi")),
                                ("Yargıtay HGK", ("yargitay", "Hukuk Genel Kurulu")),
                                ("Yargıtay Hukuk Genel Kurulu", ("yargitay", "Hukuk Genel Kurulu")),
                                ("Yargıtay CGK", ("yargitay", "Ceza Genel Kurulu")),
                                ("Yargıtay İBK", ("yargitay", "İçtihadı Birleştirme Kurulu")),
                                ("Danıştay 6. Daire", ("danistay", "6. Dairesi")),
                                ("Danıştay 6. D.", ("danistay", "6. Dairesi")),
                                ("Danıştay İDDK", ("danistay", "İdari Dava Daireleri Kurulu")),
                                ("Danıştay VDDK", ("danistay", "Vergi Dava Daireleri Kurulu")),
                                ("İzmir BAM 20. HD", ("istinaf", "İzmir Bölge Adliye Mahkemesi 20. Hukuk Dairesi")),
                                ("Ankara Bölge Adliye Mahkemesi 3. Ceza Dairesi",
                                 ("istinaf", "Ankara Bölge Adliye Mahkemesi 3. Ceza Dairesi")),
                                ("İstanbul 3. Asliye Hukuk Mahkemesi", ("yerel", "İstanbul 3. Asliye Hukuk Mahkemesi")),
                                ("Ankara 5. İş Mahkemesi", ("yerel", "Ankara 5. İş Mahkemesi"))):
            with self.subTest(yazim=yazim):
                a = k1(f"{yazim}, E. 2099/1 K. 2099/2")
                self.assertEqual((a.mahkeme_turu, a.daire), beklenen)

    def test_aym_bb(self):
        self.assertEqual(self.kunye("AYM, B. No: 2099/12345, 12.03.2099"),
                         ("aym_bb", None, None, None, "2099/12345", "12.03.2099"))
        self.assertEqual(k1("Anayasa Mahkemesi Başvuru Numarası: 2099/7").basvuru_no, "2099/7")

    def test_aym_norm(self):
        self.assertEqual(self.kunye("AYM E.2099/45 K.2099/12"), ("aym_norm", None, "2099/45", "2099/12", None, None))

    def test_kaynak_yok(self):
        for yazim in ("Sayıştay 1. Daire", "AİHM"):
            with self.subTest(yazim=yazim):
                self.assertEqual(k1(f"{yazim} E. 2099/1 K. 2099/2").mahkeme_turu, "kaynak_yok")

    def test_emsal_site_mercileri_aranir(self):
        for yazim in ("Uyuşmazlık Mahkemesi", "Ankara Bölge İdare Mahkemesi 2. İdari Dava Dairesi", "Ankara 3. Vergi Mahkemesi"):
            with self.subTest(yazim=yazim):
                self.assertEqual(k1(f"{yazim} E. 2099/1 K. 2099/2").mahkeme_turu, "emsal_site")

    def test_atif_metni_tarihi_kapsar(self):
        a = k1("Bu konuda Yargıtay 3. HD, E. 2099/1 K. 2099/2, 12.03.2099 kararı vardır.")
        self.assertEqual(a.metin, "Yargıtay 3. HD, E. 2099/1 K. 2099/2, 12.03.2099")

    def test_paragraf_ayri_mahkeme(self):
        sonuc = karar_atiflari("Danıştay 6. Daire E. 2099/1 K. 2099/2.\n\nYargıtay 3. HD E. 2099/3 K. 2099/4")
        self.assertEqual([a.mahkeme_turu for a in sonuc], ["danistay", "yargitay"])


class YanlisPozitifTestleri(unittest.TestCase):
    def test_karar_olmayanlar(self):
        for metin in ("2099/123", "dosya 2099/123 sayılı", "12.03.2099 tarihinde", "1.250,00 TL ödendi",
                      "2099/123 ve 2099/456", "%18 KDV", "Sayfa 2099/12", "saat 12.30", "1/2 oranında",
                      "Esas hakkında karar verildi", "Karar 2099 yılında", "05.03.2099-06.03.2099 arası"):
            with self.subTest(metin=metin):
                self.assertEqual(karar_atiflari(metin), [])

    def test_madde_olmayanlar(self):
        for metin in ("TBK 1.000 TL", "HMK 2 hafta içinde", "KDV 18", "SGK 5 gün", "HMK 2011 yılında",
                      "Bu konuda m. 49/1 uygulanır.", "madde 5", "ABC m.5", "HMK 6 sayılı", "1.250,00 TL",
                      "12.03.2099", "TBK 49,5 oranında", "AY 3 gün"):
            with self.subTest(metin=metin):
                self.assertEqual(madde_atiflari(metin), [])


class IstenenMaddeYazimlariTestleri(unittest.TestCase):
    def test_yazimlar(self):
        for metin, beklenen in (("HMK m.1", "HMK m.1"), ("HMK m. 1/2", "HMK m.1/2"), ("TBK m.49/1", "TBK m.49/1"),
                                ("TBK md. 49", "TBK m.49"), ("TBK madde 49", "TBK m.49"), ("TBK 49", "TBK m.49"),
                                ("TBK'nın 49. maddesi", "TBK m.49"), ("TBK’nın 49. maddesi", "TBK m.49"),
                                ("6098 sayılı Kanun'un 49. maddesi", "6098 m.49"),
                                ("6098 sayılı Kanunun 49. maddesi", "6098 m.49"),
                                ("6098 sayılı Türk Borçlar Kanunu'nun 49. maddesi", "6098 m.49"),
                                ("HMK geçici madde 3", "HMK geçici m.3"), ("HMK geçici m. 3", "HMK geçici m.3"),
                                ("TTK ek madde 2", "TTK ek m.2"), ("İİK m.89/A", "İİK m.89/A"),
                                ("Tebligat Kanununun 21. maddesi", "Tebligat Kanunu m.21")):
            with self.subTest(metin=metin):
                self.assertEqual([a.atif for a in madde_atiflari(metin)], [beklenen])

    def test_onceki_kanun_baglami(self):
        for metin, beklenen in (("TBK m.49 ve m. 49/1", ["TBK m.49", "TBK m.49/1"]),
                                ("HMK m.1; md. 49", ["HMK m.1", "HMK m.49"]),
                                ("HMK m.1, madde 49", ["HMK m.1", "HMK m.49"]),
                                ("HMK m.1 ve geçici madde 3", ["HMK m.1", "HMK geçici m.3"]),
                                ("HMK m.1 ve geçici m. 3", ["HMK m.1", "HMK geçici m.3"]),
                                ("TMK m.2 ile ek madde 2", ["TMK m.2", "TMK ek m.2"])):
            with self.subTest(metin=metin):
                self.assertEqual([a.atif for a in madde_atiflari(metin)], beklenen)

    def test_karar_icindeki_sayilar_madde_degil(self):
        metin = "Yargıtay 3. HD, E. 2099/1 K. 2099/2, 12.03.2099 kararı"
        self.assertEqual(madde_atiflari(metin), [])

    def test_mahkeme_coz_tarih_coz(self):
        from hukukkit.dogrula.ayikla import mahkeme_coz, tarih_coz
        self.assertEqual(mahkeme_coz("Yargıtay 3. HD"), ("yargitay", "3. Hukuk Dairesi"))
        self.assertEqual(mahkeme_coz("Danıştay İDDK"), ("danistay", "İdari Dava Daireleri Kurulu"))
        self.assertEqual(mahkeme_coz(""), (None, None))
        self.assertEqual(tarih_coz("12 Mart 2099"), "12.03.2099")
        self.assertIsNone(tarih_coz("yok"))


class TestAvcisiDuzeltmeleriTestleri(unittest.TestCase):
    def ozet(self, metin):
        return [(a.kanun, a.madde, a.fikra, a.bent) for a in madde_atiflari(metin)]

    def test_madde_no_sinirlari(self):
        self.assertEqual(madde_atiflari("TBK m.99999"), [])                 # "m.9999" olarak kırpılmaz
        self.assertEqual(madde_atiflari("TBK m.12345/1"), [])
        for metin in ("TBK m.0", "TBK madde 0", "TBK'nın 0. maddesi", "TBK m.00"):
            with self.subTest(metin=metin):
                self.assertEqual(madde_atiflari(metin), [])
        self.assertEqual(self.ozet("TBK m.9999"), [("TBK", "9999", None, None)])

    def test_aralik_iki_uc_uyarili(self):
        from hukukkit.dogrula.ayikla import ARALIK_UYARISI
        a = madde_atiflari("TBK m.49-50 uyarınca")
        self.assertEqual([x.atif for x in a], ["TBK m.49", "TBK m.50"])     # araya madde üretilmez
        self.assertTrue(all(ARALIK_UYARISI in x.uyarilar for x in a))
        self.assertIn("aralık: uçlar ayrı denetlendi", ARALIK_UYARISI)
        self.assertEqual([x.atif for x in madde_atiflari("TBK m.40-60")], ["TBK m.40", "TBK m.60"])
        self.assertEqual([x.atif for x in madde_atiflari("TBK m.50-49")], ["TBK m.50"])     # ters aralık alınmaz
        self.assertEqual([x.atif for x in madde_atiflari("HMK m.119/1-3")], ["HMK m.119/1"])  # fıkra aralığı belirsiz

    def test_liste_her_madde_ayri(self):
        a = madde_atiflari("TBK m. 49, 50 ve 51 uyarınca")
        self.assertEqual([x.atif for x in a], ["TBK m.49", "TBK m.50", "TBK m.51"])
        self.assertTrue(all(x.uyarilar == () for x in a))
        self.assertEqual([x.atif for x in madde_atiflari("HMK m.119/1 ile 120")], ["HMK m.119/1", "HMK m.120"])
        self.assertEqual([x.atif for x in madde_atiflari("HMK geçici m.3 ve 4")], ["HMK geçici m.3", "HMK geçici m.4"])
        for metin in ("TBK m.49, 50 TL", "HMK m.1 ve 2 gün içinde", "HMK m.1, 2099/1 E.", "TBK m.49, 50,5 oranında"):
            with self.subTest(metin=metin):
                self.assertEqual(len(madde_atiflari(metin)), 1)

    def test_parantezli_bent(self):
        self.assertEqual(self.ozet("HMK m. 119/1-(ğ)"), [("HMK", "119", "1", "ğ")])
        self.assertEqual(madde_atiflari("HMK m. 119/1-(ğ)")[0].atif, "HMK m.119/1-ğ")
        self.assertEqual(self.ozet("HMK m.119/1-ğ"), [("HMK", "119", "1", "ğ")])

    def test_kucuk_harfli_esas_karar(self):
        a = k1("2099/123 esas 2099/456 karar sayılı ilam")
        self.assertEqual((a.esas, a.karar), ("2099/123", "2099/456"))
        a = k1("esas no: 2099/1 karar no: 2099/2")
        self.assertEqual((a.esas, a.karar), ("2099/1", "2099/2"))

    def test_anayasa(self):
        for metin, beklenen in (("Anayasa m.36", ("Anayasa", "36", None, None)),
                                ("T.C. Anayasası m.10", ("Anayasa", "10", None, None)),
                                ("Türkiye Cumhuriyeti Anayasası'nın 10. maddesi", ("Anayasa", "10", None, None)),
                                ("Anayasa'nın 36 ncı maddesi", ("Anayasa", "36", None, None)),
                                ("Anayasa m.13/1", ("Anayasa", "13", "1", None))):
            with self.subTest(metin=metin):
                self.assertEqual(self.ozet(metin), [beklenen])
        self.assertEqual(madde_atiflari("Anayasa Mahkemesi kararı"), [])
        from hukukkit.mevzuat.kayit import kisaltma_coz
        for yazim in ("Anayasa", "AY", "T.C. Anayasası", "Türkiye Cumhuriyeti Anayasası", "Anayasası"):
            with self.subTest(yazim=yazim):
                self.assertEqual(kisaltma_coz(yazim), 2709)

    def test_sira_ekleri(self):
        for ek in ("uncu", "üncü", "ıncı", "inci", "ncı", "nci"):
            with self.subTest(ek=ek):
                self.assertEqual(self.ozet(f"TBK'nın 49 {ek} maddesi"), [("TBK", "49", None, None)])
        self.assertEqual(self.ozet("TBK'nın 49'uncu maddesi"), [("TBK", "49", None, None)])
        self.assertEqual(self.ozet("6098 sayılı Kanunun 1 inci maddesi"), [("6098", "1", None, None)])
        self.assertEqual(self.ozet("TBK'nın 49 uncu maddesinin 1 inci fıkrası"), [("TBK", "49", "1", None)])

    def test_mahkeme_sagda(self):
        a = k1("Esas No: 2099/123 Karar No: 2099/456 Yargıtay 9. Hukuk Dairesi kararıdır.")
        self.assertEqual((a.mahkeme_turu, a.daire), ("yargitay", "9. Hukuk Dairesi"))
        self.assertTrue(a.metin.endswith("9. Hukuk Dairesi"))
        # soldaki öncelikli
        a = k1("Danıştay 6. Daire E. 2099/1 K. 2099/2 Yargıtay 9. Hukuk Dairesi")
        self.assertEqual(a.mahkeme_turu, "danistay")
        # sonraki atfa ait mahkeme ve cümle sonrası alınmaz
        a = karar_atiflari("E. 2099/1 K. 2099/2. Danıştay 6. Daire E. 2099/5 K. 2099/6")
        self.assertEqual([(x.mahkeme_turu, x.esas) for x in a], [(None, "2099/1"), ("danistay", "2099/5")])
        a = k1("E. 2099/1 K. 2099/2 sayılı karar.\nYargıtay 9. Hukuk Dairesi başka konudadır")
        self.assertIsNone(a.mahkeme_turu)
        a = k1("E. 2099/1 K. 2099/2 " + "x" * 90 + " Yargıtay 9. Hukuk Dairesi")    # pencere dışı
        self.assertIsNone(a.mahkeme_turu)


if __name__ == "__main__":
    unittest.main()


class KomsuCumleTarihiTestleri(unittest.TestCase):
    def test_onceki_satirin_tarihi_sonraki_atfa_yapismaz(self):
        metin = ("Yargıtay 6. Hukuk Dairesi'nin 2099/1 E., 2099/2 K. sayılı ve 09.05.2099 tarihli kararı da aynı yöndedir.\n"
                 "Yargıtay 23. Hukuk Dairesi E. 2099/3 K. 2099/4 kararı da örnek gösterilebilir.")
        a = karar_atiflari(metin)
        self.assertEqual([x.tarih for x in a], ["09.05.2099", None])

    def test_sagdaki_sonraki_cumlenin_tarihi_alinmaz(self):
        a = karar_atiflari("Yargıtay 3. HD E. 2099/1 K. 2099/2 kararı. 12.03.2099 tarihinde dava açıldı.")
        self.assertIsNone(a[0].tarih)
