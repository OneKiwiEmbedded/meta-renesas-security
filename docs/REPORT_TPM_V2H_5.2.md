# Báo cáo test TPM 2.0 – SOM RZ/V2H, SDK 5.20

Ngày test: 2026-11-27. Kết quả: **13/13 bước đạt**, giống board V2L mẫu (`SOMRZV2L/TPM/REPORT_TPM.md`).

| Mục | Giá trị |
|---|---|
| Board | OneKiwi SOM RZ/V2H 4GB (bản NVP6324), boot từ thẻ SD |
| Hệ thống | Yocto 3.1.31 dunfell, AI SDK 5.20, kernel 5.10.145-cip17 |
| Meta | `renesas-rz-meta-4` nhánh `nvp6324-4gb-sdk5.20` (d38bd56) + `meta-renesas-security` + `meta-security/meta-tpm` (eb631c12) |
| Chip | SEALSQ QVault TPM 183, firmware 0x10000 (spec rev 1.83, ngày 172 năm 2024) |
| Giao tiếp | RSPI0 (`spi@12800000`), 1 MHz, CS bằng GPIO P9_3, chạy polling (chưa dùng IRQ) |
| tpm2-tools | 4.1.3, tpm2-tss 2.3.2, TCTI `device:/dev/tpmrm0` |

Log gốc: `test/logs/tpm_test_v2h.log` (phần 1) và `test/logs/tpm_test_v2h_after.log` (sau reboot).

---

## 1. Kết quả từng bước

| Bước | Nội dung | Kết quả trên V2H | |
|---|---|---|---|
| 1 | Driver nhận chip | `tpm_tis_spi spi0.0: 2.0 TPM (device-id 0x83, rev-id 2)` trên `12800000.spi` | ✅ |
| 2 | Device node, phiên bản | `/dev/tpm0`, `/dev/tpmrm0`, `tpm_version_major = 2` | ✅ |
| 3 | Thông tin chip | `"2.0"`, `SEAL`, `QVau`+`lt T`, rev 1.83, FW 0x10000 | ✅ |
| 4 | RNG phần cứng | `rng_current = tpm-rng-0`, `/dev/hwrng` và `tpm2_getrandom` ra hex | ✅ |
| 5 | EK certificate | Đọc được cả 3: `0x1c00002` RSA 2048, `0x1c0000a` ECC 256, `0x1c00016` P-384. Issuer là SEALSQ Intermediate CA | ✅ |
| 6 | EK khớp certificate | ECC `e1d6b8ad…` = `e1d6b8ad…`, RSA `1e001a43…` = `1e001a43…` | ✅ |
| 7 | Tạo khóa, ký, xác minh | `tpm2_sign` và `tpm2_verifysignature` đều `rc=0` | ✅ |
| 8 | Seal / unseal | Mở ra đúng `secret` | ✅ |
| 9 | Ghi / đọc NV | `0x1500016` đọc ra `onekiwi-nv-test`, đã xóa ô nhớ | ✅ |
| 10 | Seal gắn PCR 16 | PCR16 = `0x16D9BAD1…` (trùng V2L); mở ra `bimat`; đổi PCR thì báo `0x99D policy check failed` | ✅ |
| 11 | RSA + hash | Giải mã ra `hello tpm`; hash `4f131016…aa91e3` trùng `sha256sum` | ✅ |
| 12 | Khóa còn sau reboot | Còn `0x81000001`, public key trước/sau reboot cùng hash `01aeded3…`; đã evict | ✅ |
| 13 | Chạy lặp | 1000/1000 lần `tpm2_getrandom`, mất 29 s (V2L: 35 s) | ✅ |

Certificate là loại `SealSQ TPM DEMO EK`, tức chip mẫu. Serial của certificate: `35533348364A…0100BC…`.

Chip sạch sau khi test: không còn persistent handle, không còn NV index tạm, PCR 16 đã reset.

---

## 2. Hai lỗi phải sửa để TPM chạy

### 2.1 DTS gán chân SPI vào nhầm controller

Trên schematic, TPM nối vào net "SPI1" ở các chân P9_0..P9_3. Theo HW manual, các chân này là nhóm "A" (MOSIA/MISOA/RSPCKA/SSLA0) và thuộc **RSPI0** (`spi@12800000`). DTS gốc lại bật `&spi1` (RSPI1 @ `0x12800400`) với các chân này.

Cách sửa nằm ở `onekiwi-rzv2h-tpm.dtsi` (layer tự thêm vào cuối DTS 4gb và 8gb):
- tắt `&spi1`;
- bật `&spi0`, pinmux P9_0..2 func 1, `cs-gpios` = P9_3;
- thêm node `tpm@0` (`infineon,slb9670`, `tcg,tpm_tis-spi`, 1 MHz).

Hệ quả: `/dev/spidev0.0` cũ trên RSPI1 không còn.

