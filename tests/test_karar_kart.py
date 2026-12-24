"""karar/kart.py testleri: durum kuralı (OKUNDU yalnız tam metin + künye uyumu). YALNIZ UYDURMA VERİ, ağ yok."""
import _yol  # noqa: F401

import dataclasses
import json
import unittest

from hukukkit.karar.hatalar import ErisimSiniriHatasi
from hukukkit.karar.kart import (EN_AZ_METIN, kart_hatadan, kart_kunyeden, kart_metinden, kunye_al,
                                   kunye_metinle_uyum, kunye_metni)
from hukukkit.karar.tipler import KAYNAK_ADI, AramaOgesi, Durum, KararMetni, Kart, Kunye, resmi_link
import datetime
from unittest import mock

# Uydurma künyeler 2099 yılındadır: gelecek tarih denetiminin dayanağı testte 2100'e çekilir.
_BUGUN = mock.patch("hukukkit.karar.kart.bugun", return_value=datetime.date(2100, 1, 1))


def setUpModule():
    _BUGUN.start()


def tearDownModule():
    _BUGUN.stop()


ESAS, KARAR, TARIH, DAIRE = "2099/1", "2099/2", "01.02.2099", "3. Hukuk Dairesi"
ZAMAN = "2099-03-04T05:06:07Z"
DOLGU = ("Taraflar arasındaki uyuşmazlığın yapılan yargılaması sonunda dosya incelendi, gereği görüşüldü. "
         "İlk derece mahkemesince verilen hükmün usul ve yasaya uygun olup olmadığı değerlendirilmiş, "
         "ileri sürülen itirazlar yönünden dosya kapsamı ve toplanan deliller birlikte ele alınmıştır. "
         "Açıklanan nedenlerle hükmün onanmasına oybirliğiyle karar verildi.")


def metin_uret(daire=DAIRE, esas=ESAS, karar=KARAR, tarih=TARIH, dolgu=DOLGU) -> str:
    return f"{daire}\nEsas: {esas}\nKarar: {karar}\nTarih: {tarih}\n\n{dolgu}"


def kunye(**degisen) -> Kunye:
    return dataclasses.replace(Kunye(DAIRE, ESAS, KARAR, TARIH, "yargitay"), **degisen)


def karar_metni(metin, neden="") -> KararMetni:
    return KararMetni(kimlik="k1", metin=metin, mime="text/html", alinma_zamani=ZAMAN, onbellekten=False, neden=neden)


def oge(**degisen) -> AramaOgesi:
    return dataclasses.replace(AramaOgesi("k1", "yargitay", DAIRE, ESAS, KARAR, TARIH, 1, neden="tarih sırası"),
                               **degisen)


class KunyeMetniTestleri(unittest.TestCase):
    def test_tam_kunye_ve_kurum_oneki(self):
        self.assertEqual(kunye_metni(kunye()), f"Yargıtay 3. HD, E. {ESAS}, K. {KARAR}, {TARIH}")

    def test_onek_zaten_varsa_yinelenmez(self):
        k = kunye(mahkeme="YARGITAY Hukuk Genel Kurulu")
        self.assertTrue(kunye_metni(k).startswith("Yargıtay HGK, "))

    def test_danistay_oneki(self):
        self.assertTrue(kunye_metni(kunye(mahkeme="4. Daire", mahkeme_turu="danistay")).startswith("Danıştay 4. Daire, "))
        k = kunye(mahkeme="DANIŞTAY 4. Daire", mahkeme_turu="danistay")
        self.assertTrue(kunye_metni(k).startswith("DANIŞTAY 4. Daire, "))

    def test_diger_turlerde_ad_aynen(self):
        for tur in ("istinaf", "yerel", "kyb", None):
            self.assertTrue(kunye_metni(kunye(mahkeme_turu=tur)).startswith(f"{DAIRE}, "), tur)

    def test_eksik_alan_atlanir(self):
        self.assertEqual(kunye_metni(kunye(karar_no=None)), f"Yargıtay 3. HD, E. {ESAS}, {TARIH}")
        self.assertEqual(kunye_metni(kunye(mahkeme=None, karar_tarihi=None)), f"E. {ESAS}, K. {KARAR}")

    def test_hic_alan_yoksa(self):
        self.assertEqual(kunye_metni(None), "künye bilinmiyor")
        self.assertEqual(kunye_metni(Kunye(None, None, None, None)), "künye bilinmiyor")
        self.assertEqual(kunye_metni(Kunye(" ", "", None, None, "yargitay")), "künye bilinmiyor")

    def test_kunye_al(self):
        self.assertEqual(kunye_al(oge()), kunye())


