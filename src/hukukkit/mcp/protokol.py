"""JSON-RPC 2.0 ileti işleme (MCP alt kümesi). Taşıma bağımsızdır: stdio ve HTTP kipi aynı `Isleyici.isle` işlevini kullanır.
Ağ ve dosya erişimi yoktur.

İki MCP dönemi birlikte desteklenir (belirtimdeki "dual-era" sunucu):
- el sıkışmalı sürümler (`SURUMLER`, 2025-11-25 ve öncesi): initialize, ping, tools/list, tools/call, bildirimler;
- oturumsuz sürüm (`OTURUMSUZ`, 2026-07-28): sürüm ve istemci yetenekleri her istekte `params._meta` içindedir;
  server/discover, tools/list, tools/call. initialize ve ping bu sürümde yoktur.
Dönem istekten anlaşılır: `_meta` içinde protokol sürümü taşıyan istek oturumsuzdur.
"""
from __future__ import annotations

import json
import sys

from .. import __version__

# Desteklenen MCP protokol sürümleri, yeniden eskiye. Kaynak: MCP belirtiminin sürüm sayfaları
# (modelcontextprotocol.io/specification/<sürüm>); listeyi yeni sürüm çıktığında belirtimden doğrulayarak güncelleyin.
# initialize: istemci listedeki bir sürümü isterse o, istemezse ya da bilinmeyen sürüm isterse en yenisi döner.
SURUMLER = ("2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05")
OTURUMSUZ = "2026-07-28"
TUM_SURUMLER = (OTURUMSUZ, *SURUMLER)

META_SURUM = "io.modelcontextprotocol/protocolVersion"
META_YETENEK = "io.modelcontextprotocol/clientCapabilities"
META_SUNUCU = "io.modelcontextprotocol/serverInfo"
LISTE_OMRU_MS = 300_000         # araç listesi süreç boyunca değişmez; istemci bu süre önbellekte tutabilir

AYRISTIRMA = -32700
GECERSIZ_ISTEK = -32600
YONTEM_YOK = -32601
GECERSIZ_PARAMETRE = -32602
IC_HATA = -32603
BASLIK_UYUSMAZ = -32020         # HeaderMismatch (yalnız HTTP)
SURUM_YOK = -32022              # UnsupportedProtocolVersion

SUNUCU_ADI = "hukukkit"
YONERGE = ("hukukkit araçları karar ve mevzuat kartı üretir. Her kartta durum (OKUNDU, YALNIZ_KÜNYE, ERİŞİLEMEDİ), resmî "
           "bağlantı ve kaynak adı vardır; okunamayanlar EK listesindedir. ERİŞİLEMEDİ dönen isteği hemen yinelemeyin. "
           "Bu araç yalnız yardımcıdır; atıfları resmî kaynaktan siz doğrulayın.")


class ProtokolHatasi(Exception):
    def __init__(self, kod: int, ileti: str, veri: dict | None = None):
        self.kod, self.ileti, self.veri = kod, ileti, veri
        super().__init__(ileti)


def hata_yaniti(kimlik, kod: int, ileti: str, veri: dict | None = None) -> dict:
    hata = {"code": kod, "message": ileti}
    if veri is not None:
        hata["data"] = veri
    return {"jsonrpc": "2.0", "id": kimlik, "error": hata}


def surum_hatasi(istenen) -> ProtokolHatasi:
    return ProtokolHatasi(SURUM_YOK, "desteklenmeyen protokol sürümü (Unsupported protocol version)",
                          {"supported": list(TUM_SURUMLER), "requested": istenen if isinstance(istenen, str) else None})


def kimlik_gecerli(v) -> bool:
    """MCP: istek kimliği metin ya da tamsayıdır; null olamaz."""
    return isinstance(v, (str, int)) and not isinstance(v, bool)


def meta_surumu(mesaj):
    """İsteğin `params._meta` içindeki protokol sürümü; alan yoksa None (el sıkışmalı dönem)."""
    p = mesaj.get("params") if isinstance(mesaj, dict) else None
    meta = p.get("_meta") if isinstance(p, dict) else None
    return meta.get(META_SURUM) if isinstance(meta, dict) else None


def meta_denetle(mesaj: dict) -> ProtokolHatasi | None:
    """Oturumsuz isteğin zorunlu `_meta` alanları; sorun yoksa None."""
    surum = meta_surumu(mesaj)
    if surum is None:
        return ProtokolHatasi(GECERSIZ_PARAMETRE, f"_meta içinde {META_SURUM} gerekli")
    if surum != OTURUMSUZ:
        return surum_hatasi(surum)
    if not isinstance(mesaj["params"]["_meta"].get(META_YETENEK), dict):
        return ProtokolHatasi(GECERSIZ_PARAMETRE, f"_meta içinde {META_YETENEK} gerekli")
    return None


def coz(satir: str | bytes) -> tuple[object, dict | None]:
    """(ileti, None) ya da (None, hata yanıtı). Aşırı iç içe JSON (RecursionError) da ayrıştırma hatasıdır."""
    try:
        return json.loads(satir), None
    except (ValueError, RecursionError):            # UnicodeDecodeError bir ValueError'dır
        return None, hata_yaniti(None, AYRISTIRMA, "ayrıştırma hatası: geçerli JSON değil")


