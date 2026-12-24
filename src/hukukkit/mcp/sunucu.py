"""Taşıma: stdio (varsayılan) ve isteğe bağlı HTTP (MCP "Streamable HTTP"). Yalnız standart kütüphane.

stdio: her satır bir JSON-RPC iletisidir (UTF-8, satır sonu ayırır). Stdout YALNIZ protokol iletileri içindir; araç çalışırken
`sys.stdout` stderr'e yönlendirilir, böylece kazara yazılan bir satır protokolü bozmaz. Günlükler stderr'e gider.
Satır üst sınırı EN_COK_ILETI bayttır; aşılırsa satır atılır ve -32600 döner. `notifications/cancelled` ile iptal edilen
istek sıradaysa hiç çalıştırılmaz, çalışıyorsa yanıtı gönderilmez.

HTTP (`--http PORT`): varsayılan KAPALI, varsayılan adres 127.0.0.1. Uç: POST /mcp ya da (anahtar varsa) POST /mcp/<anahtar>;
gövde tek JSON-RPC iletisi, yanıt application/json (bildirimde 202, gövdesiz). GET ve öteki yöntemler 405: SSE akışı ve oturum
yoktur, Mcp-Session-Id yok sayılır. TLS yoktur; dışarı açılacaksa önüne TLS'li tünel ya da ters vekil konur.

Erişim denetimi:
- Anahtarsız kip yalnız loopback adresine bağlanır, yalnız loopback Host başlığını kabul eder ve vekil/tünel başlığı
  (X-Forwarded-For vb.) taşıyan isteği reddeder.
- Anahtar varsa her istekte istenir: adres yolunda (yanlışsa 404) ya da `Authorization: Bearer` ile (yanlışsa 401).
  Karşılaştırma sabit zamanlıdır; anahtar, adres yolu ve başlıklar günlüğe ve hata yanıtına yazılmaz.
- DNS yeniden bağlamaya karşı Host ve (varsa) Origin izin listesindedir; değilse 403. CORS başlığı gönderilmez.
- Gövde üst sınırı EN_COK_ILETI (413); istek okuma süresi, eşzamanlı bağlantı, sırada bekleyen çağrı ve dakikadaki istek
  sayısı sınırlıdır. Araç çağrıları tek tek işlenir (kaynağa paralel istek yok).
"""
from __future__ import annotations

import base64
import binascii
import collections
import contextlib
import dataclasses
import hmac
import http.server
import ipaddress
import itertools
import json
import os
import queue
import re
import sys
import threading
import time
import urllib.parse

from .protokol import (BASLIK_UYUSMAZ, GECERSIZ_ISTEK, GECERSIZ_PARAMETRE, OTURUMSUZ, SURUM_YOK, TUM_SURUMLER, YONTEM_YOK,
                       Isleyici, coz, hata_yaniti, kimlik_gecerli, meta_surumu, surum_hatasi)

EN_COK_ILETI = 4 * 1024 * 1024
HTTP_ADRESI = "127.0.0.1"
YEREL_ADLAR = ("127.0.0.1", "localhost")

ANAHTAR_DEGISKENI = "HUKUKKIT_MCP_ANAHTAR"
EN_AZ_ANAHTAR = 32
OKUMA_SURESI = 20.0             # başlıkların ve gövdenin tamamı bu sürede gelmeli (damla damla gönderme)
EN_COK_BAGLANTI = 32            # aynı anda açık bağlantı
EN_COK_BEKLEYEN = 8             # çalışan ve sırada bekleyen araç çağrısı
KUYRUK_BEKLEME = 120.0          # sıradaki çağrı en çok bu kadar bekler (sn)
DAKIKADA_ISTEK = 120            # varsayılan istek hızı sınırı
_BOSALT = 64 * 1024             # ret yanıtından önce okunup atılan en çok gövde (bağlantı sıfırlanmadan yanıt ulaşsın)
VEKIL_BASLIKLARI = ("Forwarded", "X-Forwarded-For", "X-Forwarded-Host", "X-Forwarded-Proto", "X-Real-IP", "Via",
                    "CF-Connecting-IP")


