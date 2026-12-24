"""karar_ara çıktı özeti ve boyutu. Varsayılan çıktıda ALAKA DOĞRULANMADI
kartlar listelenmez (yalnız sayı), kademe başına en çok 15 kart, en yeni ALAKALI kararın künyesi ve linki özette,
özet sayıları kartlarla tutarlı, KAYNAK LİNKLERİ ve EK yanıtın sonunda bir kez. Kademe 1 genel kurullardır; boş kademe için yer tutucu yok.
Ağsız; sentetik künyeler."""
import _yol  # noqa: F401  (ilk iş: src yolu, ayar yalıtımı, ağ engeli)

import json
import unittest

from test_karar_alaka import ILGILI, ILGISIZ, YARIM, Taban, Yonlendirici
from test_karar_istemci import oge

from hukukkit.daire import DAIRE, GENEL_KURUL
from hukukkit.mcp.araclar import Araclar, kart_suz


def liste(n_ilgili, n_yarim, n_bos):
    ogeler, metinler = [], {}
    for i in range(n_ilgili + n_yarim + n_bos):
        o = oge(f"k{i}", tarih=f"{(i % 27) + 1:02d}.0{(i % 9) + 1}.2099", esasNoSira=i + 1, kararNoSira=500 + i)
        ogeler.append(o)
        if i < n_ilgili:
            metinler[o["documentId"]] = ILGILI
        elif i < n_ilgili + n_yarim:
            metinler[o["documentId"]] = YARIM
    return ogeler, metinler


class CiktiOzeti(Taban):
    def cagir(self, liste_, metinler, **arg):
        bt = Yonlendirici(liste=liste_, metinler=metinler, yenilik=liste_ if arg.get("siralama") == "tarih" else ())
        a = Araclar(onbellek=self.kok, dizin_ayardan=False, karar_tasiyici=bt, saat=self.saat.simdi, uyu=self.saat.uyu,
                    gunluk=lambda _: None)
        r = a.cagir("karar_ara", {"sorgu": "kira tespit", "mahkeme": ["yargitay"], "adet": 40, **arg})
        self.assertFalse(r["isError"], r)
        return json.loads(r["content"][0]["text"])

    def test_dogrulanmadi_listelenmez_sayisi_yazilir(self):
        l, m = liste(6, 2, 20)
        y = self.cagir(l, m)
        siniflar = {k["alaka_sinifi"] for k in y["kartlar"]}
        self.assertNotIn("ALAKA DOĞRULANMADI", siniflar)
        oz = y["arama"]["ozet"]
        n_dogr = oz["ana_siniflar"]["ALAKA DOĞRULANMADI"]
        self.assertGreater(n_dogr, 0)
        self.assertEqual(oz["dogrulanmadi_notu"], f"DOĞRULANMADI: {n_dogr}; listelemek için dogrulanmadi=true")
        y2 = self.cagir(l, m, dogrulanmadi=True)
        self.assertIn("ALAKA DOĞRULANMADI", {k["alaka_sinifi"] for k in y2["kartlar"]})
        self.assertNotIn("dogrulanmadi_notu", y2["arama"]["ozet"])

    def test_ozet_sayilari_kartlarla_tutarli_ve_en_yeni_kunye_link(self):
        l, m = liste(6, 3, 10)
        y = self.cagir(l, m, dogrulanmadi=True, kademe_adet=200)
        oz = y["arama"]["ozet"]
        sayim = {}
        for k in y["kartlar"]:
            if not k.get("karsi_gorus"):
                sayim[k["alaka_sinifi"]] = sayim.get(k["alaka_sinifi"], 0) + 1
        self.assertEqual({c: n for c, n in oz["ana_siniflar"].items() if n}, sayim)
        self.assertEqual(sum(oz["ana_siniflar"].values()), len(y["kartlar"]))
        self.assertEqual(oz["ana_siniflar"], y["arama"]["alaka"]["siniflar"])        # alaka özeti ile aynı
        en = oz["en_yeni_alakali"]
        alakali = [k for k in y["kartlar"] if k["alaka_sinifi"] == "ALAKALI"]
        from hukukkit.daire import tarih_coz
        beklenen = max(alakali, key=lambda k: tarih_coz(k["karar_tarihi"]))
        self.assertEqual((en["atif"], en["resmi_baglanti"], en["karar_tarihi"]),
                         (beklenen["atif"], beklenen["resmi_baglanti"], beklenen["karar_tarihi"]))
        self.assertEqual(en["kart_no"], beklenen["kart_no"])
        self.assertEqual(y["arama"]["en_yeni_alakali_tarih"], en["karar_tarihi"])
        self.assertTrue(en["atif"].startswith("Yargıtay"))

    def test_kademe_basina_en_cok_15(self):
        l, m = liste(25, 0, 0)
        y = self.cagir(l, m, metin_kotasi=25, alaka_metin_sayisi=25)
        # Bedesten aralığı 4 sn (ag.KAYNAK_ARALIGI): 50 sn'lik çağrıda 25 metin okunamaz; devam=true ile tamamlanır
        for _ in range(4):
            if not (y["arama"].get("kismi") or {}).get("devam"):
                break
            y = self.cagir(l, m, metin_kotasi=25, alaka_metin_sayisi=25, devam=True)
        self.assertEqual(len(y["kartlar"]), 15)
        k3 = [g for g in y["arama"]["ozet"]["kademeler"] if g["kademe_no"] == DAIRE][0]
        self.assertEqual((k3["ALAKALI"], k3["gosterilen"], k3["listelenmeyen"]), (25, 15, 10))
        self.assertEqual(len(self.cagir(l, m, kademe_adet=5)["kartlar"]), 5)

    def test_bos_kademe_icin_yer_tutucu_yok(self):
        l, m = liste(2, 0, 0)
        y = self.cagir(l, m)
        self.assertEqual([g["kademe_no"] for g in y["arama"]["ozet"]["kademeler"]], [DAIRE])
        self.assertNotIn("İçtihadı Birleştirme", json.dumps(y["arama"]["ozet"], ensure_ascii=False))

    def test_kaynak_linkleri_ve_ek_sonda_bir_kez_yalniz_gosterilen_kartlar(self):
        l, m = liste(3, 0, 30)
        y = self.cagir(l, m)
        anahtarlar = list(y)
        self.assertEqual(anahtarlar[-4:], ["kaynak_linkleri", "ek", "yonerge", "uyari"][-len(anahtarlar[-4:]):]
                         if "yonerge" in y else anahtarlar[-4:])
        self.assertLess(anahtarlar.index("kartlar"), anahtarlar.index("kaynak_linkleri"))
        self.assertLess(anahtarlar.index("arama"), anahtarlar.index("kaynak_linkleri"))
        satirlar = [s for s in y["kaynak_linkleri"].splitlines() if s.startswith("- ")]
        self.assertEqual(len(satirlar), len(y["kartlar"]))                           # yalnız listelenen kartlar
        for s in satirlar:
            self.assertEqual(s.count("\n"), 0)
            self.assertIn(" — https://", s)                                          # tek satır künye + link
        metin = json.dumps(y, ensure_ascii=False)
        self.assertEqual(metin.count("KAYNAK LİNKLERİ (doğrulama için)"), 1)

    def test_cikti_boyutu_buyuk_aramada_tek_sayfa(self):
        l, m = liste(4, 0, 150)
        y = self.cagir(l, m, adet=100)
        self.assertEqual(y["cikti"]["toplam_sayfa"], 1)
        self.assertLessEqual(len(y["kartlar"]), 15)

    def test_tarih_siralamasinda_kartlar_gizlenmez(self):
        l, m = liste(0, 0, 5)
        y = self.cagir(l, m, siralama="tarih")
        self.assertEqual(len(y["kartlar"]), 5)


