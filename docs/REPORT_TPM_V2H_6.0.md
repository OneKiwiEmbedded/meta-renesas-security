# Báo cáo test TPM 2.0 + ChipDNA – SOM RZ/V2H, AI SDK 6.0

Ngày test: 2026-12-05.

Kết quả:
- **TPM:** đạt 12/13 bước. Bước 12 (khóa còn sau reboot) chưa chạy. Các bước còn lại cho kết quả giống SDK 5.20 (`REPORT_TPM_V2H_5.2.md` nhánh `dunfell`).
- **ChipDNA:** DS2477 hoạt động tốt. Board test không có DS28E50.

| Mục | Giá trị |
|---|---|
| Board | OneKiwi SOM RZ/V2H **8GB**, boot từ USB (`root=/dev/sda2`) |
| Hệ thống | Yocto scarthgap (rz-vlp 5.0.11), AI SDK 6.0, kernel **6.1.141-cip43** |
| Kernel | `renesas-rz-linux-4` nhánh `rz-6.1-cip43` (`7145b20e2`) |
| Meta | `renesas-rz-meta-4` nhánh `feature/sdk60-onekiwi` (`2501d59`) + `meta-renesas-security` nhánh `scarthgap` + `meta-security/meta-tpm` (`12c1ddce`) |
| Chip TPM | SEALSQ QVault TPM 183, firmware 0x10000 (spec rev 1.83, ngày 172 năm 2024) |
| Giao tiếp TPM | RSPI0 (`spi@12800000`), 1 MHz, CS bằng GPIO P9_3, chạy PIO polling (không dùng DMA, không dùng IRQ) |
| tpm2-tools | 5.7, tpm2-tss 4.0.2, TCTI `device:/dev/tpmrm0` |
| ChipDNA | DS2477 (U12) trên I2C8 (`11c01000`, `/dev/i2c-8`) |

Log gốc nằm trong `test/logs/`:
- `tpm_test_v2h.log`: bước 1–11, 12A, 13
- `chipdna_v2h.log`: `chipdna_test.py 8` + `i2c_scan.py 8`
- `dmesg_tpm.log`: các dòng kernel liên quan

---

## 1. TPM – kết quả từng bước

| Bước | Nội dung | Kết quả SDK 6.0 | |
|---|---|---|---|
| 1 | Driver nhận chip | `rzv2h_rspi 12800000.spi: probed` → `tpm_tis_spi spi0.0: 2.0 TPM (device-id 0x83, rev-id 2)`. Pinmux P9_0..2 = `rspi0-tpm`, P9_3 = GPIO | ✅ |
| 2 | Device node, phiên bản | `/dev/tpm0`, `/dev/tpmrm0`, `tpm_version_major = 2` | ✅ |
| 3 | Thông tin chip | `"2.0"`, `SEAL`, `QVau`+`lt T`, rev 1.83, FW 0x10000 | ✅ |
| 4 | RNG phần cứng | `rng_current = tpm-rng-0`, `/dev/hwrng` và `tpm2_getrandom` ra hex | ✅ |
| 5 | EK certificate (chỉ đọc) | Đọc được cả 3: `0x1c00002` RSA 2048, `0x1c0000a` ECC 256, `0x1c00016` P-384. Issuer là SEALSQ Intermediate CA | ✅ |
| 6 | EK khớp certificate | ECC `42390431…` = `42390431…`, RSA `195c12a3…` = `195c12a3…` → `MATCH ecc`, `MATCH rsa` | ✅ |
| 7 | Tạo khóa, ký, xác minh | `tpm2_sign` và `tpm2_verifysignature` đều `rc=0` | ✅ |
| 8 | Seal / unseal | Mở ra đúng `secret` | ✅ |
| 9 | Ghi / đọc NV | `0x1500016` đọc ra `onekiwi-nv-test`, sau đó đã xóa | ✅ |
| 10 | Seal gắn PCR 16 | PCR16 = `0x16D9BAD1…` (trùng 5.2 và V2L); mở ra `bimat`; đổi PCR thì báo `0x99D policy check failed` | ✅ |
| 11 | RSA + hash | Giải mã ra `hello tpm`; hash `4f131016…aa91e3` trùng `sha256sum` | ✅ |
| 12 | Khóa còn sau reboot | **Chưa chạy.** Handle `0x81000001` đã tạo ở lần chạy trước nên bước 12A bỏ qua; chưa reboot để chạy 12B | ⏳ |
| 13 | Chạy lặp | 1000/1000 lần `tpm2_getrandom`, mất 32 s (SDK 5.20: 29 s, V2L: 35 s) | ✅ |

Ghi chú:
- Dòng `ERROR: Esys_Unseal(0x99D) ... policy check failed` ở bước 10 là **kết quả đúng**. PCR 16 đã bị đổi nên TPM từ chối mở dữ liệu. Dòng `rc=0` ngay sau là mã trả về của `echo`, không phải của `tpm2_unseal`.
- Lúc boot, `tpm tpm0: A TPM error (256) ... starting up the TPM manually` là bình thường: bootloader chưa gửi `TPM2_Startup` nên driver tự gửi.
- Certificate là loại `SealSQ TPM DEMO EK`, tức chip mẫu. Serial `35533348364A…01012C…`, khác chip đã test ở SDK 5.20 (`…0100BC…`), tức đây là một SOM khác.

---

## 2. ChipDNA – kết quả

