"""Süre bütçesi, kademeli okuma (devam=true), önbellekteki metnin her zaman
sınıflanması, (kimlik + sorgu) sınıf önbelleği, 429 uyarlamalı yavaşlama ve süre sınırında 429 ertelemesi.
Ağsız: sahte taşıyıcı, sahte saat; sentetik (uydurma) künyeler."""
import _yol  # noqa: F401  (ilk iş: src yolu, ayar yalıtımı, ağ engeli)

import json
import shutil
import unittest
from pathlib import Path

from test_ag import TAMAM, Saat, Tasiyici
from test_karar_alaka import ILGILI, ILGISIZ, Taban, Yonlendirici
from test_karar_istemci import arama_yaniti, oge

from hukukkit import ag
from hukukkit.hatalar import ErisimSiniriHatasi
from hukukkit.karar.siralama import ALAKALI, DOGRULANMADI
from hukukkit.mcp.araclar import Araclar


def liste_kur(n, metin=ILGILI):
    liste = [oge(f"k{i}", tarih=f"{(i % 27) + 1:02d}.01.2099", esasNoSira=i + 1, kararNoSira=1000 + i)
             for i in range(n)]
    return liste, {o["documentId"]: metin for o in liste}


class SureButcesi(Taban):
    def test_sure_dolunca_kismi_not_ve_devam_yeni_arama_atmaz(self):
        liste, metinler = liste_kur(40)
        bt = Yonlendirici(liste=liste, metinler=metinler)
        ki = self.kur(bedesten=bt)
        s = ki.ara("kira tespit", mahkeme=["yargitay"], adet=40, sure_butcesi=5)
        k = s.alaka["kismi"]
        self.assertEqual(k["neden"], "süre doldu")
        self.assertTrue(k["devam"])
        self.assertIn("kısmî: süre doldu;", k["not"])
        self.assertIn("devam için devam=true", k["not"])
        self.assertLess(s.alaka["okunan_metin"], 10)                    # süre 10 metne yetmedi
        arama_istegi = len(bt.cagrilar)
        once = s.alaka["okunan_metin"]
        s2 = ki.ara("kira tespit", mahkeme=["yargitay"], adet=40, sure_butcesi=5, devam=True)
        self.assertEqual(len(bt.cagrilar), arama_istegi)               # yeni arama atılmadı
        self.assertGreater(s2.alaka["okunan_metin"], once)              # sıradaki metin grubu okundu
        self.assertIn("aday listesi önbellekten", s2.alaka["devam_notu"])
        self.assertEqual(s2.alaka["cagri"], 2)
        self.assertGreater(s2.alaka["siniflar"][ALAKALI], s.alaka["siniflar"][ALAKALI])

    def test_sure_butcesi_kutuphanede_varsayilan_yok_gecersiz_ret(self):
        from hukukkit.karar.hatalar import SorguReddedildi
        liste, metinler = liste_kur(3)
        ki = self.kur(bedesten=Yonlendirici(liste=liste, metinler=metinler))
        self.assertNotIn("kismi", ki.ara("kira tespit", mahkeme=["yargitay"]).alaka)
        with self.assertRaises(SorguReddedildi):
            ki.ara("kira tespit", mahkeme=["yargitay"], sure_butcesi=-1)
        self.assertIsNone(ki._bitis)                                    # sınır çağrıdan sonra temizlenir
        self.assertTrue(all(e.son_an is None for e in ki._erisimler()))

    def test_devam_durum_yoksa_arama_yeniden_yapilir_ve_not_yazilir(self):
        liste, metinler = liste_kur(3)
        ki = self.kur(bedesten=Yonlendirici(liste=liste, metinler=metinler))
        s = ki.ara("kira tespit", mahkeme=["yargitay"], devam=True)
        self.assertIn("bulunamadı", s.alaka["devam_notu"])


