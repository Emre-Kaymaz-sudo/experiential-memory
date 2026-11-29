# Obsidian’da deneyim grafiği

**Katmanlı Grafik Görünümü** aynı deneyim için özgün mesajı, not dayanağını ve modelin yorumunu ayrı düğümlerde gösterir. Eklenti, kasadaki Markdown dosyalarını ve Obsidian’ın yerel bağlantı dizinini okur. Sohbet ajanı kapalıyken de açılabilir.

![Bir kâğıt seçimi ve objektif denemesi arasında aynı karar ölçütünü gösteren Obsidian eklentisi önizlemesi](grafik-ornek.png)

Önizleme, eklentinin gerçek JavaScript ve CSS dosyalarıyla yerel bir Chromium test sayfasında çizildi. Test sayfası Obsidian’ın kasa ve çalışma alanı arayüzlerini taklit ediyor. Beş deneyimin tamamı kurgusaldır. Kesikli sarı çizgi, kâğıt ve objektif seçimlerinde iki örneği aynı koşullarda deneme ölçütünü gösterir.

## Masaüstünde kurulum

1. Kasayı Obsidian masaüstü uygulamasında aç. [katmanli-grafik](../obsidian-plugin/katmanli-grafik) klasörünü kasanın `.obsidian/plugins/` dizinine kopyala. Sonuçta `.obsidian/plugins/katmanli-grafik/manifest.json` ile aynı yerde `main.js` ve `styles.css` bulunmalı.
2. **Ayarlar → Topluluk eklentileri** altında topluluk eklentilerini etkinleştir. Listeyi yenile ve **Katmanlı Grafik Görünümü** eklentisini aç.
3. Sol şeritteki yörünge simgesine tıkla. Komut paletinden **Katmanlı Grafik Görünümü: Aç** da aynı sekmeyi açar. **Standart grafik** düğmesiyle Obsidian’ın genel grafiğine dönebilirsin.

Dolu daire deneyimi, boş daire özgün mesajı, baklava modelin hipotezini, kare bağlı notu gösterir. İki deneyim için kaydedilmiş aynı karar ölçütü aralarında kesikli sarı bağlantıyla görünür. **Vault ağı** düğmesi diğer notları ve aralarındaki bağlantıları açıp kapatır. Halka, bir pasajın nasıl okunabileceğini gösterir. Kullanıcının o sırada neyi amaçladığını doğrulamak için dayanağı aç.

## Bir not pasajını grafiğe bağlama

Aşağıdaki iki dosyayı aynı kasada oluştur. Bu kurgusal örnekte bir ekip, monitör parlaklığını kontrol ediyor. Özgün sohbet mesajına gerek duymadan bir notun nasıl dayanak olabildiğini deneyebilirsin.

**`Atölye/Ekran kontrolü.md`**

```markdown
# Ekran kontrolü

## Ölçüm

Gün ışığında ikinci ekranın yazıları silik görünüyordu.
```

**`notes/Kendimi Tanıma/Not kaynaklı deneyimler.md`**

Mevcut bir dizine eklerken dosyayı koru ve yeni nesneyi aynı JSON dizisine ekle. Her kayda benzersiz bir `id` ver. `heading` kaynak nottaki tam başlıktır. `excerpt` alanı o notun gövdesinden birebir bir pasajdır.

````markdown
---
project: deneyim-bellegi
visibility: private
remote_allowed: false
---

# Not kaynaklı deneyimler

## Gün ışığında ekran kontrolü

```json deneyim-belge-dizini
[
  {
    "id": "gun-isiginda-ekran",
    "title": "Gün ışığında ekran kontrolü",
    "ring": "Duyum",
    "reading": "Not, ekranın okunabilirliğini ışık koşuluyla birlikte kaydediyor.",
    "sources": [
      {
        "path": "Atölye/Ekran kontrolü.md",
        "heading": "Ölçüm",
        "excerpt": "Gün ışığında ikinci ekranın yazıları silik görünüyordu."
      }
    ]
  }
]
```
````

Grafikte **Gün ışığında ekran kontrolü** deneyimini seç. **Bağlı Obsidian notları** altında **Ekran kontrolü** görünür. Kareyi seçtiğinde **Kaynak pasajı aç** seni **Ölçüm** başlığına götürür. Kaynak cümle değişirse eklenti yalnız hâlâ doğrulanabilen pasajları gösterir.

Bir kaydı, CLI ile oluşturulmuş mevcut bir deneyime eklemek için aynı nesneye `"episode": "deneyim-kimligi"` alanı ekle. Buradaki değer kayıt sırasında verdiğin `episode.id` ile eşleşmeli.
