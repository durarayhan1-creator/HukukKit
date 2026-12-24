"""dogrula/karsilastir.py ve dogrula/hizmet.py testleri: sahte kaynakla, ağsız. Numaralar uydurmadır (2099)."""
import _yol  # noqa: F401

import json
import unittest

from hukukkit.dogrula.ayikla import KararAtfi
from hukukkit.dogrula.hizmet import (BASLIK_LINK, BASLIK_OKUNAMAYAN, atif_coz, dogrula, dogrula_sozluk, link_blogu,
                                     rapor)
from hukukkit.dogrula.karsilastir import (AYNI, BELIRSIZ, BICIM, DOGRULANAMADI, ESLESMEDI, ESLESTI, FARKLI, KISMI, YOK,
                                          alan_ozeti, daire_karsilastir, daire_norm, degerlendir, karsilastir,
                                          no_karsilastir, tarih_karsilastir)

LINK = "https://mevzuat.adalet.gov.tr/ictihat/123"
SAYFA = "https://www.mevzuat.gov.tr/mevzuat?MevzuatNo=6098&MevzuatTur=1&MevzuatTertip=5"
PDF = "https://www.mevzuat.gov.tr/MevzuatMetin/1.5.6098.pdf"


class SahteKaynak:
    def __init__(self, adaylar=(), hata=None, metin=("OKUNDU", "tam metin alındı"), madde=None, erisilemedi=True,
                 uyarilar=()):
        self.adaylar, self.hata, self.metin, self._madde = list(adaylar), hata, metin, madde
        self.erisilemedi, self.uyarilar = erisilemedi, list(uyarilar)
        self.aramalar, self.okunan, self.maddeler = [], [], []
        self.istek_sayisi = 0

    def karar_ara(self, atif):
        self.aramalar.append(atif)
        return {"adaylar": [] if self.hata else self.adaylar, "hata": self.hata, "erisilemedi": self.erisilemedi,
                "aramalar": ["sahte arama"], "uyarilar": self.uyarilar}

    def karar_metni(self, aday):
        self.okunan.append(aday["kimlik"])
        return self.metin

    def madde(self, atif):
        self.maddeler.append(atif)
        return self._madde or {"hata": "kaynak yok", "erisilemedi": True}


def aday(**ek):
    d = {"kimlik": "123", "mahkeme": "Yargıtay 3. Hukuk Dairesi", "daire": "3. Hukuk Dairesi", "esas": "2099/1",
         "karar": "2099/2", "tarih": "01.02.2099", "link": LINK, "kaynak": "bedesten.adalet.gov.tr"}
    d.update(ek)
    return d


def madde_sonucu(**ek):
    d = {"bulundu": True, "kanun_adi": "UYDURMA BORÇLAR KANUNU", "sayfa_linki": SAYFA, "pdf_linki": PDF,
         "rg_linki": "https://www.resmigazete.gov.tr/", "ilk_satir": "MADDE 49- (1) Uydurma ilk satır.",
         "durum": "OKUNDU", "kaynak": "mevzuat.gov.tr", "alinma_zamani": "2099-01-01T00:00:00Z", "fikra_var": None,
         "uyarilar": []}
    d.update(ek)
    return d


