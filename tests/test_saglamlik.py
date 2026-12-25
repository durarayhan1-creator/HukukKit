"""Sıra ekli madde listesi, sahipsiz madde uyarısı, "yalnız künye" notu, devam kaydında sorgu gizliliği, onama yönü, karşı oy,
kesik HTML ve eski metin uyarısı. Ağsız. YALNIZ UYDURMA METİN."""
import _yol  # noqa: F401  (ilk iş: src yolu, ayar yalıtımı, ağ engeli)

import json
import unittest
from pathlib import Path

from test_dogrula_hizmet import SahteKaynak
from test_ictihat_izi import seri
from test_mevzuat_istemci import HTML, KIMLIK, Taban as MevzuatTaban, metin_yaniti
from test_mevzuat_istemci_sinir import PDF_404
from test_sure_devam import Taban as AramaTaban, Yonlendirici, liste_kur

from hukukkit.dogrula.ayikla import ARALIK_UYARISI, SAHIPSIZ_MADDE, atiflar, madde_atiflari, taninmayanlar
from hukukkit.dogrula.hizmet import YALNIZ_KUNYE_NOTU
from hukukkit.hatalar import AgHatasi
from hukukkit.karar.arama import _sorgu_ac, _sorgu_gizle, _sorgu_sozleri
from hukukkit.karar.kademe import sonuc_coz
from hukukkit.mevzuat.kopru import ESKI_METIN_UYARISI, KopruKarti
from hukukkit.karar.tipler import Durum


def m(metin):
    return [(a.kanun, a.madde) for a in madde_atiflari(metin)]


class SiraEkliListe(unittest.TestCase):
    def test_listeler_butun_okunur(self):
        for metin, beklenen in (
                ("TMK'nın 166. ve 174. maddeleri uyarınca", [("TMK", "166"), ("TMK", "174")]),
                ("HMK'nın 107. ve 109. maddeleri", [("HMK", "107"), ("HMK", "109")]),
                ("HMK 107., 109. ve 110. maddeleri", [("HMK", "107"), ("HMK", "109"), ("HMK", "110")]),
                ("HMK'nın 107, 109 ve 110. maddelerine göre", [("HMK", "107"), ("HMK", "109"), ("HMK", "110")]),
                ("Türk Medeni Kanunu'nun 166. ve 174. maddeleri", [("Türk Medeni Kanunu", "166"), ("Türk Medeni Kanunu", "174")]),
                ("4721 sayılı Kanun'un 166 ncı ve 174 üncü maddeleri", [("4721", "166"), ("4721", "174")]),
                ("Anayasa'nın 10. ve 36. maddeleri", [("Anayasa", "10"), ("Anayasa", "36")]),
                ("TMK'nın 166. maddesi ile 174. maddesi", [("TMK", "166"), ("TMK", "174")]),
                ("HMK'nın geçici 1. ve 3. maddeleri", [("HMK", "geçici 1"), ("HMK", "geçici 3")])):
            with self.subTest(metin=metin):
                self.assertEqual(m(metin), beklenen)
                self.assertEqual(taninmayanlar(metin, atiflar(metin)), [])

    def test_fikra_korunur(self):
        a = madde_atiflari("HMK'nın 119/1 ve 120/2. maddeleri")
        self.assertEqual([(x.madde, x.fikra) for x in a], [("119", "1"), ("120", "2")])

    def test_aralikta_iki_uc_ve_uyari(self):
        a = madde_atiflari("TBK'nın 117 ila 119 uncu maddeleri")
        self.assertEqual([x.madde for x in a], ["117", "119"])
        self.assertTrue(all(ARALIK_UYARISI in x.uyarilar for x in a))

    def test_iki_kanun_karismaz(self):
        self.assertEqual(m("TBK'nın 49. maddesi ile HMK'nın 107. ve 109. maddeleri"),
                         [("TBK", "49"), ("HMK", "107"), ("HMK", "109")])

    def test_sahipsiz_madde_bildirilir(self):
        for metin in ("Bu nedenle 166. ve 174. maddeleri uygulanmalıdır.", "aynı Kanun'un 5. maddesi gereğince",
                      "ilgili yönetmeliğin 9. maddesi"):
            with self.subTest(metin=metin):
                t = taninmayanlar(metin, atiflar(metin))
                self.assertEqual([x[2] for x in t], [SAHIPSIZ_MADDE])

    def test_sozlesme_maddesi_mevzuat_sayilmaz(self):
        for metin in ("Taraflar arasındaki sözleşmenin 5. maddesi", "kira sözleşmesinin 7. ve 8. maddeleri",
                      "bilirkişi raporunun 3. maddesinde"):
            with self.subTest(metin=metin):
                self.assertEqual((m(metin), taninmayanlar(metin, atiflar(metin))), ([], []))


