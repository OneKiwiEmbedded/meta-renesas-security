# Hướng dẫn test TPM 2.0 + ChipDNA trên board – SOM RZ/V2H, AI SDK 6.0

Áp dụng cho image build với layer `meta-renesas-security` (nhánh `scarthgap`), board
`onekiwi-rzv2h-4gb` / `onekiwi-rzv2h-8gb`. Kết quả mẫu bên dưới lấy từ lần test **SDK 5.20**
trên cùng SOM (13/13 TPM đạt, ChipDNA OK) – trên 6.0 kết quả phải giống, trừ dòng kernel.

## 0. Chuẩn bị

Copy 3 script trong thư mục `test/` của layer lên board (WinSCP / scp), ví dụ vào `/home/root`:

```bash
scp test/tpm_test_v2h.sh test/chipdna_test.py test/i2c_scan.py root@<IP_BOARD>:/home/root/
```

Kiểm tra image có đủ công cụ:

```sh
uname -r                                  # 6.1.141-cip43...
which tpm2_getrandom openssl python3 i2cdetect
ls /usr/lib*/libtss2-tcti-device.so*
```

Thiếu gì thì xem lại `conf-example/local.conf.tpm` và build lại rootfs.

---

## 1. TPM – kiểm tra nhanh (1 phút)

```sh
dmesg | grep -i -E "tpm|rspi"
```
Mong đợi:
```
rzv2h_rspi 12800000.spi: probed
tpm_tis_spi spi0.0: 2.0 TPM (device-id 0x83, rev-id 2)
```
(có thể thêm dòng `DMA not available, using PIO` – **bình thường**, dtsi cố ý tắt DMA cho rspi0)

```sh
readlink -f /sys/bus/spi/devices/spi0.0    # .../12800000.spi/spi_master/spi0/spi0.0
ls -l /dev/tpm0 /dev/tpmrm0
cat /sys/class/tpm/tpm0/tpm_version_major  # 2
cat /sys/class/misc/hw_random/rng_current  # tpm-rng-0
export TPM2TOOLS_TCTI="device:/dev/tpmrm0"
tpm2_getrandom 16 --hex; echo              # 32 ký tự hex
```

Không ra dòng `tpm_tis_spi` → dừng lại, xem mục 4 (xử lý lỗi).

## 2. TPM – test đầy đủ 13 bước

```sh
cd /home/root
sh tpm_test_v2h.sh          # bước 1..11, 12A, 13  (~1 phút) -> /home/root/tpm_test_v2h.log
reboot
sh tpm_test_v2h.sh after    # bước 12B + dọn dẹp           -> /home/root/tpm_test_v2h_after.log
```

Đọc log: `grep -E "^=====|rc=|MATCH|done" /home/root/tpm_test_v2h.log`

| Bước | Nội dung | Kết quả mong đợi (mẫu SDK 5.20) |
|---|---|---|
| 1 | Driver nhận chip | `tpm_tis_spi spi0.0: 2.0 TPM (device-id 0x83, rev-id 2)`, trên `12800000.spi` |
| 2 | Device node, phiên bản | `/dev/tpm0`, `/dev/tpmrm0`, `tpm_version_major = 2` |
| 3 | Thông tin chip | `"2.0"`, `SEAL`, `QVau`+`lt T`, rev 1.83, FW 0x10000 |
| 4 | RNG phần cứng | `rng_current = tpm-rng-0`; `/dev/hwrng` và `tpm2_getrandom` ra hex |
| 5 | EK certificate (chỉ đọc) | Đọc được `0x1c00002` RSA 2048, `0x1c0000a` ECC 256, `0x1c00016` P-384; issuer SEALSQ |
| 6 | EK khớp certificate | `MATCH ecc`, `MATCH rsa` |
| 7 | Tạo khóa, ký, xác minh | `tpm2_sign`, `tpm2_verifysignature` đều `rc=0` |
| 8 | Seal / unseal | in ra `secret` |
| 9 | Ghi / đọc NV `0x1500016` | đọc ra `onekiwi-nv-test`, sau đó xóa |
| 10 | Seal gắn PCR 16 | mở ra `bimat`; sau khi đổi PCR thì **phải lỗi** `policy check failed` |
| 11 | RSA + hash | giải mã ra `hello tpm`; hash trùng `sha256sum` |
| 12 | Khóa còn sau reboot | `0x81000001` còn, 2 dòng `sha256sum` trùng nhau; sau đó evict |
| 13 | Chạy lặp | `done 1000/1000` (SDK 5.20: 29 s) |