class KarsilastirTestleri(unittest.TestCase):
    def test_no(self):
        self.assertEqual(no_karsilastir("2099/1", "2099/1"), AYNI)
        self.assertEqual(no_karsilastir("2099/3-10", "2099/10"), BICIM)
        self.assertEqual(no_karsilastir("2099/1", "2099/2"), FARKLI)
        self.assertEqual(no_karsilastir("2099/01", "2099/1"), AYNI)
        self.assertEqual(no_karsilastir(None, "2099/1"), YOK)
        self.assertEqual(no_karsilastir("2099/1", None), FARKLI)

    def test_tarih(self):
        self.assertEqual(tarih_karsilastir("1.2.2099", "01.02.2099"), AYNI)
        self.assertEqual(tarih_karsilastir("01.02.2099", "2099-02-01"), AYNI)
        self.assertEqual(tarih_karsilastir("02.02.2099", "01.02.2099"), FARKLI)
        self.assertEqual(tarih_karsilastir(None, "01.02.2099"), YOK)

    def test_daire(self):
        self.assertEqual(daire_karsilastir("3. Hukuk Dairesi", "3. Hukuk Dairesi"), AYNI)
        self.assertEqual(daire_karsilastir("3. HD", "Yargıtay 3. Hukuk Dairesi"), AYNI)
        self.assertEqual(daire_karsilastir("6. Dairesi", "6. Daire"), AYNI)
        self.assertEqual(daire_karsilastir("HGK", "Hukuk Genel Kurulu"), AYNI)
        self.assertEqual(daire_karsilastir("3. Hukuk Dairesi", "4. Hukuk Dairesi"), FARKLI)
        self.assertEqual(daire_karsilastir("3. Hukuk Dairesi", "3. Ceza Dairesi"), FARKLI)
        self.assertEqual(daire_karsilastir("Hukuk Genel Kurulu", "3. Hukuk Dairesi"), FARKLI)
        self.assertEqual(daire_karsilastir("İstanbul BAM 5. HD", "Ankara Bölge Adliye Mahkemesi 5. Hukuk Dairesi"), FARKLI)
        self.assertEqual(daire_karsilastir("İstanbul BAM 5. HD", "İstanbul Bölge Adliye Mahkemesi 5. Hukuk Dairesi"), AYNI)
        self.assertEqual(daire_karsilastir(None, "3. Hukuk Dairesi"), YOK)
        self.assertEqual(daire_karsilastir("3. HD", None), FARKLI)

    def test_daire_norm(self):
        self.assertEqual(daire_norm("Yargıtay 3. Hukuk Dairesi"), "3 hukuk daire")
        self.assertEqual(daire_norm("Danıştay 4. D."), "4 daire")

    def test_genel(self):
        s, alanlar = karsilastir({"esas": "2099/1", "karar": "2099/2", "tarih": "02.02.2099"}, aday())
        self.assertEqual(s, KISMI)
        self.assertEqual([a.ad for a in alanlar if a.sonuc == FARKLI], ["tarih"])
        self.assertEqual(karsilastir({"esas": "2099/1"}, aday())[0], ESLESTI)
        self.assertEqual(karsilastir({}, aday())[0], DOGRULANAMADI)

    def test_kimlik_tutmazsa_kismi_degil(self):
        # yalnız daire ve tarih tutuyor, numaralar farklı: başka karar (KISMİ sayılmaz)
        tam, kismi, _ = degerlendir({"daire": "3. HD", "esas": "2099/9", "karar": "2099/8", "tarih": "01.02.2099"},
                                    aday())
        self.assertEqual((tam, kismi), (False, False))
        self.assertEqual(karsilastir({"esas": "2099/9", "karar": "2099/8"}, aday())[0], ESLESMEDI)

    def test_tek_alan_tutarsa_kismi_degil(self):
        tam, kismi, _ = degerlendir({"daire": "5. HD", "esas": "2099/1", "karar": "2099/7"}, aday())
        self.assertEqual((tam, kismi), (False, False))

    def test_alan_ozeti(self):
        _, alanlar = karsilastir({"daire": "3. HD", "esas": "2099/1", "tarih": "02.02.2099"}, aday())
        self.assertEqual(alan_ozeti(alanlar), "daire ✔, esas ✔, tarih ✘ (atıf: 02.02.2099; kaynak: 01.02.2099)")


class YururlukTestleri(unittest.TestCase):
    def test_kalkma_notu(self):
        from hukukkit.dogrula.kaynak import yururlukten_kalkma_notu as n
        self.assertEqual(n("MADDE 107– (Mülga:16/7/2099-9999/19 md.)"), "(Mülga:16/7/2099-9999/19 md.)")
        self.assertTrue(n("Madde 5/A – (Değişik: 1/1/2098-1/1 md.) (İptal: Mahkemenin 1/2/2099 tarihli (E: 1) Kararı ile.)[12]"))
        self.assertTrue(n("GEÇİCİ MADDE 3 - (Mülga: 1/1/2099-1/1 md.)"))
        for metin in ("MADDE 1- (1) Yürürlükteki metin.", "MADDE 1- (Mülga birinci fıkra: 1/1/2099-1/1 md.) Kalan fıkra.",
                      "MADDE 1- (Değişik: 1/1/2099-1/1 md.) Metin.", "MADDE 1- (Mülga: kapanmayan", "", None):
            self.assertEqual(n(metin), "", metin)

    def test_yururlukte_olmayan_madde_eslesmez(self):
        k = dogrula("HMK m. 107", SahteKaynak([], madde=madde_sonucu(yururlukte_degil="(Mülga: 1/1/2099-1/1 md.)")))[0]
        self.assertEqual(k.sonuc, "KISMİ")
        self.assertIn("yürürlükte değil", k.neden)


