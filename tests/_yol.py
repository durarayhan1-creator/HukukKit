"""Testler için ortak hazırlık: src yolu, ayar yalıtımı ve AĞ ENGELİ. Her test dosyası ilk iş `import _yol` yapar.

- src/ içe aktarma yoluna eklenir (kurulum gerekmez).
- Kullanıcının gerçek ayarları okunmasın diye HUKUKKIT_* değişkenleri silinir, HUKUKKIT_AYAR var olmayan bir
  dosyaya yönlendirilir.
- Disk önbelleği geçici bir klasöre yönlendirilir (HUKUKKIT_ONBELLEK); süreç bitince silinir.
- Ağa çıkan her girişim (bağlanma, UDP/sendto/sendmsg, DNS çözümü, ssl sarmalama) çağrı anında AgEngeli verir:
  testler ağ kullanamaz. Engeli yoklarken gerçek ağ çağrısı yapılmaz (bkz. tests/test_ag_engeli.py).
- Tek istisna tests/canli/: yalnız HUKUKKIT_CANLI=1 iken çalışır ve ağı `ag_ac()` ile bilerek açar.
"""
import atexit
import contextlib
import os
import shutil
import socket
import sys
import tempfile
from pathlib import Path

CANLI = os.environ.get("HUKUKKIT_CANLI") == "1"     # silinmeden önce okunur
CANLI_SAYAC = os.environ.get("HUKUKKIT_CANLI_SAYAC")  # isteğe bağlı: canlı istek sayacı dosyası
CANLI_JSON = os.environ.get("HUKUKKIT_CANLI_JSON")    # isteğe bağlı: canlı alaka özeti (JSON)

KOK = Path(__file__).resolve().parent.parent
SRC = KOK / "src"
FIXTURES = Path(__file__).resolve().parent / "fixtures"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

for _ad in [a for a in os.environ if a.startswith("HUKUKKIT_")]:
    del os.environ[_ad]
os.environ["HUKUKKIT_AYAR"] = str(Path(tempfile.gettempdir()) / "hukukkit-testi-olmayan-ayar.toml")
ONBELLEK = Path(tempfile.mkdtemp(prefix="hukukkit-testi-onbellek-"))
os.environ["HUKUKKIT_ONBELLEK"] = str(ONBELLEK)
atexit.register(shutil.rmtree, ONBELLEK, True)

def sayaca_ekle(satir: str) -> None:
    """Canlı istek sayacına bir satır ekler; HUKUKKIT_CANLI_SAYAC verilmemişse hiçbir şey yapmaz."""
    if CANLI_SAYAC:
        with open(CANLI_SAYAC, "a", encoding="utf-8") as f:
            f.write(satir + "\n")


class AgEngeli(RuntimeError):
    """Testte ağa çıkma girişimi. OSError değildir: urllib gibi istemciler yutamasın."""


def _ag_yasak(*_a, **_k):
    raise AgEngeli("testlerde ağ erişimi yasak")


# (nesne, öznitelik) çiftleri. socket.socket yöntemleri SINIF düzeyinde yamalanır (örnek yaratılmadan, alt sınıflar
# ssl.SSLSocket dahil devralır). Çağrı anında hata verir; paket çıkmaz.
def _hedefler():
    import ssl
    h = [(socket.socket, a) for a in ("connect", "connect_ex", "sendto", "sendmsg", "send", "sendall")
         if hasattr(socket.socket, a)]       # sendmsg Windows'ta yoktur
    h += [(socket, a) for a in ("create_connection", "getaddrinfo", "gethostbyname", "gethostbyname_ex",
                                "gethostbyaddr", "getnameinfo", "fromfd")]
    h += [(ssl.SSLContext, a) for a in ("wrap_socket", "wrap_bio")]
    if hasattr(ssl, "wrap_socket"):          # 3.12'de kaldırıldı
        h.append((ssl, "wrap_socket"))
    return h


HEDEFLER = _hedefler()
_GERCEK_AG = {(n, a): getattr(n, a) for n, a in HEDEFLER}


def _engelle():
    for n, a in HEDEFLER:
        setattr(n, a, _ag_yasak)


_engelle()


@contextlib.contextmanager
def ag_ac():
    """YALNIZ tests/canli/ içindir: ağ engelini geçici olarak kaldırır. HUKUKKIT_CANLI=1 değilse hata verir."""
    if not CANLI:
        raise RuntimeError("canlı testler yalnız HUKUKKIT_CANLI=1 ile çalışır")
    for (n, a), g in _GERCEK_AG.items():
        setattr(n, a, g)
    try:
        yield
    finally:
        _engelle()

# Alaka-sıra öncesi davranışı sınayan testler için: yenilik geçişi ve alaka metin denetimi
# kapalı (istek sayıları ve sahte yanıt kuyrukları eski akışa göredir). Kullanım: @mock.patch.dict(os.environ, ESKI_ARAMA)
ESKI_ARAMA = {"HUKUKKIT_YENILIK_GECISI": "0", "HUKUKKIT_ALAKA_METIN_SAYISI": "0",
              "HUKUKKIT_AYM_METIN_SAYISI": "0"}   # AYM okuma sayısı genel değerden bağımsız


def dosya_ister(nesne):
    """MCP `dosya` parametresini sınayan testler: parametre güvenli açma olmayan platformda (Windows) bilerek kapalıdır."""
    import unittest

    from hukukkit.mevzuat.yerel import GUVENLI_ACMA
    return unittest.skipUnless(GUVENLI_ACMA, "dosya parametresi bu platformda kapalı")(nesne)
