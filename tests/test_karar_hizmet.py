"""hizmet.py testleri: ağsız; sahte taşıyıcı ve sahte saat. Tüm yanıtlar ve künyeler uydurmadır (yıl 2099)."""
import _yol  # noqa: F401  (ilk iş: src yolu, ayar yalıtımı, ağ engeli)

from test_karar_istemci import Taban, arama_yaniti, karar_yaniti, oge, zarf

from hukukkit.karar.hatalar import AgHatasi, SorguReddedildi
from hukukkit.karar.hizmet import EN_COK_OKU, kart_getir, kartlar_uret
from hukukkit.karar.tipler import Durum, Kunye
import datetime
from unittest import mock

# Uydurma künyeler 2099 yılındadır: gelecek tarih denetiminin dayanağı testte 2100'e çekilir.
_BUGUN = mock.patch("hukukkit.karar.kart.bugun", return_value=datetime.date(2100, 1, 1))


def setUpModule():
    _BUGUN.start()


def tearDownModule():
    _BUGUN.stop()


DOLGU = "Uydurma gerekçe cümlesi; yalnız test içindir ve gerçek bir olayı yansıtmaz. " * 5


def karar_html(daire="3. Hukuk Dairesi", esas="2099/1", karar="2099/2", tarih="01.02.2099", ek=""):
    """Künyesi verilen değerlerle yazılmış uydurma karar sayfası (en az 200 karakter)."""
    return (f"<html><body><h1>{daire}</h1><p>Esas: {esas} Karar: {karar} Tarih: {tarih}</p>"
            f"<p>{DOLGU}{ek}</p></body></html>")



def iki_zaman_asimi(ileti="ağ hatası: zaman aşımı"):
    """Zaman aşımı + yeniden denemenin zaman aşımı (ag.Erisim zaman aşımında bir kez yeniden dener)."""
    return (AgHatasi(ileti), AgHatasi(ileti))

