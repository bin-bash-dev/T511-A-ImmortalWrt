# SPDX-License-Identifier: GPL-2.0-only

include $(TOPDIR)/rules.mk

BOARD:=balong
BOARDNAME:=HiSilicon Balong (research)
FEATURES:=fpu gpio ramdisk
SUBTARGETS:=hi9500

KERNEL_PATCHVER:=6.12

define Target/Description
	Build source-only RAM research images for HiSilicon Balong SoCs.
endef

include $(INCLUDE_DIR)/target.mk

DEFAULT_PACKAGES += -mtd -block-mount -default-settings-chn \
		    -kmod-nf-nathelper -luci

KERNELNAME:=Image dtbs

$(eval $(call BuildTarget))
