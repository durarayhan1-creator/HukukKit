"""komut.py testleri (`hukukkit karar ara|getir|atif-listesi`): ağsız; sahte taşıyıcı ve sahte saat. Veriler uydurmadır."""
import _yol  # noqa: F401  (ilk iş: src yolu, ayar yalıtımı, ağ engeli)

import io
import json
import os
import sys
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

from test_karar_hizmet import karar_html
from test_karar_istemci import SahteTasiyici, Taban, arama_yaniti, karar_yaniti, oge, zarf

from hukukkit import cli
from hukukkit.karar import komut
from hukukkit.karar.atif import BASLIK_EK, BASLIK_KAYNAK
import datetime

# Uydurma künyeler 2099 yılındadır: gelecek tarih denetiminin dayanağı testte 2100'e çekilir.
_BUGUN = mock.patch("hukukkit.karar.kart.bugun", return_value=datetime.date(2100, 1, 1))


_TEK_PENCERE = mock.patch.dict(os.environ, {"HUKUKKIT_PENCERE_SAYISI": "1"})


def setUpModule():
    _BUGUN.start()
    _TEK_PENCERE.start()          # bu modül pencere dışı davranışı sınar; pencereli arama: test_karar_pencere


def tearDownModule():
    _TEK_PENCERE.stop()
    _BUGUN.stop()



ESKI_VARSAYILAN = "yargitay,danistay,istinaf,yerel,kyb"
# kol (otomatik dahil) çözülünce ana listelerden sonra kademe 1 için TEK genel kurul isteği gider
# (karar.arama adım 8). Sahte taşıyıcı kuyruğunda bu isteğin boş yanıtı.
GK_BOS = arama_yaniti()


class KomutTaban(Taban):
    def calistir(self, *argv, yanitlar=(), girdi=None, ust=False, aym=()):
        """(çıkış kodu, stdout, stderr, taşıyıcı). ust=True: `hukukkit` giriş noktasından çağırır (ağsız komutlar için).
        `aym`: AYM taşıyıcısının hazır yanıtları (taşıyıcı self.aym_tasiyici'da)."""
        t = SahteTasiyici(*yanitlar)
        self.aym_tasiyici = SahteTasiyici(*aym)
        argv = list(argv)
        if argv and argv[0] == "ara" and not {"--mahkeme", "--kol", "--dosya"} & set(argv):
            argv += ["--mahkeme", ESKI_VARSAYILAN]        # kol seçimi öncesi varsayılan: Bedesten türleri
        if argv and argv[0] in ("ara", "getir", "onbellek"):
            argv += ["--onbellek", str(self.kok)]
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err), mock.patch.object(sys, "stdin", io.StringIO(girdi or "")):
            try:
                if ust:
                    kod = cli.main(["karar", *argv])
                else:
                    kod = komut.main(argv, tasiyici=t, aym_tasiyici=self.aym_tasiyici, saat=self.saat.simdi,
                                     uyu=self.saat.uyu)
            except SystemExit as e:
                kod = e.code
        return kod, out.getvalue(), err.getvalue(), t


class Yardim(KomutTaban):
    def test_yardim_turkce(self):
        for argv in (["--help"], ["ara", "--help"], ["getir", "--help"], ["atif-listesi", "--help"]):
            with self.subTest(argv=argv):
                t = SahteTasiyici()
                out = io.StringIO()
                with redirect_stdout(out), self.assertRaises(SystemExit) as c:
                    komut.main(argv, tasiyici=t)
                self.assertEqual(c.exception.code, 0)
                metin = out.getvalue()
                self.assertIn("kullanım:", metin)
                self.assertNotIn("usage", metin.lower())
                self.assertNotIn("show this help", metin)
                self.assertEqual(t.cagrilar, [])
        genel = metin_al(["--help"])
        for parca in ("aym_bb", "aym_norm", "emsal (istinaf + yerel)", "CAPTCHA isteyen belge indirme uçları çağrılmaz",
                      "alaka_tarih"):
            self.assertIn(parca, genel)
        self.assertNotIn("YOKTUR", genel)
        self.assertIn("YİNELENMEZ", metin_al(["--help"]))

    def test_ust_giristen_yonlendirme_ve_genel_yardim(self):
        out = io.StringIO()
        with redirect_stdout(out):
            self.assertEqual(cli.main(["--help"]), 0)
        self.assertIn("hukukkit karar ara", out.getvalue())
        kod, out, err, _ = self.calistir("atif-listesi", girdi="[]", ust=True)
        self.assertEqual(kod, 0)
        self.assertIn(BASLIK_KAYNAK, out)

    def test_eksik_komut_ve_gecersiz_secim_turkce(self):
        for argv in ([], ["ara", "x", "--sirala", "rastgele"], ["bilinmeyen"]):
            with self.subTest(argv=argv):
                kod, out, err, t = self.calistir(*argv)
                self.assertEqual(kod, 2)
                self.assertIn("hata:", err)
                self.assertNotIn("error", err.lower())
                self.assertEqual(t.cagrilar, [])


