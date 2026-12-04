# meta-renesas-security – TPM 2.0 + ChipDNA trên OneKiwi SOM RZ/V2H (AI SDK 6.0, scarthgap)

Layer Yocto bật **TPM 2.0** (SEALSQ QVault TPM 183, footprint SLM9670) và chuẩn bị
userspace cho **ChipDNA** (DS2477 + DS28E50) trên SOM RZ/V2H.

| | |
|---|---|
| Yocto | 5.0 **scarthgap** (AI SDK 6.0) |
| Kernel | 6.1.141-cip43, `OneKiwiEmbedded/renesas-rz-linux-4` nhánh `rz-6.1-cip43` |
| Meta board | `OneKiwiEmbedded/renesas-rz-meta-4` (`meta-rz-bsp` + `meta-onekiwi`) |
| Board | `onekiwi-rzv2h-4gb`, `onekiwi-rzv2h-8gb` (16GB: xem mục 8) |
| Trạng thái | Port từ bản SDK 5.20 (dunfell) đã test **13/13** TPM + ChipDNA OK. **Bản 6.0 chưa test trên board.** |

Bản SDK 5.20 (dunfell): nhánh `dunfell` của repo này.

## 1. Phần cứng (schematic `som-rzv2h-fbga1368.pdf`)

**TPM** – SPI:

| Chân TPM | Net schematic | Chân V2H | Dùng như |
|---|---|---|---|
| SCLK | SPI1_MCLK | P9_2 | RSPCKA (RSPI0, func 1) |
| MOSI | SPI1_MOSI | P9_0 | MOSIA (RSPI0, func 1) |
| MISO | SPI1_MISO | P9_1 | MISOA (RSPI0, func 1) |
| CS#  | SPI1_SSL0 | P9_3 | **GPIO chip-select** |
| IRQ# | IRQ6/P96  | P9_6 | chưa dùng (polling) |
| RST# | SPI1_SSL2/P95 | P9_5 | không điều khiển |

**ChipDNA** – I2C: DS2477 (U12) trên **I2C8** (`11c01000`, P0_6 SDA / P0_7 SCL, qua TXS0102 U22),
địa chỉ `0x23`. DS28E50 nằm trên dây 1-Wire của DS2477. DTS board 6.0 đã bật `&i2c8`
(alias `i2c8` → `/dev/i2c-8`), không cần node DT – userspace nói chuyện qua `/dev/i2c-8`.

**Lưu ý:** "SPI1" chỉ là tên net. Nhóm chân "A" thuộc **RSPI0** (`rspi0`, `0x12800000`).
DTS SDK 6.0 gốc gán các chân này cho `&rsci_spi1` (RSCI1 `0x12801000`, controller khác) kèm
`spidev` → sai controller. Layer này tắt `&rsci_spi1` và đặt TPM lên `&rspi0`.
Hệ quả: `spidev` cũ trên `rsci_spi1` sẽ mất.

## 2. Layer làm gì

```
meta-renesas-security/
  conf/layer.conf                         scarthgap, phụ thuộc meta-rz-bsp
  4gb/conf/                               bblayers.conf, local.conf, site.conf, templateconf.cfg – onekiwi-rzv2h-4gb
  8gb/conf/                               bblayers.conf, local.conf, site.conf, templateconf.cfg – onekiwi-rzv2h-8gb
  conf-example/bblayers.conf.tpm          2 dòng thêm vào bblayers.conf (khi dùng conf riêng)
  conf-example/local.conf.tpm             khối nối vào cuối local.conf
  recipes-kernel/linux/
    linux-renesas_6.1.bbappend            tpm.cfg + patch + task do_tpm_dts
    linux-renesas/tpm.cfg                 TCG_TIS_SPI, HW_RANDOM(_TPM), SECURITYFS, I2C_CHARDEV
    linux-renesas/onekiwi-rzv2h-tpm.dtsi  tắt &rsci_spi1, bật &rspi0 + tpm@0 (1 MHz), alias spi0
    linux-renesas/0001-spi-rzv2h-rspi-allow-cs-gpios-and-poll-PIO-transfers.patch
  docs/HUONG_DAN_TEST.md                  test TPM 13 bước + ChipDNA trên board
  test/tpm_test_v2h.sh                    script test TPM
  test/chipdna_test.py, test/i2c_scan.py  script test ChipDNA (python3, chỉ đọc)
```

