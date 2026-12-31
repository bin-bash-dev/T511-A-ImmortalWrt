#!/usr/bin/env python3
"""Source and artifact assertions for the T511-A G1 RAM-only milestone."""

import argparse
import gzip
import hashlib
import json
import os
from pathlib import Path
import re
import struct
import subprocess
import sys
import zlib

ROOT = Path(__file__).resolve().parents[1]
BASE_COMMIT = "4fc16f2985a358bd43bb522e43f05395fcbd6ed5"
BASE_TREE = "5b31f417bd31dce9e38e3794b8ee50a92defcf3e"
TARGET = ROOT / "target/linux/balong"


class Audit:
    def __init__(self):
        self.checks = []

    def require(self, condition, name, detail=""):
        passed = bool(condition)
        self.checks.append({"name": name, "passed": passed, "detail": str(detail)})
        return passed

    def finish(self, mode, output, extra=None):
        failures = [check for check in self.checks if not check["passed"]]
        report = {
            "mode": mode,
            "status": "failed" if failures else "passed",
            "checks": self.checks,
            "hardware_boot_tested": False,
            "flash_images_generated": False,
            "modem_supported": False,
        }
        if extra:
            report.update(extra)
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        for check in self.checks:
            print(f"{'PASS' if check['passed'] else 'FAIL'}: {check['name']}: {check['detail']}")
        print(f"G1 {mode} audit: {len(self.checks) - len(failures)}/{len(self.checks)} checks passed")
        if failures:
            raise SystemExit(1)


def run_git(*args, check=True):
    return subprocess.run(
        ["git", "-C", str(ROOT), *args],
        check=check, text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
    )


def source_audit(audit):
    expected = [
        TARGET / "Makefile",
        TARGET / "hi9500/target.mk",
        TARGET / "hi9500/config-6.12",
        TARGET / "image/Makefile",
        TARGET / "patches-6.12/900-arm64-dts-hi9500-add-t511-a.patch",
        TARGET / "files-6.12/arch/arm64/boot/dts/hisilicon/hi9500.dtsi",
        TARGET / "files-6.12/arch/arm64/boot/dts/hisilicon/hi9500-hib5000-modem-v3.dtsi",
        TARGET / "files-6.12/arch/arm64/boot/dts/hisilicon/hi9500-t511-a.dts",
    ]
    for path in expected:
        audit.require(path.is_file(), f"source file {path.relative_to(ROOT)}")

    binary_suffixes = {
        ".a", ".bin", ".cpio", ".dtb", ".dtbo", ".elf", ".fit",
        ".gz", ".img", ".itb", ".ko", ".o", ".so", ".xz", ".zst",
    }
    for path in TARGET.rglob("*"):
        if path.is_dir():
            continue
        rel = path.relative_to(ROOT)
        audit.require(not path.is_symlink(), f"not a symlink: {rel}")
        audit.require(path.suffix.lower() not in binary_suffixes, f"not a binary input: {rel}")
        try:
            path.read_text(encoding="utf-8")
            decodable = True
        except UnicodeDecodeError:
            decodable = False
        audit.require(decodable, f"UTF-8 source input: {rel}")

    image_makefile = (TARGET / "image/Makefile").read_text(encoding="utf-8")
    for forbidden in ("factory", "sysupgrade", "append-metadata", "append-rootfs"):
        audit.require(forbidden not in image_makefile, f"no {forbidden} image rule")

    dts_dir = TARGET / "files-6.12/arch/arm64/boot/dts/hisilicon"
    dts_text = "\n".join(path.read_text(encoding="utf-8") for path in dts_dir.glob("*.dts*"))
    for forbidden in ("root=/dev/mtd", "skip_initramfs", "maxcpus=2"):
        audit.require(forbidden not in dts_text, f"stock boot argument excluded: {forbidden}")
    audit.require('stdout-path = "serial0:115200n8"' in dts_text, "DT stdout-path selects PL011 earlycon")
    audit.require("bootargs" not in dts_text, "DT has no second boot-argument source")

    seed = (ROOT / ".github/configs/t511-a-g1.config").read_text(encoding="utf-8")
    for token in ("CONFIG_KERNEL_DEVTMPFS=y", "CONFIG_KERNEL_DEVTMPFS_MOUNT=y", "CONFIG_TARGET_INITRAMFS_FORCE=y"):
        audit.require(token in seed, f"top-level seed contains {token}")
    target_config = (TARGET / "hi9500/config-6.12").read_text(encoding="utf-8")
    expected_cmdline = 'CONFIG_CMDLINE="earlycon console=ttyAMA0,115200 maxcpus=1 rdinit=/init"'
    for token in (expected_cmdline, "CONFIG_CMDLINE_FORCE=y"):
        audit.require(token in target_config, f"INITRAMFS_FORCE dependency present: {token}")

    feeds = (ROOT / "feeds.conf.default").read_text(encoding="utf-8").splitlines()
    pinned = [line for line in feeds if line.startswith("src-git ") and re.search(r"\^[0-9a-f]{40}(?:\s|$)", line)]
    audit.require(len(pinned) == 5, "all five feeds pinned to commits", len(pinned))
    try:
        roots = run_git("rev-list", "--max-parents=0", "HEAD").stdout.splitlines()
        audit.require(len(roots) == 1, "single self-contained snapshot root", roots)
        if len(roots) == 1:
            root_tree = run_git("rev-parse", f"{roots[0]}^{{tree}}").stdout.strip()
            audit.require(root_tree == BASE_TREE, "snapshot root matches release tree", root_tree)
            message = run_git("show", "-s", "--format=%B", roots[0]).stdout
            audit.require(BASE_COMMIT in message, "snapshot root records release commit", BASE_COMMIT)
    except (subprocess.CalledProcessError, FileNotFoundError) as exc:
        audit.require(False, "release snapshot is verifiable", exc)


