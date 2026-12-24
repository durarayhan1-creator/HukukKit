"""Sade mevzuat kartı: dipnot imlerinin sıyrılması, dolgu cümlelerinin kaldırılması, alınma saati ve
önbellek işareti, 6 saatlik önbellek üst sınırı. Ağsız; sahte taşıyıcı ve sahte saat. YALNIZ UYDURMA VERİ."""
import _yol  # noqa: F401

import io
import json
import unittest
from contextlib import redirect_stderr, redirect_stdout

from test_mevzuat_istemci import HTML, KIMLIK, Taban, Tasiyici, metin_yaniti

from hukukkit.karar.atif import BASLIK_KAYNAK, atif_listesi
from hukukkit.karar.tipler import Durum
from hukukkit.mcp.araclar import Araclar
from hukukkit.mevzuat import komut
from hukukkit.mevzuat.istemci import ONBELLEK_UST_SINIR
from hukukkit.mevzuat.kart import MevzuatKarti, kart_metni, kart_satirlari, kart_uret
from hukukkit.mevzuat.tipler import alindi_metni, dipnot_imlerini_sil, madde_ilk_satiri

# Uydurma kanun adı ve kenar başlığına dipnot imi eklenmiş sentetik sayfa.
IMLI = (HTML.replace("<b>DENEME USULÜ KANUNU</b>".encode(),
                     '<b>DENEME USULÜ KANUNU</b><a href="#_ftn8">[8]</a><a href="#_ftn9">[9]</a>'.encode())
        .replace("<b>MADDE 1-</b> (1) Bu Kanunun amacı uydurma bir deneme yapmaktır.".encode(),
                 '<b>MADDE 1-</b> (1) Bu Kanunun amacı uydurma bir deneme yapmaktır.<a href="#_ftn7">[7]</a>'.encode()))

DOLGU = ("değişiklik notu bulunamadı", "güncellik doğrulanamadı", "kanıtlamaz", "hiç değişmediğini")


class DipnotImi(unittest.TestCase):
    def test_silinenler(self):
        for once, sonra in (("HARÇLAR KANUNU[1][2]", "HARÇLAR KANUNU"),
                            ("UYDURMA HARÇ KANUNU [1]", "UYDURMA HARÇ KANUNU"),
                            ("ödenir.[3] Sonraki cümle.", "ödenir. Sonraki cümle."),
                            ("tutar [12].", "tutar."),
                            ("(Değişik: 1/1/2099-9998/1 md.)[7] metin", "(Değişik: 1/1/2099-9998/1 md.) metin"),
                            ("“uydurma”[2] terim", "“uydurma” terim"),
                            ("yıl 2099[3]", "yıl 2099"),
                            ("[ESAS_NO_1][3]", "[ESAS_NO_1]"),
                            ("birinci satır[1]\nikinci satır [2]\nüçüncü", "birinci satır\nikinci satır\nüçüncü"),
                            ("Kenar başlığı[999]", "Kenar başlığı")):
            with self.subTest(once=once):
                self.assertEqual(dipnot_imlerini_sil(once), sonra)

    def test_korunanlar(self):
        for metin in ("(1) Bu fıkra uydurmadır.", "1.000 Türk lirası", "[1] numaralı bent", "bu [2] sayılı liste",
                      "m.[5] uyarınca", "md.[5]", "x [1][2] numaralı", "[1234]", "KANUNU[1234]", "a[1]b",
                      "[3] satır başı", "E.: [ESAS_NO_1], K.: [KARAR_NO_1]", "[a]", "[ 1 ]", "(12)"):
            with self.subTest(metin=metin):
                self.assertEqual(dipnot_imlerini_sil(metin), metin)

    def test_ardisik_imler_tutarli(self):
        """Ardışık imler ya tümüyle sıyrılır ya hiç sıyrılmaz (yarım iz kalmaz)."""
        for metin in ("a[1][2]b", "[1],[2]", "[1], [2]", "x[1][2][3]y", "[1];[2]"):
            with self.subTest(metin=metin):
                self.assertEqual(dipnot_imlerini_sil(metin), metin)
        for once, sonra in (("KANUNU[1][2][3]", "KANUNU"), ("ödenir.[1][2] Sonra", "ödenir. Sonra"),
                            ("madde 12 [1][2].", "madde 12."), ("yıl 2099[3][4]", "yıl 2099"),
                            ("KANUNU[1],[2]", "KANUNU,"), ("KANUNU [1], [2]", "KANUNU,")):
            with self.subTest(once=once):
                self.assertEqual(dipnot_imlerini_sil(once), sonra)

    def test_bos_ve_none(self):
        self.assertIsNone(dipnot_imlerini_sil(None))
        self.assertEqual(dipnot_imlerini_sil(""), "")


