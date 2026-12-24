"""UYAP Emsal ve Danıştay Karar Arama (emsal.py; Bedesten emsal-karar ucu), yapısal CAPTCHA algılaması (captcha.py) ve
birleşik arama (arama.py) testleri. Ağsız: sahte taşıyıcı ve sahte saat. Bütün kayıtlar uydurmadır (yıl 2099)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _yol  # noqa: E402,F401  (ilk iş: src yolu, ayar yalıtımı, ağ engeli)

import datetime
import os  # noqa: E402
import json  # noqa: E402
import tempfile  # noqa: E402
import unittest  # noqa: E402
from unittest import mock  # noqa: E402

from test_karar_istemci import SahteSaat, SahteTasiyici, arama_yaniti, oge  # noqa: E402

from hukukkit import ag  # noqa: E402
from hukukkit.karar import captcha  # noqa: E402
from hukukkit.karar.arama import ek_satirlari, istemci_kur, rrf_birlestir  # noqa: E402
from hukukkit.karar.emsal import DanistayIstemcisi, EmsalIstemcisi, kelime_listeleri  # noqa: E402
from hukukkit.karar.istemci import BedestenIstemcisi  # noqa: E402
from hukukkit.karar.hatalar import ErisimSiniriHatasi, SorguReddedildi  # noqa: E402
from hukukkit.karar.hizmet import kart_getir, kartlar_uret  # noqa: E402
from hukukkit.karar.istemci import kaynaklari_coz  # noqa: E402
from hukukkit.karar.onbellek import Onbellek  # noqa: E402
from hukukkit.karar.tipler import KAYNAK_DANISTAY, KAYNAK_EMSAL, Durum, Kart, MAHKEME_KODLARI, resmi_link  # noqa: E402

_BUGUN = mock.patch("hukukkit.karar.kart.bugun", return_value=datetime.date(2100, 1, 1))


_TEK_PENCERE = mock.patch.dict(os.environ, {"HUKUKKIT_PENCERE_SAYISI": "1"})


def setUpModule():
    _BUGUN.start()
    _TEK_PENCERE.start()          # bu modül pencere dışı davranışı sınar; pencereli arama: test_karar_pencere


def tearDownModule():
    _TEK_PENCERE.stop()
    _BUGUN.stop()


def karar_html(mahkeme="Uydurma Bölge Adliye Mahkemesi 3. Hukuk Dairesi", esas="2099/10", karar="2099/20",
               tarih="05.03.2099"):
    return (f"<html><body><h3>T.C. {mahkeme}</h3><p>ESAS NO: {esas}</p><p>KARAR NO: {karar}</p>"
            "<p>" + "Bu metin test için uydurulmuş bir karar metnidir; kira tespiti uyuşmazlığına ilişkin genel bir "
            "değerlendirme içerir. " * 4 + f"</p><p>Karar tarihi: {tarih}</p></body></html>")


class Taban(unittest.TestCase):
    def setUp(self):
        g = tempfile.TemporaryDirectory()
        self.addCleanup(g.cleanup)
        self.kok = Path(g.name) / "o"
        self.saat = SahteSaat()


# ------------------------------------------------------------------ CAPTCHA
class Captcha(unittest.TestCase):
    def test_yapisal_izler(self):
        for sayfa in ('<div class="g-recaptcha" data-sitekey="x"></div>', "<div class='h-captcha'></div>",
                      '<div class=cf-turnstile></div>', '<span data-sitekey="abc"></span>',
                      "<script>grecaptcha.render('k', {})</script>", "<script>grecaptcha . execute(1)</script>",
                      '<p id="isDisplayCaptcha" class="d-none">true</p>', '{"detailMessage": "reCaptchaTimeout"}',
                      '{"metadata": {"FMTE": "DisplayCaptcha"}}', '<div class="kutu captcha"></div>'):
            with self.subTest(sayfa=sayfa):
                self.assertTrue(captcha.captcha_izi_var(sayfa))

    def test_yalniz_sozcuk_engel_degil(self):
        for sayfa in ("<p>recaptcha</p>", '<script src="https://www.google.com/recaptcha/api.js"></script>',
                      "<script>var a='Ben robot değilim reCaptchaTimeout'; grecaptcha.reset();</script>",
                      '<p id="isDisplayCaptcha" class="d-none">false</p>', '<div data-class="g-recaptcha"></div>',
                      "<p>Karar metninde captcha ve reCAPTCHA sözcükleri geçer.</p>", ""):
            with self.subTest(sayfa=sayfa):
                self.assertFalse(captcha.captcha_izi_var(sayfa))

    def test_json(self):
        self.assertTrue(captcha.captcha_json_mi('{"isDisplayCaptcha": true}'))
        self.assertTrue(captcha.captcha_json_mi('{"isDisplayCaptcha": "true"}'))
        self.assertTrue(captcha.captcha_json_mi('{"metadata": {"FMTE": "X DisplayCaptcha"}}'))
        self.assertFalse(captcha.captcha_json_mi('{"isDisplayCaptcha": false, "arananKelime": "captcha recaptcha"}'))
        self.assertFalse(captcha.captcha_json_mi('{"data": "recaptcha"}'))


# ------------------------------------------------------------------ UYAP Emsal ve Danıştay Karar Arama (Bedesten emsal-karar)
def emsal_oge(kimlik, tur="ISTINAFHUKUK", daire="Uydurma Bölge Adliye Mahkemesi 3. Hukuk Dairesi", tarih="05.03.2099", **ek):
    return oge(kimlik, tarih=tarih, tur=tur, daire=daire, **ek)


class Siteler(Taban):
    def kur_b(self, *yanitlar, onbellek=True):
        t = SahteTasiyici(*yanitlar)
        depo = Onbellek(self.kok, saat=self.saat.simdi) if onbellek else None
        return BedestenIstemcisi(depo, tasiyici=t, saat=self.saat.simdi, uyu=self.saat.uyu), t

    def test_kelime_listeleri(self):
        # Tırnaklı ifade tırnağıyla tek öğe (tırnaksız çok sözcüklü öğe süzgeçsiz)
        self.assertEqual(kelime_listeleri('+imar +"plan iptali" -tazminat'),
                         {"andKelimeler": ["imar", '"plan iptali"'], "orKelimeler": [], "notKelimeler": ["tazminat"]})
        self.assertEqual(kelime_listeleri('"kira tespit davası"')["orKelimeler"], ['"kira tespit davası"'])
        self.assertEqual(kelime_listeleri('+"kira  tespit davası"')["andKelimeler"], ['"kira tespit davası"'])
        self.assertEqual(kelime_listeleri('-"kira artışı" +kira')["notKelimeler"], ['"kira artışı"'])
        self.assertEqual(kelime_listeleri('+"" +kira')["andKelimeler"], ["kira"])
        for sorgu in ("+kira +tespit +davası", "kira tespit davası", '"kira tespit" davası', "imar AND plan"):
            for liste in kelime_listeleri(sorgu).values():
                for oge in liste:
                    self.assertTrue(" " not in oge or (oge.startswith('"') and oge.endswith('"')), (sorgu, oge))
        self.assertEqual(kelime_listeleri("imar plan")["orKelimeler"], ["imar", "plan"])
        self.assertEqual(kelime_listeleri("imar AND plan NOT tazminat"),
                         {"andKelimeler": ["imar", "plan"], "orKelimeler": [], "notKelimeler": ["tazminat"]})
        self.assertEqual(kelime_listeleri("imar OR plan")["orKelimeler"], ["imar", "plan"])

    def test_emsal_istek_bicimi_kunye_link(self):
        b, t = self.kur_b(arama_yaniti(emsal_oge("900001", kesinlesmeDurumu="KESİNLEŞTİ"), total=1234))
        e = EmsalIstemcisi(b)
        s = e.arama("+kira +tespit +davası", sayfa_boyu=50)
        url, govde, basliklar = t.cagrilar[0]
        self.assertEqual(url, "https://bedesten.adalet.gov.tr/emsal-karar/getEmsalKarar")
        self.assertEqual(govde, {"data": {"andKelimeler": ["kira", "tespit", "davası"], "orKelimeler": [],
                                          "notKelimeler": [],
                                          "itemTypeList": ["YERELHUKUK", "ISTINAFHUKUK", "KYB", "UYUSMAZLIK"],
                                          "pageSize": 50, "sortFieldKod": 2, "sortDirection": "DESC"}})
        self.assertEqual(basliklar["User-Agent"], ag.kullanici_araci("karar istemcisi"))
        for yasak in ("Referer", "Origin", "Cookie", "X-Requested-With", "AdaletApplicationName"):
            self.assertNotIn(yasak, basliklar)
        (o,) = s.ogeler
        self.assertEqual((o.kimlik, o.mahkeme, o.esas_no, o.karar_tarihi, o.kesinlesme, o.mahkeme_turu, o.kaynak),
                         ("emsal:900001", "Uydurma Bölge Adliye Mahkemesi 3. Hukuk Dairesi", "2099/1", "05.03.2099",
                          "KESİNLEŞTİ", "istinaf", KAYNAK_EMSAL))
        self.assertEqual((s.toplam_bildirilen, s.kaynak), (1234, KAYNAK_EMSAL))
        self.assertEqual(resmi_link(o.kimlik), "https://mevzuat.adalet.gov.tr/ictihat/900001")
        self.assertEqual(b.kunye("emsal:900001").esas_no, "2099/1")

    def test_kaynak_adi_gercek_uc(self):
        self.assertEqual(KAYNAK_EMSAL, "bedesten.adalet.gov.tr/emsal-karar (UYAP Emsal)")
        self.assertEqual(KAYNAK_DANISTAY, "bedesten.adalet.gov.tr/emsal-karar (Danıştay Karar Arama)")
        b, t = self.kur_b(arama_yaniti(emsal_oge("900001")), onbellek=False)
        s = EmsalIstemcisi(b).arama("+kira")
        self.assertTrue(all(u.startswith("https://bedesten.adalet.gov.tr/emsal-karar/") for u, _, _ in t.cagrilar))
        self.assertEqual((s.kaynak, s.ogeler[0].kaynak), (KAYNAK_EMSAL, KAYNAK_EMSAL))

    def test_onbellek_suzulmemis_liste_tarihsiz_arama_eksik_donmez(self):
        b, t = self.kur_b(arama_yaniti(emsal_oge("a1", tarih="01.02.2099"), emsal_oge("a2", tarih="01.02.2098")))
        e = EmsalIstemcisi(b)
        r1 = e.arama("kira", tarih_bas=datetime.date(2099, 1, 1))
        self.assertEqual([o.kimlik for o in r1.ogeler], ["emsal:a1"])
        r2 = e.arama("kira")
        self.assertEqual([o.kimlik for o in r2.ogeler], ["emsal:a1", "emsal:a2"])
        self.assertTrue(r2.onbellekten)
        r3 = e.arama("kira", tarih_bit=datetime.date(2098, 12, 31))
        self.assertEqual([o.kimlik for o in r3.ogeler], ["emsal:a2"])
        self.assertEqual(len(t.cagrilar), 1)                      # tek ağ isteği; sonrakiler önbellekten

    def test_danistay_turu_siralama_sayfa(self):
        b, t = self.kur_b(arama_yaniti(emsal_oge("D77", tur="DANISTAYKARAR", daire="6. Daire")), onbellek=False)
        d = DanistayIstemcisi(b)
        (o,) = d.arama("+imar +planı -tazminat", sayfa=2, sayfa_boyu=20, siralama="tarih").ogeler
        veri = t.cagrilar[0][1]["data"]
        self.assertEqual((veri["itemTypeList"], veri["pageNumber"], veri["sortFieldKod"], veri["sortDirection"]),
                         (["DANISTAYKARAR"], 2, 2, "DESC"))
        self.assertEqual(veri["notKelimeler"], ["tazminat"])
        b2, t2 = self.kur_b(arama_yaniti(), arama_yaniti(), onbellek=False)
        DanistayIstemcisi(b2).arama("+imar", siralama="alaka")
        EmsalIstemcisi(b2).arama('"kira tespit davası"', siralama="alaka_tarih")
        for _, govde, _ in t2.cagrilar:                     # alaka sırası yok: her modda karar tarihi azalan
            self.assertEqual((govde["data"]["sortFieldKod"], govde["data"]["sortDirection"]), (2, "DESC"))
        self.assertEqual(t2.cagrilar[1][1]["data"]["orKelimeler"], ['"kira tespit davası"'])
        self.assertEqual((o.kimlik, o.mahkeme_turu, o.kaynak), ("danistay-ka:D77", "danistay", KAYNAK_DANISTAY))
        self.assertEqual(resmi_link(o.kimlik), "https://mevzuat.adalet.gov.tr/ictihat/D77")
        from hukukkit.karar.kart import kunye_metni
        self.assertTrue(kunye_metni(b.kunye("danistay-ka:D77")).startswith("Danıştay 6. Daire, E. 2099/1"))

    def test_getir_getdoccontent_okundu(self):
        from test_karar_istemci import karar_yaniti
        b, t = self.kur_b(arama_yaniti(emsal_oge("900001")), karar_yaniti(karar_html(esas="2099/1", karar="2099/2")))
        e = EmsalIstemcisi(b)
        (kart,) = kartlar_uret(e, e.arama("+kira"), "kira", oku=1)
        url, govde, _ = t.cagrilar[1]
        self.assertEqual((url, govde), ("https://bedesten.adalet.gov.tr/emsal-karar/getDocContent",
                                        {"data": {"documentId": "900001"}}))
        self.assertEqual(kart.durum, Durum.OKUNDU, kart.durum_nedeni)
        self.assertEqual(kart.kaynak, KAYNAK_EMSAL)
        self.assertNotIn("guncellik", kart.sozluk())

    def test_gecersiz_kimlik_ve_sorgu_istek_atmaz(self):
        b, t = self.kur_b()
        e = EmsalIstemcisi(b)
        for kotu in ("900001", "danistay-ka:1", "emsal:", "emsal:a b", None):
            with self.assertRaises(SorguReddedildi):
                e.getir(kotu)
        for kotu in ("", "...", "x" * 501, "-yalniz"):
            with self.assertRaises(SorguReddedildi):
                e.arama(kotu)
        with self.assertRaises(SorguReddedildi):
            b.getir("emsal:1")                                  # Bedesten genel ucu önekli kimliği almaz
        self.assertEqual(t.cagrilar, [])

    def test_engel_emsal_kanalinda_bedesten_ayri_yineleme_yok(self):
        # getEmsalKarar/getDocContent ayrı erişim kanalı ("emsal"): engeli UYAP Emsal ve Danıştay KA'yı kapatır,
        # Bedesten searchDocuments'ı kapatmaz 
        b, t = self.kur_b((403, {}, b""), arama_yaniti(oge("k1")))
        e = EmsalIstemcisi(b)
        with self.assertRaises(ErisimSiniriHatasi):
            e.arama("+kira")
        for cagri in (lambda: DanistayIstemcisi(b).arama("+imar"), lambda: e.getir("emsal:1")):
            with self.assertRaises(ErisimSiniriHatasi):
                cagri()
        self.assertEqual(len(t.cagrilar), 1)
        self.assertEqual([o.kimlik for o in b.arama("kira").ogeler], ["k1"])
        self.assertEqual(len(t.cagrilar), 2)
        self.assertTrue((self.kok / "durum" / "emsal_engel.json").is_file())
        self.assertFalse((self.kok / "durum" / "engel.json").exists())
        self.assertEqual((b.istek_sayisi, e.istek_sayisi), (2, 0))          # sayaç Bedesten istemcisinde toplanır

    def test_emsal_kanali_hiz_araligi_ve_sure_siniri(self):
        b, t = self.kur_b(arama_yaniti(), arama_yaniti(), arama_yaniti(), arama_yaniti(), onbellek=False)
        e = EmsalIstemcisi(b)
        e.arama("+kira")
        e.arama("+tahliye")
        self.assertEqual(self.saat.uykular, [4.0])                         # emsal kanalı: 4 sn
        b.arama("kira")                                                     # karar kanalı kendi sayacında
        self.assertEqual(self.saat.uykular, [4.0])
        b._erisim.son_an = 123.0
        e.arama("+imar")
        self.assertEqual(b._erisim_emsal.son_an, 123.0)                    # süre sınırı ana nesneden alınır

    def test_emsal_429_uyarisi_ana_nesneye_tasinir(self):
        b, _ = self.kur_b((429, {"Retry-After": "3"}, b""), arama_yaniti(), onbellek=False)
        EmsalIstemcisi(b).arama("+kira")
        self.assertIn("bekleyip bir kez devam edildi", b._erisim.uyari_429 or "")
        self.assertIsNone(b._erisim_emsal.uyari_429)

    def test_onbellek_ve_bozuk_tarih(self):
        b, t = self.kur_b(arama_yaniti(emsal_oge("1", tarih="21.09.6006", kararNo="6006/2")))
        e = EmsalIstemcisi(b)
        (o,) = e.arama("+kira").ogeler
        self.assertIn("gelecekte", o.kunye_uyarisi)
        self.assertTrue(e.arama("+kira").onbellekten)
        self.assertEqual(len(t.cagrilar), 1)
        disk = "".join(p.read_text(encoding="utf-8") for p in self.kok.rglob("*.json"))
        self.assertNotIn("kira", disk)                           # sorgu metni diskte düz geçmez


# ------------------------------------------------------------------ birleşik arama
@mock.patch.dict(os.environ, _yol.ESKI_ARAMA)   # alaka-sıra öncesi akış (bkz. _yol)
class Birlesik(Taban):
    def kur_hepsi(self, karar=(), aym=()):
        self.bt, self.at = SahteTasiyici(*karar), SahteTasiyici(*aym)
        return istemci_kur(Onbellek(self.kok, saat=self.saat.simdi), tasiyici=self.bt, aym_tasiyici=self.at,
                           saat=self.saat.simdi, uyu=self.saat.uyu)

    def test_mahkeme_kodlari(self):
        self.assertEqual(kaynaklari_coz(["uyap_emsal", "danistay_ka"]), ([], [], ["uyap_emsal", "danistay_ka"]))
        self.assertEqual(kaynaklari_coz("uyap,karararama"), ([], [], ["uyap_emsal", "danistay_ka"]))
        self.assertEqual(kaynaklari_coz("emsal"), (["istinaf", "yerel"], [], []))
        b, a, s = kaynaklari_coz("hepsi")
        self.assertEqual((len(b), a, s), (5, ["aym_bb", "aym_norm"], ["uyap_emsal", "danistay_ka", "yargitay_site"]))
        self.assertEqual(kaynaklari_coz(None), (["yargitay", "danistay", "istinaf", "yerel", "kyb"], [], []))
        for kod in ("uyap_emsal", "danistay_ka", "uyap", "karararama"):
            self.assertIn(kod, MAHKEME_KODLARI)
        with self.assertRaises(SorguReddedildi):
            kaynaklari_coz(["sayistay"])

    def test_uc_kaynak_birlikte_kademe_kaynak_adi_tarih_sirasi(self):
        ki = self.kur_hepsi(karar=[arama_yaniti(oge("k1")), arama_yaniti(emsal_oge("e1")),
                                   arama_yaniti(emsal_oge("d1", tur="DANISTAYKARAR", daire="6. Daire",
                                                          tarih="07.04.2099"))])
        s = ki.ara("kira tespit", mahkeme=["yargitay", "uyap_emsal", "danistay_ka"], adet=1)   # adet 1: VE dolgusu yok
        # ilk kademe tırnaklı ifade (karar.sorgu); UYAP Emsal'e tırnağıyla tek öğe gider
        self.assertEqual(self.bt.cagrilar[0][1]["data"]["phrase"], '+"kira tespit"')
        self.assertEqual(self.bt.cagrilar[1][1]["data"]["andKelimeler"], ['"kira tespit"'])
        self.assertEqual(self.bt.cagrilar[2][1]["data"]["itemTypeList"], ["DANISTAYKARAR"])
        kartlar = kartlar_uret(ki, s, "kira tespit")
        # Metin denetimi kapalı (ESKI_ARAMA): bütün kararlar ALAKA DOĞRULANMADI. Sınıf içinde kaynakların
        # sunucu sırası dönüşümlü (her listenin 1. öğesi, liste sırasıyla); tarih anahtar değil.
        self.assertEqual([k.kaynak for k in kartlar], ["bedesten.adalet.gov.tr/emsal-karar", KAYNAK_EMSAL,
                                                       KAYNAK_DANISTAY])
        self.assertEqual([k.kunye.karar_tarihi for k in kartlar], ["01.02.2099", "05.03.2099", "07.04.2099"])
        self.assertEqual({k.alaka_sinifi for k in kartlar}, {"ALAKA DOĞRULANMADI"})
        self.assertEqual({k.bulma_kademesi for k in kartlar}, {"ifade"})        # ilk kademe tırnaklı ifade
        for k in kartlar:
            self.assertTrue(k.resmi_link.startswith("https://mevzuat.adalet.gov.tr/ictihat/"), k.resmi_link)

    def test_ayni_belge_bedesten_ve_emsalde_tekillesir(self):
        ki = self.kur_hepsi(karar=[arama_yaniti(emsal_oge("x1")), arama_yaniti(emsal_oge("x1"))])
        s = ki.ara("kira", mahkeme=["istinaf", "uyap_emsal"])
        self.assertEqual([o.kimlik for o in s.ogeler], ["x1"])

    def test_aym_cokerse_siteler_doner_ek_satiri(self):
        from test_karar_aym import aym_yaniti  # noqa: F401
        ki = self.kur_hepsi(karar=[arama_yaniti(emsal_oge("e1"))], aym=[(503, {}, b"")])
        s = ki.ara("kira", mahkeme=["uyap_emsal", "aym"])
        self.assertEqual([o.kimlik for o in s.ogeler], ["emsal:e1"])
        self.assertIn("ERİŞİLEMEDİ", "\n".join(ek_satirlari(s)))

    def test_hepsi_cokerse_ilk_hata(self):
        ki = self.kur_hepsi(karar=[(403, {}, b"")])
        with self.assertRaises(ErisimSiniriHatasi):
            ki.ara("kira", mahkeme="uyap")

    def test_kademe_gevsetme_site(self):
        ki = self.kur_hepsi(karar=[arama_yaniti(), arama_yaniti(emsal_oge("e1"))])
        s = ki.ara('"kira tespiti" davası', mahkeme="uyap")
        self.assertEqual([c[1]["data"]["andKelimeler"] for c in self.bt.cagrilar],
                         [['"kira tespiti"', "davası"], ["kira", "tespiti", "davası"]])
        # ifade 0 sonuç -> VE dolgusu (VE ifadenin ardına eklenir; liste özetinde ek_kademe)
        self.assertEqual((s.ogeler[0].kademe, s.listeler[0]["kademe"], s.listeler[0]["ek_kademe"]), ("VE", "ifade", "VE"))

    def test_suzgec_sitelerde_uygulanmaz(self):
        ki = self.kur_hepsi(karar=[arama_yaniti(oge("k1"))])
        s = ki.ara("kira", mahkeme=["yargitay", "uyap_emsal", "danistay_ka"], daire="3. Hukuk Dairesi")
        self.assertEqual([o["durum"] for o in s.listeler], ["bulundu", "UYGULANMADI", "UYGULANMADI"])
        self.assertEqual(len(self.bt.cagrilar), 1)
        self.assertIn("UYGULANMADI", "\n".join(ek_satirlari(s)))

    def test_getir_yonlendirme_kimlik_onekine_gore(self):
        from test_karar_istemci import karar_yaniti
        ki = self.kur_hepsi(karar=[karar_yaniti(karar_html()), karar_yaniti(karar_html()), karar_yaniti(karar_html())])
        ki.getir("emsal:900001")
        ki.getir("danistay-ka:D77")
        ki.getir("900002")
        self.assertEqual([c[0].rsplit("/", 1)[1] for c in self.bt.cagrilar],
                         ["getDocContent", "getDocContent", "getDocumentContent"])
        self.assertEqual([c[1]["data"]["documentId"] for c in self.bt.cagrilar], ["900001", "D77", "900002"])
        self.assertNotIn("applicationName", self.bt.cagrilar[0][1])
        self.assertEqual(self.bt.cagrilar[2][1]["applicationName"], "UyapMevzuat")
        kart, _ = kart_getir(ki, "emsal:900001")              # künye bilinmiyor: YALNIZ_KÜNYE (önbellekten metin)
        self.assertEqual((kart.durum, kart.kaynak), (Durum.YALNIZ_KUNYE, KAYNAK_EMSAL))

    def test_tekillestirme_kimlik_ve_kunye(self):
        from hukukkit.karar.tipler import AramaOgesi

        def o(kimlik, tur, kaynak, esas="2099/1", karar="2099/2", tarih="01.02.2099", mahkeme="6. Daire"):
            return AramaOgesi(kimlik, tur, mahkeme, esas, karar, tarih, 1, kaynak=kaynak)
        b, e, d = "bedesten.adalet.gov.tr/emsal-karar", KAYNAK_EMSAL, KAYNAK_DANISTAY
        birlesik = rrf_birlestir([[o("900001", "istinaf", b), o("y2", "yargitay", b), o("y3", "yargitay", b)],
                                  [o("emsal:900001", "istinaf", e, esas="2099/9")],
                                  [o("d1", "danistay", b, mahkeme="Danıştay 6. Daire"),
                                   o("d2", "danistay", b, mahkeme="Danıştay 7. Daire")],
                                  [o("danistay-ka:D1", "danistay", d, mahkeme="Danıştay 6. Daire")]])
        # aynı kaynakta aynı künye birleşmez (y2, y3); farklı kaynakta aynı künye ve daire birleşir (D1 -> d1)
        self.assertEqual([x.kimlik for x in birlesik], ["900001", "d1", "y2", "d2", "y3"])


class KartGeriyeUyum(unittest.TestCase):
    def test_eski_guncellik_alanli_sozluk_okunur_ve_yeniden_yazilmaz(self):
        eski = {"tur": "karar", "kimlik": "k1", "kunye": {"mahkeme": "3. Hukuk Dairesi", "esas_no": "2099/1",
                                                          "karar_no": "2099/2", "karar_tarihi": "01.02.2099"},
                "durum": "YALNIZ_KÜNYE", "durum_nedeni": "x", "alinma_zamani": "2099-01-01T00:00:00Z",
                "guncellik": "DOĞRULANAMADI", "guncellik_nedeni": "eski sürüm alanı",
                "resmi_link": "https://mevzuat.adalet.gov.tr/ictihat/k1"}
        k = Kart.sozlukten(eski)
        self.assertEqual((k.kimlik, k.durum, k.kunye.esas_no), ("k1", Durum.YALNIZ_KUNYE, "2099/1"))
        yeni = json.dumps(k.sozluk(), ensure_ascii=False)
        for yasak in ("guncellik", "DOĞRULANAMADI"):
            self.assertNotIn(yasak, yeni)


if __name__ == "__main__":
    unittest.main()
