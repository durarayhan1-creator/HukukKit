"""dogrula/kaynak.py (ResmiKaynak) testleri: karar ve mevzuat istemcileri sahte nesnelerle (duck typing), ağsız.
Bütün numaralar ve metinler uydurmadır (2099)."""
import _yol  # noqa: F401

import unittest
from types import SimpleNamespace

from hukukkit.dogrula.ayikla import karar_atiflari, madde_atiflari
from hukukkit.dogrula.hizmet import dogrula, rapor
from hukukkit.dogrula.karsilastir import DOGRULANAMADI, ESLESMEDI, ESLESTI, KISMI
from hukukkit.dogrula.kaynak import ResmiKaynak, madde_etiketi
from hukukkit.hatalar import CozumHatasi, ErisimSiniriHatasi, SorguReddedildi
from hukukkit.karar.tipler import AramaOgesi, AramaSonucu, KararMetni, Kunye
from hukukkit.mevzuat.kart import AYM_UYARISI


def oge(kimlik="abc123", mahkeme="3. Hukuk Dairesi", esas="2099/1", karar="2099/2", tarih="01.02.2099",
        tur="yargitay", basvuru=None, kaynak="bedesten.adalet.gov.tr/emsal-karar"):
    return AramaOgesi(kimlik=kimlik, mahkeme_turu=tur, mahkeme=mahkeme, esas_no=esas, karar_no=karar,
                      karar_tarihi=tarih, sunucu_sirasi=1, basvuru_no=basvuru, kaynak=kaynak)


def sonuc(*ogeler, uyarilar=()):
    return AramaSonucu(ogeler=tuple(ogeler), toplam_bildirilen=len(ogeler), sayfa=1, sayfa_boyu=100,
                       siralama="alaka_tarih", alinma_zamani="2099-01-01T00:00:00Z", onbellekten=False,
                       uyarilar=tuple(uyarilar))


class SahteKararIstemcisi:
    """KararIstemcisi'nin genel arayüzü: ara, getir, kunye, saat, istek_sayisi."""

    def __init__(self, yanitlar=(), hata=None, metin=None):
        self.yanitlar, self.hata, self.metin = list(yanitlar), hata, metin
        self.cagrilar, self.getirilen = [], []
        self.istek_sayisi = 0
        self._kunyeler = {}

    def saat(self):
        return 4070908800.0

    def ara(self, sorgu=None, *, mahkeme=None, adet=50, esas=None, karar=None, **_):
        self.cagrilar.append({"sorgu": sorgu, "mahkeme": mahkeme, "adet": adet, "esas": esas, "karar": karar})
        self.istek_sayisi += 1
        if self.hata:
            raise self.hata
        s = self.yanitlar.pop(0) if self.yanitlar else sonuc()
        for o in s.ogeler:
            self._kunyeler[o.kimlik] = Kunye(o.mahkeme, o.esas_no, o.karar_no, o.karar_tarihi, o.mahkeme_turu,
                                             None, o.basvuru_no)
        return s

    def kunye(self, kimlik):
        return self._kunyeler.get(kimlik)

    def getir(self, kimlik):
        self.getirilen.append(kimlik)
        self.istek_sayisi += 1
        return KararMetni(kimlik=kimlik, metin=self.metin, mime="text/html", alinma_zamani="2099-01-01T00:00:00Z",
                          onbellekten=False, neden="" if self.metin else "metin yok")


def madde_sonucu(bulundu=True, fikralar=(1, 2), notlar=()):
    kimlik = SimpleNamespace(sayfa_linki="https://www.mevzuat.gov.tr/mevzuat?MevzuatNo=6100&MevzuatTur=1&MevzuatTertip=5",
                             pdf_linki="https://www.mevzuat.gov.tr/MevzuatMetin/1.5.6100.pdf")
    madde = SimpleNamespace(fikralar=tuple(SimpleNamespace(no=n, metin="") for n in fikralar)) if bulundu else None
    return SimpleNamespace(kimlik=kimlik, bulundu=bulundu, madde=madde, ilk_satir="MADDE 1- (1) Uydurma." if bulundu else None,
                           kunye=SimpleNamespace(ad="UYDURMA KANUNU", numara="6100", rg_tarihi="4/2/2099"),
                           notlar=tuple(notlar), islenemeyen_var=False, alinma_zamani="2099-01-01T00:00:00Z", yol="HTML",
                           uyarilar=())