def _yaz(cikti, yanit: dict) -> None:
    # ensure_ascii: tek başına vekil karakter (ör. "\ud800") içeren kimlik ya da metin kodlamada patlamasın.
    cikti.write(json.dumps(yanit, ensure_ascii=True, separators=(",", ":")).encode("ascii") + b"\n")
    cikti.flush()


def _satir_oku(girdi, sinir: int) -> tuple[bytes | None, bool]:
    """(satır, aşıldı mı). Satır None ise girdi bitti. Sınırı aşan satırın kalanı satır sonuna kadar atılır."""
    satir = girdi.readline(sinir + 1)
    if not satir:
        return None, False
    if len(satir) > sinir and not satir.endswith(b"\n"):
        while True:
            parca = girdi.readline(65536)
            if not parca or parca.endswith(b"\n"):
                break
        return b"", True
    return satir, False


# Çok istekli çağrılar; ötekiler en çok birkaç istektir. atif_listesi kısadır ama kendinden önceki aramaların kartlarını
# listeler, bu yüzden onların önüne geçmez.
UZUN_ARACLAR = frozenset({"karar_ara", "dogrula", "atif_listesi"})
_SON = 9                                                # girdi bitti: bekleyen bütün iletiler işlendikten sonra


def _ileti(satir: bytes) -> dict:
    """Satırdaki JSON nesnesi; çözülemezse ya da nesne değilse boş sözlük."""
    m, _ = coz(satir)
    return m if isinstance(m, dict) else {}


def _oncelik(m: dict) -> int:
    if m.get("method") != "tools/call":
        return 0
    p = m.get("params")
    ad = p.get("name") if isinstance(p, dict) else None
    return 2 if isinstance(ad, str) and ad in UZUN_ARACLAR else 1


def oncelik(satir: bytes) -> int:
    """0: araç çağrısı olmayan (ya da çözülemeyen) ileti, 1: kısa araç, 2: uzun araç."""
    return _oncelik(_ileti(satir))


def _anahtarla(kimlik):
    """İstek kimliğinin türüyle birlikte anahtarı (1 ile "1" ayrı isteklerdir); geçersizse None."""
    return (type(kimlik).__name__, kimlik) if kimlik_gecerli(kimlik) else None


class _Iptaller:
    """Bekleyen isteklerin iptal kaydı. Yalnız bekleyen ya da çalışan istek iptal edilebilir; initialize edilemez."""

    def __init__(self):
        self._kilit = threading.Lock()
        self._bekleyen: collections.Counter = collections.Counter()
        self._iptal: set = set()

    def gelen(self, m: dict):
        """Okunan iletiyi kaydeder; isteğin anahtarını (izlenmiyorsa None) döner."""
        if m.get("method") == "notifications/cancelled" and "id" not in m:
            p = m.get("params")
            hedef = _anahtarla(p.get("requestId")) if isinstance(p, dict) else None
            with self._kilit:
                if hedef is not None and self._bekleyen[hedef] > 0:
                    self._iptal.add(hedef)
            return None
        anahtar = _anahtarla(m.get("id")) if "method" in m and m.get("method") != "initialize" else None
        if anahtar is not None:
            with self._kilit:
                self._bekleyen[anahtar] += 1
        return anahtar

    def iptal_mi(self, anahtar) -> bool:
        with self._kilit:
            return anahtar in self._iptal

    def bitti(self, anahtar) -> bool:
        """Kaydı kapatır; istek bu arada iptal edildiyse True."""
        if anahtar is None:
            return False
        with self._kilit:
            self._bekleyen[anahtar] -= 1
            if self._bekleyen[anahtar] <= 0:
                del self._bekleyen[anahtar]
            iptal = anahtar in self._iptal
            self._iptal.discard(anahtar)
            return iptal


