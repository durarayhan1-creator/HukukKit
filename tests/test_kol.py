"""Kol parametresi, otomatik sınıflama, kol -> kaynak, daire türünün künyeden çıkarılması ve kol
dışı / yerel eleme. Ağsız: sahte taşıyıcı ve sahte site istemcileri. Bütün künyeler uydurmadır (99. daire yoktur)."""
import _yol  # noqa: F401

import json
import re
import unittest

from test_karar_alaka import SahteAym, SahteSite, Taban, Yonlendirici
from test_karar_istemci import oge

from hukukkit.daire import AYM, DAIRE, GENEL_KURUL, ISTINAF, YEREL, daire_turu
from hukukkit.karar import kol as kolm
from hukukkit.karar.hatalar import SorguReddedildi
from hukukkit.karar.tipler import KAYNAK_AYM, KAYNAK_EMSAL, AramaOgesi


class DaireTuru(unittest.TestCase):
    def test_kunyeden_tur(self):
        tablo = [
            ("yargitay", "99. Hukuk Dairesi", "hukuk", DAIRE),
            ("yargitay", "Yargıtay 98. HD", "hukuk", DAIRE),
            ("yargitay", "97. Ceza Dairesi", "ceza", DAIRE),
            ("yargitay_site", "96. CD", "ceza", DAIRE),
            ("yargitay", "Hukuk Genel Kurulu", "hukuk", GENEL_KURUL),
            ("yargitay", "HGK", "hukuk", GENEL_KURUL),
            ("yargitay_site", "Ceza Genel Kurulu", "ceza", GENEL_KURUL),
            ("yargitay", "Yargıtay İçtihadı Birleştirme Büyük Genel Kurulu", "adli", GENEL_KURUL),
            ("yargitay", "İBBGK", "adli", GENEL_KURUL),
            ("danistay", "Danıştay İçtihatları Birleştirme Kurulu", "idari", GENEL_KURUL),
            ("danistay_ka", "İdari Dava Daireleri Kurulu", "idari", GENEL_KURUL),
            ("danistay_ka", "VDDK", "idari", GENEL_KURUL),
            ("danistay", "Danıştay 99. Daire", "idari", DAIRE),
            ("istinaf", "Uydurma Bölge Adliye Mahkemesi 99. Hukuk Dairesi", "hukuk", ISTINAF),
            ("uyap_emsal", "Uydurma BAM 98. Ceza Dairesi", "ceza", ISTINAF),
            ("uyap_emsal", "Uydurma Bölge İdare Mahkemesi 9. İdari Dava Dairesi", "idari", ISTINAF),
            ("uyap_emsal", "Uydurma 99. Asliye Hukuk Mahkemesi", "hukuk", YEREL),
            ("uyap_emsal", "Uydurma 99. Ağır Ceza Mahkemesi", "ceza", YEREL),
            ("uyap_emsal", "Uydurma 9. İdare Mahkemesi", "idari", YEREL),
            ("aym_bb", "Birinci Bölüm", "aym", AYM),
            ("aym_norm", "Genel Kurul", "aym", AYM),
        ]
        for tur, ad, kol, kademe in tablo:
            with self.subTest(ad=ad):
                d = daire_turu(tur, ad)
                self.assertEqual((d.kol, d.kademe), (kol, kademe))

    def test_tanimayan_kunye_belirsiz(self):
        for tur, ad in (("yargitay", ""), ("yargitay", None), ("uyap_emsal", "Uyuşmazlık Mahkemesi"),
                        ("bilinmiyor", "Uydurma Kurum")):
            with self.subTest(ad=ad):
                self.assertTrue(daire_turu(tur, ad).belirsiz)

    def test_daire_numarasi_ture_etki_etmez(self):
        # İş bölümü denetlenmez: aynı türde her numara aynı sonucu verir.
        for n in (1, 7, 12, 23, 99):
            self.assertEqual(tuple(daire_turu("yargitay", f"{n}. Hukuk Dairesi"))[:2], ("hukuk", DAIRE))
            self.assertEqual(tuple(daire_turu("yargitay", f"{n}. Ceza Dairesi"))[:2], ("ceza", DAIRE))


