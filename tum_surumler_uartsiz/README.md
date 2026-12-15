# TP-Link VC220-G3u v2 (Tüm Sürümler) — UART'sız Kolay OpenWrt Kurulumu

Bu paket, TP-Link VC220-G3u v2 modemin **tüm stok sürümlerine** (`210129`, `230301`, `241120`, `260605`) **kasa açmadan, lehim yapmadan, UART kablosu kullanmadan ve `conf.bin` düzenlemeden** yalnızca Ethernet kablosu üzerinden **OpenWrt 6.18.39** kurmanız için hazırlanmıştır.

Kurulum her zaman modemin **ikinci yuvasına (Slot 1)** yapılır. **Orijinal TP-Link yazılımınız silinmez**; istediğiniz zaman tek komutla geri dönebilirsiniz.

---

## Desteklenen Sürümler ve Öne Çıkan Özellikler

- ✅ **`260605` (TR-069 Güncellemeli)** — Canlı cihazda test edilip doğrulanmıştır.
- ✅ **`241120` ve `230301`** — RSA Web girişi + `ETH` modu + DHCP Option 43 ile doğrudan çalışır.
- ✅ **`210129`** — Klasik Base64 Web girişi, `autoEnable` olmayan `SYS_MODE` ve yerel TR-069 yönlendirmesi (DNS `:53` / HTTP `:80` + `:7547`) ile otomatik uyumludur; `conf.bin` kaynaklı arayüz/buton kilitleme riski tamamen ortadan kaldırılmıştır.
- 🛡️ **`SLAVE (Slot 1)` Modu Koruması:** Modeminiz 2. yuvadan (`SLAVE`) açılmışsa (örneğin `Slot 0` = eski `210129`, `Slot 1` = güncel `230301`), araç kurulumdan önce **Adım 3.5** ile `Slot 1`'i doğrulanmış şekilde `Slot 0`'a eşitler ve cihazı **MASTER (Slot 0)** yuvasına geçirir. Böylece eski/kilitli yuvaya düşme riski oluşmaz.
- 🧩 **2020 & 2021 Parti SPI-NAND Uyumluluğu (`V3.6.2`):** İmaj artık hem 2021 parti `ESMT F50L1G41LB` (`0xc8:0x01`) hem de 2020 parti `ESMT F50L1G41A` (`0xc8:0x21`, `esmt_c8_spinand_table` düzeltmesiyle) çiplerini ve ayrık OOB/BMT düzenini otomatik tanır; araç ise `mtdinfo` üzerinden `SLOT1_MTD`/`UBI_MTD` bitişik düzeni ile kapasiteyi doğrular.

---

## Adım Adım Kurulum

### 1. Kabloyu Takın ve Aracı Başlatın
1. Bilgisayarınızla modem arasındaki Ethernet kablosunu modemin arkasındaki sarı **LAN1** portuna takın.
2. **Windows:** [BASLAT.bat](BASLAT.bat) dosyasına çift tıklayın *(Yönetici İzni penceresinde **Evet** deyin; Python 3 yoksa otomatik kurulur)*.
   - **Linux:**
     ```bash
     chmod +x baslat.sh && sudo ./baslat.sh
     ```
3. Tarayıcınızda otomatik olarak `http://127.0.0.1:8080` kurulum sayfası açılır.

### 2. Ağ Kartını Seçin ve Adım 1'i Uygulayın (Kablo LAN1'de)
1. Üstteki listeden modeme kablo ile bağlı Ethernet kartınızı seçin.
2. Modem arayüz IP'sini (`192.168.1.1`), kullanıcı adını (`admin`) ve gerçek modem giriş şifrenizi girin *(Wi-Fi şifresi değil, arayüz giriş şifrenizdir)*.
3. **"Mevcut Durumu Kontrol Et"** butonuna basın:
   - Zaten `ETH` modundaysa Adım 2'ye geçebilirsiniz.
   - Değilse **"1. Modemi Hazırla & Yeniden Başlat"** butonuna basın; araç sürümü (`rsa` veya `210129`) otomatik algılayıp modemi `ETH` modunda yeniden başlatır.

