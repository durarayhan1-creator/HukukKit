"""Süreçler arası hız sınırı kilidi (POSIX fcntl.flock / Windows msvcrt.locking) testleri. Ağ yok: alt süreçler sahte taşıyıcı kullanır."""
import _yol  # noqa: F401  (ilk iş: src yolu, ayar yalıtımı, ağ engeli)

import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

from hukukkit.karar import onbellek as ob
from hukukkit.karar.onbellek import Onbellek

KILIT_DENE = """
import fcntl, os, sys
t = os.open(sys.argv[1], os.O_RDWR | os.O_CREAT, 0o600)
try:
    fcntl.flock(t, fcntl.LOCK_EX | fcntl.LOCK_NB)
    print("ALINDI")
except OSError:
    print("MESGUL")
"""

# Belirlenen ana kadar bekler, sonra tek bir arama yapar; isteğin "ağa çıktığı" anı dosyaya yazar.
YARIS = """
import json, sys, time
sys.path.insert(0, sys.argv[1])
from pathlib import Path
from hukukkit.karar.istemci import BedestenIstemcisi
from hukukkit.karar.onbellek import Onbellek
kok, kayit, baslangic = Path(sys.argv[2]), Path(sys.argv[3]), float(sys.argv[4])
def tasiyici(url, govde, basliklar, zaman_asimi):
    with open(kayit, "a", encoding="utf-8") as f:
        f.write(f"{time.time()}\\n")
    yanit = {"data": {"emsalKararList": [], "total": 0, "start": 0}, "metadata": {"FMTY": "SUCCESS"}}
    return 200, {"Content-Type": "application/json"}, json.dumps(yanit).encode("utf-8")
istemci = BedestenIstemcisi(Onbellek(kok), bekleme=1.0, tasiyici=tasiyici, onbellek_kullan=False)
time.sleep(max(0.0, baslangic - time.time()))
istemci.arama("tahliye")
"""


@unittest.skipIf(ob.fcntl is None, "fcntl yok (POSIX dışı sistem): kilit kullanılmaz")
class Kilit(unittest.TestCase):
    def setUp(self):
        gecici = tempfile.TemporaryDirectory()
        self.addCleanup(gecici.cleanup)
        self.kok = Path(gecici.name) / "onbellek"

    def _dene(self, yol: Path) -> str:
        return subprocess.run([sys.executable, "-I", "-B", "-c", KILIT_DENE, str(yol)], capture_output=True, text=True,
                              timeout=30).stdout.strip()

    def test_kilit_baska_sureci_dislar_ve_birakilir(self):
        depo = Onbellek(self.kok)
        yol = self.kok / "durum" / "son_istek.kilit"
        with depo.kilit("son_istek"):
            self.assertTrue(yol.is_file())
            self.assertEqual(self._dene(yol), "MESGUL")
        self.assertEqual(self._dene(yol), "ALINDI")
        self.assertEqual(yol.stat().st_mode & 0o777, 0o600)

    def test_kilit_adi_denetlenir_ve_istisnada_birakilir(self):
        depo = Onbellek(self.kok)
        with self.assertRaises(ValueError):
            with depo.kilit("../kacis"):
                pass
        with self.assertRaises(RuntimeError):
            with depo.kilit("son_istek"):
                raise RuntimeError("blok içinde hata")
        self.assertEqual(self._dene(self.kok / "durum" / "son_istek.kilit"), "ALINDI")

    def test_ayni_anda_baslayan_iki_surecten_biri_bekler(self):
        kayit = self.kok.parent / "istek-zamanlari.txt"
        baslangic = time.time() + 1.0
        komut = [sys.executable, "-I", "-B", "-c", YARIS, str(_yol.SRC), str(self.kok), str(kayit), repr(baslangic)]
        surecler = [subprocess.Popen(komut, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True) for _ in range(2)]
        for s in surecler:
            _, hata = s.communicate(timeout=60)
            self.assertEqual(s.returncode, 0, hata)
        zamanlar = sorted(float(x) for x in kayit.read_text(encoding="utf-8").split())
        self.assertEqual(len(zamanlar), 2)
        # Kilit olmasaydı ikisi de aynı anda (milisaniyeler içinde) çıkardı; kilitle ikincisi en az bekleme kadar sonra çıkar.
        self.assertGreaterEqual(zamanlar[1] - zamanlar[0], 0.95)
        self.assertGreaterEqual(zamanlar[0], baslangic - 0.05)


