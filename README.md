# TP-Link VC220-G3u v2 — Topluluk OpenWrt 6.18.39 Kolay Kurulum Aracı

Bu depo, **TP-Link VC220-G3u v2** modeme **UART kablosu / kasa açma / lehim olmadan** yalnızca Ethernet kablosu üzerinden **OpenWrt 6.18.39** kurmak için hazırlanmış izole topluluk aracını ve sıfırdan derlenmiş temiz imajı içerir.

> [!IMPORTANT]
> **Tek Araç ile Tüm Stok Sürümler Desteklenir (`210129`, `230301`, `241120`, `260605`)!**
> - ✅ **Desteklenen Tüm Stok Sürümler:** `VC220-G3u-v2.0_210129`, `VC220-G3u-v2.0_230301`, `VC220-G3u-v2.0_241120`, `VC220-G3u-v2.0_260605`
> - 🚀 **Yeni Birleşik Kurulum Klasörü:** **[`tum_surumler_uartsiz/`](tum_surumler_uartsiz/README.md)** *(veya ana klasördeki [BASLAT.bat](BASLAT.bat) / [baslat.sh](baslat.sh))*.
> - 🛡️ **Neden `conf.bin` Kaldırıldı?** Eski `conf.bin` yöntemi (`_arsiv_eski_yontem/` altında arşivlenmiştir) `260605`'te AES şifreli ve `210129`'da arayüz/tuş kilitleme riskine sahipti. Yeni UART'sız yöntem `conf.bin` düzenlemeden yalnızca Ethernet kablosu (`ETH` + `4/WAN` yerel TR-069) üzerinden çalışır ve `SLAVE (Slot 1)` açılışlı modemlerde kurulum öncesi **Adım 3.5 (Slot 0 Eşitleme)** ile eski yuvaya düşme sorununu tamamen önler.
> - ✅ **Donanım:** `VC220-G3u v2 00000001` (EcoNet EN751221, 128 MB RAM / 128 MB NAND)
> - 🛠️ **Açık Kaynak Derleme Deposu:** Kendi paketlerini eklemek, sürücüleri incelemek veya imajı sıfırdan derlemek isteyen geliştiriciler için → **[`vc220-g3u-v2-openwrt-acik-kaynak-derleme`](https://github.com/sarss58/vc220-g3u-v2-openwrt-acik-kaynak-derleme)**

---

## Özellikler

- **Sıfır dış bağımlılık:** Tek dosyada Python 3 standart kütüphanesi ([tum_surumler_uartsiz/kolay_kur_uartsiz.py](tum_surumler_uartsiz/kolay_kur_uartsiz.py)) — Windows & Linux uyumlu, anlaşılır Türkçe web arayüzü (`http://127.0.0.1:8080`).
- **Otomatik ağ ve sürüm uyumu:** Geçici `10.99.99.1` IP + güvenlik duvarı kurallarını kendi yönetir (`BASLAT.bat` / `sudo ./baslat.sh`), işlem sonunda otomatik DHCP'ye döndürür. Web arayüzünden `210129` (Base64 + yerel TR-069) ve `230301`/`241120`/`260605` (RSA + Option 43) profillerini otomatik algılar.
- **`SLAVE (Slot 1)` Slot 0 Eşitleme Koruması:** Modem 2. yuvadan (`SLAVE`) açılmışsa kurulumdan önce **Adım 3.5** ile `Slot 1 (mtd7+mtd8)` yedeğini SHA-256 doğrulayarak `Slot 0`'a eşitler ve cihazı `MASTER` konumuna geçirir; böylece eski/uyumsuz `210129` `Slot 0` yuvasına düşme riski ortadan kalkar.
- **Zorunlu tam modem yedeği:** Modeminizin yedekleri bilgisayara (`yedek_<tarih>/`) eksiksiz alınmadan kritik yazma adımları kilitlenir.
- **Dual-Boot *(Önerilen)*:** OpenWrt ikinci slota (`tclinux_2` / `Slot 1`) kurulur; orijinal TP-Link yazılımınız (`Slot 0`) silinmez ve `en75_chboot factory && reboot` ile geri dönülebilir.
- **Temiz OpenWrt 6.18.39 imajı:** VDSL2 PTM + PPPoE, donanımsal ağ hızlandırma (PPE), 4-port DSA (`lan1`..`lan3`, `wan`), 2.4 GHz & 5 GHz Wi-Fi, Türkçe LuCI, SQM (CAKE), USB depolama, USB yazıcı sunucusu (`p910nd` / `kmod-usb-printer` + LuCI arayüzü) ve ayarları koruyan kalıcı `sysupgrade` desteğini içerir. Sıfırdan derlenmiştir; kişisel şifre, PPPoE veya MAC verisi içermez.

---

## Eklenenler ve Güncellenenler

> Bundan sonraki tüm iyileştirmeler ve hata düzeltmeleri tarih sırasıyla burada paylaşılacaktır.

### 15.12.2026 (V3.6.2 — `ESMT F50L1G41A` Tablo Konumu Düzeltmesi)
- **`esmt_c8_spinand_table` Düzeltmesi (`0xc8:0x21`):** `V3.6.1` derlemesinde `F50L1G41A` tanımının yanlışlıkla `esmt_8c_spinand_table` (`0x8c`) altında yer alması nedeniyle 2020 parti cihazların `GigaDevice GD5F1GQ5RExxH` eşleşmesine düşmesi giderildi; girdi doğru `0xc8` üretici tablosu olan `esmt_c8_spinand_table` içine alındı.

### 14.12.2026 (V3.6.1 — 2020 Parti `ESMT F50L1G41A` Desteği & Kurulum Tanı Kontrolleri)
- **2020 Parti SPI-NAND Desteği (`ESMT F50L1G41A`, `0xc8:0x21`):** 2020 üretimi cihazlarda bulunan `F50L1G41A` çipinin `GigaDevice GD5F1GQ5RExxH` ile ID çakışmasına düşmesini engelleyen çekirdek tanımı, 1 bayt BBM (`SPINAND_BBM_1BYTE`) ve stok uyumlu `en75_bmt` ayrık OOB (`0, 8..10`) desteği eklendi. Mevcut 2021 parti `ESMT F50L1G41LB` (`0xc8:0x01`) cihazların çalışma yolu birebir korundu.
- **Dinamik MTD Doğrulaması & Tanı Kaydı:** `kolay_kur_uartsiz.py` `mtdinfo` üzerinden `SLOT1_MTD`/`UBI_MTD` bitişik düzeni ile kapasiteyi doğrular ve yedek klasörüne şifre/anahtar içermeyen `cihaz_bilgi.txt` dosyası yazar.

### 14.12.2026 (V3.6 — Sıfır-Drop Asimetrik Hibrit QoS & A+ Kararlılık Güncellemesi)
- **Asimetrik Donanım PPE + Yazılım CAKE Ayrımı (`ct reply avgpkt > 200`):** İndirme akışları donanımsal PPE + yumuşak %100 marginli `QDMA0` AQM (`0xa0c30064 / 0x04000200 / 0x00400020`) üzerinden düşük CPU (`~%18–35`) ile tam hızda akarken, yükleme akışları (yanıtta yalnızca `<200B` ACK döndüğü için) donanım çakışması yapmadan `pppoe-wan CAKE` (`diffserv3`, `overhead 34`) içinden geçer ve `QDMA1` AQM kapalı/üst tavan modunda tutularak çift kuyruk çarpışması tamamen önlenir.
- **CDN DSCP Kaçak Düzeltmesi & `eth0/eth1` Drop Temizliği:** Harici CDN sunucularından (`443`) gelen `AF21/CS2/CS3` yanıtlarının PPE'den yanlışlıkla yasaklanması düzeltildi; `CS3` interaktif eşiği `<= 32 KB` yapılarak toplu akış başlangıçlarının öncelik şeridini doldurması engellendi. `eth0` (`fq_codel target 30ms ecn` + geniş BQL) ve `eth1` (`pfifo 512`) ayarlarıyla arka uç drop'ları sıfırlandı.
- **Düşük CPU'lu Wi-Fi Koruması (`TBF + fq_codel`):** Ana modemin `5 GHz` / `2.4 GHz` Wi-Fi kartı için ağır `CAKE` yerine düşük CPU maliyetli `TBF + fq_codel` şaperı eklendi; varsayılan profil `70000 / 16500 kbps` + `Wi-Fi 12000 / 8000 kbps` olarak güncellendi *(ilk kurulumda QoS kapalı gelir, LuCI'den tek tıkla açılır)*.