def stdio_calistir(isleyici: Isleyici, girdi=None, cikti=None, *, sinir: int = EN_COK_ILETI) -> int:
    """Girdi bitene kadar iletileri işler. `girdi`/`cikti` ikili akışlardır (verilmezse sys.stdin/stdout.buffer).

    İletiler yine TEK TEK işlenir (kaynağa paralel istek yok); okuma ayrı iş parçacığındadır, böylece bekleyen kısa
    çağrılar (karar_getir, mevzuat kartı) bekleyen uzun aramaların önüne geçer (`oncelik`). Aynı öncelikte geliş sırası
    korunur. Yanıt `id` ile eşleştiği için sıra değişikliği protokole uygundur."""
    girdi = girdi if girdi is not None else sys.stdin.buffer
    cikti = cikti if cikti is not None else sys.stdout.buffer
    kuyruk: queue.PriorityQueue = queue.PriorityQueue()
    sira = itertools.count()
    iptaller = _Iptaller()

    def oku() -> None:
        try:
            while True:
                satir, asildi = _satir_oku(girdi, sinir)
                if satir is None:
                    return
                m = {} if asildi else _ileti(satir)
                kuyruk.put((_oncelik(m), next(sira), satir, asildi, iptaller.gelen(m)))
        except (OSError, ValueError):            # girdi kapandı
            return
        finally:
            kuyruk.put((_SON, next(sira), None, False, None))

    threading.Thread(target=oku, name="hukukkit-mcp-girdi", daemon=True).start()
    try:
        while True:
            _, _, satir, asildi, anahtar = kuyruk.get()
            if satir is None:
                return 0
            if asildi:
                yanit = hata_yaniti(None, GECERSIZ_ISTEK, f"ileti çok büyük (en çok {sinir} bayt)")
            elif not satir.strip():
                continue
            else:
                yanit = None
                if anahtar is None or not iptaller.iptal_mi(anahtar):
                    with contextlib.redirect_stdout(sys.stderr):
                        yanit = isleyici.metin_isle(satir)
                if iptaller.bitti(anahtar):
                    continue
            if yanit is not None:
                _yaz(cikti, yanit)
    except (BrokenPipeError, ConnectionResetError, KeyboardInterrupt):
        return 0        # istemci kapandı ya da kullanıcı durdurdu


# ------------------------------------------------------------------ HTTP ayarı
_R_ANAHTAR = re.compile(r"[A-Za-z0-9_-]{%d,256}" % EN_AZ_ANAHTAR)
_R_ALAN = re.compile(r"[a-z0-9](?:[a-z0-9.-]{0,251}[a-z0-9])?")


@dataclasses.dataclass(frozen=True)
class HttpAyari:
    """HTTP kipinin ayarı; `http_ayari` ile denetlenerek kurulur. `repr` anahtarı göstermez."""
    adres: str = HTTP_ADRESI
    anahtar: str | None = dataclasses.field(default=None, repr=False)
    hostlar: frozenset = frozenset()            # loopback dışında kabul edilen Host adları
    originler: frozenset = frozenset()          # loopback dışında kabul edilen Origin değerleri
    dakikada: int = DAKIKADA_ISTEK

    @property
    def yerel(self) -> bool:
        return ipaddress.IPv4Address(self.adres).is_loopback


def http_adresi(port, adres: str = HTTP_ADRESI) -> tuple[str, int]:
    """Bağlanılacak (adres, port). Port 1-65535 tamsayı, adres IPv4 ya da "localhost" olmalı."""
    if isinstance(port, bool) or not isinstance(port, int) or not 1 <= port <= 65535:
        raise ValueError("port 1 ile 65535 arasında tamsayı olmalı")
    try:
        return str(ipaddress.IPv4Address(HTTP_ADRESI if adres == "localhost" else adres)), port
    except ValueError:
        raise ValueError("adres bir IPv4 adresi olmalı (ör. 127.0.0.1)") from None