class KademeliOkuma(Taban):
    def test_yargitay_kotasi_25_cagri_basina_10(self):
        liste, metinler = liste_kur(40)
        bt = Yonlendirici(liste=liste, metinler=metinler)
        ki = self.kur(bedesten=bt)
        s = ki.ara("kira tespit", mahkeme=["yargitay"], adet=40)
        d = s.alaka["metin_denetimi"][0]
        self.assertEqual((d["en_cok"], d["tavan"], d["toplam_okunan"]), (10, 25, 10))
        self.assertIn("devam için devam=true", s.alaka["kismi"]["not"])
        for toplam, yeni in ((20, 10), (25, 5), (25, 0)):
            once = len(bt.getirilen)
            s = ki.ara("kira tespit", mahkeme=["yargitay"], adet=40, devam=True)
            d = s.alaka["metin_denetimi"][0]
            self.assertEqual((d["toplam_okunan"], len(bt.getirilen) - once), (toplam, yeni))
        self.assertEqual(s.alaka["siniflar"][ALAKALI], 25)
        self.assertIn("metin kotası doldu", s.alaka["kismi"]["not"])
        self.assertFalse(s.alaka["kismi"]["devam"])
        okunmayan = [o for o in s.ogeler if o.alaka_sinifi == DOGRULANMADI]
        self.assertIn("metin kotası doldu (kaynak başına en çok 25 metin)", okunmayan[0].alaka_notu)

    def test_metin_kotasi_ayari(self):
        liste, metinler = liste_kur(30)
        ki = self.kur(bedesten=Yonlendirici(liste=liste, metinler=metinler))
        s = ki.ara("kira tespit", mahkeme=["yargitay"], adet=30, metin_kotasi=4)
        self.assertEqual(s.alaka["metin_denetimi"][0]["toplam_okunan"], 4)


class OnbellektekiMetin(Taban):
    def test_onbellekteki_metin_her_zaman_siniflanir_kotaya_sayilmaz(self):
        """Regresyon: aynı karar aynı sorguda bir aramada ALAKALI, ötekinde DOĞRULANMADI çıkamaz."""
        liste, metinler = liste_kur(12)
        bt = Yonlendirici(liste=liste, metinler=metinler)
        ki = self.kur(bedesten=bt)
        s1 = ki.ara("kira tespit", mahkeme=["yargitay"], adet=12)
        alakali1 = {o.kimlik for o in s1.ogeler if o.alaka_sinifi == ALAKALI}
        self.assertEqual(len(alakali1), 10)
        once = len(bt.getirilen)
        s2 = ki.ara("kira tespit", mahkeme=["yargitay"], adet=12, alaka_metin_sayisi=0)   # yeni metin yok
        self.assertEqual(len(bt.getirilen), once)                       # ağa gidilmedi
        alakali2 = {o.kimlik for o in s2.ogeler if o.alaka_sinifi == ALAKALI}
        self.assertEqual(alakali2, alakali1)
        self.assertEqual(s2.alaka["onbellekten_siniflanan"], 10)

    def test_metin_onbellegi_silinse_de_sinif_onbellegi_tutar(self):
        liste, metinler = liste_kur(5)
        bt = Yonlendirici(liste=liste, metinler=metinler)
        ki = self.kur(bedesten=bt)
        s1 = ki.ara("kira tespit", mahkeme=["yargitay"], adet=5)
        self.assertEqual(s1.alaka["siniflar"][ALAKALI], 5)
        shutil.rmtree(Path(self.kok) / "karar")
        ki2 = self.kur(bedesten=Yonlendirici(liste=liste, metinler={}))  # yeni süreç: metin belleği boş
        s2 = ki2.ara("kira tespit", mahkeme=["yargitay"], adet=5, alaka_metin_sayisi=0)
        self.assertEqual(s2.alaka["siniflar"][ALAKALI], 5)
        self.assertIn("önbellekteki sınıf", s2.ogeler[0].alaka_notu)

    def test_sinif_sorguya_bagli(self):
        liste, metinler = liste_kur(3, metin=ILGISIZ)
        ki = self.kur(bedesten=Yonlendirici(liste=liste, metinler=metinler))
        ki.ara("kira tespit", mahkeme=["yargitay"], adet=3)
        self.assertIsNotNone(ki.sinif_oku("k0", "kira tespit"))
        self.assertIsNone(ki.sinif_oku("k0", "başka sorgu"))


