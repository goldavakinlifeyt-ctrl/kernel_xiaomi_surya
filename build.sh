#!/bin/bash
SECONDS=0
set -eo pipefail

# Set kernel path
KERNEL_PATH="out/arch/arm64/boot"

# Set kernel file
OBJ="${KERNEL_PATH}/Image"
GZIP="${KERNEL_PATH}/Image.gz"

# Set dts file
DTB="${KERNEL_PATH}/dtb.img"
DTBO="${KERNEL_PATH}/dtbo.img"

# Set date kernel
if [[ -n "${GITHUB_ACTIONS:-}" ]]; then
	DATE="$2"
else
	DATE="$(TZ=Asia/Jakarta date +%Y%m%d%H%M)"
fi

# Set defconfig path
DEFCONFIG="arch/arm64/configs/surya_defconfig"

# Set kernel name
KERNEL_NAME="Gold-Avakin-Kernel-$1-$DATE.zip"

# Simple sed function
set_cfg() {
	local key="$1"; local val="$2"
	if [ "$val" = "y" ]; then sed -i "s/^# $key is not set/$key=y/; s/^$key=.*/$key=y/" "$DEFCONFIG"
	else sed -i "s/^$key=.*/# $key is not set/" "$DEFCONFIG"; fi
}

# Setup Root
case "$1" in
        KSU)
                set_cfg CONFIG_KSU y
                rm -rf drivers/kernelsu KernelSU-Next
                sed -i '/kernelsu/d; /KernelSU/d' drivers/Kconfig drivers/Makefile
                git clone --depth=1 -b legacy-susfs-v2 https://github.com/sidex15/KernelSU-Next.git KernelSU-Next
                ln -sf ../KernelSU-Next/kernel drivers/kernelsu
                grep -q 'drivers/kernelsu/Kconfig' drivers/Kconfig || sed -i '/^endmenu$/i source "drivers/kernelsu/Kconfig"' drivers/Kconfig
                grep -q 'CONFIG_KSU' drivers/Makefile || echo 'obj-$(CONFIG_KSU) += kernelsu/' >> drivers/Makefile
                rm -rf /tmp/nongki
                git clone --depth=1 https://github.com/JackA1ltman/NonGKI_Kernel_Build_2nd.git /tmp/nongki
                patch -p1 -N --forward < /tmp/nongki/Patches/Patch/susfs_patch_to_4.14.patch || true
                python3 scripts/patch_susfs.py
                curl -LSs "https://raw.githubusercontent.com/JackA1ltman/NonGKI_Kernel_Build_2nd/mainline/Patches/syscall_hook_patches.sh" | bash
                if [ -f KernelSU-Next/kernel/sulog/event.c ]; then
                        sed -i 's/KERNEL_VERSION(4, 19, 0)/KERNEL_VERSION(4, 14, 0)/g' KernelSU-Next/kernel/sulog/event.c
                fi
                if [ -f KernelSU-Next/kernel/supercall/supercall.c ]; then
                        sed -i 's/susfs_add_try_umount(arg);/\/\* deprecated in SUSFS v2.4.0 \*\//g' KernelSU-Next/kernel/supercall/supercall.c
                fi
                if [ -f KernelSU-Next/kernel/hook/setuid_hook.c ]; then
                        sed -i 's/susfs_try_umount(new_uid);/\/\* deprecated in SUSFS v2.4.0 \*\//g' KernelSU-Next/kernel/hook/setuid_hook.c
                fi
                if [ -f KernelSU-Next/uapi/supercall.h ]; then
                        sed -i 's/KERNEL_SU_UAPI_VERSION = 4;/KERNEL_SU_UAPI_VERSION = 5;/g' KernelSU-Next/uapi/supercall.h
                fi
                python3 - << 'PYEOF'
