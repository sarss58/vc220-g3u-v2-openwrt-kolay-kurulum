# TP-Link VC220-G3u v2 — Topluluk Tek-Tık OpenWrt 6.18.39 Kurulum Kılavuzu

Bu paket, **UART adaptörü olmadan**, yalnızca bilgisayarınız ile modem arasındaki standart Ethernet kablosu üzerinden TP-Link VC220-G3u v2 cihazına OpenWrt 6.18.39 (VDSL2 + Donanımsal PPE HWNAT + 4-Port DSA + Wi-Fi 2.4G/5G + Türkçe LuCI + SQM + USB + kalıcı `sysupgrade`) kurmak için hazırlanmıştır.

---

## ⚠️ ÇOK ÖNEMLİ: Uyumluluk & Sürüm Uyarısı

Kuruluma başlamadan önce modeminizin arayüzündeki **Sistem Araçları → Cihaz Bilgisi** ekranından **Yazılım Versiyonu** satırını kontrol edin:

- ✅ **Ana Araç (`kolay_kur.py`) İle Uyumlu Sürümler:** `VC220-G3u-v2.0_241120`, `VC220-G3u-v2.0_230301`
- ✅ **`VC220-G3u-v2.0_260605` (TR-069 Güncellemeli Sürüm):**
  - Bu sürüm için bu ana araç yerine aynı depo içindeki **[`26_uartsiz/`](26_uartsiz/README.md)** klasöründeki özel aracı (`26_uartsiz/BASLAT.bat` / `26_uartsiz/kolay_kur_26.py`) kullanın!
  - Ana `kolay_kur.py` aracı `260605` üzerinde yanlışlıkla `conf.bin` yüklenmesini önlemek için işlemi durdurmaya devam eder.
- ⛔ **ENGELLİ (`VC220-G3u-v2.0_210129` ve `230301` öncesi eski sürümler):**
  - `conf_root_shell` web arayüzü ve fiziksel tuşları kilitleyebildiği için desteklenmez; kurulum aracı bu sürümleri otomatik tespit edip işlemi durdurur.
- ✅ **Donanım Versiyonu:** `VC220-G3u v2 00000001`

---

## Kurulum Adımları (Windows ve Linux)

1. Bilgisayarınızı modeminizin **LAN portlarından (1, 2 veya 3)** birine Ethernet kablosuyla bağlayın (Wi-Fi yerine kablo önerilir).
2. Aracı başlatın:
   - **Windows:** `BASLAT.bat` dosyasına çift tıklayın (Python 3 kurulu değilse otomatik kurar).
   - **Linux:** Terminalde `chmod +x baslat.sh && ./baslat.sh` komutunu çalıştırın.
   - Windows Güvenlik Duvarı sorarsa **"İzin Ver"** deyin (modemin dosyaları bilgisayardan çekebilmesi için `8090` ve `8097` portları kullanılır).
3. Tarayıcınızda otomatik olarak `http://127.0.0.1:8080` açılacaktır. *(Modeminizin stok IP adresi `192.168.1.1` dışında ise üstteki **Gelişmiş Ağ ve Bağlantı Ayarları** bölümünden **Modem IP**'yi yazıp PC IP kutusunu boş bırakarak **Ayarları Kaydet**'e basın.)*
4. **Adım 1 (`conf.bin`):** Modem arayüzünden indirdiğiniz `conf.bin` yedeğini seçip **"conf.bin Kontrol Et & Erişim Aç"** butonuna basın. Uyumluysa çıkan **`conf_root_shell.bin`** dosyasını indirip modem arayüzünden **Geri Yükle** ile yükleyin. Modem ~60 saniyede yeniden açılır.
5. **Adım 2 (Canlı Kontrol):** **"Modeme Bağlan ve Uyumluluğu Kontrol Et"** butonuna basın. Araç sürümü, çekirdeği ve NAND bölüm tablosunu salt okunur denetler.
   - Modem 2. slottan (`BOOT_SLOT=SLAVE`) çalışıyorsa araç güvenlik gereği Adım 4'ü kilitler ve Slot 0 (`mtd5`) yazılım tarihini denetler; önce **Adım 3 (Tam Yedek)** tamamlandıktan sonra **"🔄 Slot 0 (MASTER) Geçişi Yap & Yeniden Başlat"** butonu açılır *(Slot 0'da `210129` gibi 2023 öncesi eski sürüm varsa güvenlik gereği geçiş engellenir; uyumlu Slot 0'da Telnet kapalıysa Adım 1'i tekrarlayın)*.
