# Üç kollu kör test

Bir deneyimi hatırlatan soruya hangi dizinin daha uygun kaynakları getirdiğini ölçebilirsin. Aynı soru, erken mesaj havuzu, yanıtlayıcı ve yazı bütçesi üç kolda ortaktır.

| Kol | Kaynakları sıralamada kullanılan bilgi |
| --- | --- |
| wiki | Özgün mesajlar ve olayların kısa, kaynaklı özetleri |
| criteria | Wiki koluna ek olarak, kişinin bir seçim yaparken kullandığı ölçütlere bağlanan pasajlar |
| jung | Ölçüt koluna ek olarak, deneyimin hangi yönünün öne çıktığını tarif eden kaynaklı halka yorumları |

Dizinlerin her biri SQLite FTS5 ile aranır. Sıralamalar birleştirilir. Her kol en fazla dört özgün pasaj getirir. Yanıtlayıcı yalnızca bu pasajları görür. Aynı soru için aynı pasaj kümesi bir kez yanıtlanır. Ölçülen şey ek dizinin kaynak bulmaya katkısıdır. Aynı cevabı beğenmek, o cevabın öne sürdüğü gerekçeyi tarihsel olarak doğrulamaz.

## Temsili tur

[Örnek veri](../examples/blind/input.json) bu proje için yazılmış hayalî radyo, baskı ve yürüyüş kayıtlarından oluşur. Komutları proje kökünde çalıştır. Aşağıdaki kopyalama komutu yeni bir kardeş dizin oluşturur. Böylece turdaki cevaplar, kişisel oylar ve yöntem anahtarı proje dışında kalır.

```shell
python -c "import shutil; shutil.copytree('examples/blind', '../deneyim-kor-deneme')"
python -m evals.kor_uc prepare ../deneyim-kor-deneme --prompt prompts/master-prompt.md
```

1. Yanıtlayıcıya yalnız `packets.json` ver. `prompt` bütün paketler için geçerlidir. Her paketin sorusunu sadece kendi `sources` alanındaki pasajlarla, en fazla 85 kelimeyle yanıtlasın. Dayanak gösterirken pasaj kimliğini kullansın. Bir gerekçe belirsizse bunu belirtebilir.
2. Yanıtları tur dizinindeki `answers.json` dosyasına yerleştir. Biçim aşağıdadır. Örnekteki kimliğin yerine `packets.json` içindeki gerçek kimlikleri kullan. Her paketin bir girişi olmalı.
3. Kartları oluştur. Yöntem anahtarını `key.private.json` içinde kapalı tut. Girdinin ve kartların sonradan değişip değişmediğini kontrol etmek için `key.sha256` ve `cards.sha256` değerlerini oylama öncesinde kaydedebilirsin.

```json
{"paket-kimliği": "Pasajlara dayanan kısa yanıt."}
```

```shell
python -m evals.kor_uc blind ../deneyim-kor-deneme
```

4. Katılımcıya `Kor-kartlar.md` göster. Her soruda A/B/C sırası ayrı karıştırılır. Birden fazla cevap kendisine uyabilir. Hiçbirini seçmeyebilir. Kişisel uyum oylarını `votes.json` olarak kaydet. Aşağıdaki değerler yalnız biçim örneğidir. Üçüncü soru kaynak kontrolüdür ve bu dosyada yer almaz.
5. İstenirse, yöntemi bilmeyen bir değerlendirici kaynak kontrolünü ayrı puanlar. Örnekte `control-checks.json` biçimi `{"3": ["A", "C"]}` olur. Bu dosya verilmezse kontrol sonucu değerlendirilmemiş olarak kalır.

```json
{"1": ["A", "B"], "2": []}
```

```shell
python -m evals.kor_uc score ../deneyim-kor-deneme
```

`Sonuc.json` üç ikili karşılaştırmayı, kaynak kontrollerini, ham oyları ve eşdeğer metinlere genişletilmiş oyları içerir. İkisi de seçildiyse `both_selected`, yalnız üçüncü kol seçildiyse `both_unranked`, sorunun tüm cevapları reddedildiyse `all_rejected` sayılır. Birebir aynı görünen cevaplardan birini seçmek o metni gösteren tüm kolları kabul etmek anlamına gelir.

## Kendi verinle kullanma

- Her mesajın `id`, `chat`, saat dilimli `sent_at` ve `text` alanını doldur. Kaynak kimlikleri benzersiz olmalı. Aynı sohbetin sonraki mesajlarını `holdouts` listesine yalnız kimlik, sohbet ve zamanla yazabilirsin. Saklı bir mesajla aynı anda veya sonrasında yazılmış bir mesaj aynı sohbetin erken havuzuna girerse hazırlık durur.
- Önce erken mesajlardan `wiki`, `criteria` ve `jung` dizinlerini hazırla. Her satırda kısa bir `text` ve destekleyen erken mesaj kimliklerinden oluşan `sources` listesi bulunur. Ek katmanı dolduracak dayanak yoksa boş liste geçerlidir.
- Soruları sonradan yaz. Kişisel uyum sorularına ek olarak cevap için yeterli dayanak bulunmayan en az bir `control: true` sorusu koy. Sonraki sohbetlerden türetilen notların, başlıkların veya özetlerin erken dizinlere sızmasını veri hazırlayan kişi denetler.
- Gerçek bir karşılaştırmada kişisel oyları kullanıcı verir. Bu araç model çağırmaz ve oy üretmez. Dizin hazırlama emeğini, klinik geçerliği veya birden çok kullanıcıya genellenebilirliği ölçmez.
