<div align="center">

# CoreMemory

**Kodlama ajanları için ortak proje hafızası**  
**Shared project memory for coding agents**

[![CoreMemory CI](https://github.com/Huseyinpehlivan/corememory/actions/workflows/ci.yml/badge.svg)](https://github.com/Huseyinpehlivan/corememory/actions/workflows/ci.yml) · [Python 3.11+](pyproject.toml) · [MIT](LICENSE) · [Pehlivan Core](https://pehlivancore.com)

[**Türkçe**](#tr)　·　[**English**](#en)　·　[Kurulum / Quickstart](#quickstart)　·　[Fiyatlar / Pricing](#pricing)

</div>

<a id="tr"></a>

## Türkçe

Bir ajan arama işlevini düzeltir, ancak boş sorgu testini yazmadan oturumu kapatır. CoreMemory görevi, ilgili kodu ve test durumunu aynı proje ve sürümle ilişkilendirir. Yeni ajan hangi testin eksik olduğunu ve o günden beri kodun değişip değişmediğini görebilir.

| Soru | CoreMemory ne gösterir? |
| --- | --- |
| Nerede kaldık? | Son devir, açık işler ve sıradaki adım |
| Bu işlevi değiştirirsem ne etkilenir? | Kod grafında bulunan çağrılar, testler ve satır aralıkları |
| Önceki kontrol hâlâ geçerli mi? | Kontrolün bağlı olduğu sürüm ve değişen dosyalar |

Yerel SQLite veritabanıyla çevrimdışı başlayın. Kod grafını çıkarırken bir dil modeline istek gönderilmez. Ekibiniz için HTTPS üzerinden bir Hub bağlayabilirsiniz. Eşitlemeden önce kayıtları inceleyin.

[İlk deneme](docs/DENEME.md) · [Ajan bağlantıları](docs/BAGLANTI.md) · [Veri sınırları](docs/PLAN.md) · [Yönetilen hizmet](#pricing)

<a id="en"></a>

## English

One agent fixes search but ends the session before writing the empty-query test. CoreMemory links the task, the relevant code and the test status to a project and revision. The next agent can see which test is missing and whether the code has changed since the handoff.

| Question | What CoreMemory shows |
| --- | --- |
| Where did we leave off? | The last handoff, open tasks and next step |
| What might this function change affect? | Known callers, tests and source ranges in the code graph |
| Does the previous check still apply? | The revision behind the check and files that changed |

Start offline with local SQLite. Building the code graph requires no language model calls. Connect an optional Hub over HTTPS for team access. Review outgoing records before you sync.

[First exercise](docs/DENEME.md) · [Agent connections](docs/BAGLANTI.md) · [Data boundaries](docs/PLAN.md) · [Managed hosting](#pricing)

<a id="pricing"></a>

## Fiyatlar · Pricing

| Plan | Kapsam | Included | Aylık / Monthly |
| --- | --- | --- | ---: |
| **Self-hosted** | Kendi cihazınızda veya sunucunuzda MIT lisanslı yazılım | MIT software on your own hardware or VPS | **Ücretsiz / Free** |
| **Pehlivan Core Hub** | 1 alan, 5 proje, toplam 25.000 graf düğümü | 1 workspace, 5 projects, 25,000 graph nodes total | **₺499** |
| **Özel / Custom** | Daha yüksek kota veya özel kurulum | Higher limits or tailored deployment | [Teklif / Quote](mailto:huseyin@huseyinpehlivan.com?subject=CoreMemory%20Custom) |

**TR** 499 TL/ay yönetilen alan başına öneri fiyatıdır. Pehlivan Core, ortak sunucuda her alan için ayrı bir SQLite veritabanı, günlük yedekleme ve ayrı okuma ve yazma erişimi sağlar. Düğüm, örneğin bir dosya veya işlevin graf üzerindeki kaydıdır. Kendi kurulumunuzda altyapı giderleri size aittir.

**EN** TRY 499/month is the indicative price per managed workspace. Pehlivan Core provides a separate SQLite database on shared infrastructure, daily backups and distinct reader and writer access. A node represents an item such as a file or function in the code graph. Self-hosting costs depend on your infrastructure.

> **[Teklif iste / Request a quote](mailto:huseyin@huseyinpehlivan.com?subject=CoreMemory%20Hub)** · [pehlivancore.com](https://pehlivancore.com)  
> Proje sayınızı ve tahmini kapasitenizi yazın. Fiyat ve kapsam etkinleştirmeden önce teyit edilir.  
> Send your project count and estimated capacity. We confirm pricing and scope before activation.

<a id="quickstart"></a>

## Hızlı kurulum · Quickstart

**TR** Python 3.11 veya üzeri bir sanal ortamda çalışın. Aşağıdaki komutlar CoreMemory'nin kendi kaynak kodunu örnek proje olarak indeksler.

**EN** Use a Python 3.11+ virtual environment. These commands index CoreMemory's own source as a sample project.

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
