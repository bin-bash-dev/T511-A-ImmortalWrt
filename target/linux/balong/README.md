# Balong / Hi9500 G1 research target

This target is an independent AP-side source port. It does not reuse the stock
kernel, DTB, modules, libraries, daemons, boot images or modem firmware.

## Deliberately small hardware surface

The initial T511-A DT describes only the following observed resources:

- two Cortex-A73 CPUs, with `maxcpus=1` for the first boot attempt;
- the 711 MiB runtime RAM window at `0x13800000`;
- the static 3 MiB RDR reservation at `0x3e800000` and a dynamically placed
  10 MiB no-map modem-log reservation;
- GIC-400, ARMv8 timer PPI 13/14 and PL011 at `0xe4024000` (SPI 70);
- temporary 100 MHz `uartclk` and 133 MHz `apb_pclk` fixed-clock descriptions.

The timer has no guessed `clock-frequency`: archived DT properties disagree
(28.9 MHz versus 19.2 MHz), so firmware-provided `CNTFRQ_EL0` must be checked.
The fixed UART clocks are a handoff experiment, not a Hi9500 CRG driver.

The G1 kernel forces `earlycon console=ttyAMA0,115200 maxcpus=1 rdinit=/init`
and ignores bootloader arguments and external initrd images. Earlycon uses the
DT `stdout-path`; changing this research policy requires a kernel rebuild.

NAND/FMC, Ethernet/GMAC, USB/DWC3, PCIe, modem control/data paths, DVFS, CPU
idle and watchdog nodes are intentionally absent. There is no network board
configuration because no verified AP-side network device exists yet.

The root compatible currently identifies only the observed SoC. A board vendor
prefix and bindings must be resolved before an upstream board submission.

## Output and non-output

The image rules export raw `Image`, raw `Image` with embedded initramfs, and a
separate `hi9500-t511-a.dtb`. They deliberately define no factory, sysupgrade,
disk, FIT, Android boot or vendor-container image.

No load address is approved by this target. A loader must satisfy the ARM64
Linux 6.12 placement contract (`text_offset=0`) and a complete memory timeline.
Stock `0x13880000` must not be copied from the Linux 4.14 image header.

## Validation boundary

GitHub Actions checks source inputs, the final kernel configuration, decompiled
DTB, ARM64 headers, the embedded cpio and target rootfs. QEMU `virt` then checks
that the same initramfs reaches procd/ubus with a RAM root and no MTD.

Those checks do not validate the Hi9500 boot entry, DDR ownership, real UART
electrical interface, CNTFRQ_EL0, PSCI/SMC implementation, watchdog handoff or
any DMA peripheral. Cold-boot and 5G zero-blob requirements remain unsatisfied.