### 14.12.2026 — Çift Yönlü Donanımsal AQM (`QDMA0/QDMA1`), Hibrit QoS, Tek Tık DSL/AP Modu & Kararlılık Güncellemesi
- **Donanım Hızlandırmalı Hibrit QoS + Çift Yönlü Donanımsal AQM (`QDMA0` + `QDMA1` `dyncong + tail_drop`):** Tek çekirdek MIPS işlemciyi boğmadan (`~%29` CPU ile) hem indirme (`QDMA0`) hem yükleme (`QDMA1`) tarafında bufferbloat'ı ve jitter'ı düşüren donanımsal kuyruk sınırı (`08-econet-eth-qdma-aqm.patch`) ve `pppoe-wan` `CAKE` (`nowash diffserv4`) eklendi. **Ağ → Oyun & Hız QoS** sayfasından tek tıkla Oyun/Tam Hız profili ve MAC tabanlı statik IP rezervasyonlu **VIP Oyun Cihazı** seçilebilir *(temiz kurulumda varsayılan olarak "Tam Hız / QoS Kapalı" gelir; dilediğiniz zaman hattınıza göre hız girip etkinleştirebilirsiniz)*.
- **Tek Tık DSL / AP Çalışma Modu (`Ağ → Çalışma Modu (DSL/AP)`):** Ana DSL modem ve kablolu Access Point (AP) kurulumları arasında tek tıkla geçiş, AP IP/Ağ Geçidi/DNS ayarlama desteği eklendi.
- **Genel Bakış Canlı İzleme & Sistem Kararlılık Bekçisi (`econet-guard`):** **Durum → Genel Bakış** sayfasına canlı İşlemci (CPU / SoftIRQ) ve Oyun & Hız QoS durum kartları eklendi; arka planda bellek/OOM koruması, WebUI (uHTTPd/RPCD) ve gerçek Wi-Fi kanal/beaconing denetimi yapan `econet-guard` servisi ve `sysctl` bellek/conntrack iyileştirmeleri dahil edildi.

