"""MCP sunucusu (`hukukkit mcp`): stdio üzerinde JSON-RPC 2.0; isteğe bağlı yerel HTTP kipi. Yalnız standart kütüphane.

Araçlar (karar_ara, karar_getir, mevzuat_madde, mevzuat_kart, atif_listesi) mevcut hizmet katmanını çağırır; yeni iş mantığı
yoktur. Karar araçları yalnız yardımcıdır: atıfları resmî kaynaktan siz doğrulayın. Mevzuat kartları sadedir:
sabit uyarı/not satırı ve dipnot ayrıntısı yoktur.
"""
