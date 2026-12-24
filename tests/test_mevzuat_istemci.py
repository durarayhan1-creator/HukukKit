"""mevzuat/istemci.py, kart.py ve karışık atıf listesi testleri: ağsız; sahte taşıyıcı ve sahte saat. YALNIZ UYDURMA VERİ."""
import _yol  # noqa: F401

import json
import tempfile
import unittest
from pathlib import Path

from hukukkit.hatalar import AgHatasi, CozumHatasi, ErisimSiniriHatasi, KaynakHatasi, SorguReddedildi
from hukukkit.karar.atif import BASLIK_EK, atif_listesi, kart_sozlukten
from hukukkit.karar.onbellek import Onbellek
from hukukkit.karar.tipler import Durum, Kart, Kunye
from hukukkit.mevzuat import istemci as ist
from hukukkit.mevzuat.istemci import MevzuatIstemcisi, sade, tur_kodu
from hukukkit.mevzuat.kart import ESKI_ANAHTARLAR, MevzuatKarti, kart_uret
from hukukkit.mevzuat.tipler import PDF_NOTU, RG_ANA_SAYFA, Kimlik

HTML = (_yol.FIXTURES / "mevzuat" / "sentetik-kanun.html").read_bytes()
KIMLIK = Kimlik(1, 5, 9999)



def iki_zaman_asimi(ileti="ağ hatası: zaman aşımı"):
    """Zaman aşımı + yeniden denemenin zaman aşımı (ag.Erisim zaman aşımında bir kez yeniden dener)."""
    return (AgHatasi(ileti), AgHatasi(ileti))

class Saat:
    def __init__(self):
        self.t, self.uykular = 1_000_000.0, []

    def simdi(self):
        return self.t

    def uyu(self, sn):
        self.uykular.append(sn)
        self.t += sn


class Tasiyici:
    def __init__(self, *yanitlar):
        self.yanitlar, self.cagrilar = list(yanitlar), []

    def __call__(self, yontem, url, govde, basliklar, zaman_asimi):
        self.cagrilar.append((yontem, url, govde, dict(basliklar)))
        if not self.yanitlar:
            raise AssertionError("beklenmeyen istek: hazır yanıt kalmadı")
        y = self.yanitlar.pop(0)
        if isinstance(y, BaseException):
            raise y
        return y


def metin_yaniti(html=HTML):
    return 200, {"Content-Type": "text/html; charset=utf-8"}, html


def arama_yaniti(*kayitlar, toplam=None):
    veri = {"draw": 1, "recordsTotal": 99, "recordsFiltered": len(kayitlar) if toplam is None else toplam, "data": list(kayitlar)}
    return 200, {"Content-Type": "application/json; charset=utf-8"}, json.dumps(veri, ensure_ascii=False).encode("utf-8")


def kayit(ad="DENEME USULÜ KANUNU", no=9999, tur=1, tertip=5, rg="03.02.2099"):
    return {"mevzuatNo": str(no), "mevzuatTur": tur, "mevzuatTertip": str(tertip), "mevzuatTurEnumString": "Kanun",
            "mevAdi": ad.replace("USULÜ", "<span class='vurgu'>USULÜ</span>"), "kabulTarih": "01.02.2099",
            "resmiGazeteTarihi": rg, "resmiGazeteSayisi": "99999", "url": "mevzuat?MevzuatNo=9999", "pdfUrl": None}


RG_200 = (200, {"Content-Type": "application/pdf"}, b"")
RG_404 = (404, {"Content-Type": "text/html"}, b"")
RG_GUNLUK = "https://www.resmigazete.gov.tr/eskiler/2099/02/20990203.htm"
HATA_302 = (302, {"Location": "/Anasayfa/Error?code=00000000-0000-0000-0000-000000000000"}, b"")


class Taban(unittest.TestCase):
    def setUp(self):
        g = tempfile.TemporaryDirectory()
        self.addCleanup(g.cleanup)
        self.kok, self.saat = Path(g.name) / "o", Saat()

    def kur(self, *yanitlar, onbellek=True, **ek):
        t = Tasiyici(*yanitlar)
        depo = Onbellek(self.kok, saat=self.saat.simdi) if onbellek else None
        return MevzuatIstemcisi(depo, tasiyici=t, saat=self.saat.simdi, uyu=self.saat.uyu, **ek), t


