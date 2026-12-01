# meta-renesas-security – TPM 2.0 trên OneKiwi SOM RZ/V2H (SDK 5.20, dunfell)

Layer Yocto bật TPM 2.0 (SEALSQ QVault TPM 183, footprint SLM9670) trên SOM RZ/V2H.
Yocto 3.1 dunfell, kernel `OneKiwiEmbedded/renesas-rz-linux` nhánh `sdk-v5.20-rzv2h-5.10-cip17`
(5.10.145-cip17). Đã test trên board: **13/13 bước đạt** – xem [docs/REPORT_TPM_V2H_5.2.md](docs/REPORT_TPM_V2H_5.2.md).

## 1. Phần cứng (schematic `som-rzv2h-fbga1368.pdf`)

| Chân TPM | Net schematic | Chân V2H | Dùng như |
|---|---|---|---|
| SCLK | SPI1_MCLK | P9_2 | RSPCKA (RSPI0, func 1) |
| MOSI | SPI1_MOSI | P9_0 | MOSIA (RSPI0, func 1) |
| MISO | SPI1_MISO | P9_1 | MISOA (RSPI0, func 1) |
| CS#  | SPI1_SSL0 | P9_3 | **GPIO chip-select** |
| IRQ# | IRQ6/P96  | P9_6 | chưa dùng (polling) |
| RST# | SPI1_SSL2/P95 | P9_5 | không điều khiển |

**Lưu ý:** "SPI1" chỉ là tên net. Nhóm chân "A" thuộc **RSPI0** (`spi0`, `0x12800000`).
DTS gốc bật `&spi1` (RSPI1, `0x12800400`) → test spidev ra `receive timeout / -110`.
Layer này tắt `&spi1` và đặt TPM lên `&spi0`. Hệ quả: `/dev/spidev0.0` cũ sẽ mất.

Driver `spi-rspi-v2h.c` (5.10) có `use_gpio_descriptors = true` → `cs-gpios` dùng được.

## 2. Nội dung layer

```
meta-renesas-security/
  conf/layer.conf                         dunfell, phụ thuộc rz-common
  conf-example/local.conf.tpm             đoạn nối vào build/conf/local.conf
  recipes-kernel/linux/
    linux-renesas_%.bbappend              thêm tpm.cfg + patch + task do_tpm_dts
    linux-renesas/tpm.cfg                 TCG_TIS_SPI, HW_RANDOM_TPM, SECURITYFS, I2C_CHARDEV
    linux-renesas/onekiwi-rzv2h-tpm.dtsi  tắt &spi1, bật &spi0 + tpm@0 (1 MHz)
    linux-renesas/0001-spi-rspi-v2h-fix-PIO-lost-interrupt-and-RX-overrun.patch
  docs/REPORT_TPM_V2H_5.2.md              báo cáo test 13 bước
  test/tpm_test_v2h.sh                    script test TPM 13 bước trên board
  test/chipdna_test.py                    test ChipDNA DS2477 + DS28E50 (python3, chỉ đọc)
  test/i2c_scan.py                        quét I2C (có General Call cho DS2477)
  test/logs/                              log test gốc
```

**Patch driver SPI (bắt buộc):** `spi-rspi-v2h.c` (5.10) ở chế độ PIO bị mất ngắt RX
(đọc SPSR rồi mới bật SPRIE → race, lỗi ngẫu nhiên `receive timeout`, treo 10 s) và tràn
RX FIFO khi không có DMA. Patch chuyển sang poll SPSR bằng `readw_poll_timeout` và xen kẽ
TX/RX từng word. DTS không phải nguyên nhân – thiếu patch thì TPM probe lỗi/chập chờn.

`do_tpm_dts` chạy **sau** `do_configure` (sau khi meta NVP/imx415 copy DTS của nó vào
kernel) và **trước** `do_compile`: copy dtsi rồi nối `#include` vào cuối
`onekiwi-rzv2h-4gb.dts` và `onekiwi-rzv2h-8gb.dts`. Không sửa `meta-renesas`.

## 3. Cài trên server build

Thư mục yocto (chứa `poky/`, `meta-renesas/`, `build/`), ví dụ `~/yocto`:

```bash
cd ~/yocto
git clone -b dunfell https://github.com/OneKiwiEmbedded/meta-renesas-security.git
git clone -b dunfell https://git.yoctoproject.org/meta-security
git -C meta-security checkout eb631c12be585d18beddbb41f6035772b2cb17d5   # commit đã test
```

Có cần `meta-security` không?
- **Có**, nếu muốn `tpm2-tools` để chạy 13 bước test.
- **Không** bắt buộc nếu chỉ kiểm tra driver (`dmesg`, `/dev/tpm0`, `/dev/hwrng`).

`build/conf/bblayers.conf` – thêm 2 dòng vào cuối `BBLAYERS`:

```
  ${TOPDIR}/../meta-security/meta-tpm \
  ${TOPDIR}/../meta-renesas-security \
```

