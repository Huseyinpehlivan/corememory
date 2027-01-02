# Veri sınırları ve kurulum · Data boundaries and deployment

[CoreMemory](../README.md) · [Bağlantı / Connections](BAGLANTI.md) · [Veri sınırları / Data boundaries](PLAN.md) · [Deneme / Exercise](DENEME.md)

## 01 · K01 — Veriyi seçin / Choose the data

**TR** Çevrimdışı başlayın. Eşitlemeden önce projenin dışarı gönderilecek kayıtlarını inceleyin. Dosya adları ve semboller de özel bilgi içerebilir.

**EN** Start offline. Review outgoing project records before syncing. File names and symbols can also reveal confidential information.

| Veri / Data | Yerel kullanım | Hub policy |
| --- | --- | --- |
| Kaynak gövdeleri, konuşmalar / Source bodies, chats | Yerelde tutun. Hub’a göndermeyin. | Keep local. Exclude from sync. |
| Proje takma adı, görev, test / Alias, task, test | Proje izniyle paylaşın. | Sync only with project approval. |
| Kod grafı, teknik özet / Code graph, brief | Önce içeriği ve yolları denetleyin. | Inspect content and paths before sharing. |
| Parola, anahtar, kişisel veri / Passwords, keys, personal data | Hafıza kaydına eklemeyin. | Exclude from memory and sync. |

## 02 · Yerel doğrulama / Local checks

**TR** İki örnek proje ile başlayın. Dal, sürüm, olay kimliği, test sonucu ve sonraki adımı kaydedin. Ağ kapalıyken devri okuyun. Aynı olayın iki kayıt oluşturmadığını ve eski bir sürümün güncel görünmediğini doğrulayın.

**EN** Start with two sample projects. Record the branch, revision, event ID, test result and next step. Read the handoff offline. Check that replaying an event leaves a single record and that stale revisions are flagged.

~~~bash
python -m corememory selftest
python tools/kontrol.py
python -m pytest
~~~

## 03 · Hub ve yedekleme / Hub and backups

**TR** Yerel SQLite veritabanı tek başına çalışır. Ekibiniz için HTTPS üzerinden bir Hub bağlayabilirsiniz. Önce salt okunur erişimi doğrulayın. Eşitleme kuyruğunu, disk kullanımını ve yedeklerin geri yüklenmesini izleyin. Geri yüklemeyi geçici ortamda deneyin.

**EN** The local SQLite database works independently. Teams can connect a Hub over HTTPS. Verify read-only access first. Monitor the sync queue, disk usage and backup recoverability. Run restore drills in an isolated environment.

~~~bash
python -m corememory outbox
python tools/backup_restore.py drill --db data/corememory.db --backup-dir data/backups
~~~

[Dağıtım şablonları / Deployment templates](../deploy/) · [Kararlar / Decisions](../COREMEMORY.md)