class Arama(Taban):
    def test_govde_basliklar_ve_kayit(self):
        i, t = self.kur(arama_yaniti(kayit()))
        s = i.arama("  deneme   usulü ", "kanun", 5)
        yontem, url, govde, b = t.cagrilar[0]
        self.assertEqual((yontem, url), ("POST", "https://www.mevzuat.gov.tr/anasayfa/MevzuatDatatable"))
        self.assertEqual(json.loads(govde), {"draw": 1, "start": 0, "length": 5, "parameters": {
            "AranacakIfade": "deneme usulü", "AranacakYer": "Baslik", "TamCumle": False, "MevzuatTur": 1, "GenelArama": False}})
        self.assertTrue(b["User-Agent"].startswith("hukukkit/"))
        self.assertEqual(b["Accept-Encoding"], "identity")
        self.assertNotIn("Cookie", b)
        self.assertNotIn("AdaletApplicationName", b)
        k = s.kayitlar[0]
        self.assertEqual((k.kimlik, k.ad, k.rg_tarihi), ("1.5.9999", "DENEME USULÜ KANUNU", "03.02.2099"))
        self.assertTrue(i.arama("deneme usulü", "kanun", 5).onbellekten)
        self.assertEqual(len(t.cagrilar), 1)

    def test_tur_kodlari(self):
        self.assertEqual([tur_kodu(x) for x in (None, "kanun", "teblig", "yonetmelik", "cb_karari", "21", 3)], [0, 1, 9, 7, 20, 21, 3])
        for kotu in ("khk", "tüzük", -1, 1000, True):
            with self.assertRaises(SorguReddedildi):
                tur_kodu(kotu)

    def test_bos_sorgu_reddedilir(self):
        i, t = self.kur()
        for kotu in ("", "   ", None):
            with self.assertRaises(SorguReddedildi):
                i.arama(kotu)
        with self.assertRaises(SorguReddedildi):
            i.arama("deneme", adet=51)
        self.assertEqual(t.cagrilar, [])

    def test_basarisiz_govde_kaynak_hatasi_engelsiz(self):
        govde = (200, {"Content-Type": "application/json"}, b'{"Success": false, "Message": "uydurma hata"}')
        i, t = self.kur(govde, (200, {"Content-Type": "text/plain"}, "Sistemsel hata oluştu".encode()), arama_yaniti())
        with self.assertRaises(KaynakHatasi):
            i.arama("deneme")
        with self.assertRaises(KaynakHatasi):
            i.arama("deneme2")
        self.assertEqual(i.arama("deneme3").kayitlar, ())
        self.assertEqual(len(t.cagrilar), 3)

    def test_engel_yineleme_yok(self):
        for yanit, neden in (((429, {"Retry-After": "1200"}, b""), "çok fazla istek"), ((403, {}, b""), "erişim reddedildi"),
                             ((302, {"Location": "x"}, b""), "yönlendirme"),
                             ((200, {"Content-Type": "text/html"}, b"<html>captcha</html>"), "HTML yanıt")):
            with self.subTest(neden=neden), tempfile.TemporaryDirectory() as g:
                self.kok = Path(g) / "o"
                yanitlar = (yanit, yanit) if yanit[0] == 429 else (yanit,)  # 429: Erisim bir kez bekleyip yineler (ikinci yanıt da 429)
                i, t = self.kur(*yanitlar)
                with self.assertRaises(ErisimSiniriHatasi) as c:
                    i.arama("deneme")
                self.assertIn(neden, c.exception.neden)
                with self.assertRaises(ErisimSiniriHatasi):
                    i.belge(KIMLIK)                          # kaynak kapalı: ağa gidilmez
                self.assertEqual(len(t.cagrilar), len(yanitlar))
                self.assertTrue((self.kok / "durum" / "mevzuat_engel.json").exists())

    def test_hiz_siniri(self):
        i, _ = self.kur(arama_yaniti(), arama_yaniti())
        i.arama("bir")
        i.arama("iki")
        self.assertEqual(self.saat.uykular, [1.0])
        self.assertTrue((self.kok / "durum" / "mevzuat_son_istek.json").exists())


