<div align="center">

# CoreMemory

**Yeni oturumda projeyi baştan anlatmadan kaldığınız yerden devam edin.**  
**Pick up where you left off without explaining your project all over again.**

Kodlama ajanları için ortak proje hafızası · Shared project memory for AI coding agents

[**Canlı demo · Live demo**](https://ai.huseyinpehlivan.com/corememory/#demo)　·　[**60 sn · Watch video**](https://ai.huseyinpehlivan.com/corememory/#video)　·　[**Pilota katıl · Join the pilot**](https://ai.huseyinpehlivan.com/corememory/#pilot)

[**Yerel deneme · Try locally**](#demo)　·　[**Yönetilen Hub · Managed Hub**](#pricing)　·　[**Teklif iste · Get a quote**](mailto:huseyin@huseyinpehlivan.com?subject=CoreMemory%20Hub&body=Plan%20(Starter%20%2F%20Professional%20%2F%20Business%20%2F%20Enterprise)%3A%20%0D%0AProje%20say%C4%B1s%C4%B1%20%2F%20Projects%3A%20%0D%0AEkip%20b%C3%BCy%C3%BCkl%C3%BC%C4%9F%C3%BC%20%2F%20Team%20size%3A%20%0D%0AKullan%C4%B1lan%20ara%C3%A7lar%20%2F%20Tools%3A%20%0D%0AHedef%20%2F%20Goal%3A%20%0D%0A)

[![CoreMemory CI](https://github.com/Huseyinpehlivan/corememory/actions/workflows/ci.yml/badge.svg)](https://github.com/Huseyinpehlivan/corememory/actions/workflows/ci.yml) · [Python 3.11+](pyproject.toml) · [MIT](LICENSE) · [Pehlivan Core](https://pehlivancore.com)

[**Türkçe**](#tr)　·　[**English**](#en)　·　[Kurulum / Quickstart](#quickstart)　·　[Tasarruf / Savings](#savings)　·　[Fiyatlar / Pricing](#pricing)

</div>

<a id="demo"></a>

## İlk devir · First handoff

**TR** [ZIP dosyasını indirin](https://github.com/Huseyinpehlivan/corememory/archive/refs/heads/main.zip), açın ve README.md dosyasının bulunduğu klasörde aşağıdaki komutu çalıştırın. Python 3.11+ yeterli. Hesap, API anahtarı veya ek paket gerekmez.

**EN** [Download the ZIP](https://github.com/Huseyinpehlivan/corememory/archive/refs/heads/main.zip), extract it and run this command in the folder containing README.md. All you need is Python 3.11+. No account, API key or extra packages required.

~~~bash
python tests/test_handoff_demo.py
~~~

| Oturum / Session | Ne oldu? | What happened? |
| --- | --- | --- |
| A · demo-001 | Normal arama geçti. Boş sorgu denenmedi. | Regular search passed. Empty query untested. |
| B · demo-001 | Sonraki işi okudu. Boş sorgu için test yaz. | Recovered the next task. Write an empty-query test. |
| B · demo-002 | Sürüm değişti. Önceki sonucu yeniden kontrol et. | Revision changed. Recheck the previous result. |

**TR** Çıktıda `OK` görünce [kendi ajanınızı bağlayın](docs/BAGLANTI.md). Demo iki ajanı ayrı komut satırı süreçleriyle canlandırır. Geçici veritabanı kapanışta silinir.

**EN** Once you see `OK`, [connect your own agent](docs/BAGLANTI.md). Separate command-line processes simulate two agents. The temporary database is removed on exit.

<a id="tr"></a>

## Türkçe

### Neden CoreMemory’yi seçmeliyim?

Dün arama hatasını düzelttiniz. Bugün başka bir ajanla çalışıyorsunuz. Sohbet geçmişinde “arama düzeldi” yazıyor. Peki kullanıcı arama kutusunu boş bırakırsa ne olur?

CoreMemory’de önceki ajanın kaydettiği devir notunu ilgili kod ve sürümle birlikte görebilirsiniz.

> **Normal arama testi geçti. Boş sorgu henüz denenmedi.** Sıradaki adım, boş sorgu için bir test yazmak.

Böylece yeni ajana doğrudan “Son kontrolden beri arama işlevi değişti mi? Eksik testi yaz.” diyebilirsiniz.

| Soru | CoreMemory ne gösterir? |
| --- | --- |
| Nerede kaldık? | Son devir, açık işler ve sıradaki adım |
| Bu işlevi değiştirirsem ne etkilenir? | Kod grafında bulunan çağrılar, testler ve satır aralıkları |
| Önceki kontrol hâlâ geçerli mi? | Kontrolün bağlı olduğu sürüm ve değişen dosyalar |

Yerel SQLite veritabanıyla çevrimdışı başlayın. Kod grafını çıkarırken bir dil modeline istek gönderilmez. Ekibiniz için HTTPS üzerinden bir Hub bağlayabilirsiniz. Eşitlemeden önce kayıtları inceleyin.

**Proje notlarım zaten var. Ne kazanırım?** Notlar kararın nedenini açıklar. CoreMemory, o kararla ilgili kodu, testleri ve kontrol edilen sürümü birlikte bulmanıza yardımcı olur. Özellikle sık sık ajan, cihaz veya proje değiştiriyorsanız bu bağlantılar işe yarar.

**Ücretli plana ihtiyacım var mı?** Tek bilgisayarda ücretsiz başlayabilirsiniz. Ekibiniz aynı kayıtlara farklı cihazlardan erişmek istiyorsa Hub’ı kendiniz kurabilir veya barındırma ve günlük yedeklemeyi Pehlivan Core’a bırakabilirsiniz.

[Devir örneğini deneyin](docs/DENEME.md) · [Ajan bağlantıları](docs/BAGLANTI.md) · [Veri sınırları](docs/PLAN.md) · [Yönetilen hizmet](#pricing)

<a id="en"></a>

## English

### Why choose CoreMemory?

Yesterday you fixed a search bug. Today you switch coding agents. The chat says “search fixed.” What happens if someone leaves the search box empty?

CoreMemory lets you see the previous agent’s saved handoff alongside the relevant code and revision.

> **Regular search passed. Empty queries are still untested.** Next step — write a test for an empty query.

You can start the new session by asking, “Has the search function changed since the last check? Write the missing test.”

| Question | What CoreMemory shows |
| --- | --- |
| Where did we leave off? | The last handoff, open tasks and next step |
| What might this function change affect? | Known callers, tests and source ranges in the code graph |
| Does the previous check still apply? | The revision behind the check and files that changed |

Start offline with local SQLite. Building the code graph requires no language model calls. Connect an optional Hub over HTTPS for team access. Review outgoing records before you sync.

**I already keep project notes. What do I gain?** Notes explain why you made a decision. CoreMemory helps you find the related code, tests and revision you checked. Those connections are especially useful when you switch agents, devices or projects frequently.

**Do I need a paid plan?** You can start for free on one computer. If your team needs shared records across devices, host the Hub yourself or let Pehlivan Core handle hosting and daily backups.

[Try the handoff exercise](docs/DENEME.md) · [Agent connections](docs/BAGLANTI.md) · [Data boundaries](docs/PLAN.md) · [Managed hosting](#pricing)

<a id="savings"></a>

## Kod yazarken ne kadar tasarruf edebilirsiniz? · How much could you save while coding?

**TR** Bir hatayı düzeltmek için ödeme tutarını hesaplayan fonksiyonu aradığınızı düşünün. CoreMemory ile kodlama ajanınız ilgili fonksiyonu ve bağlantılarını bulabilir. Böylece her yeni oturumda aynı dosyaları modele tekrar göndermek için harcadığınız token miktarı azalabilir.

**EN** Imagine tracking down a bug in the function that calculates a payment total. With CoreMemory, your coding agent can find that function and its connections. This can reduce the number of tokens spent sending the same files to the model in each new session.

**TR** İki fonksiyon arama testinde hedefli sorgu başına ortalama 1.006,5 token kullandık. Örnek hesapta ayda 440 arama (22 gün × 20) ve milyon girdi tokenı başına 2 USD varsaydık. Son sütun, Professional ücretini düştükten sonra aylık bütçenizdeki farkı gösterir.

**EN** Targeted retrieval averaged 1,006.5 tokens across two function lookup tests. The example assumes 440 lookups per month (22 days × 20) at USD 2 per million input tokens. The last column shows the monthly difference after the Professional fee.

| Önceki yöntem / Previous workflow | Token/arama · Tokens/lookup | Aylık tasarruf / Monthly savings | Professional sonrası / After Professional |
| --- | ---: | ---: | ---: |
| Çok sayıda dosya / Multiple files | 24,001.5 | $20.24 | **+$10.24** |
| Yarı yarıya / 50% each | 12,994.5 | $10.55 | **+$0.55** |
| Tek dosya / Single file | 1,987.5 | $0.86 | **−$9.14** |

**TR** Bunlar yerel testlerden üretilen tahminlerdir. Ücretli API çağrısı yapılmadı. Önbellek, model fiyatı ve kullanım şekli sonucu değiştirir. Sabit ücretli aboneliklerde faturanız aynı kalabilir. Ücretsiz yerel kurulumda da aynı token tasarrufu mümkündür.

**EN** These estimates come from local tests with no paid API calls. Caching, model prices and usage affect results. Flat-rate bills may stay the same. Free self-hosting can deliver the same token savings.

<a id="pricing"></a>

## Fiyatlar · Pricing

| Plan | Kapsam | Included | Aylık / Monthly (USD) |
| --- | --- | --- | ---: |
| **Community (self-hosted)** | Kendi cihazınızda veya sunucunuzda MIT lisanslı yazılım | MIT software on your own hardware or VPS | **Ücretsiz / Free** |
| **Starter** | 1 proje, 5.000 graf düğümü | 1 project, 5,000 graph nodes | **$5** |
| **Professional** | 5 proje, toplam 25.000 graf düğümü | 5 projects, 25,000 graph nodes total | **$10** |
| **Business** | 15 proje, toplam 100.000 graf düğümü | 15 projects, 100,000 graph nodes total | **$19** |
| **Enterprise** | Daha yüksek kota veya özel kurulum | Higher limits or tailored deployment | [Teklif / Quote](mailto:huseyin@huseyinpehlivan.com?subject=CoreMemory%20Custom) |

**TR** Pehlivan Core Hub fiyatları yönetilen çalışma alanı başına aylık öneri fiyatlarıdır (USD). Pehlivan Core, ortak sunucuda her alan için ayrı bir SQLite veritabanı, günlük yedekleme ve ayrı okuma ve yazma erişimi sağlar. Düğüm, örneğin bir dosya veya işlevin graf üzerindeki kaydıdır. Kendi kurulumunuzda altyapı giderleri size aittir.

**EN** Pehlivan Core Hub prices are indicative monthly rates in USD per managed workspace. Pehlivan Core provides a separate SQLite database on shared infrastructure, daily backups and distinct reader and writer access. A node represents an item such as a file or function in the code graph. Self-hosting costs depend on your infrastructure.

> **[Teklif iste / Request a quote](mailto:huseyin@huseyinpehlivan.com?subject=CoreMemory%20Hub&body=Plan%20(Starter%20%2F%20Professional%20%2F%20Business%20%2F%20Enterprise)%3A%20%0D%0AProje%20say%C4%B1s%C4%B1%20%2F%20Projects%3A%20%0D%0AEkip%20b%C3%BCy%C3%BCkl%C3%BC%C4%9F%C3%BC%20%2F%20Team%20size%3A%20%0D%0AKullan%C4%B1lan%20ara%C3%A7lar%20%2F%20Tools%3A%20%0D%0AHedef%20%2F%20Goal%3A%20%0D%0A)** · [pehlivancore.com](https://pehlivancore.com)  
> **TR** Planı, proje sayısını ve ekibinizin ihtiyacını yazın. Kapsam ve fiyatı etkinleştirmeden önce birlikte doğrularız. Kaynak kodu, parola veya API anahtarı göndermeyin.
>
> **EN** Share your plan, project count and team needs. We confirm scope and price with you before activation. Keep source code, passwords and API keys out of your request.

<a id="quickstart"></a>

## Hızlı kurulum · Quickstart

**TR** Python 3.11 veya üzeri bir sanal ortamda çalışın. ZIP dosyasını açtıysanız ilk iki komutu atlayın. Aşağıdaki komutlar CoreMemory'nin kendi kaynak kodunu örnek proje olarak indeksler.

**EN** Use a Python 3.11+ virtual environment. If you extracted the ZIP, skip the first two commands. These commands index CoreMemory's own source as a sample project.

~~~bash
git clone https://github.com/Huseyinpehlivan/corememory.git
cd corememory
python -m pip install -e ".[local,grammars,dev]"
python -m corememory selftest
python -m corememory index demo src
python -m corememory brief demo --branch main
python -m corememory graph demo BrainStore
~~~

**TR** Bir ajan bağlamak için [MCP ayarlarını](docs/BAGLANTI.md) kullanın. Kendi projenize geçerken demo ve src yerine proje kimliğinizi ve dizininizi girin.

**EN** Use the [MCP configuration](docs/BAGLANTI.md) to connect an agent. Replace demo and src with your project ID and directory to index your own code.

### Kod grafı · Code graph

~~~bash
python -m corememory graph demo query_graph --body --max-tokens 800
~~~

**TR**
- PHP dosyaları Tree-sitter ile okunur: fonksiyon, sınıf, metot, çağıranlar, `include` bağları ve SQL tabloları. Sayfa kodundaki çağrılar dosyanın kendisine yazılır ve çağrı satırı gösterilir.
- `warnings` içinde `unsupported_language` varsa o dildeki çağrılar çözümlenmemiştir. Boş çağıran listesi "kullanılmıyor" anlamına gelmez.
- `--body` (MCP: `include_body=true`) kaynak metni yalnızca bu bilgisayardaki diskten okur. Metin veritabanına yazılmaz ve Hub'a gönderilmez. Bilinen parola ve anahtar biçimleri gizlenir, ancak gizleme her biçimi yakalayamaz.
- `.gitignore` kuralları uygulanır; yok sayılan klasörlere girilmez. Ek eleme için `index --ignore` kullanın.

**EN**
- PHP files are parsed with Tree-sitter: functions, classes, methods, callers, `include` links and SQL tables. Calls in page code belong to the file and show the calling line.
- An `unsupported_language` entry in `warnings` means calls in that language are not analysed. An empty caller list does not mean unused.
- `--body` (MCP: `include_body=true`) reads source text from this computer only. It is never stored in the database or sent to the Hub. Known password and key forms are redacted, but redaction cannot catch every form.
- `.gitignore` rules apply and ignored directories are not entered. Use `index --ignore` to exclude more.

## Mimari · Architecture

~~~mermaid
flowchart TD
  A["Ajanlar / Agents"] -->|MCP| B["Yerel hafıza / Local SQLite"]
  C["Kod / Source"] --> D["Kod grafı / Code graph"]
  D --> B
  B --> E["Devir / Handoff"]
  B -->|"İsteğe bağlı / Optional HTTPS"| F["Ekip alanı / Team Hub"]
  F --> G["Okuyucu / Reader"]
  F --> H["Yazıcı / Writer"]
~~~

## Ölçüm · Benchmark

**TR** İki projede üçer görevle yapılan karşılaştırmada bağlam boyutu 126.506 tokendan 6.542 tokene düştü (%94,83). Bu ölçüm örnek iş yüküne aittir. Kendi sonuçlarınız bağlama göre değişir.

**EN** Across three tasks per project in a two-project comparison, context size fell from 126,506 to 6,542 tokens (94.83%). This is a result for that workload. Your results depend on the context you provide.

[Ölçüm aracı / Benchmark](tools/token_benchmark.py) · [Dağıtım / Deployment](deploy/) · [Proje kaydı / Project log](COREMEMORY.md) · [Çalışma kuralları / Working agreements](AGENTS.md)

---

**[Hüseyin Pehlivan](https://huseyinpehlivan.com)** · [Pehlivan Core](https://pehlivancore.com) · [MIT License](LICENSE)
