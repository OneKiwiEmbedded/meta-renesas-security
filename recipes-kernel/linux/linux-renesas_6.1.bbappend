# TPM 2.0 for OneKiwi SOM RZ/V2H (AI SDK 6.0, kernel 6.1.141-cip43)
#
# - tpm.cfg      : TPM TIS SPI driver, TPM hwrng, i2c-dev (ChipDNA)
# - 0001 patch   : spi-rzv2h-rspi: allow cs-gpios + robust polled PIO
# - do_tpm_dts   : include onekiwi-rzv2h-tpm.dtsi at the end of the board DTS
#                  (TPM on RSPI0, P9_0..2 + GPIO CS P9_3)
#
# The board DTS come from the kernel git (renesas-rz-linux-4, rz-6.1-cip43),
# so the include is added in ${S} after do_configure and before do_compile.
FILESEXTRAPATHS:prepend := "${THISDIR}/${PN}:"

SRC_URI:append = " \
    file://tpm.cfg \
    file://onekiwi-rzv2h-tpm.dtsi \
    file://0001-spi-rzv2h-rspi-allow-cs-gpios-and-poll-PIO-transfers.patch \
"

TPM_DTS_DIR = "${S}/arch/arm64/boot/dts/renesas"
# 16GB: no OneKiwi 16GB DTS/machine in SDK 6.0 yet; it is picked up
# automatically as soon as onekiwi-rzv2h-16gb.dts exists in the kernel.
TPM_DTS_FILES = "onekiwi-rzv2h-4gb.dts onekiwi-rzv2h-8gb.dts onekiwi-rzv2h-16gb.dts"

do_tpm_dts() {
    install -m 0644 ${WORKDIR}/onekiwi-rzv2h-tpm.dtsi ${TPM_DTS_DIR}/onekiwi-rzv2h-tpm.dtsi
    for f in ${TPM_DTS_FILES}; do
        dts=${TPM_DTS_DIR}/$f
        [ -f $dts ] || continue
        if ! grep -q 'onekiwi-rzv2h-tpm.dtsi' $dts; then
            printf '\n#include "onekiwi-rzv2h-tpm.dtsi"\n' >> $dts
        fi
        bbnote "TPM: onekiwi-rzv2h-tpm.dtsi included in $f"
    done
}
addtask tpm_dts after do_configure before do_compile
do_tpm_dts[dirs] = "${S}"
