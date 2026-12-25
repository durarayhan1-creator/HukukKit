# Değişiklik günlüğü

Sürüm numaraları [anlamsal sürümleme](https://semver.org/lang/tr/) düzenine uyar: son rakam düzeltme, ortadaki yeni özellik, baştaki kullanım biçimini değiştiren yenilik demektir.

## Yayımlanmadı

- **Atıf doğrulama:** "TMK'nın 166. ve 174. maddeleri" gibi sıra ekli listelerde her madde ayrı denetleniyor. Önceki sürüm bu yazımı atlıyor ya da yalnız ilkini alıyordu. Hangi kanuna ait olduğu anlaşılmayan madde de artık sessizce geçilmiyor, uyarı veriliyor.
- EŞLEŞTİ kartı yalnız künyenin doğrulandığını, kararın içeriğinin denetlenmediğini açıkça yazıyor.
- **Karar arama:** `devam` kaydında arama sözleri artık diske yazılmıyor. Eski biçimdeki kayıtlar yok sayılır, arama bir kez yeniden yapılır.
- Karar sonucu, karşı oy ya da muhalefet şerhindeki "SONUÇ" bölümünden alınmıyor. Onama tek başına "ret yönünde" sayılmıyor.
- **Mevzuat:** yarım inen sayfa okunmuş sayılmıyor, bu yüzden var olan madde "bulunamadı" görünmüyor.
- Değişiklik köprüsü, değişmiş maddede gösterilen metnin bugünkü metin olduğunu ve eski hâline ayrıca bakılması gerektiğini yazıyor.

## 1.0.1 – 24.12.2026

- **Atıf doğrulama:** adında "ve", "ile" ya da virgül geçen kanunlar artık bütün adıyla okunuyor ("5846 sayılı Fikir ve Sanat Eserleri Kanunu m.13", "İcra ve İflas Kanunu m.67"). Önceki sürüm adı yarım okuyup DOĞRULANAMADI diyordu.
- **Mevzuat:** sayfada birkaç satıra bölünen uzun kanun adları bütün olarak gösteriliyor; "… Hakkında Kanun" adıyla yazılan atıflar da bulunuyor.
- Numarayla birlikte yazılan bağlaçlı ad o numaralı kanunun adıyla tutmuyorsa kartta uyarı çıkıyor.

## 1.0.0 – 24.12.2026

İlk yayımlanan sürüm.

- **Karar arama ve okuma:** Yargıtay, Danıştay, bölge adliye ve ilk derece mahkemeleri, UYAP Emsal ve Anayasa Mahkemesi kararları; her sonuçta resmî bağlantı.
- **Mevzuat:** kanun maddesinin mevzuat.gov.tr'deki metni, değişiklik notları ve maddeyi değiştiren kanunların Resmî Gazete bağlantıları.
- **Atıf doğrulama:** bir metindeki karar ve madde atıflarının resmî kaynakla karşılaştırılması.
- **Bağlantı:** Claude Desktop, Claude Code, ChatGPT masaüstü, Codex, Antigravity ve Gemini CLI için yerel MCP sunucusu; `hukukkit kur` ile tek komutla bağlama; Claude Desktop için `.mcpb` eklentisi.
- **Uzaktan kullanım:** erişim anahtarı isteyen HTTP kipi (web ve telefon için, tünel arkasında).
