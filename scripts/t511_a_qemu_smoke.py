#!/usr/bin/env python3
"""Boot the G1 initramfs on QEMU virt; this is not a Hi9500 hardware test."""

import argparse
import os
from pathlib import Path
import selectors
import subprocess
import time

ROOT = Path(__file__).resolve().parents[1]


def marker_seen(output, marker):
    return any(line.strip() == marker for line in output.splitlines())


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("image", type=Path)
    parser.add_argument("--log", type=Path, default=ROOT / "audit/qemu-virt-smoke.log")
    args = parser.parse_args()
    image = args.image.resolve()
    log_path = args.log if args.log.is_absolute() else ROOT / args.log
    log_path.parent.mkdir(parents=True, exist_ok=True)
    command = [
        "qemu-system-aarch64",
        "-machine", "virt,gic-version=2",
        "-cpu", "cortex-a72",
        "-smp", "2",
        "-m", "256M",
        "-kernel", str(image),
        "-nic", "none",
        "-monitor", "none",
        "-display", "none",
        "-serial", "stdio",
        "-no-reboot",
    ]
    process = subprocess.Popen(
        command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT, bufsize=0,
    )
    selector = selectors.DefaultSelector()
    selector.register(process.stdout, selectors.EVENT_READ)
    output = bytearray()
    entered = False
    commands_sent = False
    passed = False
    stdout_eof = False
    deadline = time.monotonic() + 150
    marker_commands = (
        "\n"
        "printf '__%s__\\n' 'T511_A_G1_BEGIN'\n"
        "uname -a\n"
        "cat /proc/cmdline\n"
        "cat /sys/devices/system/cpu/online\n"
        "test \"$(cat /sys/devices/system/cpu/online)\" = 0 && printf '__%s__\\n' 'SINGLE_CPU'\n"
        "pidof procd && printf '__%s__\\n' 'PROCD_OK'\n"
        "ubus list && printf '__%s__\\n' 'UBUS_OK'\n"
        "mount | grep ' on / type tmpfs ' && printf '__%s__\\n' 'RAM_ROOT'\n"
        "test ! -e /proc/mtd && printf '__%s__\\n' 'NO_MTD'\n"
        "printf '__%s__\\n' 'T511_A_G1_PASS'\n"
    ).encode()
    try:
        while time.monotonic() < deadline:
            if process.poll() is not None and not selector.select(timeout=0):
                break
            for key, _ in selector.select(timeout=0.25):
                chunk = os.read(key.fileobj.fileno(), 65536)
                if not chunk:
                    stdout_eof = True
                    break
                output.extend(chunk)
                print(chunk.decode("utf-8", errors="replace"), end="", flush=True)
            if stdout_eof:
                break
            recent = bytes(output[-16384:])
            if not entered and b"Please press Enter to activate this console" in recent:
                process.stdin.write(b"\n")
                process.stdin.flush()
                entered = True
            if entered and not commands_sent and b"root@" in recent and recent.rstrip().endswith(b"#"):
                process.stdin.write(marker_commands)
                process.stdin.flush()
                commands_sent = True
            required = (b"__PROCD_OK__", b"__UBUS_OK__", b"__RAM_ROOT__", b"__NO_MTD__", b"__SINGLE_CPU__", b"__T511_A_G1_PASS__")
            if all(marker_seen(output, marker) for marker in required):
                passed = True
                break
        if passed:
            process.stdin.write(b"poweroff -f\n")
            process.stdin.flush()
            try:
                process.wait(timeout=8)
            except subprocess.TimeoutExpired:
                process.terminate()
                process.wait(timeout=5)
        else:
            process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=5)
    finally:
        selector.close()
        log_path.write_bytes(output)
        if process.poll() is None:
            process.kill()
            process.wait(timeout=5)

    required = (b"__PROCD_OK__", b"__UBUS_OK__", b"__RAM_ROOT__", b"__NO_MTD__", b"__SINGLE_CPU__", b"__T511_A_G1_PASS__")
    missing = [marker.decode() for marker in required if not marker_seen(output, marker)]
    expected_cmdline = b"earlycon console=ttyAMA0,115200 maxcpus=1 rdinit=/init"
    earlycon_enabled = b"earlycon: pl11 at MMIO" in output and b"bootconsole [pl11] enabled" in output
    passed = not missing and marker_seen(output, expected_cmdline) and earlycon_enabled and b"skip_initramfs" not in output
    if not marker_seen(output, expected_cmdline):
        missing.append("exact forced /proc/cmdline")
    if not earlycon_enabled:
        missing.append("DT-selected PL011 earlycon")
    print(f"QEMU virt smoke: {'PASS' if passed else 'FAIL'}; missing={missing}")
    print("This result does not validate Hi9500 registers, clocks, PSCI, watchdog or boot entry.")
    if not passed:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
