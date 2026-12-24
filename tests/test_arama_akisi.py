"""Arama akışının temel testleri. Uç durumlar test_arama_uc_durumlar.py'dedir. Ağsız: sahte taşıyıcı ve sahte istemciler; künye ve metinler uydurmadır (99. daire yoktur, 2099 yılı)."""
import _yol  # noqa: F401  (ilk iş: src yolu, ayar yalıtımı, ağ engeli)

import dataclasses
import datetime
import json
import unittest
from unittest import mock

from test_karar_alaka import ILGILI, SahteAym, SahteSite, Taban, Yonlendirici, so
from test_karar_istemci import oge

from hukukkit.karar.arama import EN_YENI_K, _tamamlayici, sira_birlestir
from hukukkit.karar.hizmet import karsi_sorgulari
from hukukkit.karar.siralama import ALAKALI
from hukukkit.karar.tipler import KAYNAK_AYM
from hukukkit.mcp.araclar import Araclar

_BUGUN = mock.patch("hukukkit.karar.kart.bugun", return_value=datetime.date(2100, 1, 1))


def setUpModule():
    _BUGUN.start()


def tearDownModule():
    _BUGUN.stop()


YAN = "Nafaka, kira tespiti ve tahliye davalarında ücret başlıklı 9. madde"


class Birlestirme(unittest.TestCase):
    def test_sunucu_sirasi_donusumlu(self):
        a = [so(f"yargitay-site:a{i}", "01.01.2099", i + 1) for i in range(3)]
        b = [so(f"yargitay-site:b{i}", "01.01.2099", i + 1) for i in range(2)]
        self.assertEqual([o.kimlik[-2:] for o in sira_birlestir([a, b])], ["a0", "b0", "a1", "b1", "a2"])
        self.assertEqual([o.alaka_sirasi for o in sira_birlestir([a, b])], [1, 2, 3, 4, 5])

    def test_tamamlayici_tablosu(self):
        self.assertEqual(_tamamlayici(("yargitay", "istinaf", "kyb")), ("yargitay_site", "uyap_emsal"))
        self.assertEqual(_tamamlayici(("yargitay_site",)), ("yargitay",))
        self.assertEqual(_tamamlayici(("danistay_ka",)), ("danistay",))
        self.assertEqual(_tamamlayici(("uyap_emsal",)), ())          # istinaf/yerel Bedesten'e ters geçiş yok


class KarsiSorgu(unittest.TestCase):
    def test_iki_tirnakli_ifade_ve_ortuk_hata_yok(self):
        q = karsi_sorgulari("kira tespit davası", ["davanın reddine", "bozulmasına"])
        self.assertEqual(q, ['+"kira tespit davası" +"davanın reddine"', '+"kira tespit davası" +"bozulmasına"'])
        self.assertFalse(any("davası bozulmasına" in x for x in q))     # istinaf/yerel karışmaz