### 3. Adım 2 — Kabloyu 4/WAN Portuna Taşıma
1. Modem açılınca kabloyu **LAN1**'den çıkarıp **4/WAN** portuna takın.
2. **"2. Kabloyu 4/WAN'a Taktım, Erişimi Aç"** butonuna basın.
3. Bilgisayar geçici `10.99.99.1` ağına geçer, modem erişimi açılır ve `mtdinfo` çıktısı (`BOOT_SLOT=MASTER` veya `SLAVE`) görünür.

### 4. Adım 3 — Modem Yedeğini Bilgisayara Kaydetme
1. **"3. Yedeği Bilgisayara Kaydet"** butonuna basın (`MASTER` modda `mtd0..5`, `SLAVE` modda `mtd0..5, mtd7, mtd8` ve yalnızca salt okunur tanı bilgilerini içeren `cihaz_bilgi.txt` kaydedilir).
   > **Gizlilik Uyarısı:** `yedek_*/` klasöründeki `mtd1`, `mtd2`, `mtd3` dosyaları kişisel Wi-Fi/internet bilgilerinizi içerir; kesinlikle paylaşmayın. (Sadece sorun incelemesi gerekirse şifre içermeyen `cihaz_bilgi.txt` paylaşılabilir.)

### 5. *(Yalnızca `SLAVE` Modda Görünür)* Adım 3.5 — Slot 0 Eşitleme ve MASTER Geçişi
- Modem `BOOT_SLOT=SLAVE` görünürse Adım 4 güvenlik gereği kilitli kalır ve **Adım 3.5** kartı açılır.
- Kabloyu **4/WAN portundan çıkarmadan** **"3.5. Slot 0'ı Eşitle ve MASTER Yuvaya Geç"** butonuna basın.
- Araç aldığınız temiz `Slot 1` (`mtd7+mtd8`) yedeğini doğrulayarak `Slot 0` (`mtd4+mtd5`) üzerine kopyalar, `bootflag=0` yapar, modemi yeniden başlatır ve cihaz `MASTER` olarak açılınca Adım 4'ün kilidini otomatik açar.

### 6. Adım 4 — OpenWrt 6.18.39 Kurulumu
1. **"4. OpenWrt Kur & Başlat"** butonuna basın.
2. OpenWrt ikinci yuvaya (`Slot 1`) yazılır, SHA-256 ile doğrulanır, `bootflag=1` yapılır ve bilgisayarınızın ağ/güvenlik duvarı ayarları **otomatik olarak eski haline döndürülür.**
3. Ekrandaki uyarı üzerine kabloyu **4/WAN** portundan çıkarıp tekrar sarı **LAN1** portuna takın; ~60 saniye içinde `http://192.168.1.1` adresinde OpenWrt açılır (`root`, ilk girişte şifre boş).

---

## Orijinal TP-Link Yazılımına Geri Dönüş

```sh
en75_chboot factory && reboot
```
*(Orijinal yazılıma döndüğünüzde modem `ETH` modunda kalmışsa **İşlem Modu** sayfasından **DSL Modem** moduna alabilirsiniz.)*

---

## Ekran Görüntüleri

| Adım 1 — Ağ Kartı & `ETH` Hazırlık | Adım 2 — `4/WAN` Erişim & `mtdinfo` | Adım 3 & 4 — Yedek & Kurulum |
|---|---|---|
| ![Adım 1](gorseller/adim1-ag-ve-eth-hazir.jpg) | ![Adım 2](gorseller/adim2-4wan-mtdinfo.png) | ![Adım 3 ve 4](gorseller/adim3-4-yedek-ve-kurulum.jpg) |

---

## Sorumluluk Reddi ve Topluluk Katkısı

> [!WARNING]
> **Sorumluluk Reddi:** Bu araç yalnızca eğitim, teknik araştırma ve kullanıcının kendi mülkiyetinde bulunan cihazlarda bireysel kullanım amacıyla *"olduğu gibi"* (AS-IS) sunulmaktadır. İnternet servis sağlayıcılarına (İSS) ait kiralık/emanet cihazlarda veya garanti kapsamındaki ürünlerde kullanılması önerilmez; cihaz arızası, garanti kaybı, veri kaybı veya sözleşmesel/hukuki tüm sorumluluk tamamen uygulayan kullanıcıya aittir.

- [Techolay Topluluğu](https://techolay.net/sosyal/) adına [@sarss58](https://github.com/sarss58) tarafından hazırlanmıştır.