class YalnizKunye(unittest.TestCase):
    def test_eslesti_kartinda_kapsam_yazar(self):
        import test_dogrula_hizmet as t
        kaynak_kodu = Path(t.__file__).read_text(encoding="utf-8")
        self.assertIn("SahteKaynak", kaynak_kodu)
        from hukukkit.dogrula.hizmet import dogrula, rapor
        aday = {"mahkeme": "Yargıtay 3. Hukuk Dairesi", "daire": "3. Hukuk Dairesi", "esas": "2099/1", "karar": "2099/2",
                "tarih": "01.02.2099", "link": "https://ornek.test/k", "kaynak": "Deneme", "kimlik": "k1",
                "mahkeme_turu": "yargitay"}
        kartlar = dogrula("Yargıtay 3. HD, E. 2099/1 K. 2099/2, 01.02.2099", SahteKaynak([aday]))
        self.assertEqual(kartlar[0].sonuc, "EŞLEŞTİ")
        self.assertIn(YALNIZ_KUNYE_NOTU, kartlar[0].neden)
        self.assertIn(YALNIZ_KUNYE_NOTU, rapor(kartlar))


class SorguGizliligi(AramaTaban):
    def test_devam_kaydinda_sorgu_yok_ve_devam_ayni_sonucu_verir(self):
        liste, metinler = liste_kur(40)
        ki = self.kur(bedesten=Yonlendirici(liste=liste, metinler=metinler))
        sorgu = "kira tespit"
        s1 = ki.ara(sorgu, mahkeme=["yargitay"], adet=40)
        kayitlar = [p for p in (Path(self.kok) / "devam").rglob("*") if p.is_file()]
        self.assertTrue(kayitlar)
        for p in kayitlar:
            veri = json.loads(p.read_text(encoding="utf-8"))
            icerik = veri.get("veri", veri)
            for alan, deger in icerik.items():
                if alan not in ("ogeler", "okunan"):
                    self.assertNotIn("kira", json.dumps(deger, ensure_ascii=False).lower(), alan)
        s2 = ki.ara(sorgu, mahkeme=["yargitay"], adet=40, devam=True)
        self.assertIn("aday listesi önbellekten", s2.alaka["devam_notu"])
        self.assertEqual([x["sorgu"] for x in s2.listeler], [x["sorgu"] for x in s1.listeler])
        self.assertEqual(s2.alaka["okunan_metin"], 20)

    def test_gizle_ac_tersidir(self):
        sozler = _sorgu_sozleri("Ali Uydurma alacak", [("Ali Uydurma", [("ifade", '"Ali Uydurma"')])])
        veri = {"uyarilar": ["hariç: Uydurma, Ali", "Alim"], "ozetler": [{"sorgu": '"Ali Uydurma"', "n": 3, "x": None}],
                "ogeler": [{"mahkeme": "Ali"}], "tam": True}
        gizli = _sorgu_gizle(veri, sozler)
        self.assertNotIn("Uydurma", json.dumps(gizli["ozetler"] + gizli["uyarilar"], ensure_ascii=False))
        self.assertEqual(_sorgu_ac(gizli, sozler), veri)