class Uyarlamali429(unittest.TestCase):
    def setUp(self):
        self.saat = Saat()

    def kur(self, *yanitlar):
        t = Tasiyici(*yanitlar)
        return ag.Erisim("deneme", None, tasiyici=t, saat=self.saat.simdi, uyu=self.saat.uyu), t

    def test_429_sonrasi_aralik_2_sn_30_dk_sonra_1_sn(self):
        e, _ = self.kur((429, {"Retry-After": "5"}, b""), TAMAM, TAMAM, TAMAM)
        self.assertEqual(e.etkin_bekleme(), 1.0)
        e.istek("GET", "https://ornek.test/a")
        self.assertEqual(e.etkin_bekleme(), ag.YAVAS_BEKLEME)
        self.saat.uykular.clear()
        e.istek("GET", "https://ornek.test/b")
        self.assertEqual(self.saat.uykular, [2.0])
        self.saat.t += ag.YAVAS_SURE + 1
        self.assertEqual(e.etkin_bekleme(), 1.0)
        self.saat.uykular.clear()
        e.istek("GET", "https://ornek.test/c")
        self.assertEqual(self.saat.uykular, [])

    def test_sure_siniri_asilacaksa_429_beklenmez_hak_korunur(self):
        e, t = self.kur((429, {"Retry-After": "120"}, b""), TAMAM)
        e.son_an = self.saat.simdi() + 10
        durum, b, _ = e.istek("GET", "https://ornek.test/a")
        self.assertEqual((durum, len(t.cagrilar), self.saat.uykular), (429, 1, []))
        with self.assertRaises(ErisimSiniriHatasi) as c:
            e.durum_denetle(durum, b)
        self.assertIn("süre bütçesini aşıyor", str(c.exception))
        self.assertIn("devam=true", str(c.exception))
        self.assertEqual(c.exception.bekle_sn, 120)                     # engel Retry-After süresince
        self.assertFalse(e._pencere_acik())                             # bekleme hakkı kullanılmadı

    def test_sure_icinde_429_beklenir_ikinci_429_erisilemedi(self):
        e, _ = self.kur((429, {"Retry-After": "3"}, b""), (429, {"Retry-After": "3"}, b""))
        e.son_an = self.saat.simdi() + 30
        durum, b, _ = e.istek("GET", "https://ornek.test/a")
        self.assertEqual(self.saat.uykular[0], 3.0)
        with self.assertRaises(ErisimSiniriHatasi) as c:
            e.durum_denetle(durum, b)
        self.assertIn("ikinci 429: kaynak ERİŞİLEMEDİ", str(c.exception))

    def test_zaman_asimi_kalan_sureyle_sinirli(self):
        alinan = []

        def tasiyici(yontem, url, govde, basliklar, zaman_asimi):
            alinan.append(zaman_asimi)
            return 200, {}, b"ok"
        e = ag.Erisim("deneme", None, tasiyici=tasiyici, saat=self.saat.simdi, uyu=self.saat.uyu)
        e.son_an = self.saat.simdi() + 12
        e.istek("GET", "https://ornek.test/a")
        e.son_an = None
        e.istek("GET", "https://ornek.test/b")
        self.assertLessEqual(alinan[0], 12)
        self.assertEqual(alinan[1], ag.ZAMAN_ASIMI)