def anahtar_denetle(anahtar: str) -> str:
    """Anahtarı döner; zayıfsa ya da adres yoluna uygun değilse ValueError (iletide anahtar yazılmaz)."""
    if not _R_ANAHTAR.fullmatch(anahtar) or len(set(anahtar)) < 10:
        raise ValueError(f"{ANAHTAR_DEGISKENI} en az {EN_AZ_ANAHTAR} karakterlik rastgele bir anahtar olmalı "
                         "(harf, rakam, - ve _); üretmek için: hukukkit mcp anahtar")
    return anahtar


def http_ayari(port, adres: str = HTTP_ADRESI, *, anahtar: str | None = None, hostlar=(), originler=(),
               dakikada: int = DAKIKADA_ISTEK) -> HttpAyari:
    """Seçenekleri denetler. Loopback dışı adres ya da izinli alan adı (tünel) anahtarsız kabul edilmez."""
    ip, _ = http_adresi(port, adres)
    if anahtar is not None:
        anahtar_denetle(anahtar)
    temiz = set()
    for h in hostlar:
        ad = h.strip().lower()
        if not _R_ALAN.fullmatch(ad) or ".." in ad:
            raise ValueError("izinli alan adı yalnız ad olmalı: https://, port, yol ve * yazılmaz (ör. ornek.example.com)")
        temiz.add(ad)
    kaynaklar = set()
    for o in originler:
        ad = o.strip().lower().rstrip("/")
        if not re.fullmatch(r"https?://[a-z0-9.-]+(?::\d{1,5})?", ad):
            raise ValueError("izinli Origin şeması ve alanıyla yazılmalı (ör. https://ornek.example.com)")
        kaynaklar.add(ad)
    if isinstance(dakikada, bool) or not isinstance(dakikada, int) or not 1 <= dakikada <= 100_000:
        raise ValueError("dakikadaki istek sınırı 1 ile 100000 arasında olmalı")
    yerel = ipaddress.IPv4Address(ip).is_loopback
    if anahtar is None and (not yerel or temiz or kaynaklar):
        raise ValueError(f"127.0.0.1 dışına açılan ya da tünel arkasındaki sunucu anahtarsız çalışmaz; {ANAHTAR_DEGISKENI} "
                         "ortam değişkenini verin (üretmek için: hukukkit mcp anahtar)")
    if ip not in ("0.0.0.0", HTTP_ADRESI):
        temiz.add(ip)
    return HttpAyari(ip, anahtar, frozenset(temiz), frozenset(kaynaklar), dakikada)


# ------------------------------------------------------------------ HTTP başlık denetimi
def _host_adi(deger: str | None) -> str | None:
    """Host başlığındaki ad (küçük harf); isteğe bağlı sayısal port atılır. IPv6 ve bozuk biçim None."""
    if not deger:
        return None
    ad, ayrac, port = deger.strip().lower().partition(":")
    if ayrac and not (port.isascii() and port.isdigit() and len(port) <= 5 and 0 < int(port) <= 65535):
        return None
    return ad or None


def _yerel_origin(deger: str) -> bool:
    try:
        p = urllib.parse.urlsplit(deger.strip())
        return p.scheme in ("http", "https") and (p.hostname or "") in YEREL_ADLAR
    except ValueError:
        return False


def _origin_izinli(deger: str, ayar: HttpAyari) -> bool:
    if _yerel_origin(deger):
        return True
    ad = deger.strip().lower()
    return ad in ayar.originler or (ad.startswith("https://") and ad[len("https://"):] in ayar.hostlar)


def _esit(a: str, b: str) -> bool:
    return hmac.compare_digest(a.encode("utf-8", "replace"), b.encode("utf-8", "replace"))


