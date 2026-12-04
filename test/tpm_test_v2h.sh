#!/bin/sh
# TPM 2.0 test - OneKiwi SOM RZ/V2H (AI SDK 6.0, kernel 6.1) - same 13 steps as SDK 5.20
#
# Usage on board:
#   sh tpm_test_v2h.sh            -> steps 1..11, 12A (persist key), 13
#   reboot
#   sh tpm_test_v2h.sh after      -> step 12B (check key after reboot) + cleanup
# Log: /home/root/tpm_test_v2h.log (part 1), /home/root/tpm_test_v2h_after.log (part 2)
#
# Safe: never runs tpm2_clear / tpm2_changeauth, never writes EK cert NV 0x1c000xx.
# Only touches: NV 0x1500016 (created+deleted), PCR 16 (debug, reset), handle 0x81000001.

export TPM2TOOLS_TCTI="device:/dev/tpmrm0"
W=/home/root/tpmtest
mkdir -p $W && cd $W || exit 1

step() { echo; echo "================ $* ================"; }
run()  { echo "\$ $*"; sh -c "$*"; echo "rc=$?"; }

if [ "$1" = "after" ]; then
    exec > /home/root/tpm_test_v2h_after.log 2>&1
    date; uname -a
    step "12B. Persistent key after reboot"
    run 'tpm2_getcap handles-persistent'
    run 'tpm2_readpublic -c 0x81000001 -f pem -o after.pem'
    run 'sha256sum /home/root/persist_before.pem after.pem'
    step "12C. Cleanup"
    run 'tpm2_evictcontrol -C o -c 0x81000001'
    run 'rm -f /home/root/persist_before.pem'
    run 'tpm2_getcap handles-persistent'
    run 'cd ~ && rm -rf /home/root/tpmtest'
    echo; echo "ALL DONE"
    exit 0
fi

exec > /home/root/tpm_test_v2h.log 2>&1
date; uname -a
which openssl tpm2_getrandom

step "1. Driver"
run 'dmesg | grep -i -E "tpm|rspi|12800000"'
run 'readlink -f /sys/bus/spi/devices/spi0.0'
run 'ls /sys/bus/spi/drivers/tpm_tis_spi/'
run 'cat /sys/kernel/debug/pinctrl/*/pinmux-pins 2>/dev/null | grep -E "P9_[0-3]|pin 7[2-5] "'

step "2. Device node + version"
run 'ls -l /dev/tpm0 /dev/tpmrm0'
run 'cat /sys/class/tpm/tpm0/tpm_version_major'

step "3. Chip info"
run 'tpm2_getcap properties-fixed | grep -A3 -E "TPM2_PT_FAMILY_INDICATOR|TPM2_PT_REVISION|TPM2_PT_MANUFACTURER|TPM2_PT_VENDOR_STRING_1|TPM2_PT_VENDOR_STRING_2|TPM2_PT_FIRMWARE_VERSION_1|TPM2_PT_YEAR|TPM2_PT_DAY_OF_YEAR"'

step "4. RNG"
run 'cat /sys/class/misc/hw_random/rng_current'
run 'head -c 16 /dev/hwrng | od -An -tx1'
run 'tpm2_getrandom 16 --hex; echo'

step "5. EK certificates (read only)"
run 'tpm2_nvreadpublic | grep "^0x1c"'
for p in "rsa 0x1c00002" "ecc 0x1c0000a" "p384 0x1c00016"; do
    set -- $p
    run "tpm2_nvread -C o -o ek_$1.der $2"
    run "openssl x509 -inform DER -in ek_$1.der -noout -subject -issuer -dates"
done

step "6. EK public key == certificate"
for t in ecc rsa; do
    run "tpm2_createek -c ek_$t.ctx -G $t -u ek_$t.pem -f pem"
    run "openssl x509 -inform DER -in ek_$t.der -noout -pubkey > cert_$t.pem"
    A=$(openssl pkey -pubin -in ek_$t.pem -outform DER | sha256sum | cut -d" " -f1)
    B=$(openssl pkey -pubin -in cert_$t.pem -outform DER | sha256sum | cut -d" " -f1)
    echo "chip $t: $A"; echo "cert $t: $B"
    [ -n "$A" ] && [ "$A" = "$B" ] && echo "MATCH $t" || echo "MISMATCH $t"
    run 'tpm2_flushcontext -t'
done

