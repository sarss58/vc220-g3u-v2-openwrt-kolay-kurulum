# OpenWrt Sürüm Yükseltme Klasörü (`yukseltme/`)

## Bu Klasör Ne İşe Yarar?

Bu klasör, modeminize daha önce **OpenWrt 6.18.39'un ilk topluluk sürümlerini (`09.12.2026` veya `10.12.2026`)** kurduysanız, **PPPoE, Wi-Fi ve diğer ayarlarınızı kaybetmeden** güncel sürüme geçebilmeniz için hazırlanmıştır.

- **İlk kez OpenWrt kuracaksanız (modeminiz hâlâ orijinal TP-Link yazılımındaysa):** Bu klasörü kullanmanıza gerek yoktur; ana dizindeki `BASLAT.bat` / `baslat.sh` ile kurulum yapın.
- **Zaten `11.12.2026` (`Dual-Boot` / `477d4e17...`, `fa09302c...`, `619f9483...` veya `1a25dd6d...`) sürümündeyseniz:** Bu klasöre gerek yoktur; **LuCI → Sistem → Yedekle / Yazılım Güncelle** sayfasından doğrudan `../imaj/openwrt-vc220-g3u-v2-6.18.39-topluluk.bin` dosyasını seçip güncelleyebilirsiniz. *(Not: Önceki sürümlerde **Klasik Kurulum (`boot_flag=0`)** yaptıysanız, `tclinux` bölümü salt okunur olduğu için yeni `yukseltme/` aracı çekirdeği yazılabilir `tclinux_2` yuvasına taşıyıp `boot_flag=1` yapar; sonraki tüm güncellemeler LuCI'den sorunsuz çalışır.)*

---

## Eski Sürümlerde LuCI Neden `Image check failed` Hatası Veriyor?

- `09.12.2026` ve `10.12.2026` sürümlerinde modem içindeki `/lib/upgrade/platform.sh` betiği henüz ham TP-Link v2 + UBI (`sysupgrade`) imaj formatını tanımıyordu.
- Bu yüzden LuCI arayüzünden yeni `.bin` dosyası seçildiğinde `Image metadata not present / invalid sysupgrade file / Image check failed` hatası verir.

> [!CAUTION]
> **Eski sürümlerde kesinlikle "Zorla yükseltme" (Force upgrade) seçeneğini kullanmayın!** `09.12.2026` sürümünde zorla yükseltme modemi yazmadan yeniden başlatır; `10.12.2026` sürümünde ise ham `.bin` dosyasını açamaz.

---

## Nasıl Güncellenir? (2 Güvenli Yol)

### 1. Yol: Web Arayüzlü Otomatik Yükseltme Aracı *(Önerilen)*
Bilgisayarınız modemin LAN portuna bağlıyken:
- **Windows:** Bu klasördeki `GUNCELLE.bat` dosyasına çift tıklayın (eksikse Python 3 ve OpenSSH istemcisi otomatik tamamlanır ve tarayıcıda yükseltme arayüzü açılır).
- **Linux / macOS:**
  ```bash
  chmod +x guncelle.sh && ./guncelle.sh
  ```

**Web arayüzü üzerinden sırasıyla şu 3 adım uygulanır:**
1. **Modeme Bağlan:** Modem IP'sini (`192.168.1.1` veya AP IP'niz) ve belirlediyseniz `root` (LuCI) şifresini girip bağlantıyı doğrulayın (şifre belirlemediyseniz kutuyu boş bırakın).
2. **Ayar Yedeği Al:** Mevcut tüm PPPoE, Wi-Fi ve ağ ayarlarınız ana dizindeki `yedek_ayarlar/` klasörüne indirilir ve `.tar.gz` arşiv bütünlüğü doğrulanır (isterseniz tarayıcıdan da indirebilirsiniz).
3. **Güvenli Yükselt:** Eski `/lib/upgrade/platform.sh` güncel `platform.sh` ile değiştirilir, `../imaj/openwrt-vc220-g3u-v2-6.18.39-topluluk.bin` imajı SHA-256 ve `sysupgrade -T` ile doğrulandıktan sonra **ayarlarınız korunarak** kalıcı olarak yüklenir (~2,5 dakika içinde yeniden açılış takip edilir).

### 2. Yol: LuCI Web Arayüzünden Yükseltmeye Devam Etmek
Yalnızca modemdeki yükseltme betiğini güncelleyip imajı yine tarayıcıdan (`LuCI`) yüklemek isterseniz:
1. Modem SSH konsolunda şu tek komutu çalıştırın:
   ```sh
   wget -O /lib/upgrade/platform.sh https://raw.githubusercontent.com/sarss58/vc220-g3u-v2-openwrt-kolay-kurulum/main/yukseltme/platform.sh && chmod +x /lib/upgrade/platform.sh
   ```
   *(Modemin interneti yoksa bu klasördeki `platform.sh` dosyasını modemde `/lib/upgrade/platform.sh` konumuna kopyalayıp `chmod +x /lib/upgrade/platform.sh` yapın.)*
2. Ardından **LuCI → Sistem → Yedekle / Yazılım Güncelle → İmaj Yükle** ekranından `imaj/openwrt-vc220-g3u-v2-6.18.39-topluluk.bin` dosyasını seçip **Ayarları koru** işaretli şekilde devam edin.

> Sonraki tüm OpenWrt sürümlerinde bu işlem bir daha gerekmez; doğrudan LuCI üzerinden güncelleyebilirsiniz.

---

## Klasör İçeriği
- `GUNCELLE.bat`: Windows için eksik eklentileri (Python 3 / OpenSSH) tamamlayıp web yükseltme arayüzünü açan başlatıcı.
- `guncelle.sh`: Linux/macOS için eksik bağımlılıkları tamamlayıp web yükseltme arayüzünü açan başlatıcı.
- `guncelle_web.py`: Tarayıcıdan IP/şifre doğrulama, yedek alma, `platform.sh` güncelleme ve canlı takip sunan Python 3 web uygulaması.
- `platform.sh`: Modemde `/lib/upgrade/platform.sh` konumunu güncelleyen doğrulanmış OpenWrt yükseltme betiği.

---

## Sorumluluk Reddi ve Topluluk Katkısı

> [!WARNING]
> **Sorumluluk Reddi:** Bu araç yalnızca eğitim, teknik araştırma ve kullanıcının kendi mülkiyetinde bulunan cihazlarda bireysel kullanım amacıyla *"olduğu gibi"* (AS-IS) sunulmaktadır. İnternet servis sağlayıcılarına (İSS) ait kiralık/emanet cihazlarda veya garanti kapsamındaki ürünlerde kullanılması önerilmez; cihaz arızası, garanti kaybı, veri kaybı veya sözleşmesel/hukuki tüm sorumluluk tamamen uygulayan kullanıcıya aittir.

- [Techolay Topluluğu](https://techolay.net/sosyal/) adına [@sarss58](https://github.com/sarss58) tarafından hazırlanmıştır.