class SahteMevzuatIstemcisi:
    """Mevzuat istemcisinin genel arayüzü: coz (ağsız), madde_getir (tek istek), belge (bellek önbelleği, istek yok),
    kimlik_dogrula (ağsız)."""

    def __init__(self, sonuc=None, hata=None, tutarli=True):
        self.sonuc, self.hata, self.tutarli = sonuc, hata, tutarli
        self.cagrilar, self.dogrulamalar = [], []
        self.istek_sayisi = 0

    def coz(self, kanun, tur=None):
        return SimpleNamespace(kanun=kanun), {"yol": "numara" if str(kanun).isdigit() else "ad"}

    def madde_getir(self, kanun, madde, tur=None, **_):
        self.cagrilar.append((kanun, madde))
        self.istek_sayisi += 1
        if self.hata:
            raise self.hata
        return self.sonuc

    def belge(self, kimlik):
        return SimpleNamespace(kunye=self.sonuc.kunye), "2099-01-01T00:00:00Z", True

    def kimlik_dogrula(self, kimlik, bilgi, belge):
        self.dogrulamalar.append(bilgi)
        if self.tutarli:
            return True, "sayfadaki kanun numarası (6100) kimlikle uyuşuyor"
        return False, "sayfadaki kanun numarası (6101) istenen kimlikle (6100) uyuşmuyor"


# Okuma testinde tarih geçmişte olmalı (karar katmanı gelecek tarihli künyeyi makul saymaz); numaralar yine uydurmadır.
METIN_KARAR = ("T.C. YARGITAY 3. HUKUK DAİRESİ ESAS NO: 2019/9001 KARAR NO: 2019/9002 " + "uydurma gerekçe metni " * 20
               + " 01.02.2019 tarihinde oybirliğiyle karar verildi.")


def k1(metin):
    return karar_atiflari(metin)[0]


