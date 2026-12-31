ARCH:=aarch64
SUBTARGET:=hi9500
CPU_TYPE:=generic
DEVICE_TYPE:=basic
BOARDNAME:=Hi9500 / hib5000_modem_v3

define Target/Description
	Build an unencapsulated Linux 6.12 initramfs and DTB for T511-A
	RAM research. This target has no flash, modem, USB or network driver.
endef
