"""MCP sunucusu: stdio üzerinde JSON-RPC 2.0; isteğe bağlı HTTP kipi.

Araçlar: karar_ara, karar_getir, mevzuat_madde, mevzuat_kart, degisiklik_koprusu, dogrula, atif_listesi. --grup ile yalnız bir grup açılır
(hukukkit-karar, hukukkit-mevzuat, hukukkit-dogrula girişleri bunu kullanır). Her araç çıktısı kartlarla birlikte durum
(OKUNDU, YALNIZ_KÜNYE, ERİŞİLEMEDİ), resmî bağlantı ve kaynak adı taşır; OKUNDU olmayanlar EK listesine düşer.
atif_listesi yalnız bu sunucu sürecinde üretilmiş kartları listeler.

Stdout yalnız protokol iletileri içindir; günlükler stderr'e yazılır (sorgu, künye, metin ve dosya yolu yazılmaz).

Mevzuat araçlarının `dosya` parametresi yalnız HUKUKKIT_MEVZUAT_DIZIN (ya da ayar dosyasında mevzuat_dizin) ile verilen
klasörün altındaki dosyaları okur: göreli yol, '..' yok, yolda sembolik bağ yok. Ayar yoksa `dosya` kapalıdır.

--http PORT: isteğe bağlı HTTP kipi (varsayılan kapalı; POST /mcp). Varsayılan adres 127.0.0.1'dir ve yalnız yerel istemci
kabul edilir. Tünel arkasında ya da başka adreste çalışmak için HUKUKKIT_MCP_ANAHTAR zorunludur:
  hukukkit mcp anahtar                                  (rastgele anahtar üretir ve yazar)
  HUKUKKIT_MCP_ANAHTAR=... hukukkit mcp --http 8765 --http-host ornek.example.com
İstemci adresi: https://ornek.example.com/mcp/<anahtar> ya da /mcp ile "Authorization: Bearer <anahtar>". Anahtar komut
satırı argümanı olarak alınmaz (süreç listesinde görünür) ve günlüğe yazılmaz. Sunucu tek kullanıcı içindir: anahtarı bilen
herkes aynı kart kaydını (atif_listesi) görür.

Karar araçları yalnız yardımcıdır; atıfları resmî kaynaktan siz doğrulayın (mevzuat kartları sadedir: sabit
uyarı/not satırı ve dipnot ayrıntısı yok). Ağ kuralları karar ve mevzuat komutlarıyla aynıdır
(hız sınırı; zaman aşımı ve kopan bağlantıda bir yeniden deneme; 429'da kaynak başına 10 dk'da bir kez beklenip
devam edilir, ikinci 429'da ERİŞİLEMEDİ; öteki erişim sınırlarında yineleme yok).
"""
from __future__ import annotations

import argparse
import os
import secrets
import sys
from pathlib import Path

from ..arg import Ayristirici, akislari_hazirla
from ..ayar import AyarHatasi


def _ayristirici(prog: str) -> Ayristirici:
    ap = Ayristirici(prog=prog, description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--http", type=int, metavar="PORT", help="HTTP kipini aç (varsayılan kapalı)")
    ap.add_argument("--http-adres", metavar="IPV4", default=None,
                    help="HTTP kipinde bağlanılacak adres (varsayılan 127.0.0.1; başkası anahtar ister)")
    ap.add_argument("--http-host", metavar="ALAN", action="append", default=[],
                    help="tünelin ya da ters vekilin izinli alan adı; yinelenebilir (anahtar ister)")
    ap.add_argument("--http-origin", metavar="ORIGIN", action="append", default=[],
                    help="tarayıcıdan bağlanan istemcinin izinli Origin değeri; yinelenebilir (anahtar ister)")
    ap.add_argument("--http-dakikada", metavar="N", type=int, default=None,
                    help="HTTP kipinde dakikadaki en çok istek (varsayılan 120)")
    ap.add_argument("--grup", choices=("karar", "mevzuat", "dogrula"),
                    help="yalnız bir araç grubunu aç (ayrı MCP girişleri: hukukkit-karar, hukukkit-mevzuat, hukukkit-dogrula)")
    ap.add_argument("--onbellek", metavar="KLASÖR", type=Path,
                    help="önbellek klasörü (ya da HUKUKKIT_ONBELLEK / ayar dosyası; verilmezse kullanıcı önbellek klasörü)")
    return ap


def main(argv: list[str] | None = None, prog: str = "hukukkit mcp", *, girdi=None, cikti=None, **test) -> int:
    """`girdi`, `cikti` (ikili akışlar) ve `test` (Araclar'a geçen sahte taşıyıcı/saat) yalnız test içindir."""
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv == ["anahtar"]:
        print(secrets.token_urlsafe(32))
        return 0
    ap = _ayristirici(prog)
    a = ap.parse_args(argv)
    if a.http is None and (a.http_adres or a.http_host or a.http_origin or a.http_dakikada is not None):
        ap.error("--http-adres, --http-host, --http-origin ve --http-dakikada yalnız --http PORT ile kullanılır")
    from . import sunucu
    from .araclar import Araclar
    from .protokol import Isleyici
    http = None
    if a.http is not None:
        try:
            http = sunucu.http_ayari(a.http, a.http_adres or sunucu.HTTP_ADRESI,
                                     anahtar=os.environ.get(sunucu.ANAHTAR_DEGISKENI), hostlar=a.http_host,
                                     originler=a.http_origin,
                                     dakikada=sunucu.DAKIKADA_ISTEK if a.http_dakikada is None else a.http_dakikada)
        except ValueError as hata:
            print(f"HATA: --http: {hata}", file=sys.stderr)
            return 2
    try:
        # HTTP kipinde `dosya` parametresi ayardan bağımsız kapalıdır: uzaktan gelen istek yerel dosya okutamaz
        araclar = Araclar(**{"onbellek": a.onbellek, "grup": a.grup, "dizin_ayardan": http is None, **test})
    except AyarHatasi as hata:
        print(f"HATA: {hata}", file=sys.stderr)
        return 2
    isleyici = Isleyici(araclar)
    if http is not None:
        return sunucu.http_calistir(isleyici, a.http, ayar=http)
    durum = "açık" if araclar.dosya_acik else ("kapalı: platform desteklemiyor" if araclar.dizin is not None else "kapalı")
    print(f"{araclar.sunucu_adi} mcp: stdio hazır (dosya parametresi {durum})", file=sys.stderr, flush=True)
    return sunucu.stdio_calistir(isleyici, girdi, cikti)


def _grup_main(grup: str) -> int:
    akislari_hazirla()
    return main(["--grup", grup] + sys.argv[1:], prog=f"hukukkit-{grup}")


def karar_main() -> int:
    """`hukukkit-karar`: yalnız karar araçları (karar_ara, karar_getir, atif_listesi)."""
    return _grup_main("karar")


def mevzuat_main() -> int:
    """`hukukkit-mevzuat`: yalnız mevzuat araçları (mevzuat_madde, mevzuat_kart, atif_listesi)."""
    return _grup_main("mevzuat")


def dogrula_main() -> int:
    """`hukukkit-dogrula`: yalnız doğrulama aracı (dogrula)."""
    return _grup_main("dogrula")


if __name__ == "__main__":
    sys.exit(main())