class UyumTestleri(unittest.TestCase):
    def test_dolgu_yeterince_uzun(self):
        self.assertGreaterEqual(len(DOLGU), EN_AZ_METIN)

    def test_tam_uyum(self):
        uyum, gerekce = kunye_metinle_uyum(kunye(), metin_uret())
        self.assertTrue(uyum)
        self.assertEqual(gerekce, "esas no, karar no, tarih ve daire metinde bulundu")

    def test_gerekce_yalniz_denetlenen_alanlari_sayar(self):
        uyum, gerekce = kunye_metinle_uyum(kunye(mahkeme=None, karar_tarihi=None), metin_uret())
        self.assertTrue(uyum)
        self.assertEqual(gerekce, "esas no ve karar no metinde bulundu")
        uyum, gerekce = kunye_metinle_uyum(Kunye(None, ESAS, None, None), metin_uret())
        self.assertEqual((uyum, gerekce), (True, "esas no metinde bulundu"))

    def test_metin_yok_ya_da_kisa(self):
        for metin in (None, "", metin_uret(dolgu="kısa")):
            uyum, gerekce = kunye_metinle_uyum(kunye(), metin)
            self.assertFalse(uyum)
            self.assertEqual(gerekce, "tam metin alınamadı ya da metin çok kısa")

    def test_sinir_uzunluk(self):
        bas = metin_uret(dolgu="")
        self.assertFalse(kunye_metinle_uyum(kunye(), bas + "a" * (EN_AZ_METIN - 1 - len(bas)))[0])
        self.assertTrue(kunye_metinle_uyum(kunye(), bas + "a" * (EN_AZ_METIN - len(bas)))[0])

    def test_kunye_yok_ya_da_numarasiz(self):
        for k in (None, Kunye(DAIRE, None, None, TARIH), Kunye(DAIRE, "", " ", TARIH)):
            uyum, gerekce = kunye_metinle_uyum(k, metin_uret())
            self.assertFalse(uyum)
            self.assertEqual(gerekce, "künyede esas ve karar numarası yok; metinle karşılaştırılamadı")

    def test_her_uyumsuz_alan_gerekcede(self):
        durumlar = {
            "esas no": metin_uret(esas="2099/7"),
            "karar no": metin_uret(karar="2099/8"),
            "tarih": metin_uret(tarih="03.02.2099"),
            "daire": metin_uret(daire="Ceza Kurulu"),
        }
        for alan, metin in durumlar.items():
            uyum, gerekce = kunye_metinle_uyum(kunye(), metin)
            self.assertFalse(uyum, alan)
            self.assertEqual(gerekce, f"{alan} metinde bulunamadı")

    def test_birden_cok_eksik_alan_sayilir(self):
        uyum, gerekce = kunye_metinle_uyum(kunye(), metin_uret(esas="2099/7", tarih="03.02.2099"))
        self.assertFalse(uyum)
        self.assertEqual(gerekce, "esas no ve tarih metinde bulunamadı")
        uyum, gerekce = kunye_metinle_uyum(kunye(), "x" * 300)
        self.assertEqual(gerekce, "esas no, karar no, tarih ve daire metinde bulunamadı")

    def test_numara_rakam_siniri(self):
        self.assertFalse(kunye_metinle_uyum(kunye(), metin_uret(esas="2099/12"))[0])
        self.assertFalse(kunye_metinle_uyum(kunye(), metin_uret(esas="12099/1"))[0])
        self.assertFalse(kunye_metinle_uyum(kunye(karar_no="2099/1", esas_no=None), metin_uret(esas="x", karar="2099/12"))[0])

    def test_numara_yazim_varyantlari(self):
        for yazim in ("2099 / 1", "2099/ 1", "2099/3-1", "2099/13 - 1", "2099/01"):
            k = kunye(mahkeme="Hukuk Genel Kurulu")
            uyum, gerekce = kunye_metinle_uyum(k, metin_uret(daire="Hukuk Genel Kurulu", esas=yazim))
            self.assertTrue(uyum, f"{yazim}: {gerekce}")

    def test_daire_ekli_yazim_baska_numarayi_dogrulamaz(self):
        # "2099/1-5" yazımında sıra no 5'tir; 1 aranıyorsa eşleşmemeli
        k = kunye(mahkeme=None)
        self.assertFalse(kunye_metinle_uyum(k, metin_uret(esas="2099/1-5"))[0])
        self.assertFalse(kunye_metinle_uyum(k, metin_uret(esas="2099/1 - 5"))[0])
        # esas ve karar numarası tire ile art arda yazılmışsa ikisi de bulunur
        self.assertTrue(kunye_metinle_uyum(k, metin_uret(esas="2099/1-2099/2", karar="x"))[0])

    def test_tarih_yazim_varyantlari(self):
        for yazim in ("01.02.2099", "1.2.2099", "01/02/2099", "1/2/2099", "01-02-2099", "01 . 02 . 2099",
                      "1 Şubat 2099", "01 ŞUBAT 2099", "1 şubat 2099"):
            uyum, gerekce = kunye_metinle_uyum(kunye(), metin_uret(tarih=yazim))
            self.assertTrue(uyum, f"{yazim}: {gerekce}")

    def test_ay_adlari_buyuk_harf(self):
        aylar = ["OCAK", "ŞUBAT", "MART", "NİSAN", "MAYIS", "HAZİRAN", "TEMMUZ", "AĞUSTOS", "EYLÜL", "EKİM",
                 "KASIM", "ARALIK"]
        for no, ad in enumerate(aylar, 1):
            k = kunye(karar_tarihi=f"05.{no:02d}.2099")
            self.assertTrue(kunye_metinle_uyum(k, metin_uret(tarih=f"5 {ad} 2099"))[0], ad)

    def test_tarih_rakam_siniri_ve_yanlis_tarih(self):
        for yazim in ("101.02.2099", "01.02.20991", "11.02.2099", "01.12.2099", "02.01.2099", "1 Mart 2099",
                      "01.02/2099"):
            uyum, gerekce = kunye_metinle_uyum(kunye(), metin_uret(tarih=yazim))
            self.assertFalse(uyum, yazim)
            self.assertEqual(gerekce, "tarih metinde bulunamadı")

    def test_cozulemeyen_kunye_alani_dogrulanmaz(self):
        self.assertFalse(kunye_metinle_uyum(kunye(karar_tarihi="şubat"), metin_uret(tarih="şubat"))[0])
        self.assertFalse(kunye_metinle_uyum(kunye(esas_no="bir"), metin_uret(esas="bir"))[0])

    def test_daire_rakam_siniri(self):
        uyum, gerekce = kunye_metinle_uyum(kunye(), metin_uret(daire="13. Hukuk Dairesi"))
        self.assertEqual((uyum, gerekce), (False, "daire metinde bulunamadı"))
        self.assertFalse(kunye_metinle_uyum(kunye(), metin_uret(daire="3. Ceza Dairesi"))[0])

    def test_daire_buyuk_harf_ve_onek(self):
        self.assertTrue(kunye_metinle_uyum(kunye(), metin_uret(daire="T.C. YARGITAY 3. HUKUK DAİRESİ"))[0])
        k = kunye(mahkeme="İstanbul Bölge Adliye Mahkemesi 3. Hukuk Dairesi", mahkeme_turu="istinaf")
        self.assertTrue(kunye_metinle_uyum(k, metin_uret(daire="İSTANBUL BÖLGE ADLİYE MAHKEMESİ 3. HUKUK DAİRESİ"))[0])

    def test_daire_yalniz_metnin_basinda_aranir(self):
        metin = metin_uret(daire="Kurul") + "\n" + "a" * 3000 + "\n" + DAIRE
        self.assertEqual(kunye_metinle_uyum(kunye(), metin), (False, "daire metinde bulunamadı"))