class Kademe1GenelKurullar(Taban):
    def test_genel_kurul_icin_tek_birimadi_istegi(self):
        # kol seçilince kademe 1 için TEK istek (birimAdi + tırnaklı ifade); Büyük Genel Kurul ayrıca aranmaz
        l, m = liste(2, 0, 0)
        bt = Yonlendirici(liste=l, metinler=m)
        s = self.kur(bedesten=bt).ara("kira tespit", kol="hukuk", mahkeme=["yargitay"])
        gk = [d for _, d in bt.cagrilar if d.get("birimAdi")]
        self.assertEqual(len(gk), 1)
        self.assertEqual((gk[0]["birimAdi"], gk[0]["phrase"]), ("Hukuk Genel Kurulu", '+"kira tespit"'))
        self.assertNotIn("Büyük", json.dumps(bt.cagrilar, ensure_ascii=False))
        self.assertEqual(s.alaka["genel_kurul"]["istek"], 1)

    def test_daire_turu_kurullar_kademe_1(self):
        from hukukkit.daire import daire_turu
        for tur, ad in (("yargitay", "Büyük Genel Kurulu"), ("yargitay_site", "Büyük Genel Kurulu"),
                        ("yargitay", "Hukuk Genel Kurulu"), ("yargitay", "İBBGK"),
                        ("danistay", "İdare Dava Daireleri Kurulu"), ("danistay", "Vergi Dava Daireleri Kurulu"),
                        ("danistay", "Danıştay İçtihatları Birleştirme Kurulu")):
            self.assertEqual(daire_turu(tur, ad).kademe, GENEL_KURUL, ad)


class KartSuz(unittest.TestCase):
    def test_bos_liste(self):
        gos, oz = kart_suz([], kol_aramasi=False)
        self.assertEqual((gos, oz["kademeler"], oz["en_yeni_alakali"]), ([], [], None))
        self.assertEqual(oz["dogrulanmadi_notu"], "DOĞRULANMADI: 0; listelemek için dogrulanmadi=true")


if __name__ == "__main__":
    unittest.main()
