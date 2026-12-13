# Arşivlenen Eski Kurulum Yöntemleri

Bu klasördeki kurulum araçları yerini **`../tum_surumler_uartsiz/`** aracına bırakmıştır ve yalnızca geriye dönük inceleme için arşivlenmiştir:

- **`kolay_kur_conf_yontemi/`**: Eski `conf.bin` indirme/şifre çözme/değiştirme yöntemini (`kolay_kur.py`) içerir. `260605` (AES-128-CBC `conf.bin` + kapalı Telnet) ve `210129` (`X_TP_IsManufacture` / `Level=3` arayüz ve buton kilitleme riski) nedeniyle kullanımdan kaldırılmıştır.
- **`26_uartsiz_v1/`**: İlk `260605` TR-069 UART'sız sürüm betiğidir (`kolay_kur_26.py`). Güncel ve tüm sürümleri (`210129`, `230301`, `241120`, `260605` + `SLAVE` Slot 0 eşitleme) kapsayan sürümü **`../tum_surumler_uartsiz/`** klasöründedir *(ikili dosya tekrarı olmaması için büyük OpenWrt `.bin` imajı arşiv içinde tutulmamıştır)*.