class DogrulaTestleri(unittest.TestCase):
    METIN = "Yargıtay 3. HD, E. 2099/1 K. 2099/2, 01.02.2099 kararı ve TBK m.49 birlikte değerlendirilmelidir."

    def test_eslesti(self):
        k = SahteKaynak([aday()], madde=madde_sonucu())
        kartlar = dogrula(self.METIN, k)
        self.assertEqual([x.sonuc for x in kartlar], [ESLESTI, ESLESTI])
        self.assertEqual(kartlar[0].resmi_link, LINK)
        self.assertEqual(kartlar[0].metin_durumu, "OKUNDU")
        self.assertEqual([x["isaret"] for x in kartlar[0].alan_tablosu], ["✔"] * 4)
        self.assertEqual(kartlar[1].ilk_satir, "MADDE 49- (1) Uydurma ilk satır.")
        self.assertEqual(kartlar[1].pdf_ara, "MADDE 49")
        r = rapor(kartlar)
        self.assertIn(BASLIK_LINK, r)
        self.assertIn(f"- Yargıtay 3. Hukuk Dairesi, E. 2099/1, K. 2099/2, 01.02.2099 — {LINK}", r)
        self.assertIn(f"- TBK m.49 — {SAYFA} · PDF: {PDF} (PDF'te \"MADDE 49\" arayın)", r)
        self.assertIn("(kayıt yok)", r.split(BASLIK_OKUNAMAYAN)[1].split(BASLIK_LINK)[0])

    def test_tarih_uyusmuyor_kismi(self):
        kartlar = dogrula(self.METIN, SahteKaynak([aday(tarih="03.03.2099")], madde=madde_sonucu()))
        self.assertEqual(kartlar[0].sonuc, KISMI)
        self.assertIn("tarih ✘ (atıf: 01.02.2099; kaynak: 03.03.2099)", kartlar[0].alanlar)
        satir = [s for s in link_blogu(kartlar).splitlines() if LINK in s][0]
        self.assertIn("KISMİ: tarih ✘", satir)
        self.assertIn("düzeltmeden atıf yapmayın", satir)

    def test_daire_uyusmuyor_kismi(self):
        kartlar = dogrula(self.METIN, SahteKaynak([aday(daire="4. Hukuk Dairesi", mahkeme="Yargıtay 4. Hukuk Dairesi")],
                                                  madde=madde_sonucu()))
        self.assertEqual(kartlar[0].sonuc, KISMI)
        self.assertIn("daire ✘", kartlar[0].alanlar)

    def test_esas_uyusmuyor_kismi(self):
        kartlar = dogrula(self.METIN, SahteKaynak([aday(esas="2099/9")], madde=madde_sonucu()))
        self.assertEqual(kartlar[0].sonuc, KISMI)
        self.assertIn("esas ✘ (atıf: 2099/1; kaynak: 2099/9)", kartlar[0].alanlar)

    def test_bulunamadi_link_uretmez(self):
        kartlar = dogrula(self.METIN, SahteKaynak([], madde=madde_sonucu(bulundu=False, neden="madde yok",
                                                                         ilk_satir="")))
        self.assertEqual(kartlar[0].sonuc, ESLESMEDI)
        self.assertIsNone(kartlar[0].resmi_link)
        self.assertEqual(kartlar[0].bulunan, "")
        r = rapor(kartlar)
        linkler = r.split(BASLIK_LINK)[1]
        self.assertIn("— doğrulanamadı (EŞLEŞMEDİ", linkler)
        self.assertNotIn("ictihat/", r)
        self.assertEqual(kartlar[1].sonuc, ESLESMEDI)
        self.assertIsNone(kartlar[1].resmi_link)
        self.assertNotIn("PDF:", linkler)

    def test_ilgisiz_kayit_eslesmedi(self):
        kartlar = dogrula(self.METIN, SahteKaynak([aday(esas="2099/7", karar="2099/8")], madde=madde_sonucu()))
        self.assertEqual(kartlar[0].sonuc, ESLESMEDI)
        self.assertIsNone(kartlar[0].resmi_link)

    def test_erisilemedi(self):
        kartlar = dogrula(self.METIN, SahteKaynak(hata="erişim sınırı (HTTP 429)"))
        self.assertEqual([k.sonuc for k in kartlar], [DOGRULANAMADI, DOGRULANAMADI])
        self.assertEqual(kartlar[0].metin_durumu, "ERİŞİLEMEDİ")
        ek = rapor(kartlar).split(BASLIK_OKUNAMAYAN)[1].split(BASLIK_LINK)[0]
        self.assertIn("ERİŞİLEMEDİ", ek)
        self.assertIn("bağlantı yok", ek)

    def test_kismi_erisim_eslesmedi_denmez(self):
        kartlar = dogrula("Yargıtay 3. HD E. 2099/1 K. 2099/2", SahteKaynak([], uyarilar=["AYM: ERİŞİLEMEDİ"]))
        self.assertEqual(kartlar[0].sonuc, DOGRULANAMADI)

    def test_okunamayan_eke_girer_link_verilir(self):
        kartlar = dogrula(self.METIN, SahteKaynak([aday()], metin=("YALNIZ_KÜNYE", "metin türü desteklenmiyor"),
                                                  madde=madde_sonucu()))
        self.assertEqual(kartlar[0].sonuc, ESLESTI)
        ek = rapor(kartlar).split(BASLIK_OKUNAMAYAN)[1].split(BASLIK_LINK)[0]
        self.assertIn("metin türü desteklenmiyor", ek)
        self.assertIn(LINK, ek)

    def test_okuma_erisilemedi_eke_girer(self):
        kartlar = dogrula(self.METIN, SahteKaynak([aday()], metin=("ERİŞİLEMEDİ", "zaman aşımı"), madde=madde_sonucu()))
        ek = rapor(kartlar).split(BASLIK_OKUNAMAYAN)[1].split(BASLIK_LINK)[0]
        self.assertIn("ERİŞİLEMEDİ — neden: zaman aşımı", ek)

    def test_numarasiz_atif_aranmaz(self):
        k = SahteKaynak([aday()])
        kartlar = dogrula(kaynak=k, atif_listesi=[KararAtfi("Yargıtay 3. HD", 0, 1, "yargitay", "3. Hukuk Dairesi", None,
                                                             None)])
        self.assertEqual(kartlar[0].sonuc, DOGRULANAMADI)
        self.assertEqual(k.aramalar, [])

    def test_kaynak_yok_aranmaz(self):
        k = SahteKaynak([aday()])
        kartlar = dogrula("Sayıştay 1. Daire E. 2099/1 K. 2099/2", k)
        self.assertEqual(kartlar[0].sonuc, DOGRULANAMADI)
        self.assertIn("arama ucu yok", kartlar[0].neden)
        self.assertEqual(k.aramalar, [])

    def test_oku_kapali(self):
        k = SahteKaynak([aday()], madde=madde_sonucu())
        kartlar = dogrula(self.METIN, k, oku=False)
        self.assertEqual(k.okunan, [])
        self.assertEqual(kartlar[0].metin_durumu, "YALNIZ_KÜNYE")

    def test_birden_cok_aday_en_uygunu(self):
        k = SahteKaynak([aday(kimlik="9", daire="5. Hukuk Dairesi", link="L9"), aday()], madde=madde_sonucu())
        kart = dogrula(self.METIN, k)[0]
        self.assertEqual((kart.sonuc, kart.resmi_link), (ESLESTI, LINK))

    def test_belirsiz(self):
        k = SahteKaynak([aday(kimlik="9", link="L9"), aday()])
        kart = dogrula("Yargıtay E. 2099/1 K. 2099/2", k)[0]
        self.assertEqual(kart.sonuc, BELIRSIZ)
        self.assertIsNone(kart.resmi_link)
        self.assertEqual(len(kart.adaylar), 2)
        self.assertIn("doğrulanamadı (BELİRSİZ", link_blogu([kart]))
        self.assertEqual(k.okunan, [])

    def test_mahkemesiz_eslesti_uyarili(self):
        kart = dogrula("dosyadaki 2099/1 E., 2099/2 K. sayılı karar", SahteKaynak([aday()]))[0]
        self.assertEqual(kart.sonuc, ESLESTI)
        self.assertTrue(any("daire karşılaştırılmadı" in u for u in kart.uyarilar))

    def test_madde_fikra_yok_kismi(self):
        kart = dogrula("TBK m.49/7", SahteKaynak(madde=madde_sonucu(fikra_var=False)))[0]
        self.assertEqual(kart.sonuc, KISMI)
        self.assertIn("fıkra ✘", kart.alanlar)

    def test_madde_kanun_cozulemedi(self):
        kart = dogrula("TapuK m.5", SahteKaynak(madde={"hata": "kısaltma kayıt tablosunda yok", "erisilemedi": False}))[0]
        self.assertEqual(kart.sonuc, DOGRULANAMADI)
        self.assertEqual(kart.metin_durumu, "")
        self.assertIn("TapuK m.5 — doğrulanamadı", link_blogu([kart]))

    def test_madde_aym_uyarisi_tasinir(self):
        kart = dogrula("TBK m.49", SahteKaynak(madde=madde_sonucu(uyarilar=["AYM_İPTAL notu: uydurma"])))[0]
        self.assertIn("AYM_İPTAL notu: uydurma", rapor([kart]))

    def test_bos_metin(self):
        r = rapor(dogrula("atıf yok", SahteKaynak()))
        self.assertIn("(atıf bulunamadı)", r)
        self.assertIn(BASLIK_LINK, r)

    def test_cok_atif_reddedilir(self):
        with self.assertRaises(ValueError):
            dogrula(" ".join(f"HMK m.{i}" for i in range(1, 300)), SahteKaynak())