def one_path(pattern, description, audit):
    paths = [path for path in ROOT.glob(pattern) if path.is_file()]
    audit.require(len(paths) == 1, f"unique {description}", [str(path) for path in paths])
    return paths[0] if len(paths) == 1 else None


def one_dir(pattern, description, audit):
    paths = [path for path in ROOT.glob(pattern) if path.is_dir()]
    audit.require(len(paths) == 1, f"unique {description}", [str(path) for path in paths])
    return paths[0] if len(paths) == 1 else None


def sha256(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def read_config(path):
    values = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        match = re.match(r"(CONFIG_[A-Za-z0-9_]+)=(.*)$", line)
        if match:
            values[match.group(1)] = match.group(2)
            continue
        match = re.match(r"# (CONFIG_[A-Za-z0-9_]+) is not set$", line)
        if match:
            values[match.group(1)] = "n"
    return values


def node_block(text, name):
    match = re.search(rf"(?m)^\s*(?:[A-Za-z_][A-Za-z0-9_]*:\s*)?{re.escape(name)}\s*\{{", text)
    if not match:
        return None
    opening = text.index("{", match.start())
    depth = 0
    for index in range(opening, len(text)):
        if text[index] == "{":
            depth += 1
        elif text[index] == "}":
            depth -= 1
            if depth == 0:
                return text[match.start():index + 1]
    return None


def property_cells(block, name):
    match = re.search(rf"(?m)^\s*{re.escape(name)}\s*=\s*(.*?);", block, re.S)
    if not match:
        return None
    groups = re.findall(r"<([^>]*)>", match.group(1))
    if not groups:
        return None
    return [int(token, 0) for group in groups for token in group.split()]


def property_string(block, name):
    match = re.search(rf"(?m)^\s*{re.escape(name)}\s*=\s*\"([^\"]*)\";", block)
    return match.group(1) if match else None


def audit_dtb(audit, dtb, output_dir):
    result = subprocess.run(
        ["dtc", "-I", "dtb", "-O", "dts", "-o", "-", str(dtb)],
        text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=True,
    )
    text = result.stdout
    (output_dir / "hi9500-t511-a.decompiled.dts").write_text(text, encoding="utf-8")
    nodes = {name: node_block(text, name) for name in (
        "memory@13800000", "reserved-memory", "rdr@3e800000", "mdmlog",
        "interrupt-controller@e6f11000", "timer", "uart@e4024000", "chosen",
        "uart-clock", "apb-clock", "cpu@0", "cpu@1", "psci",
    )}
    for name, block in nodes.items():
        audit.require(block is not None, f"DT node present: {name}")
    property_expectations = [
        ("memory@13800000", "reg", [0x13800000, 0x2C700000]),
        ("rdr@3e800000", "reg", [0x3E800000, 0x300000]),
        ("mdmlog", "size", [0xA00000]),
        ("mdmlog", "alignment", [0x1000]),
        ("interrupt-controller@e6f11000", "reg", [0xE6F11000, 0x1000, 0xE6F12000, 0x2000]),
        ("timer", "interrupts", [1, 13, 4, 1, 14, 4]),
        ("uart@e4024000", "interrupts", [0, 70, 4]),
        ("uart@e4024000", "reg", [0xE4024000, 0x1000]),
        ("uart@e4024000", "arm,primecell-periphid", [0x41011]),
        ("uart-clock", "clock-frequency", [100000000]),
        ("apb-clock", "clock-frequency", [133000000]),
    ]
    for node, prop, expected in property_expectations:
        block = nodes[node]
        actual = property_cells(block, prop) if block else None
        audit.require(actual == expected, f"DT {node}/{prop}", actual)

    for node in ("rdr@3e800000", "mdmlog"):
        block = nodes[node]
        audit.require(block and re.search(r"(?m)^\s*no-map;", block), f"DT {node}/no-map")
    audit.require(nodes["mdmlog"] and property_cells(nodes["mdmlog"], "reg") is None, "mdmlog has no invented address")
    timer = nodes["timer"]
    audit.require(timer and "clock-frequency" not in timer, "timer rate comes from CNTFRQ_EL0")
    chosen = nodes["chosen"]
    bootargs = property_string(chosen, "bootargs") if chosen else None
    audit.require(chosen and bootargs is None, "DT bootargs absent under forced kernel command line", bootargs)
    audit.require(property_string(chosen, "stdout-path") == "serial0:115200n8" if chosen else False, "PL011 stdout path")
    for forbidden in ("balong-fmc", "nandflash", "gmac", "dwc3", "mloader", "rnic", "espe", "watchdog"):
        audit.require(forbidden not in text.lower(), f"unsupported hardware absent from DTB: {forbidden}")
    return text


def audit_image(audit, path):
    data = path.read_bytes()
    audit.require(len(data) >= 64, f"ARM64 header size: {path.name}", len(data))
    if len(data) < 64:
        return None
    text_offset, image_size, flags = struct.unpack_from("<QQQ", data, 8)
    magic = data[56:60]
    audit.require(magic == b"ARMd", f"ARM64 Image magic: {path.name}", magic)
    audit.require(text_offset == 0, f"Linux 6.12 text_offset is zero: {path.name}", hex(text_offset))
    audit.require(0 < len(data) <= image_size, f"Image size fits declared footprint: {path.name}", f"file={len(data)} footprint={image_size}")
    audit.require(image_size < 0x2B000000, f"footprint can fit before known rdr reservation: {path.name}", hex(image_size))
    return {
        "path": str(path.relative_to(ROOT)),
        "file_size": len(data),
        "text_offset": text_offset,
        "memory_footprint": image_size,
        "flags": flags,
        "sha256": sha256(path),
        "load_address_approved": False,
    }


def audit_cpio(audit, kernel_dir, output_dir, config):
    archive = kernel_dir / "usr/initramfs_data.cpio"
    packed = kernel_dir / "usr/initramfs_inc_data"
    audit.require(archive.is_file(), "uncompressed embedded initramfs archive exists", archive)
    audit.require(packed.is_file(), "packed embedded initramfs exists", packed)
    if not archive.is_file() or not packed.is_file():
        return
    cpio_data = archive.read_bytes()
    packed_data = packed.read_bytes()
    audit.require(config.get("CONFIG_INITRAMFS_COMPRESSION_GZIP") == "y", "embedded initramfs uses gzip")
    audit.require(packed_data.startswith(b"\x1f\x8b"), "packed initramfs has gzip magic")
    try:
        unpacked = gzip.decompress(packed_data)
        audit.require(unpacked == cpio_data, "packed initramfs decompresses to the audited cpio")
    except (gzip.BadGzipFile, EOFError, zlib.error) as exc:
        audit.require(False, "packed initramfs is valid gzip", exc)
    result = subprocess.run(["cpio", "-it"], input=cpio_data, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=True)
    listing = result.stdout.decode("utf-8", errors="strict")
    (output_dir / "initramfs-files.txt").write_text(listing, encoding="utf-8")
    names = {line.strip().removeprefix("./") for line in listing.splitlines() if line.strip()}
    for name in ("init", "sbin/init", "sbin/procd", "sbin/ubusd", "bin/ubus", "sbin/uci"):
        audit.require(name in names, f"initramfs contains {name}")
    audit.require(not any(name.endswith(".ko") for name in names), "no kernel modules packaged in G1 initramfs")
    audit.require(not any(name.startswith("lib/firmware/") for name in names), "no firmware files packaged in G1 initramfs")
    audit.require(not any(name.endswith((".dtb", ".dtbo", ".bin")) for name in names), "no opaque binary images packaged in G1 initramfs")


def artifact_audit(audit, output_dir):
    kernel = one_path("bin/targets/balong/hi9500/*zwp_t511-a-kernel.bin", "raw Image", audit)
    initramfs = one_path("bin/targets/balong/hi9500/*zwp_t511-a-initramfs-kernel.bin", "initramfs Image", audit)
    dtb = one_path("bin/targets/balong/hi9500/*zwp_t511-a-*.dtb", "exported DTB", audit)
    kernel_dir = one_dir("build_dir/target-*/linux-balong_hi9500/linux-*", "prepared Linux tree", audit)
    root_dir = one_dir("build_dir/target-*/root-balong", "target rootfs", audit)
    artifacts = {}
    if kernel:
        artifacts["kernel"] = audit_image(audit, kernel)
    if initramfs:
        artifacts["initramfs_kernel"] = audit_image(audit, initramfs)
    if kernel and initramfs:
        audit.require(initramfs.stat().st_size > kernel.stat().st_size, "initramfs is embedded in the larger Image")
    if dtb:
        artifacts["dtb"] = {"path": str(dtb.relative_to(ROOT)), "sha256": sha256(dtb)}
        audit_dtb(audit, dtb, output_dir)
    if kernel_dir:
        config_path = kernel_dir / ".config"
        audit.require(config_path.is_file(), "final kernel .config exists")
        config = read_config(config_path)
        for key in (
            "CONFIG_ARM64", "CONFIG_ARM64_4K_PAGES", "CONFIG_ARM_AMBA",
            "CONFIG_ARM64_VA_BITS_39", "CONFIG_ARM64_PA_BITS_48", "CONFIG_CPU_LITTLE_ENDIAN",
            "CONFIG_ARM_ARCH_TIMER", "CONFIG_ARM_GIC", "CONFIG_ARM_PSCI_FW",
            "CONFIG_COMMON_CLK", "CONFIG_DEVTMPFS",
            "CONFIG_DEVTMPFS_MOUNT", "CONFIG_SERIAL_AMBA_PL011",
            "CONFIG_SERIAL_AMBA_PL011_CONSOLE", "CONFIG_BLK_DEV_INITRD",
            "CONFIG_CMDLINE_FORCE", "CONFIG_INITRAMFS_FORCE", "CONFIG_SERIAL_EARLYCON",
            "CONFIG_OF_EARLY_FLATTREE",
        ):
            audit.require(config.get(key) == "y", f"final kernel {key}=y", config.get(key))
        for key in (
            "CONFIG_ACPI", "CONFIG_ARCH_HISI", "CONFIG_BALONG_WATCHDOG",
            "CONFIG_CPU_FREQ", "CONFIG_CPU_IDLE", "CONFIG_HIBERNATION",
            "CONFIG_ICC_BALONG", "CONFIG_MTD", "CONFIG_PCI", "CONFIG_STMMAC_ETH",
            "CONFIG_SUSPEND", "CONFIG_USB", "CONFIG_USB_DWC3",
        ):
            audit.require(config.get(key, "n") == "n", f"final kernel {key} disabled", config.get(key))
        audit.require(config.get("CONFIG_EXTRA_FIRMWARE") == '""', "no built-in extra firmware", config.get("CONFIG_EXTRA_FIRMWARE"))
        audit.require(config.get("CONFIG_ARM64_VA_BITS") == "39", "final kernel ARM64_VA_BITS=39", config.get("CONFIG_ARM64_VA_BITS"))
        audit.require(config.get("CONFIG_ARM64_PA_BITS") == "48", "final kernel ARM64_PA_BITS=48", config.get("CONFIG_ARM64_PA_BITS"))
        audit.require(config.get("CONFIG_PAGE_SHIFT") == "12", "final kernel PAGE_SHIFT=12", config.get("CONFIG_PAGE_SHIFT"))
        expected_cmdline = '"earlycon console=ttyAMA0,115200 maxcpus=1 rdinit=/init"'
        audit.require(config.get("CONFIG_CMDLINE") == expected_cmdline, "complete forced research command line", config.get("CONFIG_CMDLINE"))
        audit.require(config.get("CONFIG_CMDLINE_FROM_BOOTLOADER", "n") == "n", "bootloader command line is not inherited")
        audit.require(config.get("CONFIG_CMDLINE_EXTEND", "n") == "n", "ARM64 does not rely on CMDLINE_EXTEND")
        fixed_clock = kernel_dir / "drivers/clk/clk-fixed-rate.o"
        audit.require(fixed_clock.is_file(), "fixed-rate clock driver object built", fixed_clock)
        audit.require(bool(config.get("CONFIG_INITRAMFS_SOURCE")) and config.get("CONFIG_INITRAMFS_SOURCE") != '""', "initramfs source recorded", config.get("CONFIG_INITRAMFS_SOURCE"))
        (output_dir / "final-kernel.config").write_text(config_path.read_text(encoding="utf-8"), encoding="utf-8")
        audit_cpio(audit, kernel_dir, output_dir, config)
    if root_dir:
        modules = [path for path in root_dir.rglob("*.ko") if path.is_file()]
        firmware_root = root_dir / "lib/firmware"
        firmware = [path for path in firmware_root.rglob("*") if path.is_file()] if firmware_root.exists() else []
        audit.require(not modules, "target rootfs has no packaged .ko files", [str(path.relative_to(root_dir)) for path in modules])
        audit.require(not firmware, "target rootfs has no firmware files", [str(path.relative_to(root_dir)) for path in firmware])
        manifest_lines = []
        for path in sorted(p for p in root_dir.rglob("*") if p.is_file() and not p.is_symlink()):
            manifest_lines.append(f"{sha256(path)}  {path.relative_to(root_dir).as_posix()}")
        (output_dir / "rootfs-manifest.txt").write_text("\n".join(manifest_lines) + "\n", encoding="utf-8")
        artifacts["rootfs_regular_files"] = len(manifest_lines)
    return artifacts


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=("source", "artifacts"))
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    output = args.output or ROOT / f"audit/g1-{args.mode}-audit.json"
    if not output.is_absolute():
        output = ROOT / output
    audit = Audit()
    extra = None
    if args.mode == "source":
        source_audit(audit)
    else:
        extra = {"artifacts": artifact_audit(audit, output.parent)}
    audit.finish(args.mode, output, extra)


if __name__ == "__main__":
    main()