def metin_al(argv):
    out = io.StringIO()
    with redirect_stdout(out):
        try:
            komut.main(argv)
        except SystemExit:
            pass
    return out.getvalue()


@mock.patch.dict(os.environ, _yol.ESKI_ARAMA)   # alaka-sıra öncesi akış (bkz. _yol)
class Ara(KomutTaban):
    def test_metin_ciktisi_tarih_sirali(self):
        kod, out, err, t = self.calistir("ara", "tahliye", "--mahkeme", "yargitay,danistay",
                                         yanitlar=[arama_yaniti(oge("k1", tarih="01.02.2099"), oge("k2", tarih="05.02.2099"), total=1234),
                                                  GK_BOS])
        # genel kurul sorgusu sonuç vermedi -> uyarı (kademe 1 boş)
        self.assertEqual((kod, err), (0, "UYARI: genel kurul sorgusu (Hukuk Genel Kurulu, +tahliye): genel kurul "
                                         "kararı bulunamadı\n"))
        self.assertEqual(t.cagrilar[1][1]["data"]["birimAdi"], "Hukuk Genel Kurulu")
        satirlar = out.splitlines()
        self.assertIn("sıralama: alaka_tarih (kademe, alaka sınıfı, ALAKALI içinde tarih yeni→eski, kaynağın sunucu "
                      "sırası)", satirlar[0])
        self.assertIn("sunucunun bildirdiği toplam: 1234 (doğrulanmamış)", satirlar[0])
        self.assertIn("önbellekten: hayır", satirlar[0])
        # ilk kademe ifade (tek sözcükte ifade = sözcük); 2 sonuç < 10 ama VE aynı sorgu: ek istek yok
        self.assertIn("bulundu | denenen kademeler: ifade | bulma kademesi: ifade | gönderilen sorgu: +tahliye", satirlar[1])
        self.assertTrue(satirlar[2].startswith("istek sayısı: "))
        # alaka özeti. Metin denetimi kapalı (ESKI_ARAMA): sunucu VE eşleşmesi tek başına ALAKALI sayılmaz.
        # kol satırı (mahkeme verildi: kol otomatik, eleme yok)
        self.assertTrue(satirlar[3].startswith("kol: "), satirlar[3])
        self.assertIn("eleme: uygulanmadı", satirlar[3])
        self.assertTrue(satirlar[4].startswith("içtihat izi: "), satirlar[4])     # özet satırı
        self.assertTrue(satirlar[5].startswith("en yeni ALAKALI karar tarihi: yok"))
        self.assertIn("okunan metin: 0, alakalı: 0", satirlar[5])
        self.assertTrue(satirlar[6].startswith("  alaka denetimi Bedesten (Yargıtay)"))
        ilk_kart = next(i for i, x in enumerate(satirlar) if x.startswith("1. "))
        self.assertTrue(satirlar[ilk_kart].startswith("1. Yargıtay 3. HD"))
        self.assertIn("01.02.2099", satirlar[ilk_kart])                 # sunucu sırası (tarih anahtar değil)
        self.assertIn("durum: YALNIZ_KÜNYE", out)
        self.assertIn("neden bu sonuç: alaka: ALAKA DOĞRULANMADI (metin çekilmedi (kaynak başına en çok 0 metin); sunucu "
                      "eşleşmesi tek başına alaka sayılmaz (ifade doğrulandı — sunucu (ifade kademesi))); bulma "
                      "kademesi: ifade (+tahliye); sıra: kademe → sınıf → kaynak sunucu sırası", out)
        self.assertIn("link: https://mevzuat.adalet.gov.tr/ictihat/k2", out)
        self.assertIn("özet: gösterilen: ALAKALI 0, ALAKA DOĞRULANMADI 2", out)
        self.assertEqual(out.count("tahliye"), 4)          # gönderilen sorgu (liste satırı + iki kart) + kol işareti
        self.assertEqual(t.cagrilar[0][1]["data"]["phrase"], "+tahliye")
        self.assertEqual(t.cagrilar[0][1]["data"]["itemTypeList"], ["YARGITAYKARARI", "DANISTAYKARAR"])

    def test_json_ciktisi_ve_atif_listesine_aktarma(self):
        kod, out, _, _ = self.calistir("ara", "tahliye", "--json", "--oku", "1",
                                       yanitlar=[arama_yaniti(oge("k1", tarih="01.02.2099"), oge("k2", tarih="05.02.2099")),
                                                 GK_BOS, karar_yaniti(karar_html(tarih="01.02.2099"))])
        self.assertEqual(kod, 0)
        veri = json.loads(out)
        self.assertEqual([k["durum"] for k in veri["kartlar"]], ["OKUNDU", "YALNIZ_KÜNYE"])
        self.assertEqual(set(veri["kartlar"][0]), {"tur", "kimlik", "kunye", "resmi_link", "durum", "durum_nedeni", "alinma_zamani",
                                                    "kaynak", "neden_bu_sonuc", "karar_tarihi", "alaka_sirasi",
                                                    "bulma_kademesi", "gonderilen_sorgu", "kunye_uyarisi",
                                                "pencere", "pencere_alaka_sirasi", "kaynak_sayfa", "alaka_sinifi",
                                                "alaka_gecis", "alaka_notu", "yenilik_gecisi", "kademe_no", "kademe",
                                                "daire_turu", "karar_sonucu", "karar_sonucu_ayrinti",
                                                "karsi_gorus"})
        self.assertEqual((veri["kartlar"][0]["bulma_kademesi"], veri["kartlar"][0]["gonderilen_sorgu"],
                          veri["kartlar"][0]["alaka_sirasi"], veri["kartlar"][0]["karar_tarihi"]),
                         ("ifade", "+tahliye", 1, "01.02.2099"))
        self.assertNotIn("guncellik", out)
        self.assertEqual(veri["kaynak"], "bedesten.adalet.gov.tr/emsal-karar")
        self.assertEqual([o["kademe"] for o in veri["listeler"]], ["ifade"])
        kod, out2, err, _ = self.calistir("atif-listesi", girdi=out)
        self.assertEqual((kod, err), (0, ""))
        kaynak, ek = out2.split(BASLIK_EK)
        self.assertIn(BASLIK_KAYNAK, kaynak)
        self.assertEqual(kaynak.count("\n- "), 2)
        self.assertIn("(durum: YALNIZ_KÜNYE; bkz. EK)", kaynak)
        self.assertEqual(ek.count("\n- "), 1)
        self.assertIn("durum: YALNIZ_KÜNYE — neden: tam metin istenmedi", ek)

    def test_kesinlesme_kartta_ve_ciktida(self):
        yanit = arama_yaniti(oge("k1", tur="ISTINAFHUKUK", daire="Uydurma Bölge Adliye Mahkemesi 3. Hukuk Dairesi",
                                 kesinlesmeDurumu="KESİNLEŞMEDİ"), oge("k2", tarih="01.01.2099"))
        kod, out, _, _ = self.calistir("ara", "tahliye", yanitlar=[yanit, GK_BOS])
        self.assertEqual(out.count("kesinleşme (kaynağın bildirdiği): KESİNLEŞMEDİ"), 1)
        self.kok = self.kok.parent / "o-json"
        kod, out, _, _ = self.calistir("ara", "tahliye", "--json", yanitlar=[yanit, GK_BOS])
        kunyeler = [k["kunye"] for k in json.loads(out)["kartlar"]]
        # kademe sırası — Yargıtay dairesi (kademe 3) BAM dairesinden (kademe 4) önce gelir.
        self.assertEqual([k["kesinlesme"] for k in kunyeler], [None, "KESİNLEŞMEDİ"])
        self.assertEqual(kunyeler[1]["mahkeme_turu"], "istinaf")

    def test_bos_sonuc(self):
        kod, out, _, _ = self.calistir("ara", "tahliye", yanitlar=[arama_yaniti(), GK_BOS])
        self.assertEqual(kod, 0)
        self.assertIn("sonuç yok", out)
        kod, out, _, _ = self.calistir("ara", "başka", "--json", yanitlar=[arama_yaniti(), GK_BOS])
        self.assertEqual((kod, json.loads(out)["kartlar"]), (0, []))

    def test_alaka_secenegi_ve_suzgecler(self):
        kod, out, _, t = self.calistir("ara", "tahliye", "--sirala", "alaka", "--tarih-bas", "01.02.2099", "--tarih-bit", "2099-02-28",
                                       "--kaynak-baslangic", "2", "--sayfa-boyu", "5", "--daire", "3. Hukuk Dairesi",
                                       yanitlar=[arama_yaniti(oge("k1"), start=5)])
        self.assertEqual(kod, 0)
        data = t.cagrilar[0][1]["data"]
        self.assertNotIn("sortFields", data)
        self.assertEqual((data["pageNumber"], data["pageSize"], data["birimAdi"]), (2, 5, "3. Hukuk Dairesi"))
        self.assertEqual((data["kararTarihiStart"], data["kararTarihiEnd"]), ("2099-01-31T21:00:00.000Z", "2099-02-28T20:59:59.999Z"))
        # alaka/tarih modunda kartta neden yazılır ("bu modda metin okunmadı").
        self.assertIn("neden bu sonuç: alaka: ALAKA DOĞRULANMADI (bu modda metin okunmadı (alaka sıralaması; "
                      "alaka_denetimi=true ile metin okunur)); bulma kademesi: ifade (+tahliye); alaka sırası 1 (kendi listesinde sunucu "
                      "sırası 6)", out)

    def test_sorgu_reddi_istek_atmadan_cikis_2(self):
        for argv in (["ara", ""], ["ara", "!!! ..."],
                     ["ara", "x", "--mahkeme", "sayistay"], ["ara", "x", "--adet", "101"],
                     ["ara", "x", "--tarih-bas", "32.13.2099"], ["ara", "x", "--oku", "9"], ["ara", "x", "--sayfa", "0"], ["ara", "x", "--kaynak-baslangic", "0"]):
            with self.subTest(argv=argv[1:]):
                kod, out, err, t = self.calistir(*argv)
                self.assertEqual(kod, 2)
                self.assertTrue(err.startswith("HATA: "))
                self.assertEqual((out, t.cagrilar, self.aym_tasiyici.cagrilar), ("", [], []))

    def test_erisim_siniri_cikis_1_ve_yineleme_yok(self):
        kod, out, err, t = self.calistir("ara", "tahliye", "--json", yanitlar=[zarf({}, durum=429)] * 2)   # 429: bir yineleme
        self.assertEqual(kod, 1)
        veri = json.loads(out)
        self.assertEqual((veri["durum"], veri["kartlar"]), ("ERİŞİLEMEDİ", []))
        self.assertIn("HTTP 429", veri["durum_nedeni"])
        self.assertIn("ERİŞİLEMEDİ: erişim sınırı", err)
        self.assertEqual(len(t.cagrilar), 2)
        # Aynı önbellek klasörüyle yeni çalıştırma: engel sürüyor, ağa gidilmez.
        kod, out, err, t2 = self.calistir("ara", "tahliye")
        self.assertEqual((kod, out, t2.cagrilar), (1, "", []))
        self.assertIn("geçici olarak kapalı", err)

    def test_captcha_html_ve_bozuk_json(self):
        for ad, yanit in (("html", (200, {"Content-Type": "text/html"}, b"<html>captcha</html>")),
                          ("bozuk", (200, {"Content-Type": "application/json"}, b"{bozuk")),
                          ("captcha", zarf(None, ust={"FMTY": "ERROR", "FMTE": "DisplayCaptcha"}))):
            with self.subTest(ad=ad):
                self.kok = self.kok.parent / f"o-{ad}"
                kod, out, err, t = self.calistir("ara", "tahliye", yanitlar=[yanit])
                self.assertEqual((kod, out, len(t.cagrilar)), (1, "", 1))
                self.assertIn("ERİŞİLEMEDİ", err)

    def test_oku_sirasinda_erisilemeyen_kart_cikis_1(self):
        kod, out, _, t = self.calistir("ara", "tahliye", "--oku", "2", "--json",
                                       yanitlar=[arama_yaniti(oge("k1", tarih="02.02.2099"), oge("k2", tarih="01.02.2099")),
                                                 zarf({}, durum=403)])
        self.assertEqual(kod, 1)
        self.assertEqual([k["durum"] for k in json.loads(out)["kartlar"]], ["ERİŞİLEMEDİ", "ERİŞİLEMEDİ"])
        self.assertEqual(len(t.cagrilar), 2)

    def test_onbellek_ikinci_calistirmada_ve_onbellek_yok(self):
        yanit = arama_yaniti(oge("k1"))
        self.assertEqual(self.calistir("ara", "tahliye", yanitlar=[yanit, GK_BOS])[0], 0)
        kod, out, _, t = self.calistir("ara", "tahliye")
        self.assertEqual((kod, t.cagrilar), (0, []))
        self.assertIn("önbellekten: evet", out)
        kod, out, _, t = self.calistir("ara", "tahliye", "--onbellek-yok", yanitlar=[yanit, GK_BOS])
        self.assertEqual((kod, len(t.cagrilar)), (0, 2))                       # ana liste + genel kurul sorgusu
        self.assertTrue(self.saat.uykular)                                      # süreçler arası bekleme uygulandı

    def test_bekleme_secenegi_ve_ortam_degiskeni(self):
        yanitlar = [arama_yaniti(oge("k1")), arama_yaniti(oge("k2"))]
        with mock.patch.object(komut, "istemci_kur", wraps=komut.istemci_kur) as kur:
            self.calistir("ara", "bir", "--bekleme", "5", yanitlar=yanitlar[:1])
            self.assertEqual(kur.call_args.kwargs["bekleme"], 5.0)
            kod, _, err, _ = self.calistir("ara", "iki", "--bekleme", "0.1", "--onbellek-yok", yanitlar=yanitlar[1:])
            self.assertEqual(kod, 0)
            self.assertIn("1 sn'nin altına inemez", err)
            with mock.patch.dict(os.environ, {komut.BEKLEME_ORTAM: "3,5"}):
                self.calistir("ara", "üç", "--onbellek-yok", yanitlar=[arama_yaniti()])
            self.assertEqual(kur.call_args.kwargs["bekleme"], 3.5)
        kod, _, err, t = self.calistir("ara", "x", "--bekleme", "hızlı")
        self.assertEqual((kod, t.cagrilar), (2, []))
        self.assertIn("bekleme saniye cinsinden sayı olmalı", err)


