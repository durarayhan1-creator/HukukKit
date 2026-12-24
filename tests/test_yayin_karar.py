"""Yayın öncesi düzeltmeler: atıf ayıklama, doğrulama girdisi, beklenmeyen yanıt ve dosya okuma dayanıklılığı."""
import _yol  # noqa: F401  (ilk iş: src yolu, ayar yalıtımı, ağ engeli)

import io
import json
import plistlib
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from hukukkit.dogrula import komut
from hukukkit.dogrula.ayikla import TARIH_COZULEMEDI, karar_atiflari, tarih_coz
from hukukkit.dogrula.hizmet import atif_coz, karar_dogrula, link_blogu
from hukukkit.dogrula.karsilastir import BICIM, FARKLI, no_karsilastir
from hukukkit.karar import kayit
from hukukkit.karar.hatalar import ErisimSiniriHatasi
from hukukkit.karar.istemci import BedestenIstemcisi
from hukukkit.karar.onbellek import Onbellek
from hukukkit.karar.yargitay_site import YargitaySiteIstemcisi


def _json_yaniti(nesne):
    return 200, {"content-type": "application/json"}, json.dumps(nesne).encode("utf-8")


class AyiklamaTesti(unittest.TestCase):
    def test_noktasiz_i_ayli_tarih_cokmez(self):
        for yazim in ("12 NISAN 2024", "12 Nisan 2024"):
            self.assertEqual(tarih_coz(yazim), "12.04.2024")
        self.assertEqual(tarih_coz("3 EKIM 2024"), "03.10.2024")

    def test_iso_tarih(self):
        self.assertEqual(tarih_coz("2024-03-12"), "12.03.2024")

    def test_ayni_numara_farkli_daire_ayri_atif(self):
        a = karar_atiflari("Yargıtay 3. HD, E. 2099/1 K. 2099/2.\n\nYargıtay 9. HD, E. 2099/1 K. 2099/2.")
        self.assertEqual([x.daire for x in a], ["3. Hukuk Dairesi", "9. Hukuk Dairesi"])

    def test_ayni_atif_yinelenirse_tek(self):
        a = karar_atiflari("Yargıtay 3. HD, E. 2099/1 K. 2099/2.\n\nAnılan E. 2099/1 K. 2099/2 sayılı karar.")
        self.assertEqual(len(a), 1)

    def test_numara_kirpilmaz(self):
        self.assertEqual(karar_atiflari("E. 2099/123456789"), [])
        self.assertEqual(karar_atiflari("12099/5 E."), [])


class BaslikYazimiTesti(unittest.TestCase):
    def test_buyuk_harf_ve_satirli_kunye(self):
        for yazim in ("ESAS NO: 2020/1 KARAR NO: 2021/2", "Esas No : 2020/1 / Karar No : 2021/2",
                      "Esas No. 2020/1\nKarar No. 2021/2", "ESAS NO: 2020/1\nKARAR NO: 2021/2"):
            a = karar_atiflari(yazim)
            self.assertEqual([(x.esas, x.karar) for x in a], [("2020/1", "2021/2")], yazim)

    def test_daire_ve_karar_tarihi(self):
        a = karar_atiflari("YARGITAY 3. HUKUK DAİRESİ\nESAS NO: 2020/1\nKARAR NO: 2021/2\nKARAR TARİHİ: 12.03.2021")
        self.assertEqual((a[0].mahkeme_turu, a[0].daire, a[0].tarih), ("yargitay", "3. Hukuk Dairesi", "12.03.2021"))

    def test_dosya_kunyesi_atif_degil(self):
        for yazim in ("DOSYA NO: 2099/1 E.", "DOSYA NO : 2099/1 ESAS", "ESAS NO: 2099/1\n\nDAVACI: X"):
            self.assertEqual(karar_atiflari(yazim), [], yazim)
        self.assertEqual(len(karar_atiflari("Yargıtay 3. HD E. 2099/1 sayılı dosya")), 1)

    def test_gecersiz_tarih(self):
        a = karar_atiflari("Yargıtay 3. HD, E. 2099/1 K. 2099/2, 45.01.2024")[0]
        self.assertIsNone(a.tarih)
        self.assertIn(TARIH_COZULEMEDI, a.uyarilar)

        class Kaynak:
            def karar_ara(self, atif):
                return {"adaylar": [{"daire": "3. Hukuk Dairesi", "esas": "2099/1", "karar": "2099/2",
                                     "tarih": "05.01.2024", "link": "https://ornek.invalid/k", "kaynak": "x"}]}

        kart = karar_dogrula(1, a, Kaynak(), oku=False)
        self.assertEqual(kart.sonuc, "KISMİ")
        self.assertIn("tarih ✘", link_blogu([kart]))