def _baslik_coz(deger: str | None) -> str | None:
    """Mcp-Name değeri; `=?base64?...?=` biçimi çözülür. Bozuksa None."""
    if deger is not None and deger.startswith("=?base64?") and deger.endswith("?="):
        try:
            return base64.b64decode(deger[9:-2], validate=True).decode("utf-8")
        except (binascii.Error, ValueError):
            return None
    return deger


class HizSiniri:
    """Son 60 saniyedeki istek sayısı sınırı (bütün istemciler ortak: tünel arkasında istemci adresi ayırt edilemez)."""

    def __init__(self, dakikada: int, saat=time.monotonic):
        self.dakikada, self.saat = dakikada, saat
        self._kilit = threading.Lock()
        self._zamanlar: collections.deque = collections.deque()

    def al(self) -> int:
        """0: izin var; değilse kaç saniye sonra denenebileceği."""
        with self._kilit:
            simdi = self.saat()
            while self._zamanlar and simdi - self._zamanlar[0] >= 60:
                self._zamanlar.popleft()
            if len(self._zamanlar) < self.dakikada:
                self._zamanlar.append(simdi)
                return 0
            return max(1, int(60 - (simdi - self._zamanlar[0])) + 1)


class _GovdeHatasi(Exception):
    def __init__(self, kod: int, ileti: str):
        self.kod, self.ileti = kod, ileti
        super().__init__(ileti)