class McpSure(Taban):
    def test_mcp_varsayilan_45_sn_kismi_ve_devam(self):
        liste, metinler = liste_kur(40)
        bt = Yonlendirici(liste=liste, metinler=metinler)
        a = Araclar(onbellek=self.kok, dizin_ayardan=False, karar_tasiyici=bt, saat=self.saat.simdi, uyu=self.saat.uyu,
                    gunluk=lambda _: None)
        tanim = {t["name"]: t for t in a.tanimlar()}["karar_ara"]["inputSchema"]["properties"]
        self.assertIn("45", tanim["sure_butcesi"]["description"])
        r = a.cagir("karar_ara", {"sorgu": "kira tespit", "mahkeme": ["yargitay"], "adet": 40})
        yapi = json.loads(r["content"][0]["text"])
        self.assertIn("devam için devam=true", yapi["arama"]["kismi"]["not"])
        istek = len(bt.cagrilar)
        r2 = a.cagir("karar_ara", {"sorgu": "kira tespit", "mahkeme": ["yargitay"], "adet": 40, "devam": True})
        yapi2 = json.loads(r2["content"][0]["text"])
        self.assertEqual(len(bt.cagrilar), istek)
        self.assertEqual(yapi2["arama"]["alaka"]["okunan_metin"], 20)

    def test_mcp_sure_siniri_kucuk(self):
        liste, metinler = liste_kur(40)
        a = Araclar(onbellek=self.kok, dizin_ayardan=False, karar_tasiyici=Yonlendirici(liste=liste, metinler=metinler),
                    saat=self.saat.simdi, uyu=self.saat.uyu, gunluk=lambda _: None)
        bas = self.saat.simdi()
        r = a.cagir("karar_ara", {"sorgu": "kira tespit", "mahkeme": ["yargitay"], "adet": 40, "sure_butcesi": 4})
        yapi = json.loads(r["content"][0]["text"])
        self.assertEqual(yapi["arama"]["kismi"]["neden"], "süre doldu")
        self.assertLessEqual(self.saat.simdi() - bas, 4 + 2)            # sınır + son isteğin aralığı
        self.assertTrue(a.cagir("karar_ara", {"sorgu": "kira", "sure_butcesi": 9999})["isError"])


class DenetimEkleri(Taban):
    """Ek uç durumlar."""

    def test_sure_ilk_istekten_once_dolarsa_hata_yok_aranmayan_listeler(self):
        liste, metinler = liste_kur(5)
        ki = self.kur(bedesten=Yonlendirici(liste=liste, metinler=metinler))
        ki._bitis = self.saat.simdi() - 1                      # dış sınır zaten dolmuş
        s = ki.ara("kira tespit", mahkeme=["yargitay"], sure_butcesi=45)
        self.assertEqual(s.ogeler, ())
        self.assertTrue(s.alaka["kismi"]["aranmayan_listeler"])
        self.assertTrue(s.alaka["kismi"]["devam"])
        self.assertEqual(s.listeler[0]["durum"], "ARANMADI")
        from hukukkit.karar.arama import ek_satirlari
        self.assertEqual(ek_satirlari(s), [])                  # ARANMADI EK'e yazılmaz (kısmî notunda)

    def test_ag_hatasi_sonrasi_bitis_ve_son_an_temiz(self):
        from hukukkit.karar.hatalar import KararHatasi

        def bozuk(url, govde, basliklar, zaman_asimi):
            return 403, {}, b"Forbidden"
        ki = self.kur(bedesten=bozuk)
        with self.assertRaises(KararHatasi):
            ki.ara("kira tespit", mahkeme=["yargitay"], sure_butcesi=10)
        self.assertIsNone(ki._bitis)
        self.assertTrue(all(e.son_an is None for e in ki._erisimler()))

    def test_ic_ice_cagri_dis_siniri_asmaz(self):
        liste, metinler = liste_kur(3)
        ki = self.kur(bedesten=Yonlendirici(liste=liste, metinler=metinler))
        dis = self.saat.simdi() + 30
        ki._bitis = dis
        gorulen = []
        eski = ki._ara
        ki._ara = lambda *a, **k: (gorulen.append(ki._bitis), eski(*a, **k))[1]
        ki.ara("kira tespit", mahkeme=["yargitay"], sure_butcesi=600)
        self.assertEqual(gorulen, [dis])
        self.assertEqual(ki._bitis, dis)                       # dış sınır geri yüklenir

    def test_aym_kotasi_30_cagri_basina_10(self):
        from test_karar_alaka import SahteAym, so
        from hukukkit.karar.tipler import KAYNAK_AYM
        a = [so(f"aym-bb:00000000-0000-4000-8000-{i:012d}", "01.05.2099", i + 1, tur="aym_bb", kaynak=KAYNAK_AYM)
             for i in range(40)]
        ki = self.kur(aym=SahteAym(kaynak=KAYNAK_AYM, sayfalar=[a], metinler={x.kimlik: ILGILI for x in a}))
        d = ki.ara("kira tespit davası", mahkeme=["aym_bb"], kaynak_sayfa_sayisi=1).alaka["metin_denetimi"][0]
        self.assertEqual((d["en_cok"], d["tavan"]), (10, 30))

    def test_diger_grup_kotasi_15(self):
        from hukukkit.karar.arama import _tavan
        self.assertEqual((_tavan("bedesten:danistay", 25, 30), _tavan("bedesten:yerel", 25, 30),
                          _tavan("uyap_emsal", 25, 30), _tavan("aym_norm", 25, 30)), (15, 15, 25, 30))

    def test_bos_sorgu_sinifi_yazilmaz(self):
        ki = self.kur()
        ki.sinif_yaz("k1", "", ALAKALI, 1, "x")
        self.assertIsNone(ki.sinif_oku("k1", ""))

    def test_devam_anahtari_cagri_ayarlarina_duyarsiz_arama_argumanlarina_duyarli(self):
        liste, metinler = liste_kur(30)
        bt = Yonlendirici(liste=liste, metinler=metinler)
        ki = self.kur(bedesten=bt)
        ki.ara("kira tespit", mahkeme=["yargitay"], adet=30)
        n = len(bt.cagrilar)
        s = ki.ara("kira tespit", mahkeme=["yargitay"], adet=30, devam=True, alaka_metin_sayisi=5, istek_butcesi=60)
        self.assertEqual(len(bt.cagrilar), n)
        self.assertIn("önbellekten", s.alaka["devam_notu"])
        s = ki.ara("kira tespit", mahkeme=["yargitay"], adet=20, devam=True)
        self.assertIn("bulunamadı", s.alaka["devam_notu"])


