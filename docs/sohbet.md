# Vault erişimi olan bir sohbet ajanına bağlama

Ajanın proje dosyalarını okuyabilmesi ve Python çalıştırabilmesi gerekir. Proje bir model çağırmaz. Ajan, kullanıcının sorusu geldiğinde yerel aracı çalıştırır ve dönen dayanaklardan cevabı yazar. Vault’un başka bir hizmete eşitlenmesi ve sohbet istemcisinin model ayarları o araçların denetimindedir.

## Kurulum

1. Repoyu bilgisayarında kalıcı bir klasöre klonla. Python 3.12 veya üzeri ve SQLite FTS5 desteği kullan.
2. Vault’u ajanının çalışma alanı olarak aç. Aşağıdaki metni vault’taki `AGENTS.md` sonuna ekle. `PROJE_DIZINI` ve `VAULT_DIZINI` yerlerine kendi tam yollarını yaz. Boşluk içeren yolları tırnak içinde tut.
3. Önce [kurgusal kayıtlarla](../README.md#iki-dakikada-dene) dene. “Seradaki etiket seçimime benzer başka bir kararım var mı?” sorusunda iki farklı mesaja dönen kaynak bağlantısını kontrol et.

```markdown
Bir geçmiş kararı, gerekçesini veya iki deneyim arasındaki bağı sorarsam
PROJE_DIZINI/prompts/master-prompt.md dosyasını oku ve uygula.
Şu komutta SORU'yu kullanıcının gerçek sorusuyla değiştir:
python "PROJE_DIZINI/deneyim.py" --vault "VAULT_DIZINI" sor "SORU"
Alıntıyı, kaynağın türünü ve varsa dosya/satır bağlantısını kullan.
İki deneyimi bağlarken iki ayrı dayanak göster.
Kaydetme veya erişim iznini kapatırsam buna uy.
```

## Doğal sohbetten kayıt

Bir seçim, açık tercih, düzeltme veya bir olaya sonradan verilen anlam kayda değer olabilir. Ajan, kullanıcının sözüne ve doğrulanmış mesaj bilgilerine erişebildiğinde ilgili kaydı oluşturabilir. İstemci mesaj kimliğini veya gönderim zamanını göstermiyorsa bu değerleri tahmin ederek kayıt oluşturamaz. Var olan bir notun pasajı [grafiğin belge dizini](obsidian.md) üzerinden ayrıca bağlanabilir.

Ajanın kayıt yapmasını istiyorsan vault talimatına şunu da ekleyebilirsin:

```markdown
Deneyim belleğine kaydederken sohbet kimliği, mesaj kimliği, saat dilimli
gönderim zamanı, konuşmacı ve özgün metni kaynağından doğrula. JSON şeması
PROJE_DIZINI/examples/sera.json içinde. Olay zaten varsa episode.id değerini
koru. Yorumu ayrı interpretation alanında hipotez olarak yaz, destek yoksa
bu alanı atla. UTF-8 JSON'u komutun standart girdisine ver:
python "PROJE_DIZINI/deneyim.py" --vault "VAULT_DIZINI" kaydet --file -
Çıkış kodunu ve dönen source_ref değerini kontrol et.
```

## Tarihle sorgulama

`--as-of 2026-05-01` UTC gününün sonuna kadarki kayıtları getirir. Kesin bir an için saat dilimli ISO zamanını kullan. Bugün içeri aktardığın eski bir mesaj, içe aktarımdan önceki bir sorguda görünmez. İlk kayıt, o sıradaki yorum ve sonradan eklenen yorum ayrı incelenebilir. Geçmişte erişilebilirliği doğrulanamayan güncel not pasajları tarihli sorguların dışında tutulur.