### Vì sao cần patch driver SPI (`spi-rzv2h-rspi.c`, kernel 6.1)

1. **`cs-gpios` bị bỏ qua**: driver 6.1 không bật `use_gpio_descriptors`. `tpm_tis_spi` giữ CS
   giữa các message (header → wait-state → data, `cs_change = 1`), nhưng SSL native bị nhả mỗi
   khi driver tắt SPE sau mỗi message → TPM mất khung. Patch bật `use_gpio_descriptors = true`,
   CS do GPIO P9_3 điều khiển.
2. **PIO không ổn định** (cùng loại lỗi đã gặp và sửa ở SDK 5.20): driver ghi cả FIFO rồi chờ
   ngắt cạnh SPCEND/SPRF được bật *sau khi* đọc SPSR (mất cạnh → `receive timeout`), và không xóa
   CENDF giữa các vòng FIFO (đọc RX khi data chưa về). Patch chuyển sang **1 word ra / 1 word vào,
   poll SPSR** (timeout 100 ms).

DMA được tắt **chỉ cho `rspi0`** (`/delete-property/ dmas` trong dtsi): khung TPM ≤ 64 byte ở
1 MHz, PIO poll đủ nhanh và chắc chắn. Patch không ảnh hưởng đường DMA của các RSPI khác.

### `do_tpm_dts`

DTS board nằm trong git kernel (không nằm trong meta), nên task `do_tpm_dts` chạy **sau**
`do_configure` và **trước** `do_compile`: copy dtsi vào `arch/arm64/boot/dts/renesas/` rồi nối
`#include "onekiwi-rzv2h-tpm.dtsi"` vào cuối `onekiwi-rzv2h-4gb.dts`, `-8gb.dts` (và `-16gb.dts`
nếu có). Không sửa `meta-renesas` / `meta-onekiwi`.

## 3. Cài trên server build

Thư mục yocto SDK 6.0 (chứa `poky/`, `meta-renesas/`, `meta-openembedded/`, `build/`), ví dụ `~/yocto`:

```bash
cd ~/yocto
# Cách 1: clone (nhánh scarthgap của repo này)
git clone -b scarthgap https://github.com/OneKiwiEmbedded/meta-renesas-security.git
# Cách 2: copy thư mục meta-renesas-security từ máy Windows (WinSCP/scp) vào ~/yocto/

git clone -b scarthgap https://git.yoctoproject.org/meta-security
git -C meta-security checkout 12c1ddce4f839e37fd0de32f51edaf932c039286   # scarthgap lúc port
```

Có cần `meta-security` không?
- **Có**, nếu muốn `tpm2-tools` để chạy 13 bước test.
- **Không** bắt buộc nếu chỉ kiểm tra driver (`dmesg`, `/dev/tpm0`, `/dev/hwrng`) và ChipDNA.
  Khi đó bỏ dòng `meta-tpm` trong bblayers và bỏ các gói `tpm2-*`/`libtss2*` trong local.conf.

### Cách A – dùng conf có sẵn (nhanh nhất)

`4gb/conf` và `8gb/conf` có đủ 4 file như một `build/conf` thật (`bblayers.conf`, `local.conf`,
`site.conf`, `templateconf.cfg`). `bblayers.conf` / `local.conf` = template OneKiwi SDK 6.0
(`meta-onekiwi/conf/templates/onekiwi-rzv2h-*`) **đã gắn sẵn** 2 layer TPM và khối TPM/ChipDNA ở
cuối `local.conf`. Hai bản chỉ khác `MACHINE`.

```bash
cd ~/yocto
mkdir -p build
cp -r meta-renesas-security/4gb/conf build/      # board 4GB
# cp -r meta-renesas-security/8gb/conf build/    # board 8GB
source poky/oe-init-build-env build
```