class KararKaynakTestleri(unittest.TestCase):
    def test_filtreli_tek_arama(self):
        ist = SahteKararIstemcisi([sonuc(oge())])
        r = ResmiKaynak(ist).karar_ara(k1("Yargıtay 3. HD E. 2099/1 K. 2099/2"))
        self.assertEqual(len(ist.cagrilar), 1)
        self.assertEqual(ist.cagrilar[0], {"sorgu": None, "mahkeme": ["yargitay"], "adet": 100, "esas": "2099/1",
                                           "karar": "2099/2"})
        a = r["adaylar"][0]
        self.assertEqual((a["mahkeme"], a["esas"], a["karar"], a["tarih"]),
                         ("Yargıtay 3. Hukuk Dairesi", "2099/1", "2099/2", "01.02.2099"))
        self.assertEqual(a["link"], "https://mevzuat.adalet.gov.tr/ictihat/abc123")

    def test_yedek_arama_kismi(self):
        # esas yanlış yazılmış: filtreli arama boş, esas-yalnız boş, karar-yalnız kaydı bulur -> KISMİ
        ist = SahteKararIstemcisi([sonuc(), sonuc(), sonuc(oge(esas="2099/9"))])
        kart = dogrula("Yargıtay 3. HD E. 2099/1 K. 2099/2, 01.02.2099", ResmiKaynak(ist), oku=False)[0]
        self.assertEqual([c.get("esas") for c in ist.cagrilar], ["2099/1", "2099/1", None])
        self.assertEqual(kart.sonuc, KISMI)
        self.assertIn("esas ✘ (atıf: 2099/1; kaynak: 2099/9)", kart.alanlar)

    def test_en_cok_arama(self):
        ist = SahteKararIstemcisi()
        ResmiKaynak(ist, en_cok_arama=1).karar_ara(k1("Yargıtay 3. HD E. 2099/1 K. 2099/2"))
        self.assertEqual(len(ist.cagrilar), 1)

    def test_bulunamadi(self):
        ist = SahteKararIstemcisi()
        kart = dogrula("Yargıtay 3. HD E. 2099/1 K. 2099/2", ResmiKaynak(ist))[0]
        self.assertEqual(kart.sonuc, ESLESMEDI)
        self.assertIsNone(kart.resmi_link)
        self.assertEqual(len(ist.cagrilar), 3)

    def test_erisilemedi_yinelenmez(self):
        ist = SahteKararIstemcisi(hata=ErisimSiniriHatasi("uydurma engel", 429))
        kart = dogrula("Yargıtay 3. HD E. 2099/1 K. 2099/2", ResmiKaynak(ist))[0]
        self.assertEqual(len(ist.cagrilar), 1)
        self.assertEqual((kart.sonuc, kart.metin_durumu), (DOGRULANAMADI, "ERİŞİLEMEDİ"))
        self.assertIn("HTTP 429", kart.neden)

    def test_reddedildi(self):
        ist = SahteKararIstemcisi(hata=SorguReddedildi("uydurma ret"))
        kart = dogrula("Yargıtay 3. HD E. 2099/1 K. 2099/2", ResmiKaynak(ist))[0]
        self.assertEqual((kart.sonuc, kart.metin_durumu), (DOGRULANAMADI, ""))

    def test_hgk_esas_eki(self):
        ist = SahteKararIstemcisi([sonuc(oge(mahkeme="Hukuk Genel Kurulu", esas="2099/10", karar="2099/20"))])
        kart = dogrula("Yargıtay HGK 2099/3-10 E., 2099/20 K.", ResmiKaynak(ist), oku=False)[0]
        self.assertEqual(ist.cagrilar[0]["esas"], "2099/10")
        self.assertEqual(kart.sonuc, ESLESTI)
        self.assertIn("esas ≈ (biçim farkı", kart.alanlar)

    def test_danistay_ve_mahkemesiz(self):
        ist = SahteKararIstemcisi([sonuc(oge(tur="danistay", mahkeme="6. Daire"))])
        kart = dogrula("Danıştay 6. Daire E. 2099/1 K. 2099/2", ResmiKaynak(ist), oku=False)[0]
        self.assertEqual(ist.cagrilar[0]["mahkeme"], ["danistay"])
        self.assertEqual(kart.sonuc, ESLESTI)
        ist = SahteKararIstemcisi([sonuc(oge())])
        ResmiKaynak(ist).karar_ara(k1("dosyadaki 2099/1 E., 2099/2 K. sayılı karar"))
        self.assertIsNone(ist.cagrilar[0]["mahkeme"])

    def test_aym_bireysel(self):
        o = oge(kimlik="aym-bb:12345678-1234-1234-1234-123456789abc", tur="aym_bb", mahkeme="Anayasa Mahkemesi Genel Kurul",
                esas=None, karar=None, basvuru="2099/12345", kaynak="kararlarbilgibankasi.anayasa.gov.tr")
        ist = SahteKararIstemcisi([sonuc(o)])
        kart = dogrula("AYM, B. No: 2099/12345, 01.02.2099", ResmiKaynak(ist), oku=False)[0]
        self.assertEqual(ist.cagrilar[0], {"sorgu": "2099/12345", "mahkeme": ["aym_bb"], "adet": 50, "esas": None,
                                           "karar": None})
        self.assertEqual(kart.sonuc, ESLESTI)
        self.assertTrue(kart.resmi_link.startswith("https://kararlarbilgibankasi.anayasa.gov.tr/"))

    def test_aym_norm(self):
        o = oge(kimlik="aym-nd:12345678-1234-1234-1234-123456789abc", tur="aym_norm", mahkeme="Anayasa Mahkemesi",
                esas="2099/45", karar="2099/12", kaynak="kararlarbilgibankasi.anayasa.gov.tr")
        ist = SahteKararIstemcisi([sonuc(o)])
        kart = dogrula("Anayasa Mahkemesi E.2099/45 K.2099/12", ResmiKaynak(ist), oku=False)[0]
        self.assertEqual(ist.cagrilar[0]["sorgu"], "2099/45")
        self.assertEqual(len(ist.cagrilar), 1)
        self.assertEqual(kart.sonuc, ESLESTI)

    def test_tam_metin_okundu(self):
        ist = SahteKararIstemcisi([sonuc(oge(esas="2019/9001", karar="2019/9002", tarih="01.02.2019"))], metin=METIN_KARAR)
        kart = dogrula("Yargıtay 3. HD E. 2019/9001 K. 2019/9002", ResmiKaynak(ist))[0]
        self.assertEqual(ist.getirilen, ["abc123"])
        self.assertEqual(kart.metin_durumu, "OKUNDU")

    def test_tam_metin_okunamadi(self):
        ist = SahteKararIstemcisi([sonuc(oge())], metin=None)
        kart = dogrula("Yargıtay 3. HD E. 2099/1 K. 2099/2", ResmiKaynak(ist))[0]
        self.assertEqual(kart.metin_durumu, "YALNIZ_KÜNYE")
        self.assertIn("EK: OKUNAMAYANLAR\n- 1.", rapor([kart]))

    def test_istek_sayisi(self):
        ist, mev = SahteKararIstemcisi([sonuc(oge())]), SahteMevzuatIstemcisi(madde_sonucu())
        k = ResmiKaynak(ist, mev)
        dogrula("Yargıtay 3. HD E. 2099/1 K. 2099/2 ve HMK m.1", k, oku=False)
        self.assertEqual(k.istek_sayisi, 2)