step "7. Create key, sign, verify"
run 'tpm2_createprimary -C o -g sha256 -G ecc -c primary.ctx'
run 'tpm2_create -C primary.ctx -G rsa -u key.pub -r key.priv'
run 'tpm2_load -C primary.ctx -u key.pub -r key.priv -c key.ctx'
echo "test message" > msg.txt
run 'tpm2_sign -c key.ctx -g sha256 -o sig.bin msg.txt'
run 'tpm2_verifysignature -c key.ctx -g sha256 -s sig.bin -m msg.txt'
run 'tpm2_flushcontext -t'

step "8. Seal / unseal"
echo "secret" > secret.txt
run 'tpm2_create -C primary.ctx -u seal.pub -r seal.priv -i secret.txt'
run 'tpm2_load -C primary.ctx -u seal.pub -r seal.priv -c seal.ctx'
run 'tpm2_unseal -c seal.ctx'
run 'tpm2_flushcontext -t'

step "9. NV write / read (index 0x1500016)"
tpm2_nvundefine -C o 0x1500016 >/dev/null 2>&1
run 'tpm2_nvdefine -C o -s 32 -a "ownerread|ownerwrite" 0x1500016'
echo -n "onekiwi-nv-test" > nv.txt
run 'tpm2_nvwrite -C o -i nv.txt 0x1500016'
run 'tpm2_nvread -C o -s 15 0x1500016; echo'
run 'tpm2_nvundefine -C o 0x1500016'

step "10. PCR-bound seal (PCR 16)"
run 'tpm2_pcrreset 16'
run 'tpm2_pcrextend 16:sha256=$(echo -n fw-v1 | sha256sum | cut -d" " -f1)'
run 'tpm2_pcrread sha256:16'
run 'tpm2_createprimary -C o -c p.ctx'
run 'tpm2_createpolicy --policy-pcr -l sha256:16 -L pcr.policy'
echo -n bimat > s.txt
run 'tpm2_create -C p.ctx -L pcr.policy -i s.txt -u s.pub -r s.priv'
run 'tpm2_load -C p.ctx -u s.pub -r s.priv -c s.ctx'
run 'tpm2_unseal -c s.ctx -p pcr:sha256:16; echo'
echo "--- change PCR 16, unseal must FAIL ---"
run 'tpm2_pcrextend 16:sha256=$(echo -n hack | sha256sum | cut -d" " -f1)'
run 'tpm2_unseal -c s.ctx -p pcr:sha256:16; echo'
run 'tpm2_pcrreset 16'
run 'tpm2_flushcontext -t'

step "11. RSA encrypt/decrypt + hash"
echo -n "hello tpm" > m.txt
run 'tpm2_create -C p.ctx -G rsa2048 -u k.pub -r k.priv'
run 'tpm2_load -C p.ctx -u k.pub -r k.priv -c k.ctx'
run 'tpm2_rsaencrypt -c k.ctx -o m.enc m.txt'
run 'tpm2_rsadecrypt -c k.ctx -o m.dec m.enc'
run 'cat m.dec; echo'
run 'tpm2_hash -g sha256 -o h.bin m.txt'
run 'od -An -tx1 h.bin | tr -d " \n"; echo'
run 'sha256sum m.txt'
run 'tpm2_flushcontext -t'

step "12A. Persist key 0x81000001 (check after reboot)"
run 'tpm2_getcap handles-persistent'
if tpm2_getcap handles-persistent | grep -q 0x81000001; then
    echo "0x81000001 ALREADY EXISTS - not touched, step 12 skipped"
else
    run 'tpm2_createprimary -C o -G ecc -c prim.ctx'
    run 'tpm2_evictcontrol -C o -c prim.ctx 0x81000001'
    run 'tpm2_getcap handles-persistent'
    run 'tpm2_readpublic -c 0x81000001 -f pem -o /home/root/persist_before.pem'
    run 'tpm2_flushcontext -t'
fi

step "13. Stress 1000x tpm2_getrandom"
S=$(date +%s)
i=0; while [ $i -lt 1000 ]; do
    tpm2_getrandom 32 >/dev/null 2>&1 || { echo "FAIL at $i"; break; }
    i=$((i+1))
done
echo "done $i/1000 in $(( $(date +%s) - S )) s"

echo; echo "PART 1 DONE - now: reboot, then: sh tpm_test_v2h.sh after"