class Isleyici:
    """`araclar`: `tanimlar() -> list[dict]` ve `cagir(ad, argumanlar) -> dict` (MCP araç sonucu) sağlayan nesne."""

    def __init__(self, araclar):
        self.araclar = araclar
        self.surum: str | None = None

    def metin_isle(self, satir: str | bytes) -> dict | None:
        """Bir ileti metnini işler; yanıt sözlüğü ya da (bildirimde) None döner."""
        mesaj, hata = coz(satir)
        return hata if hata is not None else self.isle(mesaj)

    def isle(self, mesaj) -> dict | None:
        if isinstance(mesaj, list):
            return hata_yaniti(None, GECERSIZ_ISTEK, "toplu (batch) istek desteklenmiyor")
        if not isinstance(mesaj, dict) or mesaj.get("jsonrpc") != "2.0":
            return hata_yaniti(None, GECERSIZ_ISTEK, "geçersiz istek: JSON-RPC 2.0 nesnesi bekleniyor")
        if "method" not in mesaj:
            # İstemciden gelen yanıt (bu sunucu istek göndermez): yok sayılır.
            return None
        yontem = mesaj.get("method")
        if "id" not in mesaj:
            return None         # notifications/initialized, notifications/cancelled vb.: yanıt yok
        kimlik = mesaj["id"]
        if not isinstance(yontem, str) or not kimlik_gecerli(kimlik):
            return hata_yaniti(None, GECERSIZ_ISTEK, "geçersiz istek: method ya da id hatalı")
        parametre = mesaj.get("params")
        if parametre is None:
            parametre = {}
        if not isinstance(parametre, dict):
            return hata_yaniti(kimlik, GECERSIZ_PARAMETRE, "params nesne olmalı")
        try:
            if meta_surumu(mesaj) is not None or yontem == "server/discover":
                hata = meta_denetle(mesaj)
                if hata is not None:
                    raise hata
                sonuc = self._oturumsuz(yontem, parametre)
            else:
                sonuc = self._yontem(yontem, parametre)
        except ProtokolHatasi as hata:
            return hata_yaniti(kimlik, hata.kod, hata.ileti, hata.veri)
        except Exception as hata:       # noqa: BLE001 — tek ileti sunucuyu düşürmesin; ayrıntı istemciye yazılmaz
            print(f"hukukkit mcp: iç hata ({type(hata).__name__})", file=sys.stderr, flush=True)
            return hata_yaniti(kimlik, IC_HATA, "iç hata")
        return {"jsonrpc": "2.0", "id": kimlik, "result": sonuc}

    def _sunucu(self) -> dict:
        return {"name": getattr(self.araclar, "sunucu_adi", SUNUCU_ADI), "version": __version__}

    def _arac_cagir(self, p: dict) -> dict:
        ad, argumanlar = p.get("name"), p.get("arguments")
        if argumanlar is None:
            argumanlar = {}
        if not isinstance(ad, str) or not isinstance(argumanlar, dict):
            raise ProtokolHatasi(GECERSIZ_PARAMETRE, "tools/call: name metin, arguments nesne olmalı")
        if ad not in {t["name"] for t in self.araclar.tanimlar()}:
            raise ProtokolHatasi(GECERSIZ_PARAMETRE, "bilinmeyen araç")
        return self.araclar.cagir(ad, argumanlar)

    def _oturumsuz(self, yontem: str, p: dict) -> dict:
        """2026-07-28 yöntemleri. Her sonuç `resultType` ve sunucu kimliği taşır; önceki isteklere dayanılmaz."""
        onbellek = {"ttlMs": LISTE_OMRU_MS, "cacheScope": "private"}
        if yontem == "server/discover":
            sonuc = {"supportedVersions": list(TUM_SURUMLER), "capabilities": {"tools": {}}, "instructions": YONERGE,
                     **onbellek}
        elif yontem == "tools/list":
            sonuc = {"tools": self.araclar.tanimlar(), **onbellek}
        elif yontem == "tools/call":
            sonuc = self._arac_cagir(p)
        else:
            raise ProtokolHatasi(YONTEM_YOK, "yöntem desteklenmiyor")
        return {"resultType": "complete", **sonuc, "_meta": {META_SUNUCU: self._sunucu()}}

    def _yontem(self, yontem: str, p: dict) -> dict:
        if yontem == "initialize":
            istenen = p.get("protocolVersion")
            self.surum = istenen if istenen in SURUMLER else SURUMLER[0]
            return {"protocolVersion": self.surum, "capabilities": {"tools": {"listChanged": False}},
                    "serverInfo": self._sunucu(), "instructions": YONERGE}
        if yontem == "ping":
            return {}
        if yontem == "tools/list":
            return {"tools": self.araclar.tanimlar()}
        if yontem == "tools/call":
            return self._arac_cagir(p)
        raise ProtokolHatasi(YONTEM_YOK, "yöntem desteklenmiyor")
