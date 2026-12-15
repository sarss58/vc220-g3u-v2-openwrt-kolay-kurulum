# TP-Link VC220-G3u v2 — Topluluk Tek-Tık OpenWrt 6.18.39 Kurulum Kılavuzu

Bu paket, **UART adaptörü olmadan**, yalnızca bilgisayarınız ile modem arasındaki standart Ethernet kablosu üzerinden TP-Link VC220-G3u v2 cihazına OpenWrt 6.18.39 (VDSL2 + Donanımsal PPE HWNAT + 4-Port DSA + Wi-Fi 2.4G/5G + Türkçe LuCI + SQM + USB + kalıcı `sysupgrade`) kurmak için hazırlanmıştır.

---

## ✅ Sürüm Uyumluluğu (Tüm Stok Sürümler Desteklenir)

Kuruluma başlamadan önce modeminizin arayüzünden **Sistem Araçları → Cihaz Bilgisi** ekranından **Yazılım Versiyonu** satırını kontrol edebilirsiniz:

- ✅ **Birleşik UART'sız Araç (`tum_surumler_uartsiz/`) İle Uyumlu Sürümler:**
  - `VC220-G3u-v2.0_260605` *(canlı cihazda test edilip doğrulanmıştır)*
  - `VC220-G3u-v2.0_241120`
  - `VC220-G3u-v2.0_230301`
  - `VC220-G3u-v2.0_210129` *(`conf.bin` gerekmeden güvenli Base64 + yerel TR-069 yolu ile)*