Ghi chú:
- Bước 10: `rc=0` sau lần unseal bị chặn là của `echo`; dấu hiệu đúng là dòng `ERROR: ... tpm2_unseal`.
- PCR 0–23 bằng 0 là bình thường (bootloader chưa có measured boot).
- Sau test chip sạch: không còn persistent handle, NV tạm, PCR 16 đã reset.

## 3. ChipDNA (DS2477 + DS28E50) – I2C8

DS2477 (U12) trên **I2C8**. Sau khi cấp nguồn chip **chỉ trả lời địa chỉ General Call `0x00`**,
phải gửi 1 lệnh Read Status (`0xAA`, chỉ đọc) thì mới chuyển sang `0x23`. Vì vậy
`i2cdetect -y 8` ngay sau boot thường **không thấy** `0x23` – đó là đúng thiết kế chip, không
phải lỗi. Hai script tự làm bước khởi tạo này. **Phải truyền số bus 8** (script viết cho V2L, mặc
định bus 3).

```sh
ls /dev/i2c-8
python3 i2c_scan.py 8           # sau General Call: thấy 0x23
python3 chipdna_test.py 8
```

Kết quả mẫu (SDK 5.20, cùng SOM):

```
[1. Khoi tao DS2477 (General Call 0x00 -> 0x23) tren i2c-8]
[2. DS2477 Read Status (0xAA)]        Result: 0xaa (OK)
[3. DS2477 ROM ID]                    ROM ID : 20 17 6b 16 00 00 00 61   CRC8 OK
[4. DS2477 Read RNG (16 byte)]        RNG #2 khac lan 1 -> OK
[6. 1-Wire Reset]                     presence(PPD)=1  short(SD)=0
[8. 1-Wire Search -> ROM ID DS28E50]  ROM ID : 05 d1 43 49 00 00 00 ee   family=0x05  CRC8 OK
KET QUA: DS2477 OK, DS28E50 OK (1 chip)
```

Scan i2c-8 sau khi khởi tạo: `0x11`, `0x12`, **`0x23`**, `0x6f`.

- Lần chạy thứ 2 trở đi dòng General Call báo "khong ACK" là **bình thường** (chip đã ở `0x23`).
- ROM ID mỗi chip khác nhau; chỉ cần `CRC8 OK`.
- `presence(PPD)=0` → chưa gắn DS28E50 trên dây DS_1W.
- Script **chỉ đọc**; chỉ cấu hình 1-Wire master (volatile, mất khi tắt nguồn).

## 4. Xử lý lỗi

| Hiện tượng | Kiểm tra |
|---|---|
| Không có `rzv2h_rspi 12800000.spi: probed` | DTB cũ / chưa có dtsi: `ls /proc/device-tree/soc/spi@12800000/tpm@0` |
| Có `probed` nhưng không có `tpm_tis_spi` | `zcat /proc/config.gz \| grep TCG_TIS_SPI` (nếu có) hoặc kiểm tra `.config` trên server |
| `pinctrl ... already requested` | `cat /sys/kernel/debug/pinctrl/*/pinmux-pins \| grep -i "P9_"` – còn node khác giữ P9_0..3 |
| `transmit/receive timeout N` | Patch SPI chưa áp vào kernel; xem `bitbake -e linux-renesas \| grep ^SRC_URI=` |
| `tpm_tis_spi: probe ... -110 / -19` | Logic analyzer: P9_3 (CS) xuống thấp suốt cả lệnh, P9_2 clock 1 MHz; nguồn 3.3V TPM; RST# P9_5 mức cao |
| `Could not load tcti` | `export TPM2TOOLS_TCTI="device:/dev/tpmrm0"`; có `libtss2-tcti-device` chưa |
| `i2c_scan.py 8` không thấy `0x23` | `i2cdetect -l` có i2c-8 (`11c01000`) không; đo SDA/SCL phía DS2477 (sau TXS0102 U22) |
| `ModuleNotFoundError: ctypes` | thiếu `python3-ctypes` trong rootfs |

## ⚠️ Không chạy

`tpm2_clear`, `tpm2_changeauth`, ghi/xóa NV `0x1c00002`, `0x1c0000a`, `0x1c00016` (EK certificate).
ChipDNA: không gửi Write Memory / Set Page Protection / Compute and Lock Secret / Device Disable.

## 5. Gửi kết quả

Gửi lại 4 file: `/home/root/tpm_test_v2h.log`, `/home/root/tpm_test_v2h_after.log`,
output `python3 chipdna_test.py 8`, và `dmesg > /home/root/dmesg.txt`.