class MaddeKaynakTestleri(unittest.TestCase):
    def m1(self, metin):
        return madde_atiflari(metin)[0]

    def test_kisaltma_numaraya_cozulur(self):
        mev = SahteMevzuatIstemcisi(madde_sonucu())
        d = ResmiKaynak(None, mev).madde(self.m1("HMK m.1/2"))
        self.assertEqual(mev.cagrilar, [("6100", "1")])
        self.assertTrue(d["bulundu"])
        self.assertTrue(d["fikra_var"])
        self.assertIn("1.5.6100.pdf", d["pdf_linki"])
        self.assertEqual(d["ilk_satir"], "MADDE 1- (1) Uydurma.")

    def test_ek_kisaltma(self):
        mev = SahteMevzuatIstemcisi(madde_sonucu())
        ResmiKaynak(None, mev).madde(self.m1("AY m.10"))
        self.assertEqual(mev.cagrilar[0][1], "10")
        self.assertTrue(mev.cagrilar[0][0].isdigit())

    def test_bilinmeyen_kisaltma_istek_atmaz(self):
        mev = SahteMevzuatIstemcisi(madde_sonucu())
        kart = dogrula("TapuK m.5", ResmiKaynak(None, mev))[0]
        self.assertEqual(mev.cagrilar, [])
        self.assertEqual(kart.sonuc, DOGRULANAMADI)
        self.assertIn("kayıt tablosunda yok", kart.neden)

    def test_numara_ve_ad_aynen_gider(self):
        mev = SahteMevzuatIstemcisi(madde_sonucu())
        k = ResmiKaynak(None, mev)
        k.madde(self.m1("6100 sayılı Kanun'un 1. maddesi"))
        k.madde(self.m1("Tebligat Kanunu m.21"))
        self.assertEqual(mev.cagrilar, [("6100", "1"), ("Tebligat Kanunu", "21")])

    def test_gecici_madde(self):
        mev = SahteMevzuatIstemcisi(madde_sonucu())
        kart = dogrula("HMK geçici m.3", ResmiKaynak(None, mev))[0]
        self.assertEqual(mev.cagrilar, [("6100", "geçici 3")])
        self.assertEqual(kart.pdf_ara, "GEÇİCİ MADDE 3")

    def test_madde_yok(self):
        kart = dogrula("HMK m.999", ResmiKaynak(None, SahteMevzuatIstemcisi(madde_sonucu(bulundu=False))))[0]
        self.assertEqual(kart.sonuc, ESLESMEDI)
        self.assertIsNone(kart.resmi_link)
        self.assertIn("MADDE 999 resmî metinde bulunamadı", kart.neden)

    def test_madde_yok_metin_okundu_yazilmaz(self):
        kart = dogrula("HMK m.999", ResmiKaynak(None, SahteMevzuatIstemcisi(madde_sonucu(bulundu=False))))[0]
        self.assertNotEqual(kart.metin_durumu, "OKUNDU")
        self.assertEqual(kart.metin_nedeni, "madde bulunamadı")
        self.assertNotIn("Metin: OKUNDU", rapor([kart]))

    def test_madde_bulundu_kimlik_dogrulanir_istek_sayisi(self):
        mev = SahteMevzuatIstemcisi(madde_sonucu())
        k = ResmiKaynak(None, mev)
        kart = dogrula("HMK m.1", k)[0]
        self.assertEqual((kart.sonuc, kart.metin_durumu), (ESLESTI, "OKUNDU"))
        self.assertEqual(len(mev.dogrulamalar), 1)
        self.assertEqual(k.istek_sayisi, 1)                       # kimlik doğrulaması ek istek atmaz

    def test_sayfa_kunyesi_tutmazsa_dogrulanamadi(self):
        mev = SahteMevzuatIstemcisi(madde_sonucu(), tutarli=False)
        k = ResmiKaynak(None, mev)
        d = k.madde(self.m1("HMK m.1"))
        self.assertEqual((d["durum"], d["kimlik_tutarli"]), ("YALNIZ_KÜNYE", False))
        kart = dogrula("HMK m.1", k)[0]
        self.assertEqual((kart.sonuc, kart.metin_durumu), (DOGRULANAMADI, "YALNIZ_KÜNYE"))
        self.assertIn("sayfa künyesi atıfla tutmadı", kart.neden)
        self.assertIsNone(kart.resmi_link)
        self.assertEqual(mev.istek_sayisi, 2)                     # iki çağrı, çağrı başına tek istek

    def test_gecersiz_madde_cozumden_once_reddedilir(self):
        mev = SahteMevzuatIstemcisi(madde_sonucu())
        import dataclasses
        d = ResmiKaynak(None, mev).madde(dataclasses.replace(self.m1("HMK m.1"), madde="0"))
        self.assertEqual(mev.cagrilar, [])
        self.assertIn("madde numarası geçersiz", d["hata"])

    def test_fikra_yok(self):
        kart = dogrula("HMK m.1/5", ResmiKaynak(None, SahteMevzuatIstemcisi(madde_sonucu())))[0]
        self.assertEqual(kart.sonuc, KISMI)

    def test_cozum_hatasi_yinelenmez(self):
        mev = SahteMevzuatIstemcisi(hata=CozumHatasi("Bilinmeyen kanun"))
        kartlar = dogrula("Uydurma Kanunu m.1 ve Uydurma Kanunu m.2", ResmiKaynak(None, mev))
        self.assertEqual(len(mev.cagrilar), 1)
        self.assertEqual([k.sonuc for k in kartlar], [DOGRULANAMADI, DOGRULANAMADI])
        self.assertEqual(kartlar[0].metin_durumu, "")

    def test_erisilemedi(self):
        mev = SahteMevzuatIstemcisi(hata=ErisimSiniriHatasi("uydurma engel", 403))
        kart = dogrula("HMK m.1", ResmiKaynak(None, mev))[0]
        self.assertEqual((kart.sonuc, kart.metin_durumu), (DOGRULANAMADI, "ERİŞİLEMEDİ"))

    def test_aym_iptal_notu(self):
        notlar = (SimpleNamespace(sinif=SimpleNamespace(value="AYM_İPTAL"), kaynak="dipnot", metin="uydurma iptal notu"),
                  SimpleNamespace(sinif=SimpleNamespace(value="DEĞİŞİKLİK"), kaynak="dipnot", metin="değişiklik"))
        kart = dogrula("HMK m.1", ResmiKaynak(None, SahteMevzuatIstemcisi(madde_sonucu(notlar=notlar))))[0]
        self.assertEqual(kart.uyarilar[0], AYM_UYARISI)
        self.assertFalse(any("uydurma iptal notu" in u or "değişiklik" in u for u in kart.uyarilar))

    def test_bent_uyarisi(self):
        kart = dogrula("HMK m.1/1-a", ResmiKaynak(None, SahteMevzuatIstemcisi(madde_sonucu())))[0]
        self.assertTrue(any("bent (a)" in u for u in kart.uyarilar))

    def test_madde_etiketi(self):
        self.assertEqual(madde_etiketi("183/A"), "MADDE 183/A")
        self.assertEqual(madde_etiketi("ek 2"), "EK MADDE 2")

    def test_istemcisiz(self):
        self.assertIn("hata", ResmiKaynak().madde(self.m1("HMK m.1")))
        self.assertTrue(ResmiKaynak().karar_ara(k1("Yargıtay 3. HD E. 2099/1 K. 2099/2"))["hata"])