class Erteleme429(unittest.TestCase):
    def test_ertelenen_429_sonrasi_istek_aga_gitmez_engel_bitince_bekler(self):
        saat = Saat()
        t = Tasiyici((429, {"Retry-After": "120"}, b""), (429, {"Retry-After": "3"}, b""), TAMAM)
        e = ag.Erisim("deneme", None, tasiyici=t, saat=saat.simdi, uyu=saat.uyu)
        e.son_an = saat.simdi() + 10
        durum, b, _ = e.istek("GET", "https://ornek.test/a")
        with self.assertRaises(ErisimSiniriHatasi):
            e.durum_denetle(durum, b)
        with self.assertRaises(ErisimSiniriHatasi):
            e.istek("GET", "https://ornek.test/a")             # engel sürüyor: ağa gidilmez
        self.assertEqual(len(t.cagrilar), 1)
        saat.t += 121
        e.son_an = None
        durum, b, _ = e.istek("GET", "https://ornek.test/a")   # hak korunmuştu: bir kez beklenip yinelenir
        self.assertEqual((durum, len(t.cagrilar)), (200, 3))

    def test_gelecek_tarihli_yavaslama_kaydi_yok_sayilir(self):
        saat = Saat()
        e = ag.Erisim("deneme", None, tasiyici=Tasiyici(), saat=saat.simdi, uyu=saat.uyu)
        e._son_429 = saat.simdi() + 10_000
        self.assertEqual(e.etkin_bekleme(), 1.0)


class KarsiBedesten(Yonlendirici):
    """Karşı görüş terimli (tırnaklı sonuç terimi) aramaya ayrı liste döner."""

    def __init__(self, karsi=(), **ek):
        super().__init__(**ek)
        self.karsi = list(karsi)

    def __call__(self, url, govde, basliklar, zaman_asimi):
        d = json.loads(govde.decode("utf-8"))["data"]
        if url.endswith("/searchDocuments") and ("redd" in d.get("phrase", "") or "bozul" in d.get("phrase", "")):
            self.cagrilar.append((url, d))
            return arama_yaniti(*self.karsi)
        return super().__call__(url, govde, basliklar, zaman_asimi)