### 2.2 Driver `spi-rspi-v2h.c` (kernel 5.10) mất interrupt khi chạy PIO

Triệu chứng: `spi_master spi0: receive timeout N`, `SPI transfer failed: -110`. Mỗi lần treo 10 s, `N` là số ngẫu nhiên (1, 3, 11…). Kernel vẫn tạo được `tpm0`, nhưng probe fail.

Nguyên nhân:
1. IRQ rx/tx của RSPI là loại edge (xung). Driver đọc SPSR trước, sau đó mới bật SPRIE. Nếu byte đến đúng giữa 2 thao tác đó thì xung bị mất, và driver chờ hết 10 s.
2. Không có DMA nên mọi transfer chạy PIO. Driver ghi hết TX rồi mới đọc RX, nên với khung TPM 64 byte thì RX FIFO bị tràn.

Cách sửa: patch `0001-spi-rspi-v2h-fix-PIO-lost-interrupt-and-RX-overrun.patch`:
- chờ cờ SPSR bằng `readw_poll_timeout` (timeout 100 ms) thay cho interrupt;
- truyền xen kẽ, gửi 1 word rồi nhận 1 word.

Patch này sửa chung cho mọi thiết bị trên RSPI, kể cả spidev.

---

## 3. Layer `meta-renesas-security` (dunfell)

```
meta-renesas-security/
  conf/layer.conf
  recipes-kernel/linux/linux-renesas_%.bbappend      tpm.cfg + dtsi + patch, task do_tpm_dts
  recipes-kernel/linux/linux-renesas/
    tpm.cfg                                           TCG_TIS_SPI, HW_RANDOM_TPM, SECURITYFS, I2C_CHARDEV
    onekiwi-rzv2h-tpm.dtsi                            mục 2.1
    0001-spi-rspi-v2h-fix-PIO-lost-interrupt-and-RX-overrun.patch   mục 2.2
```

Layer này không sửa `meta-renesas`. Task `do_tpm_dts` chạy sau `do_configure`, tức là sau khi meta NVP đã copy DTS của nó vào. Task này nối `#include "onekiwi-rzv2h-tpm.dtsi"` vào cuối file DTS. Cách build xem `HUONG_DAN_TPM_V2H_5.2.md`.

---

## 4. Cách test lại trên board khác

Không cần flash lại thẻ SD nếu board đã có Image mới:
1. Thay `Image` (từ build có layer).
2. Lấy tpm2-tools từ rootfs mới build, rồi giải nén vào `/` trên board:
   ```bash
   tar -xjf core-image-weston-onekiwi-rzv2h-4gb.tar.bz2 -C ~/tpm2pkg --wildcards '*tpm2*' '*libtss2*' '*libcurl*'
   cd ~/tpm2pkg && rm -rf etc lib usr/sbin usr/lib64/systemd usr/lib64/libtss2-tcti-tabrmd*
   tar -czf ~/tpm2-v2h.tar.gz .
   # trên board: tar -xzf /tmp/tpm2-v2h.tar.gz -C / && ldconfig
   ```
3. Chạy `test/tpm_test_v2h.sh` (bước 1–11, 12A, 13), sau đó `reboot`, rồi chạy `sh tpm_test_v2h.sh after` (bước 12B và dọn dẹp). Log ghi vào `/home/root/tpm_test_v2h*.log`.

---

## 5. Ghi chú

- Ở bước 10, dòng `rc=0` sau lần unseal bị chặn là mã trả về của `echo`, không phải của `tpm2_unseal`. Bằng chứng bị chặn là dòng `ERROR: Unable to run tpm2_unseal`.
- PCR 0–23 đều bằng 0 vì bootloader chưa có measured boot. Điểm này giống V2L.
- Board không có RTC được set, nên sau reboot ngày về 2020. Điều này không ảnh hưởng tới TPM.
- Phân vùng `mmcblk1p2` của thẻ SD báo `EXT4-fs error count` (inode 523056), không liên quan TPM. Nên chạy `e2fsck -f` khi rảnh.

## 6. Việc tiếp theo

- Nâng `spi-max-frequency` lên 10–20 MHz và bật IRQ P9_6 (tùy chọn).
- Port sang SDK 6.0 (scarthgap, kernel 6.1). DTS 6.0 cũng gán sai controller (`&rsci_spi1`). Driver `spi-rzv2h-rspi.c` của 6.1 không hỗ trợ `cs-gpios`, nên chọn một trong hai: dùng `&rsci_spi6`, hoặc dùng `&rspi0` kèm patch. Cần kiểm tra lại PIO của driver 6.1 có lỗi tương tự mục 2.2 không.

## ⚠️ Không được chạy

`tpm2_clear`, `tpm2_changeauth`, ghi hoặc xóa NV `0x1c00002`, `0x1c0000a`, `0x1c00016` (EK certificate).