### 13.12.2026 (Birleşik Sürüm) — Tüm Sürümler İçin UART'sız Araç (`tum_surumler_uartsiz/`) & Eski Yöntemlerin Arşivlenmesi
- **Tüm Stok Sürümler (`210129`, `230301`, `241120`, `260605`) Tek Araçta Birleştirildi:** Canlı testlerden geçmiş `26_uartsiz` mimarisi temel alınarak [tum_surumler_uartsiz/](tum_surumler_uartsiz/README.md) klasörü oluşturuldu ([kolay_kur_uartsiz.py](tum_surumler_uartsiz/kolay_kur_uartsiz.py)).
- **`210129` Tam Desteği (sıfır `conf.bin` riski):** Klasik Base64 girişi, `autoEnable` içermeyen `SYS_MODE` uyumu, `EWAN_MANAGEMENT` (`enable=1`), yerel TR-069 URL (`/cgi?2`) + yerel DNS (`UDP 53`) / HTTP (`TCP 80`) yönlendirmesi eklendi; böylece `210129` kullanıcıları da arayüz/tuş kilitleme riski olmadan kurulum yapabilir.
- **`SLAVE` (`Slot 1`) Slot 0 Eşitleme Koruması (`Adım 3.5`):** Modem 2. yuvadan açılmışsa (örneğin `Slot 0 = 210129`, `Slot 1 = 230301+`), araç kurulum öncesi `Slot 1 (mtd7+mtd8)` yedeğini SHA-256 doğrulayarak `Slot 0`'a kopyalar, `bootflag=0` yapar ve modemi sağlıklı `MASTER` yuvaya geçirir; eski kilitli yuvaya düşme sorunu tamamen kapatılmıştır.
- **Arşivleme:** Eski `conf.bin` kurulum aracı (`kolay_kur.py`) ve ilk `26_uartsiz` sürümü [_arsiv_eski_yontem/](_arsiv_eski_yontem/README.md) klasörüne kaldırıldı.