`meta-tpm` (dunfell) cần `meta-oe`, `meta-python`; nếu bitbake báo thiếu
`networking-layer` thì thêm `${TOPDIR}/../meta-openembedded/meta-networking \`.

`build/conf/local.conf` – nối nội dung `conf-example/local.conf.tpm` vào cuối:

```bash
cat meta-renesas-security/conf-example/local.conf.tpm >> build/conf/local.conf
```

## 4. Build

```bash
source poky/oe-init-build-env build
bitbake-layers show-layers | grep -E "tpm|security|onekiwi"
bitbake -c cleansstate linux-renesas
bitbake core-image-weston          # hoặc image đang dùng
```

Kiểm tra trước khi flash:

```bash
M=onekiwi-rzv2h-4gb
grep -E "TCG_TIS_SPI|HW_RANDOM_TPM|SPI_RSPI_V2H" tmp/work/${M}-poky-linux/linux-renesas/*/build/.config
dtc -I dtb -O dts tmp/deploy/images/${M}/${M}.dtb 2>/dev/null | grep -B2 -A8 "tpm@0"
#   phải nằm dưới spi@12800000, có cs-gpios; spi@12800400 status = "disabled"
grep tpm2 tmp/deploy/images/${M}/core-image-weston-${M}.manifest
```

Chỉ đổi kernel/DTB thì chỉ cần thay `Image` + `onekiwi-rzv2h-4gb.dtb`;
muốn có tpm2-tools thì flash lại rootfs.

## 5. Test trên board

Bước nhanh:

```sh
readlink -f /sys/bus/spi/devices/spi0.0        # .../12800000.spi/...
dmesg | grep -i tpm                            # tpm_tis_spi spi0.0: 2.0 TPM (device-id 0x83, rev-id 2)
ls -l /dev/tpm0 /dev/tpmrm0
cat /sys/class/misc/hw_random/rng_current      # tpm-rng-0
export TPM2TOOLS_TCTI="device:/dev/tpmrm0"
tpm2_getrandom 16 --hex; echo
```

Test đầy đủ 13 bước: copy `test/tpm_test_v2h.sh` lên board

```sh
sh tpm_test_v2h.sh          # bước 1..11, 12A, 13 -> /home/root/tpm_test_v2h.log
reboot
sh tpm_test_v2h.sh after    # bước 12B + dọn dẹp -> /home/root/tpm_test_v2h_after.log
```

Kết quả mong đợi: [docs/REPORT_TPM_V2H_5.2.md](docs/REPORT_TPM_V2H_5.2.md), log mẫu trong `test/logs/`.

### ChipDNA (DS2477 + DS28E50) – python

DS2477 (U12) nằm trên **I2C8** (`11c01000`, P0_6/P0_7, qua TXS0102 U22). Sau khi
cấp nguồn, DS2477 chỉ trả lời địa chỉ General Call `0x00`; phải gửi lệnh Read Status
(`0xAA`) một lần thì nó mới chuyển sang `0x23` – vì vậy `i2cdetect` thường **không thấy**
chip. Hai script dưới tự làm bước này:

```sh
python3 i2c_scan.py 8          # quét i2c-8, thấy 0x23
python3 chipdna_test.py 8      # đọc status, ROM ID DS2477 và DS28E50 (chỉ đọc)
```

Kết quả mẫu (`test/logs/chipdna_v2h.log`): DS2477 ROM `20 17 6b 16 00 00 00 61`,
DS28E50 ROM `05 d1 43 49 00 00 00 ee`, CRC8 OK. Script viết cho V2L (mặc định bus 3)
nên trên V2H **phải truyền số bus 8**.

## 6. Xử lý lỗi

| Hiện tượng | Kiểm tra |
|---|---|
| Không có `spi0.0` | DTB chưa có node: xem lệnh `dtc` ở mục 4; `bitbake -c tpm_dts -f linux-renesas` |
| `pinctrl ... pin already requested` | Còn node khác giữ P9_0..3 – `cat /sys/kernel/debug/pinctrl/*/pinmux-pins \| grep "P9_"` |
| `receive timeout` ngẫu nhiên | Patch `0001-spi-rspi-v2h-...` chưa được áp – xem `bitbake -e linux-renesas \| grep ^SRC_URI=` |
| `tpm_tis_spi ... -19 / timeout` | Logic analyzer: P9_3 (CS) có xuống thấp, P9_2 có clock 1 MHz; nguồn 3.3V TPM, RST# (P9_5) mức cao |
| Đọc ra toàn `0xFF` | MISO/MOSI hoặc mode SPI (TPM dùng mode 0) |
| `Could not load tcti` | Thiếu `libtss2-tcti-device` hoặc chưa export `TPM2TOOLS_TCTI` |

## ⚠️ Không chạy

`tpm2_clear`, `tpm2_changeauth`, ghi/xóa NV `0x1c00002`, `0x1c0000a`, `0x1c00016` (EK certificate).

## 7. SDK 6.0 (scarthgap, kernel 6.1) – chưa làm

Khác biệt cần đổi khi port (sẽ là nhánh `scarthgap`):
- `meta-security` nhánh **scarthgap**, cú pháp `:append` / `:prepend`, `LAYERSERIES_COMPAT = "scarthgap"`.
- DTS 6.0 bật `&rsci_spi1` (RSCI1) với cùng chân → cũng sai. Driver `spi-rzv2h-rspi.c` (6.1)
  **không** có `use_gpio_descriptors` → `cs-gpios` bị bỏ qua. Hai hướng:
  `&rsci_spi6` (P9 func RSCI6, driver `spi-rsci.c` có hỗ trợ cs-gpios) hoặc `&rspi0` + patch 1 dòng driver.
