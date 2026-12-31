# SPDX-License-Identifier: GPL-2.0-only

include $(TOPDIR)/rules.mk
include $(INCLUDE_DIR)/image.mk

define Build/export-dtb
	cp $(KDIR)/image-$(firstword $(DEVICE_DTS)).dtb $@
endef

define Device/Default
  PROFILES := Default
  KERNEL_NAME := Image
  KERNEL := kernel-bin
  KERNEL_INITRAMFS := kernel-bin
  KERNEL_INSTALL := 1
  DEVICE_DTS_DIR = $$(DTS_DIR)/hisilicon
  FILESYSTEMS :=
  IMAGES :=
  SUPPORTED_DEVICES :=
endef

define Device/zwp_t511-a
  DEVICE_VENDOR := ZWP
  DEVICE_MODEL := T511-A
  DEVICE_VARIANT := G1 RAM-only research
  DEVICE_DTS := hi9500-t511-a
  ARTIFACTS := hi9500-t511-a.dtb
  ARTIFACT/hi9500-t511-a.dtb := export-dtb
  DEFAULT := 1
endef
TARGET_DEVICES += zwp_t511-a

# Artifacts have no rootfs image, but the generic artifact rule expects this aggregate.
.PHONY: zwp_t511-a-images
zwp_t511-a-images:

$(eval $(call BuildImage))