class Cozum(Taban):
    def test_kimlik_dogrudan_istek_yok(self):
        i, t = self.kur()
        self.assertEqual(i.coz("1.5.9999"), (KIMLIK, {"yol": "kimlik"}))
        self.assertEqual(t.cagrilar, [])

    def test_ad_tam_eslesme_ve_onbellek(self):
        i, t = self.kur(arama_yaniti(kayit("DENEME USULÜ KANUNU HAKKINDA YÖNETMELİK", 1, 7, 5), kayit()))
        kimlik, bilgi = i.coz("Deneme Usulü Kanunu")
        self.assertEqual((kimlik, bilgi["yol"], bilgi["kayit"]["rg_tarihi"]), (KIMLIK, "ad", "03.02.2099"))
        i2, t2 = self.kur()
        self.assertEqual(i2.coz("deneme  usulü kanunu")[0], KIMLIK)       # ad -> kimlik önbelleği
        self.assertEqual(t2.cagrilar, [])

    def test_ayni_adli_kayitlar_belirsiz(self):
        i, _ = self.kur(arama_yaniti(kayit("UYDURMA TARİFE", 1, 9, 5, "01.01.2099"), kayit("UYDURMA TARİFE", 2, 9, 5, "01.01.2098")))
        with self.assertRaises(CozumHatasi) as c:
            i.coz("Uydurma Tarife", "teblig")
        self.assertIn("otomatik seçim yapılmaz", str(c.exception))
        self.assertEqual([a[0] for a in c.exception.adaylar], ["9.5.1", "9.5.2"])

    def test_bulunamayan_ad(self):
        i, _ = self.kur(arama_yaniti(kayit("BAŞKA KANUN", 1)))
        with self.assertRaises(CozumHatasi) as c:
            i.coz("Olmayan Kanun")
        self.assertIn("Bilinmeyen kanun", str(c.exception))

    def test_numara_sayfadaki_numarayla_dogrulanir(self):
        i, t = self.kur(metin_yaniti())
        s = i.madde_getir("9999", "2")
        self.assertEqual((s.kimlik, s.madde.baslik), (KIMLIK, "Tanımlar"))
        self.assertIn("MevzuatTur=1&MevzuatNo=9999&MevzuatTertip=5", t.cagrilar[0][1])
        i2, t2 = self.kur(metin_yaniti(), HATA_302, HATA_302, onbellek=False)
        with self.assertRaises(CozumHatasi) as c:
            i2.madde_getir("9998", "2")                        # sayfadaki numara 9999: tutmaz, sonraki tertipler yok
        self.assertEqual([u.rsplit("=", 1)[1] for _, u, _, _ in t2.cagrilar], ["5", "3", "4"])
        self.assertIn("sayfadaki kanun numarası 9999", str(c.exception))
        self.assertIn("1.3.9998: bu tertipte yok", str(c.exception))
        self.assertFalse((self.kok / "durum" / "mevzuat_engel.json").exists())

    def test_numara_kanun_disi_turde_reddedilir(self):
        i, _ = self.kur()
        with self.assertRaises(SorguReddedildi):
            i.coz("9999", "teblig")

    def test_ascii_disi_rakam_numara_sayilmaz_cokme_yok(self):
        i, t = self.kur()
        for kotu in ("9999\u00b2", "\u0669\u0669\u0669\u0669", "\uff19\uff19\uff19\uff19", "1.5.\u0669\u0669",
                     "Deneme \u0669 Kanunu"):
            with self.subTest(kotu=kotu), self.assertRaises(SorguReddedildi) as c:
                i.coz(kotu)
            self.assertIn("ASCII", str(c.exception))
        self.assertEqual(t.cagrilar, [])

    def test_sade(self):
        self.assertEqual(sade("Deneme  <span>USULÜ</span> Kanunu."), "deneme usulü kanunu")
        self.assertEqual(sade("DENEME USULÜ KANUNU[1]"), sade("Deneme Usulü Kanunu"))      # dipnot işareti adı bozmaz


