"""Ağ engelinin bütünlüğü. Hiçbir test gerçek ağ çağrısı yapmaz (DNS, UDP, TCP, yerel döngü dahil).

Yöntem: önce engelin yerinde olduğu NESNE KİMLİĞİYLE sınanır (sınıf sözlüğünde `_ag_yasak`); kimlik tutmazsa test
çağrıya geçmeden başarısız olur. Çağrı yalnız kimliği doğrulanmış sahte işleve yapılır.
"""
import socket
import ssl
import sys
import unittest

import _yol


class Engel(unittest.TestCase):
    def test_hedef_listesi_tam(self):
        beklenen = {"connect", "connect_ex", "sendto", "sendmsg", "create_connection", "getaddrinfo",
                    "gethostbyname", "gethostbyname_ex", "gethostbyaddr", "getnameinfo", "wrap_socket", "wrap_bio",
                    "send", "sendall", "fromfd"}
        if sys.platform == "win32":
            beklenen.discard("sendmsg")                                # Windows'ta bu yöntem yok
        self.assertLessEqual(beklenen, {a for _, a in _yol.HEDEFLER})

    def test_her_hedef_yamali(self):
        for nesne, ad in _yol.HEDEFLER:
            with self.subTest(nesne=getattr(nesne, "__name__", nesne), ad=ad):
                self.assertIs(getattr(nesne, ad), _yol._ag_yasak)

    def test_tasiyici_sinif_duzeyinde_yamali(self):
        for ad in ("connect", "connect_ex", "sendto") + (() if sys.platform == "win32" else ("sendmsg",)):
            with self.subTest(ad=ad):
                self.assertIs(socket.socket.__dict__.get(ad), _yol._ag_yasak)      # örnek değil, sınıf sözlüğü
        self.assertTrue(issubclass(ssl.SSLSocket, socket.socket))                  # alt sınıf devralır
        self.assertIn(socket.socket, ssl.SSLSocket.__mro__)
        self.assertIs(socket.socket.__dict__.get("send"), _yol._ag_yasak)
        self.assertIs(socket.socket.__dict__.get("sendall"), _yol._ag_yasak)
        self.assertIs(ssl.SSLContext.__dict__.get("wrap_socket"), _yol._ag_yasak)
        self.assertIs(ssl.SSLContext.__dict__.get("wrap_bio"), _yol._ag_yasak)

    def test_cagri_aninda_hata(self):
        for nesne, ad in _yol.HEDEFLER:
            self.assertIs(getattr(nesne, ad), _yol._ag_yasak)          # kimlik önce: tutmazsa çağrıya geçilmez
            with self.subTest(ad=ad), self.assertRaises(_yol.AgEngeli):
                getattr(nesne, ad)(object(), ("127.0.0.1", 9), b"x")

    def test_http_client_ayni_socket_modulunu_kullanir(self):
        import http.client
        self.assertIs(http.client.socket, socket)                       # http.client önceden bağlanmış kopya tutmaz

    def test_hata_OSError_degil(self):
        self.assertFalse(issubclass(_yol.AgEngeli, OSError))           # urllib URLError ile yutamasın
        self.assertTrue(issubclass(_yol.AgEngeli, RuntimeError))


class AgAc(unittest.TestCase):
    def tearDown(self):
        _yol.CANLI = False

    def test_canli_degilken_reddeder_ve_engel_yerinde_kalir(self):
        self.assertFalse(_yol.CANLI)
        with self.assertRaises(RuntimeError):
            with _yol.ag_ac():
                self.fail("girilmemeliydi")
        for nesne, ad in _yol.HEDEFLER:
            self.assertIs(getattr(nesne, ad), _yol._ag_yasak)

    def test_ag_ac_yalniz_icinde_acar_ve_hatada_geri_kapatir(self):
        _yol.CANLI = True                                               # yalnız bayrak; ağa çıkılmaz
        with self.assertRaises(KeyError):
            with _yol.ag_ac():
                for nesne, ad in _yol.HEDEFLER:                         # yalnız kimlik karşılaştırılır, çağrı yok
                    self.assertIsNot(getattr(nesne, ad), _yol._ag_yasak)
                raise KeyError("sahte hata")
        for nesne, ad in _yol.HEDEFLER:
            self.assertIs(getattr(nesne, ad), _yol._ag_yasak)

    def test_orijinaller_yamali_degil(self):
        for (nesne, ad), g in _yol._GERCEK_AG.items():
            self.assertIsNot(g, _yol._ag_yasak, (ad,))


if __name__ == "__main__":
    unittest.main()