from pathlib import Path
import re
for f in ["fs/exec.c", "fs/open.c", "fs/read_write.c", "fs/stat.c", "drivers/input/input.c", "kernel/reboot.c", "kernel/sys.c"]:
    p = Path(f)
    if p.exists():
        t = p.read_text()
        t = re.sub(r'CONFIG_KSU_(MANUAL|SYSCALL)_HOOKS?', 'CONFIG_KSU', t)
        if f == "fs/open.c" and "ksu_handle_faccessat" in t:
            decl = "\n#ifdef CONFIG_KSU\nextern int ksu_handle_faccessat(int *dfd, const char __user **filename_user, int *mode, int *flags);\n#endif\n"
            t = t.replace("long do_faccessat(", decl + "long do_faccessat(", 1)
        p.write_text(t)
PYEOF
                ;;
        NoKSU)
                set_cfg CONFIG_KSU n ;;
        *) echo "Unknown root: $1"; exit 1 ;;
esac

# Kernel Compiler
function KERNEL_COMPILE() {
	# Set environment variables
	export USE_CCACHE=1
	export KBUILD_BUILD_HOST=GoldPatch
	export KBUILD_BUILD_USER=GoldAvakin

	# Create output directory and do a clean build
	rm -rf out anykernel && mkdir -p out

	# Download clang if not present
	if [[ ! -d clang ]]; then mkdir -p clang
		wget https://github.com/Impqxr/aosp_clang_ci/releases/download/13289611/clang-13289611-linux-x86.tar.xz -O clang.tar.gz
		tar -xf clang.tar.gz -C clang && if [ -d clang/clang-* ]; then mv clang/clang-*/* clang; fi && rm -rf clang.tar.gz
	fi

	# Add clang bin directory to PATH
	export PATH="${PWD}/clang/bin:$PATH"

	# Make the config
	make O=out ARCH=arm64 surya_defconfig

	# Build the kernel with clang
	make -j$(nproc --all) O=out ARCH=arm64 CC=clang LD=ld.lld AS=llvm-as AR=llvm-ar NM=llvm-nm OBJCOPY=llvm-objcopy OBJDUMP=llvm-objdump STRIP=llvm-strip CROSS_COMPILE=aarch64-linux-gnu- CROSS_COMPILE_COMPAT=arm-linux-gnueabi- LLVM=1 LLVM_IAS=1
}

# Kernel Results
function KERNEL_RESULT() {
	# Run compiler
	KERNEL_COMPILE

	# Check if build is successful
	if [ ! -f "$OBJ" ] || [ ! -f "$GZIP" ] || [ ! -f "$DTB" ] || [ ! -f "$DTBO" ]; then
		exit 1
	fi

	# Create anykernel
	rm -rf anykernel
	git clone https://github.com/kylieeXD/AK3-Surya.git -b staging anykernel
        rm -f anykernel/banner* anykernel/*.png anykernel/*.jpg 2>/dev/null || true
        cat << 'BANNER' > anykernel/banner
================================================
          Gold Avakin Kernel (surya)
     Developer : GoldAvakin
     GitHub    : goldavakinlifeyt-ctrl
     Root      : KernelSU-Next (Manual Hook)
     Support   : MIUI/HyperOS & AOSP (A11-A17)
================================================
BANNER
        sed -i 's/kernel.string=.*/kernel.string=Gold Avakin Kernel by GoldAvakin/' anykernel/anykernel.sh

	# Copying image
	cp "$DTB" "anykernel/kernels/"
	cp "$DTBO" "anykernel/kernels/"
	cp "$GZIP" "anykernel/kernels/"

	# Created zip kernel
	cd anykernel && zip -r9 "$2" *

	# Add kernel to artifact
	if [[ -n "${GITHUB_ACTIONS:-}" ]]; then
		cp "$2" "$3"
	else
		RESPONSE=$(curl -s -F "file=@$2" "https://store1.gofile.io/contents/uploadfile" || curl -s -F "file=@$2" "https://store2.gofile.io/contents/uploadfile")
		echo -e "\nDownload link: $(echo "$RESPONSE" | grep -oP '"downloadPage":"\K[^"]+')"
	fi

	# Back to kernel root
	cd - >/dev/null
}

# Run all function
rm -rf compile.log
KERNEL_RESULT "$1" "$KERNEL_NAME" "$3" | tee compile.log

# Done bang
echo -e "Completed in $((SECONDS / 60)) minute(s) and $((SECONDS % 60)) second(s) !\n"
git restore "$DEFCONFIG"
