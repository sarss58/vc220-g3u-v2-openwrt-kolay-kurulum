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
- **3 katmanlı brick koruması:** `conf.bin` sürüm denetimi → canlı çekirdek/MTD boyut doğrulaması → yazma sonrası SHA256 doğrulama.
- **Zorunlu tam modem yedeği:** Modeminizin `mtd0..mtd6` yedekleri bilgisayarınıza (`yedek_<MAC>/`) eksiksiz alınmadan kurulum butonu açılmaz.
- **Dual-Boot *(Önerilen)*:** OpenWrt ikinci slota (`tclinux_2`) kurulur; orijinal TP-Link yazılımınız (`mtd4`) silinmez ve tek komutla geri dönülebilir.
- **Temiz OpenWrt 6.18.39 imajı:** VDSL2 PTM + PPPoE, 2.4 GHz / 5 GHz Wi-Fi, Türkçe LuCI, SQM (CAKE), USB ve ~84 Mbps yazılımsal performans iyileştirmeleri (`econet-eth` `04` yaması + `fq_codel`/BQL + WAN LED ayarı) dahildir. Sıfırdan derlenmiştir; kişisel şifre, PPPoE veya MAC verisi içermez.
- **Geliştirme aşamasında:** Donanımsal PPE (HWNAT) canlı DSL testi, LAN portlarının ayrı ayrı yönetimi (DSA) ve `260605` sürüm desteği.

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
- `SHA256`: `92d636c8ce59f9075dbe8eca627fe00d4e2b720884d137e1621dc9ff0a922949` ([imaj/SHA256SUMS](imaj/SHA256SUMS))
- Araç kaynak kodları: [araclar/src/mtdinfo.c](araclar/src/mtdinfo.c), [araclar/src/mtdflash.c](araclar/src/mtdflash.c)
