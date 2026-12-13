# TP-Link VC220-G3u v2 (`260605`) — UART'sız Kolay OpenWrt Kurulumu

Bu paket, TP-Link VC220-G3u v2 modemin **`260605`** sürümüne **kasa açmadan, lehim yapmadan ve UART kablosu kullanmadan** yalnızca standart bir Ethernet kablosuyla **OpenWrt 6.18.39** kurmanız için hazırlanmıştır.

Kurulum modemin **ikinci yuvasına (Slot 1)** yapılır. **Orijinal TP-Link yazılımınız silinmez**; istediğiniz zaman tek komutla geri dönebilirsiniz.

---

## Başlamadan Önce Bilmeniz Gerekenler

- **Gerekenler:**
  - Bilgisayar (Windows 10/11 veya Linux)
  - Bilgisayar ile modem arasında 1 adet Ethernet kablosu
  - Modemin Web arayüzü kullanıcı adı (`admin`) ve şifresi *(genellikle modem altındaki etikette veya kendinizin belirlediği şifredir)*
- **Hiçbir komut yazmanıza gerek yok:**
  - Windows'ta [BASLAT.bat](BASLAT.bat) dosyasına çift tıkladığınızda sizden **Yönetici İzni (Evet/Hayır)** ister. İzin verdiğinizde araç kurulum için gereken geçici ağ (`10.99.99.1`) ve güvenlik duvarı (`UDP 67` / `TCP 7547`) ayarlarını **kendisi açar** ve kurulum bittiğinde **kendisi otomatik olarak kapatıp her şeyi eski haline döndürür.**
  - Programı ortada kapatırsanız bile açılışta/kapanışta ağ ayarlarınızı otomatik geri yükler (ayrıca üstte **"Ağ Ayarlarını Normale Döndür"** butonu her zaman hazırdır).

---

## Adım Adım Kurulum (Hiç Teknik Bilgi Gerektirmez)

### 1. Kabloyu Takın ve Aracı Başlatın
1. Bilgisayarınızla modem arasındaki Ethernet kablosunu modemin arkasındaki sarı **LAN1** portuna takın.
2. **Windows:** [BASLAT.bat](BASLAT.bat) dosyasına çift tıklayın *(çıkan Yönetici İzni penceresinde **Evet** deyin; Python 3 yoksa otomatik kurulur)*.
   - **Linux:** Terminalde şu komutu çalıştırın:
     ```bash
     chmod +x baslat.sh && sudo ./baslat.sh
     ```
3. Tarayıcınızda otomatik olarak `http://127.0.0.1:8080` kurulum sayfası açılacaktır.

### 2. Doğru Ağ Kartını Seçin
- Sayfanın en üstündeki listeden modeme kablo ile bağlı olan Ethernet kartınızı seçin.
  - Bilgisayarınız Wi-Fi veya başka bir ağ üzerinden internete bağlıysa listede `[DİKKAT — Farklı ağ/internet]` uyarısı olan o kartı **seçmeyin**; `[ÖNERİLEN — Modem bu kartta]` yazan kablolu kartı seçin.

### 3. Adım 1 — Modemi Hazırlama (Kablo LAN1'de)
1. Tarayıcıdan modem ayar sayfasına (`http://192.168.1.1`) giriş yaparken kullandığınız **mevcut IP adresini** (değiştirmediyseniz `192.168.1.1`), **kullanıcı adını** (genellikle `admin`) ve **mevcut gerçek arayüz şifrenizi** girin *(Wi-Fi şifresi değil, arayüze giriş şifrenizdir)*.
2. Önce mavi renkli **"Mevcut Durumu Kontrol Et"** butonuna basın:
   - Modem zaten hazırsa (`ETH` modu) hazırlama butonu kilitli kalır; doğrudan bir sonraki adıma geçebilirsiniz.
   - Modem henüz hazır değilse (`DSL` modu) **"1. Modemi Hazırla & Yeniden Başlat"** butonu aktifleşir; buna basın. Araç modemi kurulum moduna alıp yeniden başlatır ve tam açılışı otomatik yakalar.

### 4. Adım 2 — Kabloyu 4/WAN Portuna Taşıma ve Erişim Açma
1. Modem yeniden açıldıktan sonra, Ethernet kablosunu modemdeki **LAN1** portundan çıkarıp hemen yanındaki **4/WAN** portuna takın.
2. Araçta **"2. Kabloyu 4/WAN'a Taktım, Erişimi Aç"** butonuna basın.
3. Bilgisayar geçici olarak `10.99.99.1` adresini kullanır, modemle güvenli yerel iletişim kurar ve uyumluluk kontrolünü yapar.
   - *İpucu:* 10–15 saniye içinde ilerleme olmazsa **4/WAN** portundaki kabloyu çıkarıp 3 saniye bekledikten sonra tekrar takın (veya modemin güç tuşundan kapatıp açın).

### 5. Adım 3 — Modem Yedeğini Bilgisayara Kaydetme
1. **"3. Yedeği Bilgisayara Kaydet"** butonuna basın.
2. Modeminizin orijinal yazılım ve ayarları (~35.5 MB) klasörün içindeki `yedek_<tarih>/` klasörüne kaydedilir (~1 dakika).
   > **Önemli Gizlilik Uyarısı:** `yedek_*/` klasöründeki `mtd1`, `mtd2`, `mtd3` dosyaları modeminize özel Wi-Fi/internet bilgilerini içerir; bu klasörü kesinlikle internette paylaşmayın.