class SahteMsvcrt:
    """msvcrt.locking taklidi: ilk `hata` çağrıda OSError (kilit başkasında), sonra başarı."""
    LK_LOCK, LK_UNLCK = 1, 0

    def __init__(self, hata=0):
        self.hata, self.cagrilar = hata, []

    def locking(self, tutamak, kip, bayt):
        self.cagrilar.append((kip, bayt))
        if kip == self.LK_LOCK and self.hata > 0:
            self.hata -= 1
            raise OSError("kilit başkasında")


class CaprazPlatform(unittest.TestCase):
    """fcntl olmayan sistem (Windows) yolu, sahte msvcrt ile sınanır."""

    def setUp(self):
        gecici = tempfile.TemporaryDirectory()
        self.addCleanup(gecici.cleanup)
        self.depo = Onbellek(Path(gecici.name) / "onbellek")

    def test_fcntl_yoksa_msvcrt_kullanilir(self):
        from unittest import mock
        sahte = SahteMsvcrt()
        with mock.patch.object(ob, "fcntl", None), mock.patch.object(ob, "msvcrt", sahte):
            with self.depo.kilit("son_istek"):
                self.assertEqual(sahte.cagrilar, [(sahte.LK_LOCK, 1)])           # blok içinde kilit alınmış
            self.assertEqual(sahte.cagrilar, [(sahte.LK_LOCK, 1), (sahte.LK_UNLCK, 1)])

    def test_msvcrt_kilit_mesgulse_yeniden_dener(self):
        from unittest import mock
        sahte = SahteMsvcrt(hata=3)
        with mock.patch.object(ob, "fcntl", None), mock.patch.object(ob, "msvcrt", sahte):
            with self.depo.kilit("son_istek"):
                pass
        self.assertEqual([k for k, _ in sahte.cagrilar], [1, 1, 1, 1, 0])        # 3 başarısız + 1 başarılı + bırakma

    def test_msvcrt_hic_alinamazsa_kilitsiz_surer_ve_birakma_cagrilmaz(self):
        from unittest import mock
        sahte = SahteMsvcrt(hata=10**6)
        with mock.patch.object(ob, "fcntl", None), mock.patch.object(ob, "msvcrt", sahte), \
                mock.patch.object(ob, "_KILIT_DENEME", 4):
            with self.depo.kilit("son_istek"):
                pass
        self.assertEqual([k for k, _ in sahte.cagrilar], [1, 1, 1, 1])

    def test_ikisi_de_yoksa_kilitsiz_calisir(self):
        from unittest import mock
        with mock.patch.object(ob, "fcntl", None), mock.patch.object(ob, "msvcrt", None):
            with self.depo.kilit("son_istek"):
                calisti = True
        self.assertTrue(calisti)

    def test_blokta_hata_olsa_da_msvcrt_kilidi_birakilir(self):
        from unittest import mock
        sahte = SahteMsvcrt()
        with mock.patch.object(ob, "fcntl", None), mock.patch.object(ob, "msvcrt", sahte):
            with self.assertRaises(RuntimeError):
                with self.depo.kilit("son_istek"):
                    raise RuntimeError("blok içinde hata")
        self.assertEqual(sahte.cagrilar[-1], (sahte.LK_UNLCK, 1))


if __name__ == "__main__":
    unittest.main()