class Akis(Taban):
    def test_snippet_yan_atif_metin_okunmadan_elenir(self):
        y1 = dataclasses.replace(so("yargitay-site:y1", "01.01.2099", 1), ozet_parca=YAN)
        y2 = dataclasses.replace(so("yargitay-site:y2", "02.01.2099", 2), ozet_parca="kira tespiti davası açılmıştır")
        site = SahteSite(sayfalar=[[y1, y2]], metinler={"yargitay-site:y2": ILGILI + " kira tespiti"})
        s = self.kur(site=site).ara('"kira tespiti"', mahkeme=["yargitay_site"], yenilik=False)
        self.assertEqual([o.kimlik for o in s.ogeler], ["yargitay-site:y2"])
        self.assertEqual(s.alaka["elenen_metinsiz"]["yan_atif"], 1)
        self.assertNotIn("yargitay-site:y1", site.getirilen)

    def test_aym_haric_yerel_uyarisi(self):
        class HaricAym(SahteAym):
            def arama(self, q, tur="aym_bb", no=1, **k):
                r = super().arama(q, tur, no, **k)
                return dataclasses.replace(r, haric_yerel=("mülkiyet",))
        a = [so("aym-bb:00000000-0000-4000-8000-000000000001", "01.05.2099", 1, tur="aym_bb", kaynak=KAYNAK_AYM)]
        s = self.kur(aym=HaricAym(kaynak=KAYNAK_AYM, sayfalar=[a])).ara("adil yargılanma -mülkiyet", mahkeme=["aym_bb"])
        self.assertTrue(any("hariç terimler sunucuya gönderilmedi" in u and "mülkiyet" in u for u in s.uyarilar))

    def test_tamamlama_uyarisi_kol_kaynaginda(self):
        class Bozuk(Yonlendirici):
            def __call__(self, url, govde, basliklar, zaman_asimi):
                if url.endswith("/searchDocuments"):
                    return 503, {}, b""
                return super().__call__(url, govde, basliklar, zaman_asimi)
        site = SahteSite(sayfalar=[[so("yargitay-site:y1", "01.01.2099")]], metinler={"yargitay-site:y1": ILGILI})
        ki = self.kur(bedesten=Bozuk(), site=site)
        s = ki.ara("kira tespit davası", kol="hukuk")
        self.assertTrue(any("ERİŞİLEMEDİ; Yargıtay Karar Arama ile tamamlandı" in u for u in s.uyarilar), s.uyarilar)
        self.assertIn("yargitay-site:y1", [o.kimlik for o in s.ogeler])
        # mahkeme açıkça verildiyse tamamlama yok
        self.setUp()
        s = self.kur(bedesten=Bozuk(), site=site).ara("kira tespit", mahkeme=["yargitay", "aym_bb"])
        self.assertFalse(any("tamamlan" in u for u in s.uyarilar))

    def test_en_yeni_blogu_en_cok_bes_ve_mcp_ciktisi(self):
        liste = [oge(f"k{i}", tarih="01.01.2099", esasNoSira=i + 1, kararNoSira=100 + i) for i in range(10)]
        yeni = [oge(f"n{i}", tarih=f"{20 - i:02d}.12.2099", esasNoSira=50 + i, kararNoSira=150 + i) for i in range(7)]
        metinler = {o["documentId"]: ILGILI for o in liste + yeni}
        bt = Yonlendirici(liste=liste, yenilik=yeni, metinler=metinler)
        a = Araclar(onbellek=self.kok, dizin_ayardan=False, karar_tasiyici=bt, saat=self.saat.simdi, uyu=self.saat.uyu,
                    gunluk=lambda _: None)
        r = a.cagir("karar_ara", {"sorgu": "kira tespit davası", "mahkeme": ["yargitay"], "alaka_metin_sayisi": 12,
                                  "sure_butcesi": 50})
        y = json.loads(r["content"][0]["text"])
        blok = y["arama"]["en_yeni"]
        self.assertLessEqual(len(blok["kararlar"]), EN_YENI_K)
        tarihler = [k["karar_tarihi"] for k in blok["kararlar"]]
        self.assertEqual(tarihler, sorted(tarihler, key=lambda t: t[6:] + t[3:5] + t[:2], reverse=True))
        self.assertTrue(all(k["alaka_sinifi"] in (ALAKALI, "ALAKA DOĞRULANMADI") for k in blok["kararlar"]))
        bloklar = y["kademeler"]
        self.assertTrue(bloklar[-1].get("en_yeni"))                    # kademe bloklarından sonra
        self.assertIn("en yeni bloğu:", y["arama"]["ozet"]["ozet_satiri"])
        self.assertIn("gösterilmeyen: KISMEN", y["arama"]["ozet"]["ozet_satiri"])
        ana = [k for k in y["kartlar"] if k["kart_no"] not in bloklar[-1]["kart_no"]]
        self.assertTrue(all(k["alaka_sinifi"] == ALAKALI for k in ana))   # KISMEN / DOĞRULANMADI listelenmez
        self.assertEqual({d["phrase"] for _, d in bt.cagrilar if d.get("sortFields")}, {'+"kira tespit davası"'})


if __name__ == "__main__":
    unittest.main()