class Siniflama(unittest.TestCase):
    def test_otomatik(self):
        for sorgu, beklenen in (("kira tespit davası", "hukuk"), ("imar planı iptal", "idare"),
                                ("kasten yaralama", "ceza"), ("HMK m.107 belirsiz alacak", "hukuk"),
                                ("vergi ziyaı cezası", "vergi"), ("CMK tutuklama", "ceza"), ("İYUK 2577 süre", "idare")):
            with self.subTest(sorgu=sorgu):
                k = kolm.siniflandir([sorgu])
                self.assertEqual(k.kol, beklenen)
                self.assertIn(f"kol: {beklenen} (otomatik", k.notu())

    def test_usul_kanunu_agir_basar(self):
        self.assertEqual(kolm.siniflandir(["HMK sanık"]).kol, "hukuk")      # usul 3 puan > dava türü 1 puan

    def test_belirsiz_tumu(self):
        for sorgu in ("bireysel başvuru adil yargılanma hakkı", "sanık kira", "uydurma terim"):
            with self.subTest(sorgu=sorgu):
                k = kolm.siniflandir([sorgu])
                self.assertTrue(k.belirsiz)
                self.assertIn("kol belirsiz, tümü arandı", k.notu())
        self.assertEqual(kolm.siniflandir(["bireysel başvuru"]).aym_isareti, ("bireysel başvuru",))

    def test_verilen_kol_aynen(self):
        k = kolm.siniflandir(["kasten yaralama"], "hukuk")
        self.assertEqual((k.kol, k.yontem), ("hukuk", "verildi"))

    def test_kol_turkce_buyuk_harf(self):
        for kol, beklenen in (("VERGİ", "vergi"), ("İdare", "idare"), ("Hukuk", "hukuk"), (" ceza ", "ceza"),
                              (None, "otomatik")):
            with self.subTest(kol=kol):
                self.assertEqual(kolm.kol_denetle(kol), beklenen)
        for kol in ("", " ", 5, "aym"):
            with self.subTest(kol=kol), self.assertRaises(SorguReddedildi):
                kolm.kol_denetle(kol)

    def test_gecersiz_kol(self):
        for kol in ("aile", "", 3):
            with self.subTest(kol=kol), self.assertRaises(SorguReddedildi):
                kolm.siniflandir(["kira"], kol)

    def test_sozlukte_daire_numarasi_yok(self):
        metin = kolm.SOZLUK_YOLU.read_text(encoding="utf-8")
        self.assertIsNone(re.search(r"\d+\s*\.?\s*(?:hukuk|ceza|idari|vergi)?\s*dair", metin, re.I))
        self.assertIsNone(re.search(r"\b\d+\s*(?:HD|CD)\b", metin))
        json.loads(metin)

    def test_kaynaklar(self):
        k = lambda kol: kolm.KolKarari(kol, kol, "verildi")     # noqa: E731
        self.assertEqual(kolm.kaynaklar(k("hukuk")),
                         ["yargitay", "istinaf", "kyb", "uyap_emsal", "yargitay_site", "aym_bb", "aym_norm"])
        self.assertIn("kyb", kolm.kaynaklar(k("ceza")))                  # KYB
        self.assertNotIn("kyb", kolm.kaynaklar(k("idare")))
        self.assertNotIn("danistay", kolm.kaynaklar(k("ceza")))
        self.assertNotIn("istinaf", kolm.kaynaklar(k("ceza")))
        for kol in ("idare", "vergi"):
            self.assertEqual(kolm.kaynaklar(k(kol)), ["danistay", "danistay_ka", "uyap_emsal", "aym_bb", "aym_norm"])
        self.assertNotIn("yerel", kolm.kaynaklar(k("hukuk")))
        self.assertIn("yerel", kolm.kaynaklar(k("hukuk"), yerel=True))
        tumu = kolm.kaynaklar(kolm.KolKarari("otomatik", kolm.BELIRSIZ, "otomatik"))
        self.assertTrue({"yargitay", "danistay", "danistay_ka", "uyap_emsal", "aym_bb"} <= set(tumu))

    def test_zenginlestirme(self):
        self.assertEqual(kolm.zenginlestir(["kira tespit davası"], 5), ["kira tespit davası", "kira bedelinin tespiti"])
        self.assertEqual(kolm.zenginlestir(["uydurma"], 5), ["uydurma"])