class MetinVeMadde(Taban):
    def test_madde_getir_ve_onbellek(self):
        i, t = self.kur(metin_yaniti())
        s = i.madde_getir(KIMLIK, "2")
        self.assertEqual(t.cagrilar[0][0], "GET")
        self.assertEqual((s.islenemeyen_var, s.onbellekten), (True, False))
        self.assertTrue(s.metin.startswith("MADDE 2– (1)"))
        self.assertIsNone(i.madde_getir(KIMLIK, "77").madde)        # aynı nesne: bellekten, istek yok
        self.assertEqual(len(t.cagrilar), 1)
        i2, t2 = self.kur()
        self.assertTrue(i2.madde_getir(KIMLIK, "1").onbellekten)
        self.assertEqual(t2.cagrilar, [])

    def test_maddesiz_sayfa_onbellege_yazilmaz(self):
        i, t = self.kur(metin_yaniti(b"<p>bos</p>"), (404, {}, b""))
        s = i.madde_getir(KIMLIK, "1")
        self.assertIsNone(s.madde)
        self.assertEqual(s.yol, "HTML")
        self.assertEqual([c[1].rsplit("/", 1)[-1] for c in t.cagrilar][1], "1.5.9999.pdf")   # PDF yedeği denendi
        self.assertFalse((self.kok / "mevzuatmetin").exists())

    def test_kisa_captcha_sayfasi_engel(self):
        i, _ = self.kur(metin_yaniti(b"<html>Please complete the captcha</html>"))
        with self.assertRaises(ErisimSiniriHatasi):
            i.belge(KIMLIK)

    def test_gecersiz_madde_istek_atmaz(self):
        i, t = self.kur()
        with self.assertRaises(SorguReddedildi):
            i.madde_getir(KIMLIK, "abc")
        self.assertEqual(t.cagrilar, [])