> Ghi đè `build/conf/local.conf` cũ: nếu trước đó đã sửa gì riêng (DL_DIR, SSTATE_DIR,
> BB_NUMBER_THREADS, camera…) thì backup và chép lại phần đó. Nếu dùng meta khác
> (camera, NVP…) có conf riêng thì dùng **Cách B**.

Cách A xong thì sang mục 4 (Build).

### Cách B – thêm vào conf đang có

#### `build/conf/bblayers.conf`

Thêm 2 dòng vào **cuối** `BBLAYERS` (trước dấu `"` đóng) – nội dung `conf-example/bblayers.conf.tpm`:

```
  ${TOPDIR}/../meta-security/meta-tpm \
  ${TOPDIR}/../meta-renesas-security \
```

`meta-tpm` cần `meta-oe` và `meta-python` – template OneKiwi 6.0 đã có sẵn.

#### `build/conf/local.conf`

Nối `conf-example/local.conf.tpm` vào cuối:

```bash
cat meta-renesas-security/conf-example/local.conf.tpm >> build/conf/local.conf
```

Khối này thêm `DISTRO_FEATURES:append = " tpm2"` (tắt cảnh báo sanity của meta-tpm) và các gói:
`tpm2-tools tpm2-abrmd libtss2 libtss2-mu libtss2-tcti-device openssl-bin i2c-tools python3-core python3-ctypes`.

> Đổi `DISTRO_FEATURES` làm bitbake build lại nhiều gói. Nếu không muốn, bỏ dòng đó và đặt
> `SKIP_META_TPM_SANITY_CHECK = "1"` thay thế – TPM vẫn chạy bình thường.

Đổi board: copy đúng folder `4gb/conf` hoặc `8gb/conf` (`MACHINE` nằm trong cả `site.conf` và
`local.conf`, hai chỗ cùng giá trị).

## 4. Build

```bash
cd ~/yocto
source poky/oe-init-build-env build
bitbake-layers show-layers | grep -E "tpm|security|onekiwi"
bitbake -c cleansstate linux-renesas
bitbake core-image-weston          # hoặc image đang dùng
```

Kiểm tra trước khi flash (`M` = machine đang build):

```bash
M=onekiwi-rzv2h-4gb
# 1. config kernel
CFG=$(find tmp/work -path "*linux-renesas*" -name .config -path "*build*" | head -1)
grep -E "TCG_TIS_SPI|HW_RANDOM_TPM|SPI_RZV2H_RSPI|I2C_CHARDEV" $CFG
# 2. patch + include đã vào
bitbake -e linux-renesas | grep -E "^SRC_URI=" | tr ' ' '\n' | grep -E "tpm|rspi"
# 3. DTB: tpm@0 nằm dưới spi@12800000, có cs-gpios; spi@12801000 disabled
dtc -I dtb -O dts tmp/deploy/images/${M}/${M}.dtb 2>/dev/null | grep -B3 -A10 "tpm@0"
dtc -I dtb -O dts tmp/deploy/images/${M}/${M}.dtb 2>/dev/null | grep -A3 "spi@12801000" | grep status
# 4. rootfs có tpm2-tools
grep -E "tpm2|libtss2-tcti-device|i2c-tools|python3-core" \
    tmp/deploy/images/${M}/core-image-weston-${M}.rootfs.manifest
```

Chỉ đổi kernel/DTB thì chỉ cần thay `Image` + `onekiwi-rzv2h-*.dtb`; muốn có tpm2-tools /
python3 / i2c-tools thì flash lại rootfs.

## 5. Test trên board – nhanh

```sh
dmesg | grep -i tpm              # tpm_tis_spi spi0.0: 2.0 TPM (device-id 0x83, rev-id 2)
readlink -f /sys/bus/spi/devices/spi0.0   # .../12800000.spi/spi_master/spi0/spi0.0
ls -l /dev/tpm0 /dev/tpmrm0
cat /sys/class/misc/hw_random/rng_current # tpm-rng-0
export TPM2TOOLS_TCTI="device:/dev/tpmrm0"
tpm2_getrandom 16 --hex; echo

python3 i2c_scan.py 8            # thấy 0x23 (DS2477)
python3 chipdna_test.py 8        # ROM ID DS2477 + DS28E50, CRC8 OK
```

