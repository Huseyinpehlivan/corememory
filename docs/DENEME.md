# Çevrimdışı devir denemesi

Bu senaryo yapay veridir. Gerçek proje ilerlemesi olarak kaydetme.

| Alan | Örnek |
|---|---|
| Proje ve dal | demo-a / feature-search |
| Kaynak sürümü | demo-001 |
| Olay | ev-001 |
| Görev | Aramada boş sorguyu ele al |
| Son durum | Normal sorgu geçti. Boş sorgu denenmedi. |
| Sonraki işlem | Boş sorgu için test yaz |

İlk ajan örnek kaydı hazırlar. İkinci ajan yeni oturumda yalnızca bu kayıttan sonraki işlemi belirler. Aynı denemeyi demo-b projesi ve demo-002 sürümüyle tekrarla.

| Kontrol | Beklenen sonuç |
|---|---|
| Aynı proje, aynı sürüm | Boş sorgu testinin eksik olduğu anlaşılır |
| Farklı proje | demo-a kaydı sonuçlara karışmaz |
| Farklı sürüm | Eski sonuç güncel sayılmaz |
| Aynı olayı iki kez kaydetme | Tek kayıt kalır |
| Ağ ve Hermes kapalı | Yerel devir okunabilir |

İlk satır elle denenebilir. Kalan kontrolleri prototip hazır olunca çalıştır. Her sonuç için ana belgeye komutu, gözlemi ve varsa engeli yaz.