class McpKarsiGorusSure(Taban):
    def kur_mcp(self, n=40, m=20):
        liste, metinler = liste_kur(n)
        karsi = [oge(f"z{i}", tarih=f"{(i % 27) + 1:02d}.02.2099", esasNoSira=500 + i, kararNoSira=5000 + i)
                 for i in range(m)]
        # karşı görüş kartı için konu ifadesi ve karşı terim (ret/bozma) metinde birlikte geçmeli
        metinler.update({o["documentId"]: ILGILI + " Davanın reddine karar verilmiştir." for o in karsi})
        bt = KarsiBedesten(karsi=karsi + liste[:3], liste=liste, metinler=metinler)
        a = Araclar(onbellek=self.kok, dizin_ayardan=False, karar_tasiyici=bt, saat=self.saat.simdi,
                    uyu=self.saat.uyu, gunluk=lambda _: None)
        return a, bt

    def cagir(self, a, **ek):
        bas = self.saat.simdi()
        r = a.cagir("karar_ara", {"sorgu": "kira tespit", "mahkeme": ["yargitay"], "adet": 40, **ek})
        self.assertFalse(r["isError"], r["content"][0]["text"][:300])
        return json.loads(r["content"][0]["text"]), self.saat.simdi() - bas

    def aramalar(self, bt):
        return [d["phrase"] for url, d in bt.cagrilar if url.endswith("/searchDocuments")]

    def test_ayri_cagri_ana_arama_onbellekten(self):
        a, bt = self.kur_mcp()
        self.cagir(a)
        once = len(self.aramalar(bt))
        y, _ = self.cagir(a, karsi_gorus=True)
        yeni = self.aramalar(bt)[once:]
        self.assertTrue(yeni)
        self.assertTrue(all("redd" in q or "bozul" in q for q in yeni), yeni)     # ana arama yinelenmedi
        karsi = y["arama"]["karsi_gorus"]
        self.assertEqual(karsi["ana_arama"]["kaynak"], "önbellek")
        self.assertEqual(karsi["tekrar_notu"], "3 karar ana listede de var, tekrar edilmedi")
        self.assertTrue(all(k["karsi_gorus"] for k in y["kartlar"]))

    def test_blok_sayilari_kademe_satirlariyla_tutarli_ve_ilk_sayfada(self):
        a, _ = self.kur_mcp()
        self.cagir(a)
        y, _ = self.cagir(a, karsi_gorus=True)
        karsi, ozet = y["arama"]["karsi_gorus"], y["arama"]["ozet"]
        for sinif in ("ALAKALI", "KISMEN", DOGRULANMADI):
            satirlar = sum(g[sinif] for g in ozet["kademeler"] if g["karsi_gorus"])
            self.assertEqual(karsi["siniflar"][sinif], satirlar, sinif)
            self.assertEqual(ozet["siniflar"][sinif], satirlar, sinif)
        self.assertEqual([g for g in ozet["kademeler"] if not g["karsi_gorus"]], [])
        self.assertGreater(karsi["siniflar"][ALAKALI], 0)
        self.assertEqual(y["cikti"]["sayfa"], 1)
        self.assertTrue(any(k["alaka_sinifi"] == ALAKALI for k in y["kartlar"]))

    def test_ana_kayit_yoksa_kisa_ana_arama_ve_toplam_sure(self):
        a, _ = self.kur_mcp()
        y, gecen = self.cagir(a, karsi_gorus=True)
        karsi = y["arama"]["karsi_gorus"]
        self.assertIn("kısa ana arama (en çok 25 sn)", karsi["ana_arama"]["kaynak"])
        self.assertNotEqual(karsi["durum"], "ARANMADI")
        self.assertGreater(karsi["sonuc"], 0)
        self.assertLessEqual(gecen, 45 + 4)        # en çok bir Bedesten aralığı (ag.KAYNAK_ARALIGI 4 sn) taşma
        self.assertAlmostEqual(y["arama"]["sure_sn"], gecen, delta=0.1)

    def test_kisa_butcede_karsi_gorus_yine_aranir(self):
        a, _ = self.kur_mcp()
        y, gecen = self.cagir(a, karsi_gorus=True, sure_butcesi=9)
        self.assertIn("en çok 5 sn", y["arama"]["karsi_gorus"]["ana_arama"]["kaynak"])
        self.assertNotEqual(y["arama"]["karsi_gorus"]["durum"], "ARANMADI")
        self.assertGreater(y["arama"]["karsi_gorus"]["sonuc"], 0)
        self.assertLessEqual(gecen, 9 + 4)         # en çok bir Bedesten aralığı (4 sn) taşma

    def test_karsi_gorus_metin_hakkini_ana_listedekilere_harcamaz(self):
        a, bt = self.kur_mcp()
        self.cagir(a)
        once = len(bt.getirilen)
        y, _ = self.cagir(a, karsi_gorus=True)
        yeni = bt.getirilen[once:]
        self.assertTrue(yeni)
        self.assertTrue(all(k.startswith("z") for k in yeni), yeni)       # ana listede olan (k*) istenmedi
        self.assertEqual(y["arama"]["karsi_gorus"]["tekrar_notu"], "3 karar ana listede de var, tekrar edilmedi")
        y2, _ = self.cagir(a, karsi_gorus=True, devam=True)
        self.assertEqual(y2["arama"]["karsi_gorus"]["tekrar_notu"], "3 karar ana listede de var, tekrar edilmedi")

    def test_karsi_gorus_devam_ile_surer(self):
        a, bt = self.kur_mcp()
        self.cagir(a)
        y1, _ = self.cagir(a, karsi_gorus=True)
        self.assertIn("karsi_gorus=true ile birlikte", y1["arama"]["kismi"]["not"])
        once = len(self.aramalar(bt))
        y2, _ = self.cagir(a, karsi_gorus=True, devam=True)
        self.assertEqual(len(self.aramalar(bt)), once)                   # yeni arama yok
        self.assertGreater(y2["arama"]["karsi_gorus"]["siniflar"][ALAKALI],
                           y1["arama"]["karsi_gorus"]["siniflar"][ALAKALI])

    def test_sure_ust_siniri_50(self):
        a, _ = self.kur_mcp(n=3, m=2)
        for istenen in (120, 0, 100000):
            y, _ = self.cagir(a, sure_butcesi=istenen)
            satir = y["arama"]["ozet"]["sure_satiri"]
            self.assertIn("bütçe 50 sn; üst sınır 50 sn", satir)
            self.assertIn("indirildi", satir)
        y, _ = self.cagir(a)
        self.assertIn("bütçe 45 sn; üst sınır 50 sn", y["arama"]["ozet"]["sure_satiri"])
        self.assertNotIn("indirildi", y["arama"]["ozet"]["sure_satiri"])
        self.assertIsInstance(y["arama"]["sure_sn"], float)
        sema = {t["name"]: t for t in a.tanimlar()}["karar_ara"]["inputSchema"]["properties"]["sure_butcesi"]
        self.assertNotIn("maximum", sema)
        self.assertIn("üst sınır 50 sn", sema["description"])

    def test_oku_sure_dolunca_yeni_metin_istemez(self):
        a, bt = self.kur_mcp()
        y, gecen = self.cagir(a, sure_butcesi=3, oku=5)
        self.assertLessEqual(gecen, 3 + 2)

    def test_sayfa_2_devam_sayacini_artirmaz(self):
        liste, metinler = liste_kur(40)
        bt = Yonlendirici(liste=liste, metinler=metinler)
        ki = self.kur(bedesten=bt)
        ki.ara("kira tespit", mahkeme=["yargitay"], adet=40)
        s = ki.ara("kira tespit", mahkeme=["yargitay"], adet=40, devam=True, yeni_metin=False)
        self.assertEqual(s.alaka["cagri"], 1)
        s = ki.ara("kira tespit", mahkeme=["yargitay"], adet=40, devam=True)
        self.assertEqual((s.alaka["cagri"], s.alaka["metin_denetimi"][0]["toplam_okunan"]), (2, 20))


if __name__ == "__main__":
    unittest.main()
