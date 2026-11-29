# Deneyim Belleği

**Bir sohbet bana ne seçtiğimi hatırlatabilir. Peki o seçime nasıl anlam verdiğimi de gösterebilir mi?**

Deneyim Belleği, Obsidian kullanan bir sohbet ajanının geçmiş kararları dayanaklarıyla geri getirmesini sağlar. Özgün mesajı, o mesajın anlattığı olayı ve modelin yorumunu ayrı Markdown kayıtlarında tutar. Arama Türkçe sorular için tasarlanmıştır. Python tarafı standart kütüphane ve SQLite FTS5 ile çalışır.

> **“Seradaki etiket seçimime benzer başka bir kararım var mı?”**
>
> Kurgusal örnekte iki karar bulunur. Serada sulamadan sonra okunabilen bir etiket, yürüyüşte yağmurda okunabilen bir harita seçilmiştir. Sistem iki ayrı mesaja döner. *Islandıktan sonra okunabilirlik* bu iki kararı bağlayan yorumdur. Yeni bir mesaj bu okumayı değiştirebilir.

## İki dakikada dene

Python 3.12 veya üzeriyle aşağıdaki komutları çalıştır. Örneği denemek için Obsidian, API anahtarı veya bir model hesabı gerekmez.

```sh
git clone https://github.com/Emre-Kaymaz-sudo/deneyim-bellegi.git
cd deneyim-bellegi
mkdir ornek-kasa
python deneyim.py --vault ornek-kasa kaydet --file examples/sera.json
python deneyim.py --vault ornek-kasa kaydet --file examples/harita.json
python deneyim.py --vault ornek-kasa sor "Seradaki etiket seçimime benzer başka bir kararım var mı?"
```

Son komutun JSON çıktısında `related_experiences` alanını aç. `left` sera etiketine, `right` yürüyüş haritasına gider. Her iki taraftaki `evidence` özgün sözü ve Obsidian referansını içerir. `sources` getirilen pasajları, `interpretations` ise bunlara dayanan hipotezleri gösterir. Aynı örnek dosyayı yeniden kaydettiğinde aynı kaynak kimliğini alırsın.

## Kendi vault’unda kullan

![Beş kurgusal deneyimin halkaları ve iki deneyim arasındaki ortak ölçüt](docs/grafik-ornek.png)

*Eklentinin kendi JavaScript ve CSS dosyalarıyla, kurgusal veriler üzerinde üretilmiş tarayıcı önizlemesi.*

| İstediğin | Nasıl çalışır |
| --- | --- |
| Bir kararı sohbette hatırlamak | Yerel dosyalara erişebilen ajan, soruyu CLI’a iletir. Ortak prompt, alıntının kime ait olduğunu ve gerekçenin ne kadarının bilindiğini korur. [Sohbet bağlantısı](docs/sohbet.md) |
| Kaynaktan yoruma grafikte gitmek | Obsidian eklentisi mesajları, not pasajlarını, deneyimleri ve halka yorumlarını gösterir. Bir dayanağa tıklayarak notu açabilirsin. [Eklenti kurulumu ve not örneği](docs/obsidian.md) |
| Belirli bir tarihte neyin bilindiğini görmek | `sor` komutuna `--as-of` ekle. O tarihten sonra kaydedilmiş mesajlar ve tarihsel erişimi doğrulanamayan notlar dışarıda kalır. |
| Yorum katmanının katkısını ölçmek | Aynı erken mesajları üç şekilde ara. Sade wikiye önce karar ölçütlerini, sonra Jung halkalarını ekle. Aynı kaynakları getiren yöntemler aynı cevabı alır. [Kör test kılavuzu](docs/blind-test.md) |

## Model deneyi

`python demo.py` kurgusal bir prova ve sunum üzerinden üç ayrı soru sorar. Kelly örneğinde, konusu farklı iki olay aynı kişisel ayrım üzerinden eşleşebilir. Scherer örneğinde, aynı gerilimi dile getiren iki kişi ya da sahne için hangi müdahale seçeneklerinin bildirildiği sorgulanır. Conway örneğinde ise arama amacı değiştiğinde hatırlamaya yardımcı olan ipuçları da değişir. Demo yalnız örnek veriyle çalışan ayrı bir SQLite deneyidir. [Kurgusal veri](examples/prova.json) · [Model sorguları](src/bellek.py)

Jung halkaları bir pasajı farklı açılardan inceleme olanağı sunar. Hangi yorumun kişiye uyduğu, dayanaklar ve kullanıcının değerlendirmesiyle sınanır. Depodaki örneklerin tamamı kurgusaldır. Kör test araçlarıyla kendi verin üzerinde bir karşılaştırma yapabilirsin.

## Doğrulama

```sh
python -m unittest discover -s tests -v
node --test tests/graph.test.cjs
```

Python testleri kayıtların yeniden işlenmesini, kaynak bütünlüğünü, tarih sınırlarını ve kör oylamanın sayımını sınar. Node testleri örnek notun grafikte doğru halkaya bağlandığını kontrol eder. Gerçek kullanılabilirlik ayrı bir sorudur: İki kaynak gösterildiğinde kullanıcı o bağlantıyı anlamlı buluyor mu?