class KartlarUret(Taban):
    # alaka_tarih kart sırası sunucu sırasıdır; tarih sırasını sınayan testler siralama="tarih" kullanır.
    def test_okumadan_hepsi_yalniz_kunye_ve_tarih_sirasi(self):
        i, t = self.kur(arama_yaniti(oge("k1", tarih="01.02.2099"), oge("k2", tarih="05.02.2099")))
        sonuc = i.arama("tahliye", siralama="tarih")
        kartlar = kartlar_uret(i, sonuc, "tahliye")
        self.assertEqual([k.kimlik for k in kartlar], ["k2", "k1"])              # yeni → eski
        self.assertEqual({k.durum for k in kartlar}, {Durum.YALNIZ_KUNYE})
        self.assertTrue(all("tam metin istenmedi" in k.durum_nedeni for k in kartlar))
        self.assertTrue(all(k.neden_bu_sonuc for k in kartlar))
        self.assertTrue(all(k.resmi_link.endswith("/" + k.kimlik) for k in kartlar))
        self.assertEqual(len(t.cagrilar), 1)                                    # metin için istek atılmadı

    def test_oku_ilk_n_karar_okundu(self):
        i, t = self.kur(arama_yaniti(oge("k1", tarih="01.02.2099"), oge("k2", tarih="05.02.2099"), oge("k3", tarih="03.02.2099")),
                        karar_yaniti(karar_html(tarih="05.02.2099")), karar_yaniti(karar_html(tarih="03.02.2099")))
        kartlar = kartlar_uret(i, i.arama("tahliye", siralama="tarih"), "tahliye", oku=2)
        self.assertEqual([(k.kimlik, k.durum) for k in kartlar],
                         [("k2", Durum.OKUNDU), ("k3", Durum.OKUNDU), ("k1", Durum.YALNIZ_KUNYE)])
        self.assertEqual([c[1]["data"].get("documentId") for c in t.cagrilar[1:]], ["k2", "k3"])
        self.assertEqual(len(self.saat.uykular), 2)                             # her metin isteğinden önce bekleme
        self.assertTrue(all(u >= 0.5 for u in self.saat.uykular))

    def test_kunye_metinle_uyusmazsa_yalniz_kunye(self):
        i, _ = self.kur(arama_yaniti(oge("k1")), karar_yaniti(karar_html(karar="2099/99")))
        (kart,) = kartlar_uret(i, i.arama("tahliye"), "tahliye", oku=1)
        self.assertEqual(kart.durum, Durum.YALNIZ_KUNYE)
        self.assertIn("künye doğrulanamadı", kart.durum_nedeni)
        self.assertIn("karar no", kart.durum_nedeni)

    def test_erisim_sinirinda_kalanlar_aga_gitmeden_erisilemedi(self):
        i, t = self.kur(arama_yaniti(oge("k1", tarih="03.02.2099"), oge("k2", tarih="02.02.2099"), oge("k3", tarih="01.02.2099")),
                        zarf({}, durum=429, basliklar={"Retry-After": "1200"}),
                        zarf({}, durum=429, basliklar={"Retry-After": "1200"}))          # 429: bir kez beklenip yinelenir
        kartlar = kartlar_uret(i, i.arama("tahliye"), "tahliye", oku=3)
        self.assertEqual([k.durum for k in kartlar], [Durum.ERISILEMEDI] * 3)
        self.assertIn("HTTP 429", kartlar[0].durum_nedeni)
        self.assertIn("geçici olarak kapalı", kartlar[1].durum_nedeni)
        self.assertEqual(len(t.cagrilar), 3)                                    # arama + 429 + tek yineleme (yine 429)
        self.assertTrue(all(k.kunye.esas_no == "2099/1" and k.resmi_link for k in kartlar))   # künye ve link kartta kalır

    def test_ag_hatasi_tek_karti_etkiler(self):
        i, t = self.kur(arama_yaniti(oge("k1", tarih="02.02.2099"), oge("k2", tarih="01.02.2099")),
                        *iki_zaman_asimi("ağ hatası: zaman aşımı (TimeoutError)"), karar_yaniti(karar_html()))
        kartlar = kartlar_uret(i, i.arama("tahliye"), "tahliye", oku=2)
        self.assertEqual([k.durum for k in kartlar], [Durum.ERISILEMEDI, Durum.OKUNDU])
        self.assertIn("zaman aşımı", kartlar[0].durum_nedeni)
        self.assertEqual(len(t.cagrilar), 4)                                    # arama + metin (bir yeniden deneme) + metin

    def test_oku_ust_siniri_ve_gecersiz_deger(self):
        ogeler = [oge(f"k{n}", tarih=f"{n:02d}.02.2099") for n in range(1, 9)]
        yanitlar = [karar_yaniti(karar_html(tarih=f"{n:02d}.02.2099")) for n in range(8, 0, -1)]
        i, t = self.kur(arama_yaniti(*ogeler), *yanitlar)
        sonuc = i.arama("tahliye", siralama="tarih")
        kartlar = kartlar_uret(i, sonuc, "tahliye", oku=50)
        self.assertEqual(sum(k.durum is Durum.OKUNDU for k in kartlar), EN_COK_OKU)
        self.assertEqual(len(t.cagrilar), 1 + EN_COK_OKU)
        for kotu in (-1, 1.5, "2", True):
            with self.assertRaises(ValueError):
                kartlar_uret(i, sonuc, "tahliye", oku=kotu)

    def test_alaka_modunda_sunucu_sirasi_korunur_okunan_metin_etkilemez(self):
        i, _ = self.kur(arama_yaniti(oge("k1"), oge("k2", daire="Hukuk Genel Kurulu", tarih="05.02.2099")),
                        karar_yaniti(karar_html()),
                        karar_yaniti(karar_html(daire="Hukuk Genel Kurulu", tarih="05.02.2099", ek=" kira tespiti ")))
        sonuc = i.arama("kira tespiti", siralama="alaka")
        kartlar = kartlar_uret(i, sonuc, "kira tespiti", oku=2)
        self.assertEqual([k.kimlik for k in kartlar], ["k1", "k2"])
        self.assertEqual([k.alaka_sirasi for k in kartlar], [1, 2])
        self.assertEqual({k.durum for k in kartlar}, {Durum.OKUNDU})

    def test_bozuk_tarihli_karar_okunsa_da_okundu_olmaz(self):
        # Sunucu alanı "21.09.6006" türü bozuk tarih döndürürse metin okunsa ve künye metinde bulunsa bile OKUNDU verilmez.
        i, _ = self.kur(arama_yaniti(oge("k1", tarih="21.09.6006", kararNo="6006/2", esasNo="2099/1")),
                        karar_yaniti(karar_html(tarih="21.09.6006", karar="6006/2")))
        (kart,) = kartlar_uret(i, i.arama("tahliye"), "tahliye", oku=1)
        self.assertEqual(kart.durum, Durum.YALNIZ_KUNYE)
        self.assertIn("künye makul değil", kart.durum_nedeni)
        self.assertIn("gelecekte", kart.kunye_uyarisi)

    def test_iso_ve_str_tarih_uyusmazsa_uyari(self):
        i, _ = self.kur(arama_yaniti(oge("k1", kararTarihi="2099-03-09T21:00:00.000+00:00")),
                        karar_yaniti(karar_html()))
        (kart,) = kartlar_uret(i, i.arama("tahliye"), "tahliye", oku=1)
        self.assertEqual(kart.durum, Durum.YALNIZ_KUNYE)
        self.assertIn("iki tarih alanı uyuşmuyor", kart.kunye_uyarisi)
        self.assertEqual(kart.sozluk()["kunye_uyarisi"], kart.kunye_uyarisi)

    def test_tarih_ve_karar_no_yili_uyusmazligi(self):
        i, _ = self.kur(arama_yaniti(oge("k1", kararNo="2098/2", esasNo="2098/1")),
                        karar_yaniti(karar_html(karar="2098/2", esas="2098/1")))
        (kart,) = kartlar_uret(i, i.arama("tahliye"), "tahliye", oku=1)
        self.assertEqual(kart.durum, Durum.YALNIZ_KUNYE)
        self.assertIn("karar no yılı (2098) karar tarihinin yılıyla (2099) aynı değil", kart.kunye_uyarisi)

    def test_pdf_kararin_metni_sahte_cikariciyla_okunur(self):
        import base64
        i, _ = self.kur(zarf({"content": base64.b64encode(b"%PDF-1.4 uydurma").decode(), "mimeType": "application/pdf"}),
                        pdf_cikarici=lambda ham: karar_html().replace("<", " <"))
        kart, karar = kart_getir(i, "k1", Kunye("3. Hukuk Dairesi", "2099/1", "2099/2", "01.02.2099", "yargitay"))
        self.assertEqual(kart.durum, Durum.OKUNDU, kart.durum_nedeni)

    def test_bos_sonuc(self):
        i, _ = self.kur(arama_yaniti())
        self.assertEqual(kartlar_uret(i, i.arama("tahliye"), "tahliye", oku=3), [])