- ✅ **Donanım Versiyonu:** `VC220-G3u v2 00000001`
- 🛠️ **Açık Kaynak Derleme Deposu:** İmajı sıfırdan derlemek veya özelleştirmek için → **[`vc220-g3u-v2-openwrt-acik-kaynak-derleme`](https://github.com/sarss58/vc220-g3u-v2-openwrt-acik-kaynak-derleme)**
- ℹ️ Eski `conf.bin` (`kolay_kur.py`) ve ilk `26_uartsiz` araçları [`_arsiv_eski_yontem/`](_arsiv_eski_yontem/README.md) altına arşivlenmiştir.

---

## Kurulum Adımları (Windows ve Linux)

1. Bilgisayarınızı modeminizin **LAN1** portuna Ethernet kablosuyla bağlayın.
2. Aracı başlatın (otomatik olarak `tum_surumler_uartsiz/` çalıştırılır):
   - **Windows:** `BASLAT.bat` dosyasına çift tıklayın (Yönetici İzni ister; Python 3 kurulu değilse otomatik kurar).
   - **Linux:** Terminalde `chmod +x baslat.sh && sudo ./baslat.sh` komutunu çalıştırın.
3. Tarayıcınızda otomatik olarak `http://127.0.0.1:8080` açılır.
4. **Adım 1 (Kablo LAN1'de):** Modem arayüz IP (`192.168.1.1`), kullanıcı adı (`admin`) ve gerçek arayüz şifrenizi girip **"Mevcut Durumu Kontrol Et"** → gerekiyorsa **"1. Modemi Hazırla & Yeniden Başlat"** butonuna basın (modem `ETH` moduna geçip ~45–60 sn içinde açılır).
5. **Adım 2 (Kablo 4/WAN'da):** Modem açılınca kabloyu **LAN1**'den çıkarıp **4/WAN** portuna takın ve **"2. Kabloyu 4/WAN'a Taktım, Erişimi Aç"** butonuna basın. Bilgisayar geçici `10.99.99.1` ağına geçer ve `mtdinfo` çıktısı (`BOOT_SLOT=MASTER` / `SLAVE`) görünür.
6. **Adım 3 (Zorunlu Yedek):** **"3. Yedeği Bilgisayara Kaydet"** butonuna basın (`yedek_<tarih>/`). Modeminizin `mtd1/mtd2/mtd3` dosyalarını kesinlikle paylaşmayın.
7. **Adım 3.5 *(Yalnızca `SLAVE` Modda Açılır)*:** Modem 2. slottan açılmışsa kabloyu **4/WAN portundan çıkarmadan** **"3.5. Slot 0'ı Eşitle ve MASTER Yuvaya Geç"** butonuna basın. Temiz `Slot 1 (mtd7+mtd8)` yedeği `Slot 0`'a eşitlenir, `bootflag=0` olur ve cihaz `MASTER` yuvadan yeniden açılır.
8. **Adım 4 (Dual-Boot Kurulum):** **"4. OpenWrt Kur & Başlat"** butonuna basın. OpenWrt `Slot 1` (`mtd7`) üzerine yazılır, SHA-256 ile doğrulanır, ağ/güvenlik duvarı ayarlarınız otomatik eski haline döner; kabloyu tekrar **LAN1** portuna taktığınızda `http://192.168.1.1` açılır.

Ayrıntılı adım adım anlatım için [`tum_surumler_uartsiz/README.md`](tum_surumler_uartsiz/README.md) dosyasına bakın.

---

## İlk Açılış ve Giriş

- Modem ~60–90 saniye içinde OpenWrt ile açılır:
  - Web arayüzü (Türkçe LuCI): **`http://192.168.1.1`** (kullanıcı: `root`, şifre yok — ilk girişte hemen şifre koyun!)
  - SSH: `ssh root@192.168.1.1`
- VDSL2 / PPPoE internet ayarlarınızı **Ağ → Arayüzler → WAN (`eth1.35`)** altından kullanıcı adı / şifrenizi girerek başlatabilirsiniz; canlı hat hızı, SNR ve hat değerlerini **Durum → Genel Bakış** veya **Durum → xDSL** menüsünden izleyebilirsiniz.
- **Kablosuz Ağ (Wi-Fi):** İlk açılışta güvenlik gereği 2.4 GHz (`MT7603E`) ve 5 GHz (`MT7663`) Wi-Fi kapalı gelebilir; **Ağ → Kablosuz** menüsünden ülke kodunu (`TR`), ağ adını ve şifresini belirleyerek etkinleştirebilirsiniz (2.4G / 5G ve WAN LED'leri aktiftir).
- **Portlar & Donanım Hızlandırma:** Donanımsal PPE (HWNAT) ve asimetrik `fw4` flow offload (`ct reply avgpkt > 200`) ilk açılıştan itibaren etkindir. MT7530 4-port DSA sayesinde arka `lan1`, `lan2`, `lan3` ve `wan` portları birbirinden bağımsız olarak yönetilebilir.
- **Oyun & Hız QoS ve Tek Tık DSL/AP Modu:** **Ağ → Oyun & Hız QoS** sayfasından tek tıkla A+ Düşük Gecikme / Tam Hız moduna geçebilir, MAC tabanlı **VIP Oyun Cihazı** ve Ana Modem Wi-Fi koruması ayarlayabilirsiniz *(temiz kurulumda Tam Hız / QoS kapalı başlar)*. Cihazı kablosuz erişim noktası olarak kullanmak için **Ağ → Çalışma Modu (DSL/AP)** sayfasından tek tıkla AP moduna geçebilirsiniz.
- **USB Ağ Yazıcısı (`p910nd`):** USB portuna bağlanan yazıcıları **Hizmetler → p910nd - Yazıcı sunucusu** üzerinden ağ paylaşımına açabilirsiniz.
- **Gelecek Güncellemeler ve Eski OpenWrt Sürümlerinden Yükseltme (`sysupgrade`):**
  - **11.12.2026 ve sonrası sürümde olanlar:** Ayrı bir yükseltme dosyası gerekmez; doğrudan LuCI (**Sistem → Yedekle / Yazılım Güncelle → İmaj Yükle**) üzerinden `imaj/openwrt-vc220-g3u-v2-6.18.39-topluluk.bin` dosyasını seçerek ayarlarınızı kaybetmeden yükseltebilirsiniz.
  - **09.12.2026 veya 10.12.2026 ilk sürümünde olanlar (`Image metadata not present / Image check failed` hatası alanlar):** Eski sürümdeki `/lib/upgrade/platform.sh` ham imajı desteklemez (**"Zorla yükseltme" yapmayın**). Ayrıntılar [yukseltme/README.md](yukseltme/README.md) içindedir:
    1. **Web Arayüzlü Otomatik Araç:** Windows'ta **`yukseltme\GUNCELLE.bat`** (veya Linux'ta `chmod +x yukseltme/guncelle.sh && ./yukseltme/guncelle.sh`) çalıştırın; eksikse Python/SSH'ı tamamlayıp tarayıcıda açar, otomatik ayar yedeği alıp yeni sürüme geçirir.
    2. **LuCI Üzerinden Devam Etmek İçin:** Modem SSH'ında tek seferlik `wget -O /lib/upgrade/platform.sh https://raw.githubusercontent.com/sarss58/vc220-g3u-v2-openwrt-kolay-kurulum/main/yukseltme/platform.sh && chmod +x /lib/upgrade/platform.sh` komutunu çalıştırın; ardından LuCI **Sistem → Yedekle / Yazılım Güncelle** ekranı imajı hatasız kabul edip ayarlarınızı koruyarak yükseltecektir.

---

## Orijinal TP-Link Yazılımına Geri Dönüş

- **Dual-Boot ile kurduysanız:** OpenWrt SSH üzerinden tek komutla orijinal yazılıma dönebilirsiniz:
  ```sh
  en75_chboot factory && reboot
  ```
  Tekrar OpenWrt'ye geçmek için stok shell üzerinden veya kurulum aracından `en75_chboot openwrt` kullanabilirsiniz.
- **Klasik mod ile kurduysanız:** Aracın aldığı `yedek_<MAC>/` içindeki `mtd4.bin + mtd5.bin` yedeklerini araçtaki *Acil Durum / Eski TP-Link Yazılımına Geri Dönüş* bölümünden **"Tam Yedeği Geri Yükle (Klasik Dönüş)"** butonuyla geri yükleyebilirsiniz.

---

## Son Güncellemeler ve Düzeltmeler (15.12.2026 — V3.6.2)

- **15.12.2026 (V3.6.2) — `ESMT F50L1G41A` (`0xc8:0x21`) Tablo Konumu Düzeltmesi (`esmt_c8`):**
  - `V3.6.1` imajında `F50L1G41A` (`0xc8:0x21`) girdisinin `esmt_8c_spinand_table` (`0x8c`) altında kalması nedeniyle çekirdeğin `GigaDevice` eşleşmesine düşüp `split_oob_fdm` (`0, 8..10`) yolunu açamaması giderildi; girdi doğru üretici tablosu `esmt_c8_spinand_table` (`0xc8`) içine taşındı ve bağlı `vmlinux` ile doğrulandı. *(Güncel İmaj `SHA256`: `d48540f5cd300d5160ef497edd31930361fcbff051a37a8dd11ccc9054bf866a`)*
- **14.12.2026 (V3.6.1) — 2020 Parti `ESMT F50L1G41A` (`0xc8:0x21`) Desteği & Kurulum Güvenlik Kontrolleri:**
  - **2020 Parti SPI-NAND Çekirdek Desteği:** Eski partilerde yer alan `ESMT F50L1G41A` (`0xc8:0x21`) bellek çipinin `GigaDevice` ile ID çakışması yaşayıp `en75_bmt` / `ubi0` hatasına düşmesini engelleyen çekirdek yaması (`esmt.c`, 1 bayt BBM ve `en75_bmt` ayrık `0, 8..10` OOB düzeni) eklendi; `2021` parti `ESMT F50L1G41LB` (`0xc8:0x01`) davranışı birebir korundu.
  - **Dinamik MTD & Tanı Kaydı:** `kolay_kur_uartsiz.py` artık `mtdinfo` çıktısındaki `SLOT1_MTD`/`UBI_MTD` bitişik düzeni ile kapasiteyi doğrulayıp yerel yedek klasörüne gizli bilgi içermeyen `cihaz_bilgi.txt` dosyası kaydeder.
- **14.12.2026 (V3.6) — Sıfır-Drop Asimetrik Hibrit QoS, DSL/AP Modu & Kararlılık Bekçisi:**
  - **Asimetrik Donanım PPE + Yazılım CAKE Ayrımı:** İndirmeler yumuşak %100 marginli `QDMA0` AQM (`0xa0c30064 / 0x04000200 / 0x00400020`) + donanımsal PPE ile düşük CPU'da (`~%18–35`) tam hızda akarken, yüklemeler donanımla çakışmadan `pppoe-wan CAKE` (`diffserv3`) içinden geçer (`QDMA1` AQM kapalı tutulur).
  - **CDN DSCP, `CS3 <= 32 KB` ve `eth0/eth1` Drop Temizliği:** Harici `443` CDN yanıtlarının PPE'den yanlışlıkla yasaklanması giderildi; `eth0` (`fq_codel target 30ms ecn` + geniş BQL) ve `eth1` (`pfifo 512`) ile ara kuyruk drop'ları sıfırlandı.
  - **Düşük CPU'lu Wi-Fi Koruması & LuCI Yönetim:** Ana modemin `5 GHz` / `2.4 GHz` Wi-Fi arayüzü için hafif `TBF + fq_codel` şaperı, **Ağ → Oyun & Hız QoS** (MAC bazlı statik IP rezervasyonlu VIP cihaz + tek tık profil), **Ağ → Çalışma Modu (DSL/AP)** ve **Durum → Genel Bakış** canlı CPU / QoS kartları ile `econet-guard` eklendi.
- **13.12.2026:** Tüm stok sürümler (`210129`, `230301`, `241120`, `260605`) `tum_surumler_uartsiz/` altında tek araçta birleştirildi; `SLAVE -> MASTER` Adım 3.5 eşitleme koruması ve güvenli `210129` desteği eklendi.
- **11.12.2026:** USB ağ yazıcısı (`kmod-usb-printer` + `p910nd`), canlı xDSL hat değerleri, ayarları koruyan kalıcı `sysupgrade`, donanım PPE hızlandırma ve 30 sn `watchdog` kararlılık paketi yayınlandı.

*(Daha eski değişiklik notları ve sürüm ayrıntıları için [README.md](README.md) dosyasına bakın.)*

---

## Ekran Görüntüleri

### Adım 1 — Ağ Kartı Seçimi & `ETH` Modu Hazırlığı
![Ağ kartı ve ETH modu](tum_surumler_uartsiz/gorseller/adim1-ag-ve-eth-hazir.jpg)

### Adım 2 — `4/WAN` Portu ve `mtdinfo` Doğrulama
![4/WAN ve mtdinfo](tum_surumler_uartsiz/gorseller/adim2-4wan-mtdinfo.png)

### Adım 3 & 4 — Yedekleme ve Dual-Boot Kurulumu
![Yedekleme ve kurulum](tum_surumler_uartsiz/gorseller/adim3-4-yedek-ve-kurulum.jpg)

### OpenWrt İlk Giriş (`root`, Şifresiz) ve Durum Ekranı (4-Port DSA)
![OpenWrt ilk giriş](gorseller/openwrt-ilk-giris.png)
![OpenWrt durum ve DSA portları](gorseller/openwrt-durum-dsa.png)

---

## Sorumluluk Reddi ve Topluluk Katkısı

> [!WARNING]
> **Sorumluluk Reddi:** Bu depo ve içindeki araçlar/imajlar yalnızca eğitim, teknik araştırma ve kullanıcının kendi mülkiyetinde bulunan cihazlarda bireysel kullanım amacıyla *"olduğu gibi"* (AS-IS), hiçbir açık veya zımni garanti verilmeksizin sunulmaktadır. İnternet servis sağlayıcılarına (İSS) ait kiralık/emanet cihazlarda veya üretici garantisi altındaki ürünlerde üçüncü parti yazılım yüklenmesi önerilmez; cihaz arızası (brick), garanti dışı kalma, veri kaybı veya sözleşmesel/hukuki her türlü sonuçtan doğacak tüm sorumluluk tamamen uygulayan kullanıcıya aittir.

- [Techolay Topluluğu](https://techolay.net/sosyal/) adına açık kaynak topluluk çalışması olarak [@sarss58](https://github.com/sarss58) tarafından hazırlanmıştır.
- Hata bildirimleri ve teknik geri bildirimler için GitHub **Issues** sekmesini kullanabilirsiniz.