class KurTestleri(unittest.TestCase):
    def test_gercek_istemcilerle_kurulur_ag_yok(self):
        k = ResmiKaynak.kur(None, tasiyici=lambda *a: (_ for _ in ()).throw(AssertionError("ağ")))
        self.assertEqual(k.istek_sayisi, 0)
        kart = dogrula("TapuK m.5", k)[0]          # kayıt tablosunda yok: istek atılmaz
        self.assertEqual(kart.sonuc, DOGRULANAMADI)
        self.assertEqual(k.istek_sayisi, 0)


if __name__ == "__main__":
    unittest.main()


class EmsalSitePlaniTestleri(unittest.TestCase):
    def test_idari_merci_emsal_ve_danistay_sitesinde_metin_sorgusuyla_aranir(self):
        from hukukkit.dogrula.ayikla import karar_atiflari
        from hukukkit.dogrula.kaynak import ResmiKaynak
        atif = karar_atiflari("Ankara 3. Vergi Mahkemesi E. 2099/1 K. 2099/2")[0]
        planlar = ResmiKaynak()._planlar(atif)
        self.assertEqual([p["mahkeme"] for p in planlar], [["uyap_emsal", "danistay_ka"]] * 2)
        self.assertEqual([p["sorgu"] for p in planlar], ['"2099/1"', '"2099/2"'])