class KartTestleri(Taban):
    def test_okundu_kart_alanlari(self):
        i, t = self.kur(metin_yaniti(), RG_200)
        k = kart_uret(i, "1.5.9999", "2", rg_denetle=True)
        self.assertEqual((k.durum, k.yol), (Durum.OKUNDU, "HTML"))
        self.assertEqual((k.madde, k.madde_etiketi, k.kenar_basligi, k.kanun_no), ("m.2", "MADDE 2", "Tanımlar", "9999"))
        self.assertTrue(k.aym_iptal and k.islenemeyen_uyarisi and not k.yururluk_durdurma)
        self.assertTrue(k.metin.startswith("MADDE 2– (1)"))
        self.assertEqual(k.sayfa_linki, "https://www.mevzuat.gov.tr/mevzuat?MevzuatNo=9999&MevzuatTur=1&MevzuatTertip=5")
        self.assertEqual(k.pdf_linki, "https://www.mevzuat.gov.tr/MevzuatMetin/1.5.9999.pdf")
        self.assertEqual(k.rg_linki, RG_GUNLUK)
        self.assertNotIn("aciklama", k.sozluk())                       # sabit NOT/açıklama alanı yok
        self.assertEqual(k.atif, "DENEME USULÜ KANUNU (9999 sayılı) m.2")
        self.assertEqual([(c[0], c[1].split("/")[2]) for c in t.cagrilar],
                         [("GET", "www.mevzuat.gov.tr"), ("HEAD", "www.resmigazete.gov.tr")])
        self.assertEqual(t.cagrilar[1][1], RG_GUNLUK)
        d = k.sozluk()
        self.assertEqual(d["tur"], "mevzuat")
        self.assertEqual(d["metin"], k.metin)
        for eski in ESKI_ANAHTARLAR:
            self.assertNotIn(eski, d)
            self.assertFalse(hasattr(k, eski))
        self.assertEqual(MevzuatKarti.sozlukten(json.loads(json.dumps(d))), k)

    def test_eski_sozlukteki_guncellik_anahtarlari_yok_sayilir(self):
        i, _ = self.kur(metin_yaniti())
        k = kart_uret(i, "1.5.9999", "2")
        eski = dict(k.sozluk(), guncellik="DOĞRULANDI", guncellik_nedeni="eski", guncellik_dayanaklari=["x"])
        del eski["yol"], eski["rg_linki"], eski["rg_notu"], eski["uyarilar"]
        k2 = MevzuatKarti.sozlukten(eski)
        self.assertEqual((k2.durum, k2.yol, k2.rg_linki), (Durum.OKUNDU, "HTML", None))
        self.assertEqual(k2.sozluk().keys() & set(ESKI_ANAHTARLAR), set())
        with self.assertRaises(ValueError):
            MevzuatKarti.sozlukten(dict(k.sozluk(), yol="FTP"))

    def test_rg_gunluk_yoksa_ana_sayfa_ve_onbellek(self):
        i, t = self.kur(metin_yaniti(), RG_404)
        k = kart_uret(i, "1.5.9999", "1", rg_denetle=True)
        self.assertEqual(k.rg_linki, RG_ANA_SAYFA)
        self.assertIn("HTTP 404", k.rg_notu)
        self.assertEqual(kart_uret(i, "1.5.9999", "2", rg_denetle=True).rg_linki, RG_ANA_SAYFA)   # bellekten: yeni istek yok
        self.assertEqual(len(t.cagrilar), 2)
        self.assertFalse((self.kok / "durum" / "resmigazete_engel.json").exists())
        i2, t2 = self.kur()
        self.assertEqual(i2.rg_linki("3/2/2099", denetle=True)[0], RG_ANA_SAYFA)       # önbellekten
        self.assertEqual(i2.rg_linki("3/2/2099")[0], RG_GUNLUK)          # denetimsiz: künyeden, istek yok
        self.assertEqual(t2.cagrilar, [])
        self.assertEqual(i2.rg_linki(None)[0], RG_ANA_SAYFA)
        self.assertEqual(i2.rg_linki("31/2/2099")[0], RG_ANA_SAYFA)       # geçersiz tarih: istek yok
        self.assertEqual(t2.cagrilar, [])

    def test_rg_engeli_karti_dusurmez(self):
        i, _ = self.kur(metin_yaniti(), (403, {}, b""))
        k = kart_uret(i, "1.5.9999", "1", rg_denetle=True)
        self.assertEqual((k.durum, k.rg_linki), (Durum.OKUNDU, RG_GUNLUK))      # adres künyeden; denetim notta
        self.assertIn("denetlenemedi", k.rg_notu)
        self.assertTrue((self.kok / "durum" / "resmigazete_engel.json").exists())
        self.assertFalse((self.kok / "durum" / "mevzuat_engel.json").exists())   # kaynaklar ayrı

    def test_rg_yok_istek_atmaz(self):
        i, t = self.kur(metin_yaniti())
        k = kart_uret(i, "1.5.9999", "1", rg=False)
        self.assertEqual((k.rg_linki, len(t.cagrilar)), (RG_ANA_SAYFA, 1))

    def test_madde_yoksa_yalniz_kunye(self):
        i, t = self.kur(metin_yaniti(), RG_200)
        k = kart_uret(i, "1.5.9999", "88", rg_denetle=True)
        self.assertEqual(k.durum, Durum.YALNIZ_KUNYE)
        self.assertIn("MADDE 88 metinde bulunamadı", k.durum_nedeni)
        self.assertEqual(len(t.cagrilar), 2)                            # metin + RG HEAD
        self.assertIsNone(k.metin)

    def test_kimlik_tutarsizsa_yalniz_kunye(self):
        i, _ = self.kur(metin_yaniti())
        k = kart_uret(i, "1.5.9998", "2")                               # sayfa 9999 diyor
        self.assertEqual(k.durum, Durum.YALNIZ_KUNYE)
        self.assertIn("uyuşmuyor", k.durum_nedeni)
        self.assertIsNone(k.metin)                                      # doğrulanmayan metin karta girmez

    def test_kanun_disi_kimlik_dogrulanamaz(self):
        i, _ = self.kur(metin_yaniti(b"<p><b>UYDURMA TEBLIG</b></p><p><b>MADDE 1-</b> (1) x.</p>"))
        self.assertEqual(kart_uret(i, "9.5.1", "1", rg=False).durum, Durum.YALNIZ_KUNYE)

    def test_ad_ile_rg_tarihi(self):
        i, _ = self.kur(arama_yaniti(kayit()), metin_yaniti(), RG_200)
        k = kart_uret(i, "Deneme Usulü Kanunu", "1")
        self.assertEqual((k.durum, k.rg_tarihi, k.rg_linki), (Durum.OKUNDU, "3/2/2099", RG_GUNLUK))

    def test_erisilemedi(self):
        i, t = self.kur(*iki_zaman_asimi("ağ hatası: zaman aşımı"), *iki_zaman_asimi("ağ hatası: zaman aşımı"))
        k = kart_uret(i, "1.5.9999", "2")
        self.assertEqual((k.durum, k.kimlik, k.rg_linki), (Durum.ERISILEMEDI, "1.5.9999", RG_ANA_SAYFA))
        self.assertIn("PDF yedeği de alınamadı", k.durum_nedeni)
        self.assertEqual([c[1].rsplit("/", 1)[-1].split("?")[0] for c in t.cagrilar], ["MevzuatFihristDetayIframe"] * 2 + ["1.5.9999.pdf"] * 2)

    def test_cozum_hatasi_yukselir(self):
        i, _ = self.kur(arama_yaniti())
        with self.assertRaises(CozumHatasi):
            kart_uret(i, "Olmayan Kanun", "1")