def _o(kimlik, daire, tur="yargitay", kaynak=None, n=1):
    from hukukkit.karar.tipler import KAYNAK_ADI
    return AramaOgesi(kimlik=kimlik, mahkeme_turu=tur, mahkeme=daire, esas_no=f"2099/{n}", karar_no=f"2099/{n + 1}",
                      karar_tarihi="01.02.2099", sunucu_sirasi=1, kaynak=kaynak or KAYNAK_ADI)


class Eleme(unittest.TestCase):
    def test_kol_disi_ve_yerel(self):
        ogeler = [_o("a", "99. Hukuk Dairesi"), _o("b", "98. Ceza Dairesi"), _o("c", "Hukuk Genel Kurulu"),
                  _o("d", "İBBGK"), _o("e", ""), _o("f", "Uydurma 9. Asliye Hukuk Mahkemesi", "uyap_emsal"),
                  _o("g", "Birinci Bölüm", "aym_bb")]
        hukuk = kolm.KolKarari("hukuk", "hukuk", "verildi")
        kalan, kol_disi, yerel = kolm.ele(ogeler, hukuk)
        self.assertEqual([o.kimlik for o in kalan], ["a", "c", "d", "e", "g"])
        self.assertEqual((kol_disi, yerel), (1, 1))
        kalan, kol_disi, yerel = kolm.ele(ogeler, hukuk, yerel=True)
        self.assertIn("f", [o.kimlik for o in kalan])
        ceza = kolm.KolKarari("ceza", "ceza", "verildi")
        self.assertEqual([o.kimlik for o in kolm.ele(ogeler, ceza)[0]], ["b", "d", "e", "g"])
        belirsiz = kolm.KolKarari("otomatik", kolm.BELIRSIZ, "otomatik")
        self.assertEqual(len(kolm.ele(ogeler, belirsiz)[0]), 6)   # yalnız yerel elenir


class KolArama(Taban):
    def kur_kol(self):
        liste = [oge("h1", "05.02.2099", daire="99. Hukuk Dairesi"), oge("c1", "06.02.2099", daire="98. Ceza Dairesi"),
                 oge("x1", "07.02.2099", daire="Uydurma Kurum")]
        metinler = {"h1": "kira tespit davası metni", "c1": "kira tespit davası metni", "x1": "kira tespit davası"}
        emsal = SahteSite(kaynak=KAYNAK_EMSAL, sayfalar=[[
            _o("emsal:y1", "Uydurma 9. Asliye Hukuk Mahkemesi", "uyap_emsal", KAYNAK_EMSAL, n=7),
            _o("emsal:b1", "Uydurma BAM 9. Hukuk Dairesi", "uyap_emsal", KAYNAK_EMSAL, n=8)]],
            metinler={"emsal:b1": "kira tespit davası", "emsal:y1": "kira tespit davası"})
        self.aym = SahteAym(kaynak=KAYNAK_AYM)
        i = self.kur(bedesten=Yonlendirici(liste=liste, metinler=metinler), emsal=emsal, aym=self.aym)
        from hukukkit.karar.tipler import KAYNAK_DANISTAY
        self.danistay = i.danistay = SahteSite(kaynak=KAYNAK_DANISTAY)
        return i

    def test_hukuk_kolu_ceza_dairesini_ve_yereli_eler(self):
        i = self.kur_kol()
        s = i.ara("kira tespit davası", kol="hukuk", kaynak_sayfa_sayisi=1)
        kimlikler = [o.kimlik for o in s.ogeler]
        self.assertNotIn("c1", kimlikler)
        self.assertNotIn("emsal:y1", kimlikler)
        self.assertIn("h1", kimlikler)
        self.assertIn("x1", kimlikler)                   # tür belirsiz elenmez
        self.assertEqual((s.kol["elenen_kol_disi"], s.kol["elenen_yerel"], s.kol["tur_belirsiz"]), (1, 1, 1))
        self.assertEqual(s.kol["kol"], "hukuk")
        self.assertNotIn("c1", self.bt.getirilen)        # elenen kararın metni istenmez
        # kaynak seçimi: Bedesten isteğinde Yargıtay, istinaf ve KYB türleri (KYB kol kaynağı)
        turler = self.bt.cagrilar[0][1]["itemTypeList"]
        self.assertEqual(sorted(turler), ["ISTINAFHUKUK", "KYB", "YARGITAYKARARI"])

    def test_kol_belirsiz_eleme_yok(self):
        i = self.kur_kol()
        s = i.ara("uydurma terim", kol="otomatik", kaynak_sayfa_sayisi=1, alaka_metin_sayisi=0)
        self.assertTrue(s.kol["kol"] == "belirsiz" and "tümü arandı" in s.kol["not"])
        self.assertEqual(s.kol["elenen_kol_disi"], 0)
        self.assertIn("c1", [o.kimlik for o in s.ogeler])

    def test_yerel_true(self):
        i = self.kur_kol()
        s = i.ara("kira tespit davası", kol="hukuk", yerel=True, kaynak_sayfa_sayisi=1, alaka_metin_sayisi=0)
        self.assertIn("emsal:y1", [o.kimlik for o in s.ogeler])
        self.assertIn("YERELHUKUK", self.bt.cagrilar[0][1]["itemTypeList"])

    def test_kol_yoksa_eski_davranis(self):
        i = self.kur_kol()
        s = i.ara("kira tespit davası", alaka_metin_sayisi=0)
        self.assertIsNone(s.kol)
        self.assertIn("c1", [o.kimlik for o in s.ogeler])
        self.assertTrue(all(o.kademe_no is None for o in s.ogeler))

    def test_mahkeme_verilirse_otomatik_kol_elemez(self):
        i = self.kur_kol()
        s = i.ara("kira tespit davası", kol="otomatik", mahkeme=["yargitay"], alaka_metin_sayisi=0)
        self.assertIn("c1", [o.kimlik for o in s.ogeler])
        self.assertIn("uygulanmadı", s.kol["eleme"])
        s = i.ara("kira tespit davası", kol="hukuk", mahkeme=["yargitay"], alaka_metin_sayisi=0)
        self.assertNotIn("c1", [o.kimlik for o in s.ogeler])