def istek_isleyici_sinifi(isleyici: Isleyici, *, sinir: int = EN_COK_ILETI, ayar: HttpAyari | None = None):
    ayar = ayar or HttpAyari()
    izinli_hostlar = frozenset(YEREL_ADLAR) | ayar.hostlar
    hiz = HizSiniri(ayar.dakikada)
    tek_islem = threading.Lock()
    yer = threading.BoundedSemaphore(EN_COK_BEKLEYEN)

    class _Istek(http.server.BaseHTTPRequestHandler):
        server_version = "hukukkit-mcp"
        sys_version = ""
        protocol_version = "HTTP/1.1"
        timeout = 30            # tek bir okuma/yazma bu süreyi aşamaz; toplam okuma süresi OKUMA_SURESI
        _zamanlayici = None
        _govde_okundu = False

        def setup(self):
            super().setup()
            self._zamanlayici = threading.Timer(OKUMA_SURESI, self._kes)
            self._zamanlayici.daemon = True
            self._zamanlayici.start()

        def finish(self):
            self._okuma_bitti()
            with contextlib.suppress(OSError):
                super().finish()

        def _kes(self) -> None:
            with contextlib.suppress(OSError):
                self.connection.shutdown(2)         # SHUT_RDWR: bekleyen okuma hemen döner

        def _okuma_bitti(self) -> None:
            if self._zamanlayici is not None:
                self._zamanlayici.cancel()

        def log_message(self, bicim, *argumanlar):      # stderr'e yalnız yöntem ve durum; adres ve yol yazılmaz
            pass

        def send_error(self, code, message=None, explain=None):
            """Temel sınıfın bozuk istek yanıtı istek satırını (adres yolu, anahtar) yineler; burada yalnız durum döner."""
            self._yanit(int(code), json.dumps({"hata": "geçersiz HTTP isteği"}).encode("ascii"))

        def _yanit(self, kod: int, govde: bytes = b"", basliklar: dict | None = None) -> None:
            self.close_connection = True        # kalıcı bağlantı yok: okunmamış gövde sonraki istek sanılmasın
            yontem = self.command if self.command in ("GET", "POST", "PUT", "DELETE", "PATCH", "HEAD", "OPTIONS") else "?"
            try:
                self.send_response(kod)
                self.send_header("Connection", "close")
                self.send_header("Cache-Control", "no-store")
                if govde:
                    self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(govde)))
                for ad, deger in (basliklar or {}).items():
                    self.send_header(ad, deger)
                self.end_headers()
                if govde and yontem != "HEAD":
                    self.wfile.write(govde)
            except OSError:
                print(f"hukukkit mcp http: {yontem} istemci yanıtı beklemeden ayrıldı", file=sys.stderr, flush=True)
                return
            print(f"hukukkit mcp http: {yontem} {kod}", file=sys.stderr, flush=True)

        def _hata(self, kod: int, ileti: str, basliklar: dict | None = None) -> None:
            self._bosalt()
            self._yanit(kod, json.dumps({"hata": ileti}, ensure_ascii=True).encode("ascii"), basliklar)

        def _json(self, kod: int, yanit: dict, basliklar: dict | None = None) -> None:
            self._yanit(kod, json.dumps(yanit, ensure_ascii=True).encode("ascii"), basliklar)

        def _bosalt(self) -> None:
            uzunluk = self.headers.get("Content-Length") or ""
            if not self._govde_okundu and re.fullmatch(r"[0-9]{1,6}", uzunluk) and int(uzunluk) <= _BOSALT:
                with contextlib.suppress(OSError):
                    self.rfile.read(int(uzunluk))
            self._govde_okundu = True

        # --- denetim ---
        def _denetle(self) -> bool:
            hostlar = self.headers.get_all("Host") or []
            if len(hostlar) != 1 or _host_adi(hostlar[0]) not in izinli_hostlar:
                self._hata(403, "Host başlığı yerel ya da izinli değil")
                return False
            originler = self.headers.get_all("Origin") or []
            if len(originler) > 1 or (originler and not _origin_izinli(originler[0], ayar)):
                self._hata(403, "Origin yerel ya da izinli değil")
                return False
            if ayar.anahtar is None and any(self.headers.get(b) is not None for b in VEKIL_BASLIKLARI):
                self._hata(403, "anahtarsız kip vekil ya da tünel arkasında çalışmaz")
                return False
            yol = self.path.partition("?")[0]
            if yol != "/mcp":
                if ayar.anahtar is None or not _esit(yol.removesuffix("/"), "/mcp/" + ayar.anahtar):
                    self._hata(404, "bulunamadı")
                    return False
            elif ayar.anahtar is not None:
                tur, _, deger = (self.headers.get("Authorization") or "").strip().partition(" ")
                if tur.lower() != "bearer" or not _esit(deger.strip(), ayar.anahtar):
                    self._hata(401, "yetki gerekli", {"WWW-Authenticate": "Bearer"})
                    return False
            return True

        def _parcali_oku(self) -> bytes:
            """Transfer-Encoding: chunked gövde (bazı vekiller uzunluk bildirmez)."""
            govde = bytearray()
            while True:
                satir = self.rfile.readline(1024)
                m = re.fullmatch(rb"([0-9A-Fa-f]{1,8})[ \t]*(?:;[^\r\n]*)?\r?\n", satir)
                if m is None:
                    raise _GovdeHatasi(400, "gövde eksik ya da bozuk")
                boy = int(m.group(1), 16)
                if boy == 0:
                    for _ in range(32):                     # sondaki başlıklar yok sayılır
                        if self.rfile.readline(8192) in (b"\r\n", b"\n", b""):
                            return bytes(govde)
                    raise _GovdeHatasi(400, "gövde eksik ya da bozuk")
                if len(govde) + boy > sinir:
                    raise _GovdeHatasi(413, f"gövde çok büyük (en çok {sinir} bayt)")
                parca = self.rfile.read(boy)
                if len(parca) < boy or self.rfile.readline(3) not in (b"\r\n", b"\n"):
                    raise _GovdeHatasi(400, "gövde eksik ya da bozuk")
                govde += parca

        def _govde_oku(self) -> bytes:
            aktarim = self.headers.get_all("Transfer-Encoding") or []
            uzunluklar = self.headers.get_all("Content-Length") or []
            if aktarim:
                self._govde_okundu = True
                if uzunluklar or [a.strip().lower() for a in aktarim] != ["chunked"]:
                    raise _GovdeHatasi(400, "Transfer-Encoding kabul edilmedi")
                return self._parcali_oku()
            if len(uzunluklar) != 1 or not re.fullmatch(r"[0-9]+", uzunluklar[0]):
                raise _GovdeHatasi(411, "Content-Length gerekli")
            if len(uzunluklar[0]) > 12 or int(uzunluklar[0]) > sinir:
                raise _GovdeHatasi(413, f"gövde çok büyük (en çok {sinir} bayt)")
            self._govde_okundu = True
            govde = self.rfile.read(int(uzunluklar[0]))
            if len(govde) < int(uzunluklar[0]):
                raise _GovdeHatasi(400, "gövde eksik")
            return govde

        def _baslik_hatasi(self, mesaj: dict) -> dict | None:
            """MCP başlıklarının gövdeyle uyumu (yalnız `id` taşıyan istek). Uyumsuzsa 400 ile dönecek hata yanıtı."""
            kimlik = mesaj.get("id")
            kimlik = kimlik if kimlik_gecerli(kimlik) else None
            surum, meta = self.headers.get("MCP-Protocol-Version"), meta_surumu(mesaj)
            if surum is not None:
                surum = surum.strip()

            def uyusmaz(ad: str) -> dict:
                return hata_yaniti(kimlik, BASLIK_UYUSMAZ, f"Header mismatch: {ad} başlığı eksik ya da gövdeyle uyuşmuyor")
            if meta is None and surum != OTURUMSUZ:
                # El sıkışmalı dönem: başlık isteğe bağlıdır; initialize'da sürüm gövdede pazarlık edilir.
                if surum is None or surum in TUM_SURUMLER or mesaj.get("method") == "initialize":
                    return None
                h = surum_hatasi(surum)
                return hata_yaniti(kimlik, h.kod, h.ileti, h.veri)
            if meta is None:
                return hata_yaniti(kimlik, GECERSIZ_PARAMETRE, "params._meta içinde protokol sürümü gerekli")
            if surum != meta:
                return uyusmaz("MCP-Protocol-Version")
            if meta != OTURUMSUZ:
                return None                                 # sürüm hatasını Isleyici verir
            if self.headers.get("Mcp-Method") != mesaj.get("method"):
                return uyusmaz("Mcp-Method")
            if mesaj.get("method") == "tools/call" and _baslik_coz(self.headers.get("Mcp-Name")) != mesaj["params"].get("name"):
                return uyusmaz("Mcp-Name")
            return None

        def _isle(self, mesaj):
            """(durum kodu, yanıt, ek başlıklar). Araç çağrıları tek tek işlenir; öteki iletiler beklemez."""
            if not (isinstance(mesaj, dict) and mesaj.get("method") == "tools/call" and "id" in mesaj):
                return 200, isleyici.isle(mesaj), None
            if not yer.acquire(blocking=False):
                return 503, None, {"Retry-After": "10"}
            try:
                if not tek_islem.acquire(timeout=KUYRUK_BEKLEME):
                    return 503, None, {"Retry-After": "30"}
                try:
                    return 200, isleyici.isle(mesaj), None
                finally:
                    tek_islem.release()
            finally:
                yer.release()

        def do_POST(self):  # noqa: N802
            if not self._denetle():
                return
            bekle = hiz.al()
            if bekle:
                self._hata(429, "çok fazla istek", {"Retry-After": str(bekle)})
                return
            tur = self.headers.get("Content-Type")
            if tur is not None and tur.partition(";")[0].strip().lower() != "application/json":
                self._hata(415, "Content-Type application/json olmalı")
                return
            try:
                govde = self._govde_oku()
            except _GovdeHatasi as hata:
                self._hata(hata.kod, hata.ileti)
                return
            self._okuma_bitti()
            mesaj, hata = coz(govde)
            if hata is not None:
                self._json(400, hata)
                return
            istek_mi = isinstance(mesaj, dict) and "method" in mesaj and "id" in mesaj
            if istek_mi:
                hata = self._baslik_hatasi(mesaj)
                if hata is not None:
                    self._json(400, hata)
                    return
            kod, yanit, basliklar = self._isle(mesaj)
            if kod == 503:
                self._hata(503, "sunucu meşgul; biraz sonra yeniden deneyin", basliklar)
            elif yanit is None:
                self._yanit(202)
            else:
                if istek_mi and meta_surumu(mesaj) is not None and "error" in yanit:
                    kod = {YONTEM_YOK: 404, SURUM_YOK: 400, GECERSIZ_PARAMETRE: 400}.get(yanit["error"]["code"], 200)
                self._json(kod, yanit)

        def do_GET(self):  # noqa: N802
            if self._denetle():
                self._hata(405, "yalnız POST", {"Allow": "POST"})

        do_PUT = do_DELETE = do_PATCH = do_HEAD = do_OPTIONS = do_GET

    return _Istek