class KarisikAtif(Taban):
    def test_karar_ve_mevzuat_tek_listede(self):
        i, _ = self.kur(metin_yaniti())
        m_kart = kart_uret(i, "1.5.9999", "2")
        m_yok = kart_uret(i, "1.5.9999", "88")
        karar = Kart(Kunye("3. Hukuk Dairesi", "2099/1", "2099/2", "01.02.2099", "yargitay"), Durum.OKUNDU, "tam metin",
                     "2099-01-01T00:00:00Z", kimlik="k1", resmi_link="https://mevzuat.adalet.gov.tr/ictihat/k1")
        liste = atif_listesi([karar, m_kart, m_yok, m_kart])
        satirlar = liste.kaynak_linkleri.split("\n")
        self.assertEqual(len(satirlar), 4)                              # başlık + 3 (yinelenen mevzuat kartı atlanır)
        self.assertTrue(satirlar[1].startswith("- Yargıtay 3. HD"))
        self.assertEqual(satirlar[2], "- DENEME USULÜ KANUNU (9999 sayılı) m.2 — "
                         "https://www.mevzuat.gov.tr/mevzuat?MevzuatNo=9999&MevzuatTur=1&MevzuatTertip=5 · PDF: "
                         "https://www.mevzuat.gov.tr/MevzuatMetin/1.5.9999.pdf (PDF'te \"MADDE 2\" arayın) · RG: "
                         f"{RG_GUNLUK} (AYM iptal notu var; işlenemeyen hükümler uyarısı)")
        self.assertNotIn("güncellik", liste.kaynak_linkleri)
        self.assertIn("durum: YALNIZ_KÜNYE; bkz. EK", satirlar[3])
        self.assertEqual(liste.ek.split("\n")[0], BASLIK_EK)
        self.assertIn("m.88 — durum: YALNIZ_KÜNYE", liste.ek)

    def test_json_turune_gore_kart(self):
        i, _ = self.kur(metin_yaniti(), RG_200)
        m = kart_uret(i, "1.5.9999", "2")
        karar = Kart(Kunye(None, "2099/1", None, None), Durum.YALNIZ_KUNYE, "x", "z", kimlik="k1")
        self.assertEqual(kart_sozlukten(m.sozluk()), m)
        self.assertEqual(kart_sozlukten(karar.sozluk()), karar)
        eski = karar.sozluk()
        del eski["tur"]
        self.assertEqual(kart_sozlukten(eski), karar)                   # eski karar çıktıları da okunur
        with self.assertRaises(ValueError):
            kart_sozlukten({"tur": "baska"})
        with self.assertRaises(TypeError):
            atif_listesi([object()])


class Sabitler(unittest.TestCase):
    def test_kullanici_araci(self):
        from hukukkit import ag
        self.assertIn("mevzuat istemcisi", ist.USER_AGENT)
        self.assertEqual(ist.USER_AGENT, ag.kullanici_araci("mevzuat istemcisi"))
        self.assertNotIn("mozilla", ist.USER_AGENT.lower())
        self.assertEqual(ist.ARAMA_UCU, "https://www.mevzuat.gov.tr/anasayfa/MevzuatDatatable")


if __name__ == "__main__":
    unittest.main()
