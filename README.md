# TP-Link VC220-G3u v2 — Topluluk OpenWrt 6.18.39 Kolay Kurulum Aracı

Bu depo, **TP-Link VC220-G3u v2** modeme **UART kablosu / kasa açma / lehim olmadan** yalnızca Ethernet kablosu üzerinden **OpenWrt 6.18.39** kurmak için hazırlanmış izole topluluk aracını ve sıfırdan derlenmiş temiz imajı içerir.

> [!IMPORTANT]
> **Sürüm Uyumluluğu (Okumadan Başlamayın!)**
> - ✅ **Uyumlu bilinen sürümler:** `VC220-G3u-v2.0_241120`, `VC220-G3u-v2.0_230301`
> - ⛔ **ENGELLİ (TR-069 güncellemeli sürüm):** `VC220-G3u-v2.0_260605` — Kurulum aracı güvenliğiniz için hem `conf.bin` aşamasında hem canlı modem kontrolünde bu sürümü tespit edip işlemi otomatik durdurur.
> - ✅ **Donanım:** `VC220-G3u v2 00000001` (EcoNet EN751221, 128 MB RAM / 128 MB NAND)

---

## Özellikler

- **Sıfır dış bağımlılık:** Tek dosyada Python 3 standart kütüphanesi ([kolay_kur.py](kolay_kur.py)) — Windows & Linux uyumlu, anlaşılır Türkçe web arayüzü (`http://127.0.0.1:8080`).
- **3 katmanlı brick koruması:** `conf.bin` sürüm denetimi → canlı çekirdek/MTD/`BOOT_SLOT` doğrulaması *(2. slottan açılmış cihazlarda tek tıkla güvenli `MASTER` geçişi)* → yazma sonrası birebir geri okuma ve SHA256 doğrulama.
- **Zorunlu tam modem yedeği & canlı takip:** Modeminizin `mtd0..mtd6` yedekleri bilgisayarınıza (`yedek_<MAC>/`) eksiksiz alınmadan kurulum butonu açılmaz; yeniden başlatma sonrası açılış otomatik algılanır.
- **Dual-Boot *(Önerilen)*:** OpenWrt ikinci slota (`tclinux_2`) kurulur; orijinal TP-Link yazılımınız (`mtd4`) silinmez ve tek komutla geri dönülebilir.
- **Temiz OpenWrt 6.18.39 imajı (Kararlı Sürüm):**
  - **Donanımsal PPE (HWNAT / `TC_SETUP_FT`):** `econet-eth` `ppe_enable=1` + `fw4` VLAN flow offload ilk açılıştan itibaren aktiftir.
  - **MT7530 4-Port DSA:** `lan1`, `lan2`, `lan3` ve `wan` portlarının tamamı ayrı ayrı yönetilebilir.
  - **2.4 GHz & 5 GHz Wi-Fi ve LED'ler:** 2.4 GHz (`MT7603E`, fabrika `0x7592` EEPROM desteği) ve 5 GHz (`MT7663` AP firmware) ile 5 GHz / WAN LED'leri düzeltilmiştir.
  - **Kalıcı `sysupgrade`:** Sonraki OpenWrt güncellemeleri ayarları koruyarak doğrudan LuCI veya SSH üzerinden yapılabilir.
  - **Diğer:** VDSL2 PTM + PPPoE, Türkçe LuCI, SQM (CAKE), USB ve `fq_codel`/BQL ayarları dahildir. Sıfırdan derlenmiştir; kişisel şifre, PPPoE veya MAC verisi içermez.
- **Geliştirme aşamasında:** TR-069 güncellemeli `260605` sürüm desteği.

---

## Hızlı Başlangıç

1. Bilgisayarınızı modemin sarı LAN portlarından birine **Ethernet kablosuyla** bağlayın.
2. Aracı başlatın:
   - **Windows:** `BASLAT.bat` dosyasına çift tıklayın (Python 3 yoksa otomatik kurar).
   - **Linux:**
     ```bash
     chmod +x baslat.sh && ./baslat.sh
     ```
3. Tarayıcıda açılan sayfada (`http://127.0.0.1:8080`) sırasıyla **Adım 1 → 4** yönergelerini izleyin.

Ayrıntılı adım adım kılavuz ve stok yazılıma dönüş komutları için [BENI_OKU.md](BENI_OKU.md) dosyasına bakın.

---

## İmaj Bütünlüğü

- Dosya: `imaj/openwrt-vc220-g3u-v2-6.18.39-topluluk.bin` (`12.058.624` bayt)
- `SHA256`: `20e75ec735991630643dc6c3ad5668a9f8d51b55fe34e4b6eb2987aeedabe783` ([imaj/SHA256SUMS](imaj/SHA256SUMS))
- Araç kaynak kodları: [araclar/src/mtdinfo.c](araclar/src/mtdinfo.c), [araclar/src/mtdflash.c](araclar/src/mtdflash.c)

---

## Ekran Görüntüleri

| Adım 2 & 3 — Canlı Doğrulama ve Yedekleme | Adım 4 — Kurulum ve Otomatik Açılış |
|---|---|
| ![Adım 2 ve 3](gorseller/adim2-3-yedekleme.png) | ![Adım 4](gorseller/adim4-kurulum-tamam.png) |

| OpenWrt İlk Giriş (`root`) | OpenWrt Durum & 4-Port DSA (`lan1..lan3`, `wan`) |
|---|---|
| ![OpenWrt ilk giriş](gorseller/openwrt-ilk-giris.png) | ![OpenWrt durum ve DSA](gorseller/openwrt-durum-dsa.png) |