class HttpSunucusu(http.server.ThreadingHTTPServer):
    """Bağlantı başına iş parçacığı, en çok EN_COK_BAGLANTI. Fazlası yanıtsız kapatılır."""
    daemon_threads = True
    allow_reuse_address = os.name == "posix"        # Windows'ta SO_REUSEADDR aynı portu başka sürece açar

    def __init__(self, *args, **kw):
        self._yer = threading.BoundedSemaphore(EN_COK_BAGLANTI)
        super().__init__(*args, **kw)

    def server_bind(self):
        super(http.server.HTTPServer, self).server_bind()       # HTTPServer'ın ters DNS sorgusu (getfqdn) yapılmaz
        self.server_name, self.server_port = self.server_address[:2]

    def process_request(self, request, client_address):
        if not self._yer.acquire(blocking=False):
            self.shutdown_request(request)
            return
        try:
            super().process_request(request, client_address)
        except BaseException:
            self._yer.release()
            raise

    def process_request_thread(self, request, client_address):
        try:
            super().process_request_thread(request, client_address)
        finally:
            self._yer.release()

    def handle_error(self, request, client_address):            # yığın izi ve istemci adresi yazılmaz
        hata = sys.exc_info()[1]
        print(f"hukukkit mcp http: bağlantı hatası ({type(hata).__name__})", file=sys.stderr, flush=True)