### 13.12.2026 (`260605` Desteği) — İlk UART'sız TR-069 Kurulum Aracı (`26_uartsiz` → Arşivlendi)
- **`260605` Sürümü İçin Tam Otomatik UART'sız Kurulum Eklendi:** AES-128-CBC `conf.bin` ve kapalı Telnet koruması içeren `260605` stok sürümü için arşivlenen [_arsiv_eski_yontem/26_uartsiz_v1/](_arsiv_eski_yontem/26_uartsiz_v1/README.md) sürümü eklendi ([kolay_kur_26.py](_arsiv_eski_yontem/26_uartsiz_v1/kolay_kur_26.py), [BASLAT.bat](_arsiv_eski_yontem/26_uartsiz_v1/BASLAT.bat), [baslat.sh](_arsiv_eski_yontem/26_uartsiz_v1/baslat.sh)).
- **Nasıl Çalışır:** Araç normal Web arayüzü oturumuyla modemi `ETH` moduna (`4/WAN` = `EWAN_MANAGEMENT`) geçirir, geçici yerel ağ (`10.99.99.1`) + güvenlik duvarı izinlerini otomatik açıp DHCP Option 43 / yerel TR-069 üzerinden erişim sağlar, `mtd0..mtd5` yedeğini bilgisayara alır ve OpenWrt 6.18.39'u Dual-Boot olarak `Slot 1` (`mtd7+mtd8`) üzerine kurduktan sonra ağ ayarlarını otomatik olarak DHCP'ye döndürür.

### 11.12.2026 (USB Yazıcı Desteği) — Ağ Yazıcısı Sunucusu (`p910nd` + LuCI)
- **USB Ağ Yazıcısı Desteği Eklendi:** Çekirdek USB yazıcı sürücüsü (`kmod-usb-printer`), `p910nd` ağ yazıcı sunucusu (TCP port `9100`) ve Türkçe LuCI yönetim sayfası (**Hizmetler → p910nd - Yazıcı sunucusu**) imaja entegre edildi. Yazıcıyı modemin USB portuna bağlayıp LuCI ekranından etkinleştirerek ağ üzerinden çıktı alabilirsiniz.

### 11.12.2026 (Yükseltme & Klasik Kurulum Güncellemesi) — `yukseltme/` Web Arayüzü ve Salt Okunur `tclinux` Çözümü
- **Klasik Kurulum (`boot_flag=0`) `tclinux` Salt Okunur Düzeltmesi:** İlk sürümlerde Klasik kurulumla kurulan modemlerde `tclinux` (`mtd4`) çekirdek DTS'inde salt okunur (`read-only`) kaldığı için `sysupgrade` yarıda kesiliyordu. Güncellenen `platform.sh` (ve yeni imaj içine eklenen kalıcı denetleyici), `tclinux` salt okunur olduğunda çekirdeği otomatik olarak yazılabilir `tclinux_2` (`mtd5`) yuvasına ve rootfs'i `ubi` (`mtd6`) üzerine yazıp `boot_flag` değerini `0 → 1` geçirir; tüm PPPoE/Wi-Fi ayarları korunur ve sonraki güncellemeler LuCI'den sorunsuz devam eder.
- **Web Arayüzlü Güvenli Yükseltme Aracı (`yukseltme/GUNCELLE.bat` / `guncelle.sh`):** Eski sürümlerden (`09.12` / `10.12`) yükseltme için tarayıcıdan modem IP + `root` şifresi girişi, otomatik ayar yedeği alma ve canlı yeniden başlama takibi sunan [yukseltme/guncelle_web.py](yukseltme/guncelle_web.py) eklendi.

