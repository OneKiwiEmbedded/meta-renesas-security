# TPM 2.0 for OneKiwi SOM RZ/V2H (SDK 5.20, kernel 5.10)
# Works on top of meta-renesas variants that copy their own onekiwi-rzv2h-*.dts
# in do_configure_prepend (NVP6324, imx415, ...): the include is added AFTER
# do_configure and BEFORE do_compile, so it is never overwritten.
FILESEXTRAPATHS_prepend := "${THISDIR}/${PN}:"

SRC_URI_append = " \
    file://tpm.cfg \
    file://onekiwi-rzv2h-tpm.dtsi \
    file://0001-spi-rspi-v2h-fix-PIO-lost-interrupt-and-RX-overrun.patch \
"

TPM_DTS_DIR = "${S}/arch/arm64/boot/dts/renesas"
TPM_DTS_FILES = "onekiwi-rzv2h-4gb.dts onekiwi-rzv2h-8gb.dts"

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
