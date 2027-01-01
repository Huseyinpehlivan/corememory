# Yerel çalışma sırası

## 1. Veri sınırları • K01

Aşağıdaki tablo tartışma önerisidir. Karar verilene kadar ağ üzerinden kayıt gönderme.

| Bilgi | Yerelde saklama | İleride VPS'e aktarım |
|---|---|---|
| Kaynak kod, sohbet, tam dosya yolu | Gerektiği kadar | Varsayılan olarak kapalı |
| Proje takma adı, görev, test durumu | Evet | Alan bazında izinle |
| Özet, grafik, vektör | Önce yerelde | Her biri için ayrı karar |
| Parola, erişim anahtarı, personel bilgisi | Hafıza kaydına alma | Kapalı |

Karar sorusu — Bilgisayar kapalıyken diğer ajan yalnızca görev durumunu mu görmeli, yoksa temizlenmiş teknik özeti de okuyabilmeli mi? Seçimi ana belgede K01 altında kaydet.

## 2. Yerel prototip • Geliştirme başladığında

1. Önce iki hayalî proje için proje kimliği, dal, kaynak sürümü, olay kimliği, test ve sonraki adım alanlarını tanımla.
2. Python ve SQLite ile yerel kayıt, arama ve iş devri işlevlerini dene. Bu bir prototip önerisidir. Ortak sunucunun veritabanı kararı ayrıdır.
3. Aynı olayın ikinci gönderimini, eski commit uyarısını ve proje izolasyonunu test et. Yerel model olmadan temel akışı doğrula.
4. Gerekiyorsa Ollama ile özetlemeyi ekle. Ham kayıt ve kısa özetle aynı görevi tekrarla. Süreyi, token tüketimini ve test başarısını karşılaştır.
5. Daha sonra kod ilişkilerini yerelde çıkar. Sadece bilinen ilişkileri kaynaklarıyla göster. Eksik ilişkiyi tahmin diye işaretle.

## 3. Hibrit aşama • Ayrı karardan sonra

VPS için MCP ve PostgreSQL öneriliyor. Yerel istemci izinli verileri kuyruğa alır. Çevrimdışı birikim tekrar gönderildiğinde kopya kayıt oluşmamalı. Sunucu son eşitleme zamanını göstermeli.

Hermes isteğe bağlı koordinatör adayıdır. İlk rolü yalnızca izinli görev durumlarını ve kuyruk gecikmesini okumak olabilir. Hermes kapalıyken kaydetme, arama ve devir çalışmalı. Bildirim, kayıt düzenleme ve GitHub yazma yetkileri ayrı değerlendirilir.

RAM ve disk artışını pilot ölçümlerinden sonra değerlendir. Bir hafta boyunca yoğun saatlerde kullanılabilir RAM, takas kullanımı, disk büyümesi, kuyruk süresi ve mevcut servis gecikmelerini izle. Yedekler dahil 90 günlük disk ihtiyacını hesapla. Şimdilik yükseltme kararı yok.