class KartTestleri(unittest.TestCase):
    def test_okundu_yalniz_tam_metin_ve_uyum(self):
        kart = kart_metinden(kunye(), karar_metni(metin_uret()), "tarih sırası")
        self.assertIs(kart.durum, Durum.OKUNDU)
        self.assertEqual(kart.durum_nedeni, "tam metin alındı; esas no, karar no, tarih ve daire metinde bulundu")
        self.assertEqual((kart.kimlik, kart.alinma_zamani, kart.kaynak), ("k1", ZAMAN, KAYNAK_ADI))
        self.assertEqual(kart.resmi_link, resmi_link("k1"))
        self.assertEqual(kart.neden_bu_sonuc, "tarih sırası")
        self.assertEqual(kart.kunye, kunye())

    def test_uyumsuzluk_yalniz_kunye(self):
        for metin in (metin_uret(esas="2099/12"), metin_uret(karar="2099/9"), metin_uret(tarih="02.02.2099"),
                      metin_uret(daire="13. Hukuk Dairesi"), metin_uret(dolgu="kısa")):
            kart = kart_metinden(kunye(), karar_metni(metin))
            self.assertIs(kart.durum, Durum.YALNIZ_KUNYE)
            self.assertTrue(kart.durum_nedeni.startswith("metin alındı ama künye doğrulanamadı: "), kart.durum_nedeni)

    def test_metin_none(self):
        kart = kart_metinden(kunye(), karar_metni(None, "içerik türü okunamıyor: application/pdf"))
        self.assertIs(kart.durum, Durum.YALNIZ_KUNYE)
        self.assertEqual(kart.durum_nedeni, "içerik türü okunamıyor: application/pdf")
        self.assertEqual(kart_metinden(kunye(), karar_metni(None)).durum_nedeni, "karar metni okunamadı")

    def test_kunye_none(self):
        kart = kart_metinden(None, karar_metni(metin_uret()))
        self.assertIs(kart.durum, Durum.YALNIZ_KUNYE)
        self.assertEqual(kart.kunye, Kunye(None, None, None, None))
        self.assertTrue(kart.durum_nedeni.startswith("künye bilinmiyor: "), kart.durum_nedeni)
        self.assertIn("künyede esas ve karar numarası yok", kart.durum_nedeni)

    def test_kart_kunyeden(self):
        kart = kart_kunyeden(oge(), ZAMAN)
        self.assertIs(kart.durum, Durum.YALNIZ_KUNYE)
        self.assertEqual(kart.durum_nedeni, "tam metin istenmedi; yalnız arama sonucundaki künye")
        self.assertEqual((kart.neden_bu_sonuc, kart.kimlik, kart.alinma_zamani), ("tarih sırası", "k1", ZAMAN))
        self.assertEqual(kart.resmi_link, resmi_link("k1"))
        self.assertEqual(kart_kunyeden(oge(), ZAMAN, "başka neden").durum_nedeni, "başka neden")

    def test_kart_hatadan(self):
        hata = ErisimSiniriHatasi("çok fazla istek", 429, 60)
        kart = kart_hatadan(kunye(), "k1", hata, ZAMAN, "tarih sırası")
        self.assertIs(kart.durum, Durum.ERISILEMEDI)
        self.assertEqual(kart.durum_nedeni, str(hata))
        self.assertIn("erişim sınırı: çok fazla istek (HTTP 429)", kart.durum_nedeni)
        self.assertEqual((kart.resmi_link, kart.neden_bu_sonuc, kart.alinma_zamani), (resmi_link("k1"), "tarih sırası", ZAMAN))

    def test_kart_hatadan_kimliksiz_ve_iletisiz(self):
        kart = kart_hatadan(None, None, RuntimeError(), ZAMAN)
        self.assertIs(kart.durum, Durum.ERISILEMEDI)
        self.assertEqual(kart.durum_nedeni, "RuntimeError")
        self.assertIsNone(kart.resmi_link)
        self.assertEqual(kart.kunye, Kunye(None, None, None, None))

    def test_json_gidis_donus(self):
        for kart in (kart_metinden(kunye(), karar_metni(metin_uret()), "n"), kart_kunyeden(oge(), ZAMAN),
                     kart_hatadan(None, None, ErisimSiniriHatasi("engel", 403), ZAMAN)):
            yazi = json.dumps(kart.sozluk(), ensure_ascii=False)
            self.assertEqual(Kart.sozlukten(json.loads(yazi)), kart)

    def test_kartta_metin_saklanmaz(self):
        kart = kart_metinden(kunye(), karar_metni(metin_uret()))
        self.assertNotIn("metin", {a.name for a in dataclasses.fields(kart)})
        yazi = json.dumps(kart.sozluk(), ensure_ascii=False)
        self.assertNotIn("metin", kart.sozluk())
        self.assertNotIn("oybirliğiyle", yazi)



class HgkEsasYiliTesti(unittest.TestCase):
    def test_hgk_daireli_esastan_yil_alinir_makullik_calisir(self):
        from hukukkit.karar.kart import _yil, kunye_makullugu
        self.assertEqual(_yil("2099/3-320"), 2099)
        self.assertEqual(_yil("2099 / 3 – 320"), 2099)
        self.assertEqual(_yil("2099/320"), 2099)
        self.assertIsNone(_yil("2099/3-"))
        self.assertIsNone(_yil("99/3-320"))
        k = Kunye("Hukuk Genel Kurulu", "2099/3-320", "2098/5", "01.02.2098", "yargitay")
        self.assertIn("esas/başvuru yılından (2099)", kunye_makullugu(k) or "")
        uygun = Kunye("Hukuk Genel Kurulu", "2098/3-320", "2099/5", "01.02.2099", "yargitay")
        self.assertIsNone(kunye_makullugu(uygun))


if __name__ == "__main__":
    unittest.main()