@mock.patch.dict(os.environ, _yol.ESKI_ARAMA)   # alaka-sıra öncesi akış (bkz. _yol)
class OnbellekKomutu(KomutTaban):
    def _doldur(self):
        self.calistir("ara", "tahliye", "--oku", "1",
                      yanitlar=[arama_yaniti(oge("k1"), oge("k2", tarih="01.01.2099")), GK_BOS,
                                karar_yaniti(karar_html())])
        return sorted(p.parent.name for p in self.kok.rglob("*.json"))

    def test_temizle_hepsini_siler_durumu_korur(self):
        self.assertEqual(self._doldur(), ["arama", "arama", "devam", "durum", "karar", "kunye", "kunye", "kunyeno"])   # kunyeno: numara dizini; devam: aday listesi ; 2. arama: genel kurul sorgusu
        kod, out, err, t = self.calistir("onbellek", "temizle")
        self.assertEqual((kod, err, t.cagrilar), (0, "", []))
        self.assertIn("önbellek: 7 girdi silindi", out)
        self.assertEqual(sorted(p.parent.name for p in self.kok.rglob("*.json")), ["durum"])   # hız sınırı kaydı durur
        kod, out, _, _ = self.calistir("onbellek", "temizle")
        self.assertIn("0 girdi silindi", out)

    def test_temizle_engel_kaydini_silmez(self):
        self.calistir("ara", "tahliye", yanitlar=[zarf({}, durum=429)] * 2)   # 429: bir kez beklenip yinelenir
        self.calistir("onbellek", "temizle")
        kod, _, err, t = self.calistir("ara", "tahliye")
        self.assertEqual((kod, t.cagrilar), (1, []))                             # engel sürüyor; ağa gidilmedi
        self.assertIn("geçici olarak kapalı", err)

    def test_suresi_dolan_yalniz_eskileri_siler(self):
        self._doldur()
        self.saat.t += 12 * 3600 + 1                                             # arama (12 saat) ve devam (6 saat) doldu; karar (7 gün) dolmadı
        kod, out, _, _ = self.calistir("onbellek", "temizle", "--suresi-dolan")
        self.assertIn("3 süresi dolmuş girdi silindi", out)                      # ana liste + genel kurul sorgusu + devam
        self.assertEqual(sorted(p.parent.name for p in self.kok.rglob("*.json")), ["durum", "karar", "kunye", "kunye", "kunyeno"])
        self.saat.t += 7 * 24 * 3600
        kod, out, _, _ = self.calistir("onbellek", "temizle", "--suresi-dolan")
        self.assertIn("2 süresi dolmuş girdi silindi", out)                      # karar metni ve numara dizini 7 günde düşer; künye 30 gün

    def test_yardim_ve_eksik_islem(self):
        kod, out, err, _ = self.calistir("onbellek")
        self.assertEqual(kod, 2)
        self.assertIn("hata:", err)
        self.assertNotIn("error", err.lower())