### 11.12.2026 (Araç Güvenlik Güncellemesi) — `210129` Engeli, `:8090` Teşhisi & Slot 0 Koruması
- **Eski `210129` Sürüm Tespiti ve Engeli:** Klasik DES anahtarıyla (`478da50bf9e3d2cf`) şifreli `210129` (`conf.bin` ve canlı çekirdek) sürümleri tanınarak Adım 1'de güvenli şekilde engellendi; `X_TP_IsManufacture` kaynaklı arayüz/buton kilitlenme riski kapatıldı.
- **`SLAVE -> MASTER` Yedek & Slot 0 Tarih Koruması:** 2. slottan (`SLAVE`) açılmış modemlerde önce Adım 3 tam yedeği zorunlu kılındı; Slot 0 (`mtd5`) SquashFS tarihi `2023` öncesi (`210129` gibi) ise `mtd2` ayar çakışmasını önlemek için otomatik Slot 0 geçişi engellendi.
- **Adım 2 Ağ Teşhisi & Telnet Kilit Uyarısı:** `mtdinfo` indirme hatası (`/proc/mtd` yerine `:8090` güvenlik duvarı/Wi-Fi-VPN uyarısı) ayrıştırıldı, `Teknik Hata Ayrıntıları` zenginleştirildi ve 5 hatalı giriş sonrası 600 sn Telnet kilidi algılama eklendi.

### 11.12.2026 (Güncelleme) — Web Arayüzünde Canlı DSL Hat Değerleri & Güncelleme İyileştirmesi
- **Web Arayüzünde Canlı DSL (VDSL2/ADSL) Değerleri:** OpenWrt arayüzünde **Durum → Genel Bakış** ve **Durum → xDSL** sayfalarına canlı hat bilgileri eklendi (hat durumu, hız, ulaşılabilir maksimum hız, gürültü marjı / SNR, hat zayıflaması, gecikme ve hata sayaçları).
- **Daha Güvenilir Yazılım Güncellemesi (`sysupgrade`):** Güncelleme sırasında nadiren disk kilidi nedeniyle işlemin yarıda kalmasına yol açabilen takılma sorunu giderildi.

### 11.12.2026 — Kalıcı `sysupgrade`, Kararlılık ve Wi-Fi/LED Düzeltmeleri
- **Ayarları Koruyan Kalıcı `sysupgrade`:** Sonraki yazılım güncellemelerinde PPPoE, Wi-Fi ve tüm cihaz ayarlarının silinmeden otomatik olarak korunması sağlandı.
- **Uzun Süreli Kararlılık ve Donma Koruması:** Yoğun yük altında yaşanabilen donma ve kilitlenmelere karşı bellek ve sistem zamanlayıcı iyileştirmeleri yapıldı; olası bir kilitlenmede modemi ~30 saniye içinde otomatik yeniden başlatıp toparlayan koruma (`watchdog`) eklendi.
- **Donanımsal Ağ Hızlandırma (PPE) ve Switch İyileştirmesi:** Yüksek hızlarda işlemci yükünü azaltan donanımsal hızlandırma aktif edildi; dahili switch kaynaklı kopmalara karşı kararlılık artırıldı.
- **2.4 GHz & 5 GHz Wi-Fi ve LED Düzeltmeleri:** 5 GHz Wi-Fi kapatıp açma sonrası yaşanan bağlantı kopması giderildi; 5 GHz LED'inin doğru/sabit yanması sağlandı.
- **VDSL2 & Akıllı İnternet LED'i:** Canlı VDSL2 bağlantısı kararlı hale getirildi; internet kesildiğinde veya modem AP modunda kullanıldığında kırmızı WAN LED'inin doğru yanıp sönmesi sağlandı.