class KartGetir(Taban):
    def test_aramada_gorulen_kunye_ile_okundu(self):
        i, t = self.kur(arama_yaniti(oge("k1")), karar_yaniti(karar_html()))
        i.arama("tahliye")
        kart, karar = kart_getir(i, "k1")
        self.assertEqual(kart.durum, Durum.OKUNDU)
        self.assertEqual((kart.kunye.esas_no, kart.kunye.karar_no, kart.kunye.karar_tarihi), ("2099/1", "2099/2", "01.02.2099"))
        self.assertIn("Uydurma gerekçe", karar.metin)
        self.assertNotIn("metin", kart.sozluk())                                # kart metni taşımaz

    def test_kesinlesme_kunye_onbelleginden_gelir(self):
        i, _ = self.kur(arama_yaniti(oge("k1", tur="YERELHUKUK", daire="Uydurma 3. Asliye Hukuk Mahkemesi",
                                     kesinlesmeDurumu="KESİNLEŞTİ")),
                        karar_yaniti(karar_html(daire="Uydurma 3. Asliye Hukuk Mahkemesi")))
        i.arama("tahliye")
        kart, _ = kart_getir(i, "k1")
        self.assertEqual((kart.durum, kart.kunye.kesinlesme, kart.kunye.mahkeme_turu), (Durum.OKUNDU, "KESİNLEŞTİ", "yerel"))
        self.assertEqual(kart.sozluk()["kunye"]["kesinlesme"], "KESİNLEŞTİ")
        self.assertEqual(type(kart).sozlukten(kart.sozluk()), kart)

    def test_kunye_bilinmiyorsa_yalniz_kunye(self):
        i, _ = self.kur(karar_yaniti(karar_html()))
        kart, karar = kart_getir(i, "k9")
        self.assertEqual(kart.durum, Durum.YALNIZ_KUNYE)
        self.assertIn("künye bilinmiyor", kart.durum_nedeni)
        self.assertIsNotNone(karar.metin)

    def test_verilen_kunye_onceliklidir(self):
        i, _ = self.kur(arama_yaniti(oge("k1")), karar_yaniti(karar_html()))
        i.arama("tahliye")
        kart, _ = kart_getir(i, "k1", Kunye("3. Hukuk Dairesi", "2099/7", "2099/2", "01.02.2099", "yargitay"))
        self.assertEqual(kart.durum, Durum.YALNIZ_KUNYE)
        self.assertIn("esas no", kart.durum_nedeni)

    def test_erisim_siniri_erisilemedi_karti(self):
        i, t = self.kur(zarf({}, durum=403))
        kart, karar = kart_getir(i, "k1", Kunye("3. Hukuk Dairesi", "2099/1", "2099/2", "01.02.2099", "yargitay"))
        self.assertIsNone(karar)
        self.assertEqual(kart.durum, Durum.ERISILEMEDI)
        self.assertIn("HTTP 403", kart.durum_nedeni)
        self.assertEqual(kart.kunye.esas_no, "2099/1")
        self.assertEqual(len(t.cagrilar), 1)

    def test_gecersiz_kimlik_istek_atmadan_reddedilir(self):
        i, t = self.kur()
        with self.assertRaises(SorguReddedildi):
            kart_getir(i, "../etc")
        self.assertEqual(t.cagrilar, [])

    def test_metin_turu_desteklenmiyorsa_yalniz_kunye(self):
        import base64
        i, _ = self.kur(zarf({"content": base64.b64encode(b"uydurma").decode(), "mimeType": "image/tiff"}))
        kart, karar = kart_getir(i, "k1", Kunye("3. Hukuk Dairesi", "2099/1", "2099/2", "01.02.2099", "yargitay"))
        self.assertEqual(kart.durum, Durum.YALNIZ_KUNYE)
        self.assertIn("desteklenmiyor", kart.durum_nedeni)
        self.assertIsNone(karar.metin)


if __name__ == "__main__":
    import unittest
    unittest.main()