class KYB(unittest.TestCase):
    """KYB kararları kademe 2'de (daireler) "KYB" etiketiyle; kol künyedeki daireden."""

    def test_kyb_kademe_3_etiket(self):
        from hukukkit.daire import DAIRE, daire_turu
        d = daire_turu("kyb", "9. Ceza Dairesi")
        self.assertEqual((d.kol, d.kademe), ("ceza", DAIRE))
        self.assertTrue(d.ad.startswith("KYB"))
        d = daire_turu("kyb", "3. Hukuk Dairesi")
        self.assertEqual((d.kol, d.kademe), ("hukuk", DAIRE))
        d = daire_turu("kyb", None)
        self.assertEqual((d.kol, d.kademe, d.ad), ("adli", DAIRE, "KYB (kanun yararına bozma)"))

    def test_kademe_no_kyb(self):
        from hukukkit.karar.kademe import kademe_no
        no, ad = kademe_no("kyb", "9. Ceza Dairesi")
        self.assertEqual(no, 2)                 # kademe 2: daireler
        self.assertIn("KYB", ad)

    def test_mahkeme_kyb_secimi_kalir(self):
        from hukukkit.karar.istemci import kaynaklari_coz
        self.assertEqual(kaynaklari_coz(["kyb"])[0], ["kyb"])



class Tamamlama(unittest.TestCase):
    def test_sozluk_ve_sira(self):
        self.assertEqual(kolm.TAMAMLAMA, {"yargitay": ("yargitay", "yargitay_site"),
                                          "danistay": ("danistay", "danistay_ka"),
                                          "istinaf": ("uyap_emsal",), "yerel": ("uyap_emsal",)})
        self.assertEqual(kolm.tamamlayicilar("yargitay"), ("yargitay_site",))
        self.assertEqual(kolm.tamamlayicilar("danistay"), ("danistay_ka",))
        self.assertEqual(kolm.tamamlayicilar("istinaf"), ("uyap_emsal",))
        self.assertEqual(kolm.tamamlayicilar("yerel"), ("uyap_emsal",))

    def test_bilinmeyen_ve_kendisi(self):
        for tur in ("aym_bb", "kyb", "uyap_emsal", "yargitay_site", "", None, 3):
            self.assertEqual(kolm.tamamlayicilar(tur), ())

    def test_turler_gecerli_kod(self):
        from hukukkit.karar.istemci import kaynaklari_coz
        for tur, sira in kolm.TAMAMLAMA.items():
            kaynaklari_coz([tur, *sira])                    # bilinmeyen kod SorguReddedildi verirdi


if __name__ == "__main__":
    unittest.main()