| Bước | Nội dung | Kết quả | |
|---|---|---|---|
| 1 | General Call `0x00` → DS2477 chuyển sang `0x23` | Lần chạy đầu: ACK. Từ lần thứ 2 trở đi báo "khong ACK" vì chip đã ở `0x23` (bình thường) | ✅ |
| 2 | Read Status (`0xAA`) | `0xaa (OK)`, page protection `00 00 00 00 01 01 01 20 20` | ✅ |
| 3 | ROM ID (page 7) | `20 5e d7 17 00 00 00 63`, CRC8 OK | ✅ |
| 4 | RNG 16 byte | 2 lần đọc ra 2 giá trị khác nhau | ✅ |
| 5 | Cấu hình 1-Wire master (volatile) | `0xaa (OK)` | ✅ |
| 6 | 1-Wire Reset | `presence(PPD)=0`: không có thiết bị trên `DS_1W` | — |
| 8 | Search ROM DS28E50 | Không chạy vì không có thiết bị | — |

Scan `i2c-8`: `0x11`, `0x12`, **`0x23`** (DS2477), `0x6f`. Kết quả giống SDK 5.20.

**DS28E50:** board 8GB dùng để test không có DS28E50 trên dây 1-Wire, nên `PPD=0`. ROM ID DS2477 của board này khác board đã test ở SDK 5.20 (`20 17 6b 16 …`), tức đây là một SOM khác. Phần mềm không có gì cần sửa: driver I2C, bus 8 và DS2477 đều chạy. Để kiểm tra phần DS28E50 thì cần một board có gắn chip đó.

Script chỉ đọc. Bước duy nhất có ghi là cấu hình 1-Wire master, và cấu hình này nằm trong RAM (volatile), mất khi tắt nguồn.

---

## 3. Khác với SDK 5.20

| | SDK 5.20 (`dunfell`) | SDK 6.0 (`scarthgap`) |
|---|---|---|
| Kernel | 5.10.145-cip17 | 6.1.141-cip43 |
| Controller trong DTS gốc | `&spi1` (sai) | `&rsci_spi1` + spidev (sai) |
| Controller đúng | `&spi0` (RSPI0) | `&rspi0` (RSPI0), alias `spi0` |
| Driver SPI | `spi-rspi-v2h.c` | `spi-rzv2h-rspi.c` |
| Patch SPI | PIO mất interrupt + RX overrun → polling | Cùng lỗi PIO → polling từng word; thêm `use_gpio_descriptors` để dùng `cs-gpios` |
| tpm2-tools / tss | 4.1.3 / 2.3.2 | 5.7 / 4.0.2 |
| ChipDNA | DS2477 + DS28E50 OK | DS2477 OK (board không có DS28E50) |

Chi tiết patch xem `README.md` của layer.

---

## 4. Cách test lại

1. Build image có `meta-renesas-security` và `meta-tpm` (xem `README.md`), rồi copy `Image` và `onekiwi-rzv2h-8gb.dtb` lên board.
2. Nếu rootfs trên board là bản cũ, lấy `tpm2-tools` và `libtss2` từ rootfs mới build:
   ```sh
   # trên server, thư mục tmp/deploy/images/onekiwi-rzv2h-8gb
   mkdir -p /tmp/tpmfs
   tar -xzf core-image-weston-onekiwi-rzv2h-8gb.rootfs.tar.gz -C /tmp/tpmfs --wildcards './usr/bin/tpm2*' './usr/lib/libtss2*'
   tar -czf /tmp/tpm-tools.tgz -C /tmp/tpmfs .
   scp /tmp/tpm-tools.tgz root@<IP_BOARD>:/tmp/
   # trên board (tar của BusyBox): -k để không ghi đè file đã có
   tar -xzkf /tmp/tpm-tools.tgz -C / ; ldconfig
   ```
3. Chạy test trên board:
   ```sh
   cd /home/root && export TPM2TOOLS_TCTI="device:/dev/tpmrm0"
   sh tpm_test_v2h.sh                  # ~2 phút, log: tpm_test_v2h.log
   reboot                              # U-Boot: run bootusb
   sh tpm_test_v2h.sh after            # bước 12B + dọn dẹp
   python3 chipdna_test.py 8
   python3 i2c_scan.py 8
   ```
   Để xem nhanh kết quả TPM:
   ```sh
   grep -a -E "^=====|tpm_tis_spi|MATCH|value: \"|done [0-9]|^secret|onekiwi-nv|^bimat|policy check|^hello tpm|  m.txt|^[0-9a-f]{64}$|rc=[1-9]" tpm_test_v2h.log
   ```

---

## 5. Việc còn lại

- Chạy bước 12: reboot board, `run bootusb`, rồi `sh tpm_test_v2h.sh after`. Lệnh này cũng xóa handle `0x81000001`; **handle này hiện vẫn còn trong chip**.
- Test DS28E50 trên board có gắn chip.
- Test board 4GB (chưa test trên SDK 6.0).
- Kernel lấy theo `AUTOREV`: khi `renesas-rz-linux-4` có commit mới thì patch SPI có thể không áp được nữa. Nếu `do_patch` báo lỗi thì cần xem lại patch.
- Tùy chọn: nâng `spi-max-frequency` lên 10–20 MHz, bật IRQ P9_6.

## ⚠️ Không được chạy

- TPM: `tpm2_clear`, `tpm2_changeauth`, ghi hoặc xóa NV `0x1c00002`, `0x1c0000a`, `0x1c00016` (EK certificate).
- ChipDNA: Write Memory, Set Page Protection, Compute and Lock Secret, Device Disable.