class AlindiMetni(unittest.TestCase):
    def test_bicim(self):
        self.assertEqual(alindi_metni("2099-02-03T07:05:00Z"), "alındı: 03.02.2099 10:05")     # Türkiye saati (UTC+3)
        self.assertEqual(alindi_metni("2099-02-03T22:30:00Z", True), "alındı: 04.02.2099 01:30 (önbellek)")
        self.assertEqual(alindi_metni(""), "alındı: bilinmiyor")
        self.assertEqual(alindi_metni("biçimsiz"), "alındı: biçimsiz")


class SadeKart(Taban):
    def kart(self, html=IMLI, madde="1", **ek):
        i, t = self.kur(metin_yaniti(html), **ek)
        return kart_uret(i, KIMLIK, madde, rg=False), i, t

    def test_ad_ve_baslik_imsiz_notlar_yok(self):
        k, _, _ = self.kart()
        self.assertEqual(k.kanun_adi, "DENEME USULÜ KANUNU")
        self.assertEqual(k.atif, "DENEME USULÜ KANUNU (9999 sayılı) m.1")
        metin = kart_metni(k)
        self.assertTrue(metin.startswith("DENEME USULÜ KANUNU (9999 sayılı) m.1 (Amaç)\n"))
        self.assertNotRegex(metin, r"\[\d{1,3}\]")
        k2, _, _ = self.kart(HTML, "2")
        # `notlar` alanı yok (dipnot ayrıntısı taşınmaz)
        self.assertFalse(hasattr(k2, "notlar"))
        self.assertNotIn("notlar", k2.sozluk())
        self.assertNotIn("not [", kart_metni(k2))                           # düz metinde yok
        self.assertNotIn("DEĞİŞİKLİK NOTU", kart_metni(k2))

    def test_dolgu_ve_tarih_satiri_yok(self):
        k1, _, _ = self.kart(HTML, "1")
        k2, _, _ = self.kart(HTML, "2")
        for k in (k1, k2):
            metin = kart_metni(k).lower()
            for d in DOLGU + ("son değişiklik",):
                self.assertNotIn(d, metin)
        self.assertIn("UYARI: AYM iptal notu var; maddeyi resmî PDF'te okuyun.", kart_satirlari(k2))

    def test_alindi_ve_onbellek(self):
        k, _, t = self.kart(HTML, "1")
        self.assertFalse(k.onbellekten)
        self.assertEqual(len(t.cagrilar), 1)
        satir = next(s for s in kart_satirlari(k) if s.startswith("kimlik:"))
        self.assertRegex(satir, r"\| alındı: \d{2}\.\d{2}\.\d{4} \d{2}:\d{2} \| kaynak:")
        self.assertNotIn("(önbellek)", satir)
        self.saat.t += 3600                                                  # yeni istemci, aynı disk önbelleği
        i2, t2 = self.kur()
        k2 = kart_uret(i2, KIMLIK, "1", rg=False)
        self.assertEqual(t2.cagrilar, [])
        self.assertTrue(k2.onbellekten)
        self.assertEqual(k2.alinma_zamani, k.alinma_zamani)                  # ilk alınışın saati
        self.assertIn("(önbellek)", kart_metni(k2))
        self.assertTrue(MevzuatKarti.sozlukten(k2.sozluk()).onbellekten)

    def test_onbellek_en_cok_6_saat(self):
        self.assertEqual(ONBELLEK_UST_SINIR, 6 * 3600)
        self.kart(HTML, "1")
        self.saat.t += 6 * 3600 - 60                                         # sınır içinde: istek yok
        i2, t2 = self.kur()
        self.assertTrue(kart_uret(i2, KIMLIK, "1", rg=False).onbellekten)
        self.assertEqual(t2.cagrilar, [])
        self.saat.t += 120                                                   # 6 saati aştı: yeniden istek
        i3, t3 = self.kur(metin_yaniti())
        k3 = kart_uret(i3, KIMLIK, "1", rg=False)
        self.assertEqual((len(t3.cagrilar), k3.onbellekten), (1, False))

    def test_kaynak_linkleri_bicimi_degismez(self):
        k, _, _ = self.kart()
        liste = atif_listesi([k]).kaynak_linkleri
        self.assertTrue(liste.startswith(BASLIK_KAYNAK))
        self.assertIn("- DENEME USULÜ KANUNU (9999 sayılı) m.1 — https://www.mevzuat.gov.tr/mevzuat?MevzuatNo=9999"
                      "&MevzuatTur=1&MevzuatTertip=5 · PDF: https://www.mevzuat.gov.tr/MevzuatMetin/1.5.9999.pdf "
                      "(PDF'te \"MADDE 1\" arayın)", liste)

    def test_eski_json_imleri_sozlukten_temizlenir(self):
        k, _, _ = self.kart(HTML, "1")
        d = k.sozluk()
        d["kanun_adi"], d["kenar_basligi"] = "DENEME USULÜ KANUNU[1][2]", "Amaç[3]"
        k2 = MevzuatKarti.sozlukten(d)
        self.assertEqual((k2.kanun_adi, k2.kenar_basligi), ("DENEME USULÜ KANUNU", "Amaç"))

    def test_ilk_satir_imsiz(self):
        i, _ = self.kur(metin_yaniti(IMLI))
        s = i.madde_getir(KIMLIK, "1")
        self.assertIn("[7]", s.madde.metin)                                  # ham madde nesnesi imi korur
        self.assertEqual(madde_ilk_satiri(s.madde), "MADDE 1- (1) Bu Kanunun amacı uydurma bir deneme yapmaktır.")