### 09.12.2026 — İlk Topluluk Sürümü
- UART kablosu gerektirmeyen tek dosyalı Türkçe web kurulum aracı (`kolay_kur.py`), 3 katmanlı güvenlik doğrulaması, 7 bölümlü zorunlu yedekleme (`mtd0..mtd6`) ve Dual-Boot kurulum desteği eklendi.
- 4-port DSA (`lan1..lan3`, `wan`), 2.4 GHz & 5 GHz Wi-Fi, Türkçe LuCI, SQM (CAKE) ve USB depolama desteğiyle temiz OpenWrt 6.18.39 imajı yayınlandı.

---

## Hızlı Başlangıç (Tüm Sürümler: `210129` – `260605`)

1. Bilgisayarınızı modemin sarı **LAN1** portuna Ethernet kablosuyla bağlayın.
2. Kök dizindeki veya **[`tum_surumler_uartsiz/`](tum_surumler_uartsiz/README.md)** klasöründeki başlatıcıyı çalıştırın:
   - **Windows:** `BASLAT.bat` *(veya `tum_surumler_uartsiz\BASLAT.bat`)* dosyasına çift tıklayın *(Yönetici İzni penceresinde Evet deyin; Python 3 yoksa otomatik kurulur)*.
   - **Linux:**
     ```bash
     chmod +x baslat.sh && sudo ./baslat.sh
     ```
3. Tarayıcıda açılan sayfada (`http://127.0.0.1:8080`) **Adım 1 → 4** *(modem `SLAVE` moddaysa otomatik açılan **Adım 3.5** dahil)* yönergelerini izleyin. Ayrıntılar için [tum_surumler_uartsiz/README.md](tum_surumler_uartsiz/README.md) ve [BENI_OKU.md](BENI_OKU.md) dosyalarına bakın.

---

## Mevcut OpenWrt Kurulumunu Yeni Sürüme Yükseltme (`sysupgrade`)

> [!IMPORTANT]
> **Tek imaj dosyası kullanılır:** [imaj/openwrt-vc220-g3u-v2-6.18.39-topluluk.bin](imaj/openwrt-vc220-g3u-v2-6.18.39-topluluk.bin) dosyası hem ilk kurulum hem de LuCI / `sysupgrade` yükseltme imajıdır (ayrı bir yükseltme dosyası yoktur).