def http_calistir(isleyici: Isleyici, port: int, *, ayar: HttpAyari | None = None, sunucu_sinifi=None) -> int:
    """`sunucu_sinifi` yalnız test içindir (testlerde soket açılmaz; sahte sınıfla bağlama adresi denetlenir)."""
    ayar = ayar or HttpAyari()
    adres = http_adresi(port, ayar.adres)
    try:
        sunucu = (sunucu_sinifi or HttpSunucusu)(adres, istek_isleyici_sinifi(isleyici, ayar=ayar))
    except OSError as hata:
        print(f"HATA: {adres[0]}:{port} dinlenemedi ({hata.strerror or type(hata).__name__}); port kullanımda olabilir.",
              file=sys.stderr)
        return 2
    yol = "/mcp" if ayar.anahtar is None else "/mcp/<anahtar>"
    print(f"hukukkit mcp: HTTP kipi http://{adres[0]}:{port}{yol} "
          f"({'anahtarsız, yalnız yerel' if ayar.anahtar is None else 'anahtar zorunlu; Bearer ile /mcp'})",
          file=sys.stderr, flush=True)
    if ayar.hostlar:
        print("hukukkit mcp: izinli alan adları: " + ", ".join(sorted(ayar.hostlar)), file=sys.stderr, flush=True)
    if not ayar.yerel:
        print("UYARI: bağlantı şifrelenmez (HTTP); anahtar ağda açık gider. Önüne TLS'li tünel ya da ters vekil koyun.",
              file=sys.stderr, flush=True)
    try:
        with contextlib.redirect_stdout(sys.stderr):
            sunucu.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        sunucu.server_close()
    return 0