Test đầy đủ (13 bước TPM + ChipDNA): [docs/HUONG_DAN_TEST.md](docs/HUONG_DAN_TEST.md).

## 6. Xử lý lỗi

| Hiện tượng | Kiểm tra |
|---|---|
| Không có `spi0.0` / không có dòng `tpm_tis_spi` | DTB chưa có node: lệnh `dtc` mục 4; `bitbake -c tpm_dts -f linux-renesas && bitbake linux-renesas` |
| `pinctrl ... pin already requested` | Còn node khác giữ P9_0..3 – `cat /sys/kernel/debug/pinctrl/*/pinmux-pins \| grep -i "P9_"` |
| `transmit/receive timeout N` | Patch chưa được áp (xem SRC_URI mục 4) hoặc TPM không có clock/nguồn |
| `tpm_tis_spi ... -19 / -110` | Logic analyzer: P9_3 (CS) xuống thấp suốt cả lệnh, P9_2 có clock 1 MHz; nguồn 3.3V TPM, RST# (P9_5) mức cao |
| Đọc ra toàn `0xFF` / `0x00` | MISO/MOSI, hoặc mode SPI (TPM dùng mode 0) |
| `Could not load tcti` | Thiếu `libtss2-tcti-device` hoặc chưa `export TPM2TOOLS_TCTI` |
| `do_patch` lỗi ở `0001-spi-rzv2h-rspi-...` | Kernel 6.0 dùng `AUTOREV`; nếu `spi-rzv2h-rspi.c` trong `renesas-rz-linux-4` đã đổi thì cần làm lại patch |
| `i2c_scan.py 8` không thấy `0x23` | DS2477 chỉ trả lời General Call `0x00` sau khi cấp nguồn – script tự làm; nếu vẫn không thấy: `ls /dev/i2c-8`, `i2cdetect -l` |

## ⚠️ Không chạy

`tpm2_clear`, `tpm2_changeauth`, ghi/xóa NV `0x1c00002`, `0x1c0000a`, `0x1c00016` (EK certificate).
ChipDNA: không gửi Write Memory / Set Page Protection / Compute and Lock Secret / Device Disable
(các script ở `test/` chỉ đọc).

## 7. Khác biệt so với bản SDK 5.20 (nhánh `dunfell`)

| | SDK 5.20 (dunfell) | SDK 6.0 (scarthgap) |
|---|---|---|
| Kernel | 5.10.145-cip17 | 6.1.141-cip43 |
| Driver SPI | `spi-rspi-v2h.c` (`CONFIG_SPI_RSPI_V2H`) | `spi-rzv2h-rspi.c` (`CONFIG_SPI_RZV2H_RSPI`) |
| Controller sai trong DTS gốc | `&spi1` (RSPI1 `12800400`) | `&rsci_spi1` (RSCI1 `12801000`) |
| Controller đúng | `&spi0` | `&rspi0` |
| `cs-gpios` | driver có sẵn | **patch** bật `use_gpio_descriptors` |
| DMA | không có | tắt cho `rspi0` trong dtsi |
| tpm2-tools | 4.1.3 | 5.7 (lệnh trong script dùng được cho cả hai) |
| Cú pháp | `_append` | `:append` |

## 8. 16GB

SDK 6.0 hiện **chưa có** machine `onekiwi-rzv2h-16gb` trong `meta-onekiwi` và chưa có
`onekiwi-rzv2h-16gb.dts` trong kernel `rz-6.1-cip43`. Layer đã sẵn: `TPM_DTS_FILES` có
`onekiwi-rzv2h-16gb.dts`, khi DTS 16GB được thêm (cùng SOM, cùng chân P9 / I2C8) thì TPM tự
được include, không cần sửa layer.