class KomutVeMcp(Taban):
    def calistir(self, *argv, yanitlar=()):
        t = Tasiyici(*yanitlar)
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            kod = komut.main(list(argv) + ["--onbellek", str(self.kok)], tasiyici=t, saat=self.saat.simdi, uyu=self.saat.uyu)
        return kod, out.getvalue()

    def test_cli_madde_ve_kart(self):
        kod, out = self.calistir("madde", "1.5.9999", "1", yanitlar=[metin_yaniti(IMLI)])
        self.assertEqual(kod, 0)
        self.assertTrue(out.startswith("DENEME USULÜ KANUNU m.1 (Amaç)\n"))
        self.assertIn("deneme yapmaktır.\n", out)
        self.assertNotRegex(out, r"\[\d{1,3}\]")
        self.assertNotIn("yürürlük tablosu:", out)
        self.assertRegex(out, r"\nalındı: \d{2}\.\d{2}\.\d{4} \d{2}:\d{2}\n")
        kod, out = self.calistir("madde", "1.5.9999", "1", "--json")
        veri = json.loads(out)
        self.assertNotIn("[7]", veri["metin"])
        self.assertTrue(veri["onbellekten"])
        kod, out = self.calistir("kart", "1.5.9999", "1")
        self.assertIn("(önbellek)", out)
        self.assertNotRegex(out, r"\[\d{1,3}\]")

    def test_mcp_kart_metni(self):
        araclar = Araclar(onbellek=self.kok, dizin_ayardan=False, mevzuat_tasiyici=Tasiyici(metin_yaniti(IMLI)),
                          saat=self.saat.simdi, uyu=self.saat.uyu, gunluk=[].append)
        s = araclar.cagir("mevzuat_madde", {"kanun": "1.5.9999", "madde": "1"})["structuredContent"]
        k = s["kartlar"][0]
        self.assertEqual(k["durum"], Durum.OKUNDU.value)
        self.assertIs(k["onbellekten"], False)
        self.assertTrue(k["kart_metni"].startswith("DENEME USULÜ KANUNU (9999 sayılı) m.1 (Amaç)"))
        self.assertIn("alındı: ", k["kart_metni"])
        self.assertNotRegex(k["kart_metni"] + s["madde"]["metin"] + s["kaynak_linkleri"], r"\[\d{1,3}\]")
        self.assertNotIn("notlar", s["madde"])
        s2 = araclar.cagir("mevzuat_kart", {"kanun": "1.5.9999", "maddeler": ["1"]})["structuredContent"]
        self.assertIn("(önbellek)", s2["kartlar"][0]["kart_metni"])
        for d in DOLGU:
            self.assertNotIn(d, json.dumps(s2, ensure_ascii=False).lower())
        aciklamalar = {t["name"]: t["description"] for t in araclar.tanimlar()}
        self.assertIn("6 saat", aciklamalar["mevzuat_kart"])
        self.assertIn("madde metni", aciklamalar["mevzuat_madde"])


class DogrulaMaddeKarti(unittest.TestCase):
    def test_bulunan_kanun_adi_imsiz(self):
        from test_dogrula_hizmet import SahteKaynak, madde_sonucu
        from hukukkit.dogrula.hizmet import dogrula, rapor
        kartlar = dogrula("TBK m.49 uydurma.", SahteKaynak(madde=madde_sonucu(kanun_adi="UYDURMA BORÇLAR KANUNU[1][2]")))
        self.assertEqual(kartlar[0].bulunan, "UYDURMA BORÇLAR KANUNU")
        self.assertIn("- Bulunan: UYDURMA BORÇLAR KANUNU (mevzuat.gov.tr)", rapor(kartlar))


if __name__ == "__main__":
    unittest.main()
