# Çevrimdışı devir denemesi · Offline handoff exercise

[CoreMemory](../README.md) · [Bağlantı / Connections](BAGLANTI.md) · [Veri sınırları / Data boundaries](PLAN.md) · [Deneme / Exercise](DENEME.md)

**TR** Geçici bir veritabanı kullanın. Örneği gerçek proje geçmişine eklemeyin.

**EN** Use a disposable database. Keep this example out of your project's history.

| Alan / Field | Örnek / Example |
| --- | --- |
| Proje ve dal / Project and branch | `demo-a` · `feature-search` |
| Sürüm / Revision | demo-001 |
| Olay / Event | ev-001 |
| Görev / Task | Boş aramayı ele al / Handle an empty search |
| Durum / Status | Normal arama geçti. Boş arama denenmedi. / Regular search passed. Empty search is untested. |
| Sonraki adım / Next step | Boş arama için test yaz / Write an empty-search test |

## Uygulama · Walkthrough

**TR** İlk ajan yukarıdaki devri kaydeder. İkinci ajan yeni bir oturumda yalnızca bu kaydı okuyup sıradaki işi söyler. Aynı akışı demo-b ve demo-002 ile tekrarlayın.

**EN** The first agent records the handoff above. In a fresh session the second agent reads only that record and identifies the next task. Repeat with demo-b and demo-002.

| Kontrol / Check | Beklenen sonuç | Expected result |
| --- | --- | --- |
| Aynı sürüm / Same revision | Eksik test bulunur. | The agent identifies the missing test. |
| Başka proje / Different project | İlk projenin kaydı görünmez. | The first project's record stays separate. |
| Yeni sürüm / New revision | Eski sonuç güncel sayılmaz. | Prior results are marked stale. |
| Aynı olay / Duplicate event | Tek kayıt kalır. | Only one record remains. |
| Çevrimdışı / Offline | Devir yerelden okunur. | The handoff remains available locally. |