class AtifSozlukTesti(unittest.TestCase):
    taban = {"mahkeme": "Yargıtay 3. HD", "esas": "2099/1", "karar": "2099/2"}

    def test_cozulemeyen_tarih_ve_numara_reddedilir(self):
        for ek in ({"tarih": "mart 2024"}, {"esas": "2099-1"}):
            self.assertEqual(atif_coz({**self.taban, **ek})[0].tur, "karar")
            self.assertTrue(hasattr(atif_coz({**self.taban, **ek})[0], "neden"), ek)

    def test_iso_tarih_dusmez(self):
        self.assertEqual(atif_coz({**self.taban, "tarih": "2024-03-12"})[0].tarih, "12.03.2024")

    def test_ayri_daire_alani_dusmez(self):
        a = atif_coz({"mahkeme": "Yargıtay", "daire": "3. Hukuk Dairesi", "esas": "2099/1"})[0]
        self.assertEqual((a.mahkeme_turu, a.daire), ("yargitay", "3. Hukuk Dairesi"))

    def test_farkli_daire_eki(self):
        self.assertEqual(no_karsilastir("2012/3-320", "2012/9-320"), FARKLI)
        self.assertEqual(no_karsilastir("2012/3-320", "2012/320"), BICIM)


class KomutGirdisiTesti(unittest.TestCase):
    def test_stdin_utf8(self):
        girdi = io.TextIOWrapper(io.BytesIO("\ufeffYargıtay".encode("utf-8")), encoding="ascii")
        with mock.patch("sys.stdin", girdi):
            self.assertEqual(komut._metin("-"), "Yargıtay")


class SemaDegisikligiTesti(unittest.TestCase):
    """Tanınmayan kayıtlar "sonuç yok" sayılmaz."""

    def test_bedesten(self):
        yanit = {"metadata": {"FMTY": "SUCCESS"}, "data": {"emsalKararList": [{"id": "1"}], "total": 1}}
        with tempfile.TemporaryDirectory() as k:
            i = BedestenIstemcisi(Onbellek(Path(k)), tasiyici=lambda *a: _json_yaniti(yanit), uyu=lambda s: None)
            with self.assertRaises(ErisimSiniriHatasi):
                i.arama("tahliye")

    def test_yargitay_site(self):
        with tempfile.TemporaryDirectory() as k:
            i = YargitaySiteIstemcisi(Onbellek(Path(k)), uyu=lambda s: None,
                                      tasiyici=lambda *a: _json_yaniti({"content": [{"uuid": "x"}], "totalElements": 1}))
            with self.assertRaises(ErisimSiniriHatasi):
                i.arama("tahliye")


class DosyaTesti(unittest.TestCase):
    def test_okunamayan_durum_dosyasi_silinmez(self):
        with tempfile.TemporaryDirectory() as k:
            depo = Onbellek(Path(k))
            depo.durum_yaz("engel", {"a": 1})
            with mock.patch.object(Path, "read_text", side_effect=PermissionError):
                self.assertIsNone(depo.durum_oku("engel"))
            self.assertEqual(depo.durum_oku("engel"), {"a": 1})

    def test_windows_replace_yinelenir(self):
        import os
        asil, cagri = os.replace, []

        def bir_kez_hata(a, b):
            cagri.append(1)
            if len(cagri) == 1:
                raise PermissionError
            asil(a, b)

        with tempfile.TemporaryDirectory() as k, mock.patch("os.replace", bir_kez_hata):
            depo = Onbellek(Path(k))
            depo.durum_yaz("engel", {"a": 1})
            self.assertEqual(depo.durum_oku("engel"), {"a": 1})

    def test_bozuk_webarchive(self):
        veri = plistlib.dumps({"WebSubresources": 1, "WebSubframeArchives": 2,
                               "WebMainResource": {"WebResourceData": b"<p>x</p>"}}, fmt=plistlib.FMT_BINARY)
        with self.assertRaises(kayit.YerelDosyaHatasi):
            kayit.karar_sayfasi_oku(veri)


if __name__ == "__main__":
    unittest.main()