class OnamaYonu(unittest.TestCase):
    def test_onama_ret_ve_kabulle_karsilastirilmaz(self):
        for ikili in (("ONAMA", "KABUL"), ("KABUL", "ONAMA"), ("ONAMA", "RET"), ("RET", "ONAMA")):
            self.assertEqual(seri(*ikili)["uyarilar"], [], ikili)

    def test_gercek_degisimler_surer(self):
        for ikili in (("ONAMA", "BOZMA"), ("DÜZELTİLEREK ONAMA", "KALDIRMA"), ("RET", "KABUL"), ("BOZMA", "RET")):
            self.assertEqual(len(seri(*ikili)["uyarilar"]), 1, ikili)


class KarsiOy(unittest.TestCase):
    def test_karsi_oydaki_sonuc_alinmaz(self):
        govde = "Uydurma gerekçe.\nSONUÇ: Hükmün ONANMASINA, oy çokluğuyla karar verildi.\n"
        for baslik in ("KARŞI OY", "KARŞI OY YAZISI", "(X) KARŞI OY", "Muhalefet Şerhi", "AYRIŞIK OY"):
            with self.subTest(baslik=baslik):
                metin = govde + baslik + "\nUydurma görüş.\nSONUÇ: Hükmün BOZULMASINA karar verilmelidir.\n"
                self.assertEqual(sonuc_coz(metin)[0], "ONAMA")

    def test_tek_satira_inmis_metin(self):
        self.assertEqual(sonuc_coz("Gerekçe. SONUÇ: Hükmün ONANMASINA karar verildi. KARŞI OY Görüşüm. SONUÇ: Hükmün "
                                   "BOZULMASINA karar verilmelidir.")[0], "ONAMA")

    def test_hukumden_onceki_karsi_oy_sozu_kesmez(self):
        self.assertEqual(sonuc_coz("KARŞI OY\nönceki kararın özeti\nSONUÇ: Hükmün BOZULMASINA karar verildi.")[0], "BOZMA")
        self.assertEqual(sonuc_coz("SONUÇ: Üyenin karşı oyu ve oy çokluğuyla hükmün BOZULMASINA karar verildi.")[0], "BOZMA")


class KesikHtml(MevzuatTaban):
    def test_yarim_sayfa_bulunamadi_sayilmaz(self):
        durum, b, govde = metin_yaniti(HTML)
        yarim = (durum, {**b, "Content-Length": str(len(govde) + 500)}, govde)
        i, _ = self.kur(yarim, PDF_404)
        with self.assertRaises(Exception) as c:
            i.belge(KIMLIK)
        self.assertIn("eksik gelmiş olabilir" if isinstance(c.exception, AgHatasi) else "kesin değil", str(c.exception))
        tam = (durum, {**b, "Content-Length": str(len(govde))}, govde)
        i, _ = self.kur(tam, onbellek=False)
        self.assertTrue(i.belge(KIMLIK)[0].maddeler)


class EskiMetin(unittest.TestCase):
    def test_degisen_maddede_uyari(self):
        from hukukkit.mevzuat.kopru import not_etiketleri
        etiketler = not_etiketleri("(Değişik: 1/2/2099-9999/3 md.)", "madde")
        k = KopruKarti("HMK", "m.1", Durum.OKUNDU, madde_bulundu=True, madde_metni="Uydurma metin", etiketler=etiketler)
        self.assertTrue(etiketler)
        self.assertIn(ESKI_METIN_UYARISI, k.metin())
        self.assertEqual(k.sozluk()["eski_metin_uyarisi"], ESKI_METIN_UYARISI)
        k = KopruKarti("HMK", "m.1", Durum.OKUNDU, madde_bulundu=True, madde_metni="Uydurma metin")
        self.assertNotIn(ESKI_METIN_UYARISI, k.metin())


if __name__ == "__main__":
    unittest.main()