6. **Adım 3 (Zorunlu Yedek):** **"Tam Yedeği Bilgisayara Al (~70 MB)"** butonuna basın. Modeminizin `mtd0..mtd6` yedekleri `yedek_<MAC>/` klasörüne alınmadan kurulum açılmaz (~1 dakika); aktarım ilerlemesi ve günlüğü Adım 3 içinde canlı izlenebilir.
7. **Adım 4 (Kurulum):**
   - **Seçenek A — Çift Sistemli Kurulum (Dual-Boot) *(Önerilen)*:** OpenWrt ikinci slota (`tclinux_2`) kurulur, orijinal TP-Link yazılımınız **silinmez**.
   - **Seçenek B — Klasik Kurulum (Tek Sistem / Ana Bölüm):** Slot 0 (`mtd4+mtd5`) üzerine yazar.
   - **"🚀 OpenWrt 6.18.39 Kurulumunu Başlat"** butonuna basın. İşlem ~1–2 dakika sürer; yazılan her bayt geri okunup doğrulandıktan sonra modem otomatik yeniden başlar ve araç `192.168.1.1` açılışını otomatik yakalar.

---

## İlk Açılış ve Giriş

- Modem ~60–90 saniye içinde OpenWrt ile açılır:
  - Web arayüzü (Türkçe LuCI): **`http://192.168.1.1`** (kullanıcı: `root`, şifre yok — ilk girişte hemen şifre koyun!)
  - SSH: `ssh root@192.168.1.1`
- VDSL2 / PPPoE internet ayarlarınızı **Ağ → Arayüzler → WAN (`eth1.35`)** altından kullanıcı adı / şifrenizi girerek başlatabilirsiniz; canlı hat hızı, SNR ve hat değerlerini **Durum → Genel Bakış** veya **Durum → xDSL** menüsünden izleyebilirsiniz.
- **Kablosuz Ağ (Wi-Fi):** İlk açılışta güvenlik gereği 2.4 GHz (`MT7603E`) ve 5 GHz (`MT7663`) Wi-Fi kapalı gelebilir; **Ağ → Kablosuz** menüsünden ülke kodunu (`TR`), ağ adını ve şifresini belirleyerek etkinleştirebilirsiniz (2.4G / 5G ve WAN LED'leri aktiftir).
- **Portlar & Donanım Hızlandırma:** Donanımsal PPE (HWNAT) ve `fw4` flow offload ilk açılıştan itibaren etkindir. MT7530 4-port DSA sayesinde arka `lan1`, `lan2`, `lan3` ve `wan` portları birbirinden bağımsız olarak yönetilebilir.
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

## Son Güncellemeler ve Düzeltmeler (11.12.2026)

- **Web Arayüzünde Canlı DSL Hat Değerleri:** **Durum → Genel Bakış** ve **Durum → xDSL** sayfalarında hat durumu, indirme/yükleme hızı, ulaşılabilir hız, SNR, hat zayıflaması, gecikme ve hata sayaçlarının canlı olarak izlenmesi eklendi.
- **Ayarları Koruyan Kalıcı Güncelleme (`sysupgrade`):** Artık sonraki OpenWrt güncellemelerinde internet (PPPoE), Wi-Fi ve sistem ayarlarınız silinmeden otomatik olarak korunur; güncelleme sırasındaki olası disk kilidi takılması giderildi.
- **Kilitlenme ve Donma Koruması:** Uzun süreli kullanımda veya yoğun trafikte modemde yaşanabilen donmalara karşı sistem ve bellek yönetimi iyileştirildi; olası bir kilitlenmede kendini ~30 saniyede otomatik yeniden başlatarak kurtaran koruma (`watchdog`) eklendi.
- **VDSL2 & İnternet LED İyileştirmesi:** Canlı VDSL2 bağlantısı kararlı hale getirildi; internet kesildiğinde veya modem AP modunda kullanıldığında kırmızı WAN LED'inin doğru durumda kalması sağlandı.
- **Wi-Fi (2.4G / 5G) ve LED Düzeltmeleri:** 5 GHz Wi-Fi kapatıp açma sonrası oluşan bağlantı sorunu ve LED yanma modu düzeltildi.
- **Ethernet ve Donanımsal Hızlandırma:** Switch kararlılığı iyileştirildi ve yüksek hızlarda düşük işlemci yükü için donanımsal ağ hızlandırma (PPE) eklendi.

---

## Ekran Görüntüleri

### Adım 2 & 3 — Canlı Doğrulama ve 7 Bölümlü Zorunlu Yedekleme
![Canlı doğrulama ve yedekleme](gorseller/adim2-3-yedekleme.png)

### Adım 4 — Dual-Boot Kurulumu ve Otomatik Açılış Yakalama
![Kurulum tamamlandı](gorseller/adim4-kurulum-tamam.png)

### OpenWrt İlk Giriş (`root`, Şifresiz) ve Durum Ekranı (4-Port DSA)
![OpenWrt ilk giriş](gorseller/openwrt-ilk-giris.png)
![OpenWrt durum ve DSA portları](gorseller/openwrt-durum-dsa.png)