@mock.patch.dict(os.environ, _yol.ESKI_ARAMA)   # alaka-sıra öncesi akış (bkz. _yol)
class Getir(KomutTaban):
    KUNYE = ["--esas", "2099/1", "--karar", "2099/2", "--tarih", "01.02.2099", "--mahkeme-adi", "3. Hukuk Dairesi"]

    def test_verilen_kunye_ile_okundu(self):
        kod, out, err, t = self.calistir("getir", "k1", *self.KUNYE, yanitlar=[karar_yaniti(karar_html())])
        self.assertEqual((kod, err), (0, ""))
        self.assertIn("durum: OKUNDU", out)
        self.assertIn("link: https://mevzuat.adalet.gov.tr/ictihat/k1", out)
        self.assertNotIn("Uydurma gerekçe", out)                                 # --metin verilmedi
        self.assertEqual(t.cagrilar[0][1]["data"], {"documentId": "k1"})

    def test_metin_secenegi_ve_json(self):
        kod, out, _, _ = self.calistir("getir", "k1", *self.KUNYE, "--metin", yanitlar=[karar_yaniti(karar_html())])
        self.assertIn("Uydurma gerekçe", out)
        self.kok = self.kok.parent / "o2"
        kod, out, _, _ = self.calistir("getir", "k1", *self.KUNYE, "--metin", "--json", yanitlar=[karar_yaniti(karar_html())])
        veri = json.loads(out)
        self.assertEqual(veri["kart"]["durum"], "OKUNDU")
        self.assertIn("Uydurma gerekçe", veri["metin"])
        self.kok = self.kok.parent / "o3"
        kod, out, _, _ = self.calistir("getir", "k1", *self.KUNYE, "--json", yanitlar=[karar_yaniti(karar_html())])
        self.assertEqual(set(json.loads(out)), {"kart"})

    def test_kunyesiz_yalniz_kunye_aramadan_sonra_okundu(self):
        kod, out, _, _ = self.calistir("getir", "k1", "--onbellek-yok", yanitlar=[karar_yaniti(karar_html())])
        self.assertEqual(kod, 0)
        self.assertIn("durum: YALNIZ_KÜNYE", out)
        self.assertIn("künye bilinmiyor", out)
        self.calistir("ara", "tahliye", yanitlar=[arama_yaniti(oge("k1")), GK_BOS])     # künye önbelleğe girer
        kod, out, _, _ = self.calistir("getir", "k1", yanitlar=[karar_yaniti(karar_html())])
        self.assertIn("durum: OKUNDU", out)

    def test_uyusmayan_kunye(self):
        kod, out, _, _ = self.calistir("getir", "k1", "--esas", "2099/77", "--karar", "2099/2", yanitlar=[karar_yaniti(karar_html())])
        self.assertEqual(kod, 0)
        self.assertIn("durum: YALNIZ_KÜNYE", out)
        self.assertIn("esas no", out)

    def test_erisilemedi_cikis_1(self):
        kod, out, _, t = self.calistir("getir", "k1", *self.KUNYE, "--json", yanitlar=[zarf({}, durum=403)])
        self.assertEqual(kod, 1)
        kart = json.loads(out)["kart"]
        self.assertEqual((kart["durum"], kart["kunye"]["esas_no"]), ("ERİŞİLEMEDİ", "2099/1"))
        self.assertEqual(len(t.cagrilar), 1)

    def test_gecersiz_kimlik(self):
        kod, out, err, t = self.calistir("getir", "a b/c")
        self.assertEqual((kod, out, t.cagrilar), (2, "", []))
        self.assertIn("HATA: karar kimliği geçersiz", err)


