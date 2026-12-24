"""Sayfalı kaynaklar (UYAP Emsal, Danıştay Karar Arama, AYM): kaynak başına tek sayfa (kaynak_sayfa_sayisi yalnız denetlenir), ifade < 10 sonuçta VE eklenir, sunucu sırası. Ağsız: sahte
taşıyıcı ve sahte saat; kayıtlar uydurma (2099)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _yol  # noqa: E402,F401  (ilk iş: src yolu, ayar yalıtımı, ağ engeli)

import datetime  # noqa: E402
import os  # noqa: E402
import tempfile  # noqa: E402
import unittest  # noqa: E402
from unittest import mock  # noqa: E402

from test_karar_aym import UUID, aym_bb, aym_yaniti  # noqa: E402
from test_karar_istemci import SahteSaat, SahteTasiyici, arama_yaniti, oge  # noqa: E402

from hukukkit.karar.arama import istemci_kur  # noqa: E402
from hukukkit.karar.hatalar import SorguReddedildi  # noqa: E402
from hukukkit.karar.hizmet import kartlar_uret  # noqa: E402
from hukukkit.karar.onbellek import Onbellek  # noqa: E402
from hukukkit.karar.pencere import VARSAYILAN_SAYFA_SAYISI, sayfa_sayisi_coz  # noqa: E402

_BUGUN = mock.patch("hukukkit.karar.kart.bugun", return_value=datetime.date(2100, 1, 1))


def setUpModule():
    _BUGUN.start()


def tearDownModule():
    _BUGUN.stop()


def eo(kimlik, tarih, **ek):
    return oge(kimlik, tarih=tarih, tur="ISTINAFHUKUK", daire="Uydurma Bölge Adliye Mahkemesi 3. Hukuk Dairesi",
               esasNoSira=int("".join(c for c in kimlik if c.isdigit()) or 1), **ek)


def uuid(n):
    return f"00000000-0000-4000-8000-{n:012d}"


class Taban(unittest.TestCase):
    def setUp(self):
        g = tempfile.TemporaryDirectory()
        self.addCleanup(g.cleanup)
        self.kok = Path(g.name) / "o"
        self.saat = SahteSaat()

    def kur(self, *yanitlar, aym=()):
        self.t = SahteTasiyici(*yanitlar)
        self.ta = SahteTasiyici(*aym)
        return istemci_kur(Onbellek(self.kok, saat=self.saat.simdi), tasiyici=self.t, aym_tasiyici=self.ta,
                           saat=self.saat.simdi, uyu=self.saat.uyu)


class SayfaAyari(unittest.TestCase):
    def test_varsayilan_ortam_ve_sinir(self):
        # geriye uyum: değer denetlenir, arama kaynak başına tek sayfa çeker
        self.assertEqual((VARSAYILAN_SAYFA_SAYISI, sayfa_sayisi_coz()), (1, 1))
        self.assertEqual(sayfa_sayisi_coz(2), 2)
        with mock.patch.dict(os.environ, {"HUKUKKIT_KAYNAK_SAYFA_SAYISI": "3"}):
            self.assertEqual(sayfa_sayisi_coz(), 3)
        for kotu in (0, 6, True, "3", 2.0):
            with self.subTest(kotu=kotu), self.assertRaises(SorguReddedildi):
                sayfa_sayisi_coz(kotu)


@mock.patch.dict(os.environ, _yol.ESKI_ARAMA)   # en yeni bloğu ve metin denetimi kapalı (istek sayıları)
class Emsal(Taban):
    """Kaynak başına tek istek; ifade < 10 sonuçta VE eklenir."""

    def test_kaynak_basina_tek_sayfa_ve_ve_dolgusu(self):
        i = self.kur(arama_yaniti(eo("e1", "01.01.2099"), eo("e2", "02.01.2099"), total=2),     # ifade
                     arama_yaniti(eo("e2", "02.01.2099"), eo("e3", "05.06.2099"), total=500))   # VE (e2 yineleniyor)
        s = i.ara("kira tespit davası", mahkeme=["uyap_emsal"], kaynak_sayfa_sayisi=3)          # sayfa sayısı yok sayılır
        self.assertEqual(len(self.t.cagrilar), 2)
        self.assertEqual([c[1]["data"].get("andKelimeler") for c in self.t.cagrilar][1], ["kira", "tespit", "davası"])
        self.assertEqual([c[1]["data"]["pageSize"] for c in self.t.cagrilar], [10, 10])
        oz = s.listeler[0]
        self.assertEqual((oz["durum"], oz["kademe"], oz["ek_kademe"], oz["ek_eklenen"], oz["tekil_sonuc"]),
                         ("bulundu", "ifade", "VE", 1, 3))
        self.assertEqual([o.kimlik for o in s.ogeler], ["emsal:e1", "emsal:e2", "emsal:e3"])   # sunucu sırası
        self.assertEqual([o.kademe for o in s.ogeler], ["ifade", "ifade", "VE"])
        self.assertTrue(all(o.kaynak_sayfa is None for o in s.ogeler))

    def test_ifade_on_sonuc_verirse_ve_istenmez(self):
        i = self.kur(arama_yaniti(*[eo(f"e{n}", "01.01.2099") for n in range(1, 11)], total=500))
        s = i.ara("kira tespit davası", mahkeme=["uyap_emsal"])
        self.assertEqual(len(self.t.cagrilar), 1)
        self.assertEqual(s.listeler[0]["denenen"], ["ifade"])

    def test_ilk_istek_hatasi_ve_kademesine_gecmez(self):
        i = self.kur((503, {}, b""))
        with self.assertRaises(Exception):
            i.ara("kira tespit davası", mahkeme=["uyap_emsal"], adet=2)                   # tek liste: hata yükselir
        self.assertEqual(len(self.t.cagrilar), 1)

    def test_gecersiz_sayfa_sayisi_istek_atmaz(self):
        i = self.kur()
        with self.assertRaises(SorguReddedildi):
            i.ara("kira tespit davası", mahkeme=["uyap_emsal"], kaynak_sayfa_sayisi=9)
        self.assertEqual(self.t.cagrilar, [])

    def test_baslangic_sayfasi(self):
        i = self.kur(arama_yaniti(eo("e1", "01.01.2099"), total=500), arama_yaniti(eo("e2", "02.01.2099"), total=500))
        i.ara("kira tespit davası", mahkeme=["uyap_emsal"], adet=1, sayfa=4)
        self.assertEqual([c[1]["data"].get("pageNumber") for c in self.t.cagrilar], [4])


@mock.patch.dict(os.environ, _yol.ESKI_ARAMA)
class Aym(Taban):
    def test_aym_tek_sayfa_sunucu_sirasi(self):
        i = self.kur(aym=(aym_yaniti(aym_bb(uuid(1), basvuru="2099/1", tarih="2099-01-01"),
                                     aym_bb(uuid(2), basvuru="2099/2", tarih="2099-03-01"), total=90),))
        s = i.ara("adil yargılanma", mahkeme=["aym_bb"], adet=2)
        self.assertEqual([c[1]["page"] for c in self.ta.cagrilar], [1])                    # 2 = adet: VE istenmez
        self.assertEqual(self.ta.cagrilar[0][1]["query"], '+"adil yargılanma"')
        self.assertEqual(self.t.cagrilar, [])                                             # Bedesten'e istek yok
        kartlar = kartlar_uret(i, s, "adil yargılanma", 0)
        self.assertEqual([k.kimlik for k in kartlar], [f"aym-bb:{uuid(1)}", f"aym-bb:{uuid(2)}"])   # sunucu sırası
        self.assertNotEqual(UUID, uuid(1))


class Arayuzler(unittest.TestCase):
    def test_cli_ve_mcp_parametresi(self):
        from hukukkit.karar import komut
        from hukukkit.mcp import araclar
        sema = {t["name"]: t for t in araclar.arac_tanimlari(False)}["karar_ara"]["inputSchema"]["properties"]
        self.assertEqual((sema["kaynak_sayfa_sayisi"]["minimum"], sema["kaynak_sayfa_sayisi"]["maximum"]), (1, 5))
        a = komut._ayristirici("hukukkit karar").parse_args(["ara", "kira", "--kaynak-sayfa-sayisi", "2"])
        self.assertEqual(a.kaynak_sayfa_sayisi, 2)

if __name__ == "__main__":
    unittest.main()