class AtifListesiTestleri(unittest.TestCase):
    def test_dize_ve_sozluk(self):
        liste = ["Yargıtay 3. HD E. 2099/1 K. 2099/2", {"tur": "karar", "mahkeme": "Yargıtay 3. HD", "esas": "2099/1",
                                                        "karar": "2099/2", "tarih": "1 Şubat 2099"},
                 {"kanun": "TBK", "madde": "49", "fikra": "1"}, {"kanun": "HMK", "madde": "geçici 3"},
                 {"tur": "karar", "mahkeme": "AYM", "basvuru_no": "2099/5"}]
        atiflar = [a for o in liste for a in atif_coz(o)]
        self.assertEqual(atiflar[1].mahkeme_turu, "yargitay")
        self.assertEqual(atiflar[1].daire, "3. Hukuk Dairesi")
        self.assertEqual(atiflar[1].tarih, "01.02.2099")
        self.assertEqual((atiflar[2].atif, atiflar[3].atif), ("TBK m.49/1", "HMK geçici m.3"))
        self.assertEqual((atiflar[4].mahkeme_turu, atiflar[4].basvuru_no), ("aym_bb", "2099/5"))

    def test_taninmayan(self):
        kartlar = dogrula(kaynak=SahteKaynak(), atif_listesi=["rastgele söz", {"tur": "madde", "kanun": "HMK"}, 5])
        self.assertEqual([k.sonuc for k in kartlar], [DOGRULANAMADI] * 3)

    def test_bozuk_gecici_madde_toplu_istegi_dusurmez(self):
        k = SahteKaynak(madde=madde_sonucu())
        d = dogrula_sozluk(atif_listesi=[{"kanun": "TBK", "madde": "geçici"}, {"kanun": "TBK", "madde": "ek"},
                                         {"kanun": "HMK", "madde": "1"}], kaynak=k)
        kartlar = d["kartlar"]
        self.assertEqual(len(kartlar), 3)
        self.assertEqual([x["sonuc"] for x in kartlar[:2]], [DOGRULANAMADI] * 2)
        self.assertIn("madde numarası çözülemedi", kartlar[0]["neden"])
        self.assertEqual(len(k.maddeler), 1)                       # yalnız sağlam öğe kaynağa gitti
        for yazim in ("geçici3", "geçici 3", "Geçici Madde 3", "GEÇİCİ m.3", "gecici3"):
            with self.subTest(yazim=yazim):
                a = atif_coz({"kanun": "TBK", "madde": yazim})
                self.assertEqual((a[0].madde, a[0].atif), ("geçici 3", "TBK geçici m.3"))
        self.assertEqual(atif_coz({"kanun": "TBK", "madde": "ek2"})[0].madde, "ek 2")

    def test_uzun_fikra_bent_madde_kesilmez(self):
        k = SahteKaynak(madde=madde_sonucu())
        ornekler = [({"kanun": "HMK", "madde": "1", "fikra": "123456"}, "fıkra numarası geçersiz"),
                    ({"kanun": "HMK", "madde": "1", "fikra": "x"}, "fıkra numarası geçersiz"),
                    ({"kanun": "HMK", "madde": "1", "fikra": "0"}, "fıkra numarası geçersiz"),
                    ({"kanun": "HMK", "madde": "1", "fikra": "2", "bent": "abcdef"}, "bent geçersiz"),
                    ({"kanun": "HMK", "madde": "1", "bent": "12"}, "bent geçersiz"),
                    ({"kanun": "HMK", "madde": "12345678"}, "madde numarası geçersiz"),
                    ({"kanun": "HMK", "madde": "geçici 123456"}, "madde numarası geçersiz")]
        d = dogrula_sozluk(atif_listesi=[o for o, _ in ornekler] + [{"kanun": "HMK", "madde": "1"}], kaynak=k)
        for (o, neden), kart in zip(ornekler, d["kartlar"]):
            with self.subTest(oge=o):
                self.assertEqual(kart["sonuc"], DOGRULANAMADI)
                self.assertIn(neden, kart["neden"])
        self.assertEqual(len(k.maddeler), 1)                       # yalnız sağlam öğe kaynağa gitti
        self.assertEqual(atif_coz({"kanun": "HMK", "madde": "1", "fikra": "123"})[0].fikra, "123")
        self.assertEqual(atif_coz({"kanun": "HMK", "madde": "119", "fikra": "1", "bent": "(ğ)"})[0].atif, "HMK m.119/1-ğ")
        self.assertEqual(atif_coz({"kanun": "HMK", "madde": "183/a"})[0].madde, "183/A")
        self.assertEqual(atif_coz({"kanun": "HMK", "madde": "9999"})[0].madde, "9999")

    def test_aralik_uyarisi_karta_gecer(self):
        k = SahteKaynak(madde=madde_sonucu())
        kartlar = dogrula("TBK m.49-50 uyarınca", k)
        self.assertEqual(len(kartlar), 2)
        self.assertTrue(all(any("aralık: uçlar ayrı denetlendi" in u for u in x.uyarilar) for x in kartlar))
        self.assertEqual(len(k.maddeler), 2)

    def test_sozluk_cikti(self):
        k = SahteKaynak([aday()], madde=madde_sonucu())
        d = dogrula_sozluk(DogrulaTestleri.METIN, kaynak=k)
        json.dumps(d, ensure_ascii=False)
        self.assertEqual(set(d), {"kartlar", "okunamayanlar", "ek_okunamayanlar", "kaynak_linkleri", "rapor", "ozet",
                                  "istek_sayisi", "uyari"})
        self.assertEqual(d["ozet"]["EŞLEŞTİ"], 2)
        self.assertTrue(d["kaynak_linkleri"].startswith(BASLIK_LINK))
        self.assertTrue(d["ek_okunamayanlar"].startswith(BASLIK_OKUNAMAYAN))
        self.assertEqual(d["kartlar"][0]["resmi_link"], LINK)

    def test_sozluk_liste_ile(self):
        d = dogrula_sozluk(atif_listesi=["HMK m.1"], kaynak=SahteKaynak(madde=madde_sonucu()))
        self.assertEqual(d["ozet"]["madde"], 1)

    def test_sozluk_girdi_hatasi(self):
        with self.assertRaises(TypeError):
            dogrula_sozluk(None, kaynak=SahteKaynak())
        with self.assertRaises(TypeError):
            dogrula_sozluk(atif_listesi="HMK m.1", kaynak=SahteKaynak())


if __name__ == "__main__":
    unittest.main()