class GercekMevzuatIstemcisiKimlik(unittest.TestCase):
    """ResmiKaynak + gerçek MevzuatIstemcisi (sahte taşıyıcı): sayfa künyesi atıfla karşılaştırılır, istek sayısı sabit."""

    def kur(self, *yanitlar):
        import tempfile
        from pathlib import Path
        from test_mevzuat_istemci import Saat, Tasiyici
        from hukukkit.karar.onbellek import Onbellek
        from hukukkit.mevzuat.istemci import MevzuatIstemcisi
        g = tempfile.TemporaryDirectory()
        self.addCleanup(g.cleanup)
        saat, t = Saat(), Tasiyici(*yanitlar)
        m = MevzuatIstemcisi(Onbellek(Path(g.name) / "o", saat=saat.simdi), tasiyici=t, saat=saat.simdi, uyu=saat.uyu)
        return ResmiKaynak(None, m), t

    def test_ad_tutarsa_okundu_iki_istek(self):
        from test_mevzuat_istemci import arama_yaniti, kayit, metin_yaniti
        k, t = self.kur(arama_yaniti(kayit()), metin_yaniti())
        kart = dogrula("Deneme Usulü Kanunu m.1", k)[0]
        self.assertEqual((kart.sonuc, kart.metin_durumu), (ESLESTI, "OKUNDU"))
        self.assertEqual(len(t.cagrilar), 2)                      # arama + metin; doğrulama ek istek atmaz

    def test_sayfa_adi_tutmazsa_yalniz_kunye_dogrulanamadi(self):
        from test_mevzuat_istemci import arama_yaniti, kayit, metin_yaniti
        k, t = self.kur(arama_yaniti(kayit(ad="BAŞKA USULÜ KANUNU")), metin_yaniti())
        kart = dogrula("Başka Usulü Kanunu m.1", k)[0]
        self.assertEqual((kart.sonuc, kart.metin_durumu), (DOGRULANAMADI, "YALNIZ_KÜNYE"))
        self.assertIn("sayfa künyesi atıfla tutmadı", kart.neden)
        self.assertEqual(len(t.cagrilar), 2)

    def test_madde_yok_okundu_degil(self):
        from test_mevzuat_istemci import arama_yaniti, kayit, metin_yaniti
        k, t = self.kur(arama_yaniti(kayit()), metin_yaniti())
        kart = dogrula("Deneme Usulü Kanunu m.900", k)[0]
        self.assertEqual(kart.sonuc, ESLESMEDI)
        self.assertNotEqual(kart.metin_durumu, "OKUNDU")
        self.assertEqual(len(t.cagrilar), 2)
