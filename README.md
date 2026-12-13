# TP-Link VC220-G3u v2 — Topluluk OpenWrt 6.18.39 Kolay Kurulum Aracı

Bu depo, **TP-Link VC220-G3u v2** modeme **UART kablosu / kasa açma / lehim olmadan** yalnızca Ethernet kablosu üzerinden **OpenWrt 6.18.39** kurmak için hazırlanmış izole topluluk aracını ve sıfırdan derlenmiş temiz imajı içerir.

> [!IMPORTANT]
> **Sürüm Uyumluluğu (Okumadan Başlamayın!)**
> - ✅ **`VC220-G3u-v2.0_241120`, `VC220-G3u-v2.0_230301`:** Ana klasördeki araçla ([BASLAT.bat](BASLAT.bat) / [kolay_kur.py](kolay_kur.py)) doğrudan kurulur.
> - ✅ **`VC220-G3u-v2.0_260605` (TR-069 Güncellemeli Sürüm):** Aynı depo içindeki **[`26_uartsiz/`](26_uartsiz/README.md)** klasöründe bulunan özel UART'sız kurulum aracıyla ([26_uartsiz/BASLAT.bat](26_uartsiz/BASLAT.bat) / [26_uartsiz/kolay_kur_26.py](26_uartsiz/kolay_kur_26.py)) kurulur *(canlı cihazda test edilip doğrulanmıştır)*.
> - ⛔ **ENGELLİ (`VC220-G3u-v2.0_210129` ve `230301` öncesi):** Klasik şifreleme/ayar yapısı nedeniyle `conf_root_shell` web arayüzü ve fiziksel tuşları kilitleyebildiği için araç işlemi güvenlik gereği durdurur.
> - ✅ **Donanım:** `VC220-G3u v2 00000001` (EcoNet EN751221, 128 MB RAM / 128 MB NAND)

---

## Özellikler

- **Sıfır dış bağımlılık:** Tek dosyada Python 3 standart kütüphanesi ([kolay_kur.py](kolay_kur.py)) — Windows & Linux uyumlu, anlaşılır Türkçe web arayüzü (`http://127.0.0.1:8080`).
- **3 katmanlı brick koruması:** `conf.bin` sürüm denetimi → canlı çekirdek/MTD/`BOOT_SLOT` doğrulaması *(2. slottan açılmış cihazlarda tek tıkla güvenli `MASTER` geçişi)* → yazma sonrası birebir geri okuma ve SHA256 doğrulama.
- **Zorunlu tam modem yedeği & canlı takip:** Modeminizin `mtd0..mtd6` yedekleri bilgisayarınıza (`yedek_<MAC>/`) eksiksiz alınmadan kurulum butonu açılmaz; yeniden başlatma sonrası açılış otomatik algılanır.
- **Dual-Boot *(Önerilen)*:** OpenWrt ikinci slota (`tclinux_2`) kurulur; orijinal TP-Link yazılımınız (`mtd4`) silinmez ve tek komutla geri dönülebilir.
- **Temiz OpenWrt 6.18.39 imajı:** VDSL2 PTM + PPPoE, donanımsal ağ hızlandırma (PPE), 4-port DSA (`lan1`..`lan3`, `wan`), 2.4 GHz & 5 GHz Wi-Fi, Türkçe LuCI, SQM (CAKE), USB depolama, USB yazıcı sunucusu (`p910nd` / `kmod-usb-printer` + LuCI arayüzü) ve ayarları koruyan kalıcı `sysupgrade` desteğini içerir. Sıfırdan derlenmiştir; kişisel şifre, PPPoE veya MAC verisi içermez.
- **`260605` (TR-069) sürüm desteği eklendi:** [26_uartsiz/](26_uartsiz/README.md) klasöründeki bağımsız araçla UART olmadan, yalnızca Ethernet kablosu üzerinden Dual-Boot OpenWrt kurulabilir.

---

## Eklenenler ve Güncellenenler

> Bundan sonraki tüm iyileştirmeler ve hata düzeltmeleri tarih sırasıyla burada paylaşılacaktır.

### 13.12.2026 (`260605` Desteği) — UART'sız TR-069 Kurulum Aracı (`26_uartsiz/`)
- **`260605` Sürümü İçin Tam Otomatik UART'sız Kurulum Eklendi:** AES-128-CBC `conf.bin` ve kapalı Telnet koruması içeren `260605` stok sürümü için [26_uartsiz/](26_uartsiz/README.md) klasörü eklendi ([kolay_kur_26.py](26_uartsiz/kolay_kur_26.py), [BASLAT.bat](26_uartsiz/BASLAT.bat), [baslat.sh](26_uartsiz/baslat.sh)).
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

## Hızlı Başlangıç

- **Modeminiz `230301` veya `241120` sürümündeyse:**
  1. Bilgisayarınızı modemin sarı LAN portlarından birine **Ethernet kablosuyla** bağlayın.
  2. Ana klasörde aracı başlatın:
     - **Windows:** `BASLAT.bat` dosyasına çift tıklayın (Python 3 yoksa otomatik kurar).
     - **Linux:**
       ```bash
       chmod +x baslat.sh && ./baslat.sh
       ```
  3. Tarayıcıda açılan sayfada (`http://127.0.0.1:8080`) sırasıyla **Adım 1 → 4** yönergelerini izleyin. Ayrıntılar için [BENI_OKU.md](BENI_OKU.md) dosyasına bakın.

- **Modeminiz `260605` (TR-069 güncellemeli) sürümündeyse:**
  - Doğrudan **[`26_uartsiz/`](26_uartsiz/README.md)** klasörüne girin, Windows'ta `26_uartsiz/BASLAT.bat` (Linux'ta `sudo ./26_uartsiz/baslat.sh`) çalıştırın ve **[26_uartsiz/README.md](26_uartsiz/README.md)** adımlarını izleyin *(ana klasördeki `kolay_kur.py` güvenlik gereği `260605` sürümünü engellemeye devam eder)*.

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
- `SHA256`: `477d4e17b3fcaf0458918c43ac4421614f88983ff13f0ed07beba00e1860826d` ([imaj/SHA256SUMS](imaj/SHA256SUMS))
- Araç kaynak kodları ve eski sürümlerden yükseltme klasörü: [araclar/src/mtdinfo.c](araclar/src/mtdinfo.c), [araclar/src/mtdflash.c](araclar/src/mtdflash.c), [yukseltme/](yukseltme/README.md)

---

## Ekran Görüntüleri

| Adım 2 & 3 — Canlı Doğrulama ve Yedekleme | Adım 4 — Kurulum ve Otomatik Açılış |
|---|---|
| ![Adım 2 ve 3](gorseller/adim2-3-yedekleme.png) | ![Adım 4](gorseller/adim4-kurulum-tamam.png) |

| OpenWrt İlk Giriş (`root`) | OpenWrt Durum & 4-Port DSA (`lan1..lan3`, `wan`) |
|---|---|
| ![OpenWrt ilk giriş](gorseller/openwrt-ilk-giris.png) | ![OpenWrt durum ve DSA](gorseller/openwrt-durum-dsa.png) |