### 6. Adım 4 — OpenWrt Kurulumu ve Bitiriş
1. **"4. OpenWrt Kur & Başlat"** butonuna basın.
2. Kurulum aracı OpenWrt'yi modemin ikinci yuvasına (`Slot 1`) yazar, yazdığı her baytı geri okuyarak doğrular ve modemi yeniden başlatır.
3. Bilgisayarınızın geçici IP ve güvenlik duvarı ayarları **otomatik olarak eski haline döndürülür.**
4. Araç ekranında *"kabloyu LAN1 portuna takın"* uyarısını görünce kabloyu **4/WAN** portundan çıkarıp tekrar sarı **LAN1** portuna takın.

### 7. OpenWrt'ye İlk Giriş
- Yaklaşık 60 saniye içinde `http://192.168.1.1` adresinde Türkçe OpenWrt arayüzü açılır.
- İlk girişte:
  - **Kullanıcı adı:** `root`
  - **Parola:** *(boş bırakıp doğrudan Giriş Yap'a basın)*
- Giriş yaptıktan sonra **Sistem → Yönetim** sayfasından mutlaka yeni bir `root` şifresi belirleyin.
- **Saat Bilgisi:** Cihazda pil destekli saat (RTC) olmadığından internete bağlanana kadar saat imaj derleme tarihini (`UTC`) gösterir; internete bağlandığınızda otomatik güncellenir (**Sistem → Sistem → Saat Dilimi** altından `Europe/Istanbul` seçebilirsiniz).

---

## Herhangi Bir Sorun Olursa: Elle Ağ Ayarı ve Geri Kapatma

Aracı Yönetici İzni olmadan açtıysanız veya ayarları elle kontrol etmek isterseniz **Yönetici (Administrator) PowerShell** üzerinden şu komutları kullanabilirsiniz *(Ethernet kartınızın adı sizde farklıysa `Ethernet` yerine o adı yazın)*:

**Kurulum sırasında (Adım 2 öncesi):**
```powershell
netsh interface ip set address name="Ethernet" static 10.99.99.1 255.255.255.0
New-NetFirewallRule -DisplayName "KK26-TR069-UDP67" -Direction Inbound -Protocol UDP -LocalPort 67 -Action Allow
New-NetFirewallRule -DisplayName "KK26-TR069-TCP7547" -Direction Inbound -Protocol TCP -LocalPort 7547 -Action Allow
```

**Kurulum bitince (veya iptal ettiğinizde) her şeyi eski haline döndürmek için:**
```powershell
netsh interface ip set address name="Ethernet" dhcp
Remove-NetFirewallRule -DisplayName "KK26-TR069-UDP67"
Remove-NetFirewallRule -DisplayName "KK26-TR069-TCP7547"
```

*(Linux'ta ise `sudo ip addr flush dev eth0 && sudo nmcli device reapply eth0` veya ağ yöneticisinden bağlantıyı kapatıp açmanız yeterlidir.)*

---

## Orijinal TP-Link `260605` Yazılımına Geri Dönüş

OpenWrt, ikinci yuvaya (`Slot 1`) kurulduğu için orijinal yazılımınız silinmez. Geri dönmek için OpenWrt SSH (`ssh root@192.168.1.1`) üzerinden şu komutu çalıştırmanız yeterlidir:

```sh
en75_chboot factory && reboot
```

*(Orijinal yazılıma döndüğünüzde modem `ETH` modunda kalmışsa, TP-Link arayüzündeki **İşlem Modu** sayfasından tekrar **DSL Modem** modunu seçebilirsiniz.)*

---

## Paket İçeriği ve Nasıl Çalışır? (Meraklısı İçin Teknik Özet)

- `260605` sürümünde klasik `conf.bin` (`DES`) Telnet açığı kapatıldığı için araç normal `admin` oturumuyla `SYS_MODE=ETH` (`nas10_2` / `EWAN_MANAGEMENT`) geçişi yapar; 4/WAN portundan yerel DHCP **Option 43** ile `cwmp` sürecini PC'deki yerel ACS sunucusuna yönlendirip `cwmp:Download` (`FileType="LIFEMOTE"`) üzerinden geçici yönetim kabuğu açar ve [mtdinfo](../../tum_surumler_uartsiz/araclar/mtdinfo) / [mtdflash](../../tum_surumler_uartsiz/araclar/mtdflash) ile imajı `mtd7 + mtd8` yuvasına yazar.
- İmaj: [imaj/openwrt-vc220-g3u-v2-6.18.39-topluluk.bin](../../tum_surumler_uartsiz/imaj/openwrt-vc220-g3u-v2-6.18.39-topluluk.bin) (`12.058.624` bayt, `SHA256`: `477d4e17b3fcaf0458918c43ac4421614f88983ff13f0ed07beba00e1860826d`).

---

## Ekran Görüntüleri

| Adım 1 — Ağ Kartı & ETH Hazırlık Kontrolü | Adım 2 — 4/WAN Erişim & `mtdinfo` Doğrulaması |
|---|---|
| ![Adım 1](../../tum_surumler_uartsiz/gorseller/adim1-ag-ve-eth-hazir.jpg) | ![Adım 2](../../tum_surumler_uartsiz/gorseller/adim2-4wan-mtdinfo.png) |

### Adım 3 & 4 — Tam NAND Yedeği (`mtd0..mtd5`) ve OpenWrt Kurulumu
![Adım 3 ve 4](../../tum_surumler_uartsiz/gorseller/adim3-4-yedek-ve-kurulum.jpg)