- **11.12.2026 veya sonrası sürümde olanlar:** Doğrudan **LuCI → Sistem → Yedekle / Yazılım Güncelle → İmaj Yükle** üzerinden `imaj/openwrt-vc220-g3u-v2-6.18.39-topluluk.bin` dosyasını seçip güncelleyebilirsiniz; ayarlarınız otomatik korunur.
- **09.12.2026 / 10.12.2026 ilk sürümünü kurmuş olanlar (`Image check failed` hatası alanlar):**
  - Eski sürümlerdeki `/lib/upgrade/platform.sh` ham imajı tanımadığı için **kesinlikle "Zorla yükseltme" seçeneğini kullanmayın!**
  - Ayrıntılı rehber ve araçlar [yukseltme/](yukseltme/README.md) klasöründedir:
    - **1. Yol (Web Arayüzlü Otomatik Araç):** Windows'ta **`yukseltme\GUNCELLE.bat`** (veya Linux'ta `./yukseltme/guncelle.sh`) çalıştırın; tarayıcıda yükseltme ekranını açar, önce ayar yedeğinizi alır, ardından PPPoE/Wi-Fi ayarlarınızı koruyarak yeni sürüme yükseltir.
    - **2. Yol (LuCI'den Yükseltmek İçin):** Modem SSH konsolunda tek seferlik şu komutu çalıştırdıktan sonra LuCI'den `openwrt-vc220-g3u-v2-6.18.39-topluluk.bin` dosyasını hatasız yükleyebilirsiniz:
      ```sh
      wget -O /lib/upgrade/platform.sh https://raw.githubusercontent.com/sarss58/vc220-g3u-v2-openwrt-kolay-kurulum/main/yukseltme/platform.sh && chmod +x /lib/upgrade/platform.sh
      ```

---

## İmaj Bütünlüğü

- Dosya: `imaj/openwrt-vc220-g3u-v2-6.18.39-topluluk.bin` (`12.058.624` bayt)
- `SHA256`: `d48540f5cd300d5160ef497edd31930361fcbff051a37a8dd11ccc9054bf866a` ([imaj/SHA256SUMS](imaj/SHA256SUMS))
- Araç kaynak kodları ve eski sürümlerden yükseltme klasörü: [araclar/src/mtdinfo.c](araclar/src/mtdinfo.c), [araclar/src/mtdflash.c](araclar/src/mtdflash.c), [yukseltme/](yukseltme/README.md)
- Açık kaynak OpenWrt 6.18.39 derleme yamaları, DTS, sürücüler ve tek komutlu derleme betikleri: **[https://github.com/sarss58/vc220-g3u-v2-openwrt-acik-kaynak-derleme](https://github.com/sarss58/vc220-g3u-v2-openwrt-acik-kaynak-derleme)**

---

## Ekran Görüntüleri

| Adım 1 — Ağ Kartı & `ETH` Hazırlığı | Adım 2 — `4/WAN` Erişim & `mtdinfo` | Adım 3 & 4 — Yedek & Kurulum |
|---|---|---|
| ![Adım 1](tum_surumler_uartsiz/gorseller/adim1-ag-ve-eth-hazir.jpg) | ![Adım 2](tum_surumler_uartsiz/gorseller/adim2-4wan-mtdinfo.png) | ![Adım 3 ve 4](tum_surumler_uartsiz/gorseller/adim3-4-yedek-ve-kurulum.jpg) |

| OpenWrt İlk Giriş (`root`) | OpenWrt Durum & 4-Port DSA (`lan1..lan3`, `wan`) |
|---|---|
| ![OpenWrt ilk giriş](gorseller/openwrt-ilk-giris.png) | ![OpenWrt durum ve DSA](gorseller/openwrt-durum-dsa.png) |

---

## Sorumluluk Reddi ve Topluluk Katkısı

> [!WARNING]
> **Sorumluluk Reddi:** Bu depo ve içindeki araçlar/imajlar yalnızca eğitim, teknik araştırma ve kullanıcının kendi mülkiyetinde bulunan cihazlarda bireysel kullanım amacıyla *"olduğu gibi"* (AS-IS), hiçbir açık veya zımni garanti verilmeksizin sunulmaktadır. İnternet servis sağlayıcılarına (İSS) ait kiralık/emanet cihazlarda veya üretici garantisi altındaki ürünlerde üçüncü parti yazılım yüklenmesi önerilmez; cihaz arızası (brick), garanti dışı kalma, veri kaybı veya sözleşmesel/hukuki her türlü sonuçtan doğacak tüm sorumluluk tamamen uygulayan kullanıcıya aittir.

- [Techolay Topluluğu](https://techolay.net/sosyal/) adına açık kaynak topluluk çalışması olarak [@sarss58](https://github.com/sarss58) tarafından hazırlanmıştır.
- Hata bildirimleri ve teknik geri bildirimler için GitHub **Issues** sekmesini kullanabilirsiniz.