class AtifListesi(KomutTaban):
    KART = {"kimlik": "k1", "kunye": {"mahkeme": "3. Hukuk Dairesi", "esas_no": "2099/1", "karar_no": "2099/2",
                                      "karar_tarihi": "01.02.2099", "mahkeme_turu": "yargitay"},
            "resmi_link": "https://mevzuat.adalet.gov.tr/ictihat/k1", "durum": "OKUNDU", "durum_nedeni": "tam metin alındı",
            "alinma_zamani": "2099-02-02T00:00:00Z", "kaynak": "bedesten.adalet.gov.tr/emsal-karar", "neden_bu_sonuc": ""}

    def test_dosyalardan_ve_bicimler(self):
        erisilemedi = dict(self.KART, kimlik="k2", durum="ERİŞİLEMEDİ", durum_nedeni="erişim sınırı: çok fazla istek", resmi_link=None)
        a, b = self.kok.parent / "a.json", self.kok.parent / "b.json"
        a.write_text(json.dumps({"kartlar": [self.KART]}, ensure_ascii=False), encoding="utf-8")
        b.write_text(json.dumps({"kart": erisilemedi}, ensure_ascii=False), encoding="utf-8")
        kod, out, err, t = self.calistir("atif-listesi", str(a), str(b))
        self.assertEqual((kod, err, t.cagrilar), (0, "", []))
        bloklar = out.split("\n\n")
        self.assertEqual(len(bloklar), 2)
        self.assertTrue(bloklar[0].startswith(BASLIK_KAYNAK + "\n- Yargıtay 3. HD"))
        self.assertIn("— https://mevzuat.adalet.gov.tr/ictihat/k1", bloklar[0])
        self.assertIn("— doğrulanamadı (durum: ERİŞİLEMEDİ; bkz. EK)", bloklar[0])
        self.assertTrue(bloklar[1].startswith(BASLIK_EK))
        self.assertIn("durum: ERİŞİLEMEDİ — neden: erişim sınırı: çok fazla istek — bağlantı yok", bloklar[1])
        kod, out, _, _ = self.calistir("atif-listesi", str(a), "--json")
        veri = json.loads(out)
        self.assertEqual(set(veri), {"kaynak_linkleri", "ek"})
        self.assertIn("(kayıt yok)", veri["ek"])

    def test_standart_girdi_tek_kart_ve_liste(self):
        for girdi in (json.dumps(self.KART), json.dumps([self.KART]), json.dumps({"kart": self.KART})):
            kod, out, _, _ = self.calistir("atif-listesi", "-", girdi=girdi)
            self.assertEqual(kod, 0)
            self.assertEqual(out.count("ictihat/k1"), 1)

    def test_hatali_girdi_cikis_2(self):
        yok = self.kok.parent / "yok.json"
        for argv, girdi, ileti in ((["atif-listesi"], "{bozuk", "geçerli JSON değil"),
                                   (["atif-listesi"], '{"baska": 1}', "kart bulunamadı"),
                                   (["atif-listesi"], json.dumps([dict(self.KART, durum="BİLİNMEYEN")]), "bilinmeyen durum"),
                                   (["atif-listesi", str(yok)], "", "okunamadı")):
            with self.subTest(ileti=ileti):
                kod, out, err, _ = self.calistir(*argv, girdi=girdi)
                self.assertEqual((kod, out), (2, ""))
                self.assertIn(ileti, err)
                self.assertNotIn(str(Path.home()), err)                         # iletide tam yol yok


if __name__ == "__main__":
    unittest.main()
