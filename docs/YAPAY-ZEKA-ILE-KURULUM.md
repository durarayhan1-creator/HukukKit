# Yapay zekâ ile kurulum adımları

Bu sayfa, kullanıcının "HukukKit'i kur" dediği yapay zekâ uygulaması içindir (Codex, ChatGPT masaüstü, Antigravity, Claude Code). Kendiniz de okuyup uygulayabilirsiniz.

## Uyulacak kurallar

- Yalnız bu sayfadaki adımları uygula. Her komuttan önce ne yapacağını Türkçe, tek cümleyle söyle ve kullanıcının iznini iste.
- `sudo` ya da yönetici yetkisi kullanma, güvenlik ayarı değiştirme. Uygulamanın ayar dosyasını elle düzenleme; bunu `hukukkit kur` yapar ve önce yedek alır.
- Bir adım hata verirse dur, iletiyi olduğu gibi göster. Başka kaynaktan ya da başka yolla kurmayı deneme.
- Depoyu klonlama; kurulum için gerekmez. 2. ve 3. adımdaki indirme komutları internet, 4. adım da uygulamanın ayar dosyasına yazma izni ister. Korumalı alanda (sandbox) çalışıyorsan bu komutları baştan kullanıcı onayıyla, korumalı alanın dışında çalıştırmayı iste. `Could not resolve host` ya da `Operation not permitted` hatası çoğunlukla bu iznin eksik olduğunu gösterir: aynı komut için izin iste, bir kez yinele.
- Bu bilgisayarda komut çalıştıramıyorsan bunu söyle ve kullanıcıyı [README](../README.md#kurulum)'deki yollara yönlendir.

## Adımlar

1. **HukukKit kurulu mu?** `hukukkit --version` çalıştır. Sürüm numarası çıkarsa 4. adıma geç.
2. **uv kurulu mu?** HukukKit'i kuran ücretsiz araçtır. `uv --version` hata verirse şunu çalıştır ([resmî anlatım](https://docs.astral.sh/uv/getting-started/installation/)):
   - Mac ve Linux: `curl -LsSf https://astral.sh/uv/install.sh | sh`
   - Windows: `winget install --id=astral-sh.uv -e`

   Komut hemen bulunmazsa yeni bir terminal oturumu aç.
3. **HukukKit'i kur:**

   ```bash
   uv tool install https://github.com/durarayhan1-creator/hukukkit/archive/refs/heads/main.zip
   ```

   `hukukkit` komutu bulunamazsa `uv tool update-shell` çalıştır ve yeni bir terminal oturumu aç.
4. **Uygulamaya bağla.** Kullanıcının uygulamasına uyan tek satırı seç. İlk üçünü önce sonuna `--goster` ekleyerek çalıştır, değişecek dosyayı kullanıcıya göster, onay alınca `--goster` olmadan yinele.

   | Uygulama | Komut |
   |---|---|
   | ChatGPT masaüstü, Codex | `hukukkit kur chatgpt` |
   | Antigravity | `hukukkit kur antigravity` |
   | Claude Desktop | `hukukkit kur claude` |
   | Claude Code | `claude mcp add --scope user hukukkit -- hukukkit mcp` |

5. **Bitir.** Kullanıcıya uygulamayı tamamen kapatıp yeniden açmasını, sonra "HukukKit ile TBK 344'ün metnini getir" yazmasını söyle. Yeni bağlantı bu oturumda görünmeyebilir. Bağlantıyı beklemeden denemek için `hukukkit mevzuat madde TBK 344` çalıştır.

Sonunda neyin kurulduğunu ve hangi dosyanın değiştiğini kullanıcıya kısaca yaz.

## Güncelleme

`uv tool install --reinstall https://github.com/durarayhan1-creator/hukukkit/archive/refs/heads/main.zip`; ardından uygulama kapatılıp açılır. Yeniden bağlamak gerekmez.

## Kaldırma

`hukukkit kur chatgpt --kaldir` (uygulamanın adını değiştirerek), ardından `uv tool uninstall hukukkit`. Claude Code'da bağlantı `claude mcp remove --scope user hukukkit` ile kaldırılır.
