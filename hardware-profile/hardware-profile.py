#!/usr/bin/env python3
"""Kiln plan plugin: hardware-profile

Injects coherent OEM hardware identity into a Kiln Plan v2:
- SMBIOS Type 0 / 1 / 2 / 3 (with kiln-qemu chassis-type) / 4 / 11 / 17
- ACPI OEM header alignment (x-oem-id, x-oem-table-id, kiln-qemu x-oem-creator-id,
  x-fwcfg-acpi=off, x-acpi-waet=off), optional ICH9-LPC.enable_tco=off, and optional assets/ .aml tables
- Dynamic OVMF UEFI firmware identity via standard QEMU -fw_cfg (opt/org.kiln/*)
- PCI global subsystem ID (kiln-qemu x-pci-subvendor-id / x-pci-subdevice-id) and
  per-device PCI ID overrides (Root Ports, xHCI, NVMe, NICs, the q35 chipset, any
  device by its ID in the plan)
- NVMe controller model, firmware-version, SubNQN (nvme-subsys + nvme-ns), and
  SATA/CD-ROM model & serial overrides
- Optional CPU flags (kvm=off, hypervisor=off, strip_hyperv)
- Optional AMD virtualization inside the guest: an AMD IOMMU, SVM ASID count
- Built-in deterministic single-VM coherence & marker audit

100% deterministic (SHA-256 derived from seed + explicit config; no random/clock/network).
Python 3 standard library only.
"""

import hashlib
import json
import os
import re
import sys

# ---------------------------------------------------------------------------
# Reference hardware catalog (deterministic, CPU-architecture & chassis coherent)
#
# The seed picks from these lists: adding, removing or reordering entries gives
# existing VMs another computer.
# ---------------------------------------------------------------------------

OEM_TEMPLATES = {
    "lenovo-legion": {
        "label": "Lenovo Legion",
        "oem_id": "LENOVO",
        "bios_vendor": "LENOVO",
        "bios_releases": [
            {"version": "LPCN59WW", "release": "1.59", "date": "11/25/2024", "table_id": "LPCN59WW", "creator_id": "LPCN", "battery_asset": "battery-lenovo-LPCN59WW.aml"},
            {"version": "LPCN56WW", "release": "1.56", "date": "09/14/2024", "table_id": "LPCN56WW", "creator_id": "LPCN", "battery_asset": "battery-lenovo-LPCN56WW.aml"},
            {"version": "LPCN52WW", "release": "1.52", "date": "06/18/2024", "table_id": "LPCN52WW", "creator_id": "LPCN", "battery_asset": "battery-lenovo-LPCN52WW.aml"},
            {"version": "LPCN61WW", "release": "1.61", "date": "01/15/2025", "table_id": "LPCN61WW", "creator_id": "LPCN", "battery_asset": "battery-lenovo-LPCN61WW.aml"},
        ],
        "sys_mfr": "LENOVO",
        "amd_models": [
            {"prod": "82WM", "ver": "Legion R9000P ARX8", "family": "Legion R9000P ARX8", "sku": "LENOVO_MT_82WM_BU_idea_FM_Legion R9000P ARX8"},
            {"prod": "82WS", "ver": "Legion Pro 5 16ARX8", "family": "Legion Pro 5 16ARX8", "sku": "LENOVO_MT_82WS_BU_idea_FM_Legion Pro 5 16ARX8"},
            {"prod": "82YQ", "ver": "Legion Pro 7 16ARX8H", "family": "Legion Pro 7 16ARX8H", "sku": "LENOVO_MT_82YQ_BU_idea_FM_Legion Pro 7 16ARX8H"},
        ],
        "intel_models": [
            {"prod": "82WK", "ver": "Legion Pro 5 16IRX8", "family": "Legion Pro 5 16IRX8", "sku": "LENOVO_MT_82WK_BU_idea_FM_Legion Pro 5 16IRX8"},
            {"prod": "83DF", "ver": "Legion Y9000P IRX9", "family": "Legion Y9000P IRX9", "sku": "LENOVO_MT_83DF_BU_idea_FM_Legion Y9000P IRX9"},
        ],
        "board_mfr": "LENOVO",
        "amd_boards": ["LNVNB161216", "LNVNB161218"],
        "intel_boards": ["LNVNB161216", "LNVNB161220"],
        "board_ver": "SDK0T76479 WIN",
        "chassis_type": 10,
        "subvendor_id": "0x17aa",
        "subdevice_ids": ["0x380d", "0x3812", "0x3820"],
        "mac_ouis": ["50:7b:9d", "c8:5b:76", "98:fa:9b", "68:05:ca"],
        "oem_strings": ["Lenovo", "Legion"],
        "battery_asset": "battery-lenovo-LPCN61WW.aml",
        "serial_style": "lenovo",
    },
    "asus-rog": {
        "label": "ASUS ROG",
        "oem_id": "ALASKA",
        "bios_vendor": "American Megatrends Inc.",
        "bios_releases": [
            {"version": "3057", "release": "5.27", "date": "10/16/2024", "table_id": "A M I ", "creator_id": "AMI "},
            {"version": "2613", "release": "5.27", "date": "08/22/2024", "table_id": "A M I ", "creator_id": "AMI "},
            {"version": "3208", "release": "5.27", "date": "01/18/2025", "table_id": "A M I ", "creator_id": "AMI "},
        ],
        "sys_mfr": "ASUS",
        "amd_models": [
            {"prod": "System Product Name", "ver": "System Version", "family": "ROG STRIX", "sku": "SKU-ROG-B650E"},
            {"prod": "System Product Name", "ver": "System Version", "family": "ROG STRIX", "sku": "SKU-ROG-X670E"},
        ],
        "intel_models": [
            {"prod": "System Product Name", "ver": "System Version", "family": "ROG STRIX", "sku": "SKU-ROG-Z790"},
        ],
        "board_mfr": "ASUSTeK COMPUTER INC.",
        "amd_boards": ["ROG STRIX B650E-F GAMING WIFI", "ROG STRIX X670E-A GAMING WIFI", "TUF GAMING B650-PLUS WIFI"],
        "intel_boards": ["ROG STRIX Z790-F GAMING WIFI", "TUF GAMING Z790-PLUS WIFI"],
        "board_ver": "Rev 1.xx",
        "chassis_type": 3,
        "subvendor_id": "0x1043",
        "subdevice_ids": ["0x8877", "0x8882", "0x8899"],
        "mac_ouis": ["3c:7c:3f", "04:d4:c4", "b0:6e:bf", "68:05:ca"],
        "oem_strings": ["Default string", "ASUSTeK"],
        "battery_asset": "battery-asus.aml",
        "serial_style": "asus",
    },
    "msi-mpg": {
        "label": "MSI",
        "oem_id": "ALASKA",
        "bios_vendor": "American Megatrends International, LLC.",
        "bios_releases": [
            {"version": "1.J0", "release": "5.27", "date": "09/28/2024", "table_id": "A M I ", "creator_id": "AMI "},
            {"version": "1.K0", "release": "5.27", "date": "11/12/2024", "table_id": "A M I ", "creator_id": "AMI "},
            {"version": "1.L0", "release": "5.27", "date": "01/20/2025", "table_id": "A M I ", "creator_id": "AMI "},
        ],
        "sys_mfr": "Micro-Star International Co., Ltd.",
        "amd_models": [
            {"prod": "MS-7D75", "ver": "1.0", "family": "MAG Series", "sku": "7D75.10"},
            {"prod": "MS-7D70", "ver": "1.0", "family": "MPG Series", "sku": "7D70.20"},
        ],
        "intel_models": [
            {"prod": "MS-7D91", "ver": "1.0", "family": "MAG Series", "sku": "7D91.10"},
        ],
        "board_mfr": "Micro-Star International Co., Ltd.",
        "amd_boards": ["MAG B650 TOMAHAWK WIFI (MS-7D75)", "MPG X670E CARBON WIFI (MS-7D70)"],
        "intel_boards": ["MAG Z790 TOMAHAWK WIFI (MS-7D91)"],
        "board_ver": "1.0",
        "chassis_type": 3,
        "subvendor_id": "0x1462",
        "subdevice_ids": ["0x7d75", "0x7d70", "0x7d91"],
        "mac_ouis": ["00:e0:4c", "68:05:ca", "d8:cb:8a", "00:1b:21"],
        "oem_strings": ["Default string", "MSI"],
        "battery_asset": "battery-msi.aml",
        "serial_style": "msi",
    },
    "gigabyte-aorus": {
        "label": "GIGABYTE AORUS",
        "oem_id": "ALASKA",
        "bios_vendor": "American Megatrends International, LLC.",
        "bios_releases": [
            {"version": "F31", "release": "5.27", "date": "08/15/2024", "table_id": "A M I ", "creator_id": "AMI "},
            {"version": "F32b", "release": "5.27", "date": "10/30/2024", "table_id": "A M I ", "creator_id": "AMI "},
            {"version": "F33", "release": "5.27", "date": "01/08/2025", "table_id": "A M I ", "creator_id": "AMI "},
        ],
        "sys_mfr": "Gigabyte Technology Co., Ltd.",
        "amd_models": [
            {"prod": "X670 AORUS ELITE AX", "ver": "Default string", "family": "AORUS", "sku": "GBT-X670-AE"},
            {"prod": "B650 AORUS PRO AX", "ver": "Default string", "family": "AORUS", "sku": "GBT-B650-AP"},
        ],
        "intel_models": [
            {"prod": "Z790 AORUS MASTER", "ver": "Default string", "family": "AORUS", "sku": "GBT-Z790-AM"},
        ],
        "board_mfr": "Gigabyte Technology Co., Ltd.",
        "amd_boards": ["X670 AORUS ELITE AX", "B650 AORUS PRO AX"],
        "intel_boards": ["Z790 AORUS MASTER"],
        "board_ver": "x.x",
        "chassis_type": 3,
        "subvendor_id": "0x1458",
        "subdevice_ids": ["0x5000", "0x5001", "0xd000"],
        "mac_ouis": ["18:c0:4d", "74:d4:35", "68:05:ca", "00:1b:21"],
        "oem_strings": ["Default string", "GIGABYTE"],
        "battery_asset": "battery-gigabyte.aml",
        "serial_style": "gigabyte",
    },
    "dell-xps": {
        "label": "Dell Alienware",
        "oem_id": "DELL",
        "bios_vendor": "Dell Inc.",
        "bios_releases": [
            {"version": "1.18.0", "release": "1.18", "date": "10/08/2024", "table_id": "CBX3", "creator_id": "ASL "},
            {"version": "1.20.0", "release": "1.20", "date": "12/19/2024", "table_id": "CBX3", "creator_id": "ASL "},
            {"version": "1.21.0", "release": "1.21", "date": "02/03/2025", "table_id": "CBX3", "creator_id": "ASL "},
        ],
        "sys_mfr": "Alienware",
        "amd_models": [
            {"prod": "Alienware m16 R1 AMD", "ver": "1.0", "family": "Alienware", "sku": "0C4D"},
            {"prod": "Alienware m18 R1 AMD", "ver": "1.0", "family": "Alienware", "sku": "0C4E"},
        ],
        "intel_models": [
            {"prod": "Alienware m16 R2", "ver": "1.0", "family": "Alienware", "sku": "0C74"},
            {"prod": "XPS 15 9530", "ver": "1.0", "family": "XPS", "sku": "0B92"},
        ],
        "board_mfr": "Alienware",
        "amd_boards": ["0X8R2K", "0F7K9P"],
        "intel_boards": ["0N4P7V", "0T9H3M"],
        "board_ver": "A00",
        "chassis_type": 10,
        "subvendor_id": "0x1028",
        "subdevice_ids": ["0x0c4d", "0x0c4e", "0x0c74"],
        "mac_ouis": ["a4:bf:01", "68:05:ca", "f8:b1:56", "00:1b:21"],
        "oem_strings": ["Dell System", "1[0C4D]"],
        "battery_asset": "battery-dell.aml",
        "serial_style": "dell",
    },
}

PRESET_ORDER = ["lenovo-legion", "asus-rog", "msi-mpg", "gigabyte-aorus", "dell-xps"]

# `brands` in plugin.toml: what `[identity] brand` may say -> the preset it stands for
BRAND_PRESETS = {
    "lenovo": "lenovo-legion",
    "asus": "asus-rog",
    "msi": "msi-mpg",
    "gigabyte": "gigabyte-aorus",
    "dell": "dell-xps",
}

NVME_PROFILES = [
    {"model": "SAMSUNG MZVL2512HCJQ-00B00", "fw": "GXA7601Q", "vendor_id": "0x144d", "device_id": "0xa80a", "nqn_vendor": "samsung", "ser_prefix": "S64G", "ser_len": 15},
    {"model": "Samsung SSD 990 PRO 1TB", "fw": "4B2QJXD7", "vendor_id": "0x144d", "device_id": "0xa80c", "nqn_vendor": "samsung", "ser_prefix": "S73V", "ser_len": 15},
    {"model": "WD_BLACK SN850X 1000GB", "fw": "620361WD", "vendor_id": "0x15b7", "device_id": "0x5030", "nqn_vendor": "wdc", "ser_prefix": "2341", "ser_len": 12},
    {"model": "SK hynix Platinum P41 1TB", "fw": "51060A20", "vendor_id": "0x1c5c", "device_id": "0x1959", "nqn_vendor": "skhynix", "ser_prefix": "CY3N", "ser_len": 16},
    {"model": "KIOXIA-EXCERIA PRO SSD", "fw": "ECFA13.3", "vendor_id": "0x1e0f", "device_id": "0x000f", "nqn_vendor": "kioxia", "ser_prefix": "93PA", "ser_len": 12},
    {"model": "CT1000P5PSSD8", "fw": "P7CR403", "vendor_id": "0xc0a9", "device_id": "0x540a", "nqn_vendor": "micron", "ser_prefix": "2318E", "ser_len": 12},
]

SATA_PROFILES = [
    {"model": "Samsung SSD 870 EVO 1TB", "ser_prefix": "S626", "ser_len": 15},
    {"model": "WDC WDS100T2B0A-00SM50", "ser_prefix": "2140", "ser_len": 12},
    {"model": "CT1000MX500SSD1", "ser_prefix": "2248", "ser_len": 12},
]

LAPTOP_MEM_BY_TIER = {
    "8g": [
        {"mfr": "Samsung", "part": "M425R1GB4BB0-CQK", "speed": 4800},
        {"mfr": "SK Hynix", "part": "HMCG66MEBSA092N", "speed": 4800},
        {"mfr": "Micron Technology", "part": "MTC4C10163S1SC48BA1", "speed": 4800},
        {"mfr": "Samsung", "part": "M425R1GB4PB0-CWM", "speed": 5600},
    ],
    "16g": [
        {"mfr": "Samsung", "part": "M425R2GA3BB0-CQK", "speed": 4800},
        {"mfr": "Samsung", "part": "M425R2GA3BB0-CWM", "speed": 5600},
        {"mfr": "SK Hynix", "part": "HMCG78AGBSA095N", "speed": 5600},
        {"mfr": "Micron Technology", "part": "MTC8C1084S1SC48BA1", "speed": 4800},
    ],
    "32g": [
        {"mfr": "Samsung", "part": "M425R4GA3BB0-CQK", "speed": 4800},
        {"mfr": "Samsung", "part": "M425R4GA3PB0-CWM", "speed": 5600},
        {"mfr": "SK Hynix", "part": "HMCG88AGBSA095N", "speed": 5600},
    ],
}

DESKTOP_MEM_BY_TIER = {
    "8g": [
        {"mfr": "Samsung", "part": "M323R1GB4BB0-CQK", "speed": 4800},
        {"mfr": "SK Hynix", "part": "HMCG66AEBUA081N", "speed": 4800},
        {"mfr": "Crucial Technology", "part": "CT8G48C40U5.M4A1", "speed": 4800},
    ],
    "16g": [
        {"mfr": "Samsung", "part": "M323R2GA3BB0-CQK", "speed": 4800},
        {"mfr": "SK Hynix", "part": "HMCG78AEBUA081N", "speed": 5600},
        {"mfr": "Kingston", "part": "KF560C36-16", "speed": 6000},
        {"mfr": "Crucial Technology", "part": "CT16G56C46U5.M8G1", "speed": 5600},
    ],
    "32g": [
        {"mfr": "Samsung", "part": "M323R4GA3BB0-CQK", "speed": 4800},
        {"mfr": "SK Hynix", "part": "HMCG88AEBUA081N", "speed": 5600},
        {"mfr": "Corsair", "part": "CMK32GX5M2B5600C36", "speed": 5600},
    ],
}

AMD_LAPTOP_CPU_PROFILES = [
    {"socket": "FP7r2", "mfr": "Advanced Micro Devices, Inc.", "version": "AMD Ryzen 9 7945HX with Radeon Graphics", "max_speed": 5400, "cur_speed": 2500, "family": 107},
    {"socket": "FP7r2", "mfr": "Advanced Micro Devices, Inc.", "version": "AMD Ryzen 7 7745HX with Radeon Graphics", "max_speed": 5100, "cur_speed": 3600, "family": 107},
]

AMD_DESKTOP_CPU_PROFILES = [
    {"socket": "AM5", "mfr": "Advanced Micro Devices, Inc.", "version": "AMD Ryzen 7 7800X3D 8-Core Processor", "max_speed": 5050, "cur_speed": 4200, "family": 107},
    {"socket": "AM5", "mfr": "Advanced Micro Devices, Inc.", "version": "AMD Ryzen 9 7950X 16-Core Processor", "max_speed": 5700, "cur_speed": 4500, "family": 107},
]

INTEL_LAPTOP_CPU_PROFILES = [
    {"socket": "BGA1964", "mfr": "Intel(R) Corporation", "version": "13th Gen Intel(R) Core(TM) i9-13900HX", "max_speed": 5400, "cur_speed": 2200, "family": 198},
    {"socket": "BGA1964", "mfr": "Intel(R) Corporation", "version": "Intel(R) Core(TM) i9-14900HX", "max_speed": 5800, "cur_speed": 2200, "family": 198},
]

INTEL_DESKTOP_CPU_PROFILES = [
    {"socket": "LGA1700", "mfr": "Intel(R) Corporation", "version": "13th Gen Intel(R) Core(TM) i7-13700K", "max_speed": 5400, "cur_speed": 3400, "family": 198},
    {"socket": "LGA1700", "mfr": "Intel(R) Corporation", "version": "14th Gen Intel(R) Core(TM) i9-14900K", "max_speed": 6000, "cur_speed": 3200, "family": 198},
]

BRAND_SUBVENDOR_MAP = {
    "LENOVO": "0x17aa",
    "ASUS": "0x1043",
    "ASUSTEK": "0x1043",
    "MSI": "0x1462",
    "MICRO-STAR": "0x1462",
    "GIGABYTE": "0x1458",
    "DELL": "0x1028",
    "ALIENWARE": "0x1028",
    "HP": "0x103c",
    "HEWLETT": "0x103c",
    "ACER": "0x1025",
}

VIRT_MARKERS = ("QEMU", "BOCHS", "BXPC", "SEABIOS", "RED HAT", "REDHAT", "VIRTIO", "OVMF")
VIRT_PCI_VENDORS = {"0x1af4", "0x1b36", "0x1234"}
VIRT_MAC_OUIS = {"52:54:00", "00:0c:29", "00:50:56", "08:00:27", "00:15:5d"}
NIC_DRIVERS = {"e1000e", "e1000", "igb", "virtio-net-pci", "rtl8139", "vmxnet3"}

# PCI identity keys -> kiln-qemu's x-id-* device options
PCI_ID_OPTS = {
    "vendor_id": "x-id-vendor",
    "device_id": "x-id-device",
    "subvendor_id": "x-id-subvendor",
    "subdevice_id": "x-id-subdevice",
}

# config.pci.chipset parts -> drivers of the PCI functions that q35 always has;
# they have no -device argument, so their IDs are set with -global
CHIPSET_DRIVERS = {
    "host_bridge": "mch",
    "lpc": "ICH9-LPC",
    "sata": "ich9-ahci",
    "smbus": "ICH9-SMB",
}

# AMD root port device ID -> device ID of the same chip's IOMMU (pci.ids)
AMD_IOMMU_DEVICE_IDS = {"0x14db": "0x14d9", "0x14dd": "0x14d9", "0x1483": "0x1481"}

# QEMU takes one IOMMU per machine
IOMMU_DRIVERS = {"amd-iommu", "intel-iommu", "virtio-iommu-pci"}
# pcie.0 slot of the IOMMU's PCI function: Kiln has the display at 0x1 and its
# root ports from 0x2 up, the q35 chipset has 0x0 and 0x1f
IOMMU_SLOT = "0x1e"

# config.smbios.cpu switches -> kiln-qemu's -smbios type=4 options
CPU_CHARACTERISTICS = {
    "64bit": "processor-64bit",
    "multi_core": "processor-multi-core",
    "hw_thread": "processor-hw-thread",
    "nx": "processor-nx",
    "virt": "processor-virt",
    "power_control": "processor-power-control",
}

ALPHANUM = "ABCDEFGHJKLMNPQRSTUVWXYZ0123456789"
ALPHA = "ABCDEFGHJKLMNPQRSTUVWXYZ"
DIGITS = "0123456789"
HEX_UPPER = "0123456789ABCDEF"

TOP_KEYS = {
    "engine",
    "preset",
    "seed",
    "preserve_kiln_serials",
    "smbios",
    "acpi",
    "pci",
    "disks",
    "cpu",
    "virtualization",
    "audit",
}

HEX16_RE = re.compile(r"^0[xX]([0-9a-fA-F]{1,4})$")
# The model number in a processor's name and the letters after it: 7945HX, 1165G7, 13700K, 7600
CPU_MODEL_RE = re.compile(r"(?<![A-Z0-9])\d{3,5}([A-Z][A-Z0-9]*)?(?![A-Z0-9])")
LAPTOP_CPU_SUFFIX_RE = re.compile(r"H|HK|HQ|HS|HX|HX3D|U|P|V|Y|G[1-7]")
RELEASE_RE = re.compile(r"^\d+\.\d+$")
ASSET_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")


# ---------------------------------------------------------------------------
# Helpers: errors, deterministic derivation, QEMU option parsing
# ---------------------------------------------------------------------------


def fail(message: str) -> None:
    print(message, file=sys.stderr)
    sys.exit(1)


class Deriver:
    """Deterministic SHA-256 generator scoped to this plugin."""

    def __init__(self, seed: str):
        self._seed = seed.encode("utf-8")

    def _digest(self, label: str) -> bytes:
        h = hashlib.sha256()
        h.update(self._seed)
        h.update(b"\x00kiln-hardware-profile-v1:")
        h.update(label.encode("utf-8"))
        return h.digest()

    def pick(self, label: str, items: list):
        d = self._digest(label)
        idx = int.from_bytes(d[:8], "big") % len(items)
        return items[idx]

    def chars(self, label: str, alphabet: str, n: int) -> str:
        out = []
        block = 0
        while len(out) < n:
            d = self._digest(f"{label}:{block}")
            for b in d:
                out.append(alphabet[b % len(alphabet)])
                if len(out) == n:
                    break
            block += 1
        return "".join(out)

    def mac(self, label: str, ouis: list[str]) -> str:
        oui = self.pick(f"{label}:oui", ouis)
        d = self._digest(f"{label}:tail")
        return f"{oui}:{d[0]:02x}:{d[1]:02x}:{d[2]:02x}"

    def serials_for_style(self, style: str) -> tuple[str, str]:
        if style == "lenovo":
            sys_ser = "PF4" + self.chars("sys_serial", ALPHANUM, 5)
            board_ser = "L1HF" + self.chars("board_d", DIGITS, 4) + self.chars("board_a", ALPHANUM, 3)
        elif style == "asus":
            sys_ser = "R9N0CX" + self.chars("sys_d", DIGITS, 6) + self.chars("sys_a", ALPHA, 2)
            board_ser = "2310" + self.chars("board_d", DIGITS, 11)
        elif style == "msi":
            sys_ser = "601-7D75-" + self.chars("sys_d1", DIGITS, 3) + "SB" + self.chars("sys_d2", DIGITS, 6)
            board_ser = "07D7511_" + self.chars("board_h", HEX_UPPER, 8)
        elif style == "gigabyte":
            sys_ser = "SN24" + self.chars("sys_d1", DIGITS, 2) + "50" + self.chars("sys_d2", DIGITS, 6)
            board_ser = "SN24" + self.chars("board_d", DIGITS, 8)
        elif style == "dell":
            sys_ser = self.chars("sys_serial", ALPHANUM, 7)
            board_ser = "CN0" + self.chars("board_a", ALPHANUM, 6) + "-A00"
        else:
            sys_ser = self.chars("sys_serial", ALPHANUM, 12)
            board_ser = self.chars("board_serial", ALPHANUM, 12)
        return sys_ser, board_ser


def split_opts(value: str) -> list[tuple[str | None, str]]:
    """Parse QEMU key=value,... handling ,, comma escaping."""
    if not value:
        return []
    parts = []
    cur = []
    i = 0
    n = len(value)
    while i < n:
        c = value[i]
        if c == ",":
            if i + 1 < n and value[i + 1] == ",":
                cur.append(",")
                i += 2
                continue
            parts.append("".join(cur))
            cur = []
        else:
            cur.append(c)
        i += 1
    parts.append("".join(cur))
    out: list[tuple[str | None, str]] = []
    for p in parts:
        key, sep, val = p.partition("=")
        out.append((key, val) if sep else (None, p))
    return out


def join_opts(opts: list[tuple[str | None, str]]) -> str:
    return ",".join(
        (f"{k}=" if k is not None else "") + str(v).replace(",", ",,")
        for k, v in opts
    )


def get_opt(opts: list[tuple[str | None, str]], key: str) -> str | None:
    for k, v in opts:
        if k == key:
            return v
    return None


def set_opt(opts: list[tuple[str | None, str]], key: str, value: str) -> list[tuple[str | None, str]]:
    out = [(k, v) for k, v in opts if k != key]
    out.append((key, value))
    return out


def set_pci_ids(opts: list[tuple[str | None, str]], ids: dict) -> list[tuple[str | None, str]]:
    for key, opt in PCI_ID_OPTS.items():
        if key in ids:
            opts = set_opt(opts, opt, ids[key])
    return opts


def remove_opt(opts: list[tuple[str | None, str]], key: str) -> list[tuple[str | None, str]]:
    return [(k, v) for k, v in opts if k != key]


def device_driver(arg: dict) -> str | None:
    if arg.get("flag") != "-device":
        return None
    opts = split_opts(arg.get("value") or "")
    if opts and opts[0][0] is None:
        return opts[0][1]
    return get_opt(opts, "driver")


def find_arg_index(args: list[dict], arg_id: str) -> int | None:
    for idx, a in enumerate(args):
        if a.get("id") == arg_id:
            return idx
    return None


def check_keys(obj: dict, allowed: set[str], path: str) -> None:
    if not isinstance(obj, dict):
        fail(f"{path} 必须是对象（表）")
    unknown = sorted(set(obj.keys()) - allowed)
    if unknown:
        fail(f"{path} 包含不认识的字段：{', '.join(unknown)}")


def check_str(val, path: str, max_len: int = 128, allow_empty: bool = False) -> str:
    if not isinstance(val, str):
        fail(f"{path} 必须是字符串")
    if not allow_empty and not val:
        fail(f"{path} 不能为空")
    if len(val) > max_len:
        fail(f"{path} 长度不能超过 {max_len} 个字符")
    if not all(" " <= c <= "~" for c in val):
        fail(f"{path} 只能包含可打印 ASCII 字符")
    if val.lstrip().startswith("{"):
        fail(f"{path} 不能以 '{{' 开头")
    if val.startswith("/") or ":/" in val:
        fail(f"{path} 不能包含文件路径风格的前缀（{val}）")
    return val


def check_hex16(val, path: str) -> str:
    if isinstance(val, int) and not isinstance(val, bool):
        if not (1 <= val <= 0xFFFE):
            fail(f"{path} 必须是 0x0001..0xfffe 之间的 16 位十六进制数")
        return f"0x{val:04x}"
    if not isinstance(val, str):
        fail(f"{path} 必须是十六进制字符串（如 \"0x17aa\"）")
    m = HEX16_RE.match(val.strip())
    if not m:
        fail(f"{path} 格式错误：「{val}」，应写成 0x17aa 这样的 16 位十六进制数")
    num = int(m.group(1), 16)
    if num in (0x0000, 0xFFFF):
        fail(f"{path} 不能是 0x0000 或 0xffff")
    return f"0x{num:04x}"


def check_bool(val, path: str) -> bool:
    if not isinstance(val, bool):
        fail(f"{path} 必须是布尔值（true 或 false）")
    return val


def check_int(val, path: str, lo: int, hi: int) -> int:
    if isinstance(val, bool) or not isinstance(val, int) or not (lo <= val <= hi):
        fail(f"{path} 必须是 {lo}..{hi} 之间的整数")
    return val


def build_nvme_subnqn(model_name: str, serial: str) -> str:
    s = serial.strip()
    if not s:
        return ""
    u = model_name.upper()
    vendor = "nvmexpress"
    if "SAMSUNG" in u or "MZVL" in u:
        vendor = "samsung"
    elif "WD_" in u or "WDC" in u or "SN770" in u or "SN850" in u:
        vendor = "wdc"
    elif "KIOXIA" in u or "EXCERIA" in u:
        vendor = "kioxia"
    elif "HYNIX" in u:
        vendor = "skhynix"
    elif "MICRON" in u or "CRUCIAL" in u or u.startswith("CT"):
        vendor = "micron"
    elif "KINGSTON" in u:
        vendor = "kingston"
    return f"nqn.2018-01.com.{vendor}:{s}"


def host_is_intel(host: dict) -> bool:
    cpu = host.get("cpu") or {}
    vendor = (cpu.get("vendor") or "").lower()
    if vendor == "intel":
        return True
    if vendor == "amd":
        return False
    model = (cpu.get("model_name") or "").upper()
    return "INTEL" in model


def usable_host_cpu_model(host: dict) -> str | None:
    model = ((host.get("cpu") or {}).get("model_name") or "").strip()
    if not model:
        return None
    u = model.upper()
    if any(m in u for m in ("EXAMPLE HOST", "QEMU", "KVM", "VIRTUAL", "BOCHS")):
        return None
    if not all(" " <= c <= "~" for c in model) or len(model) > 96:
        return None
    return model


def is_laptop_cpu(name: str) -> bool | None:
    """Whether a Ryzen or Core processor is one for laptops; None for any other name."""
    u = name.upper()
    if "RYZEN AI" in u:
        return True
    model = CPU_MODEL_RE.search(u)
    if model is None or not ("RYZEN" in u or "CORE(TM)" in u):
        return None
    return LAPTOP_CPU_SUFFIX_RE.fullmatch(model.group(1) or "") is not None


def merge_dict(base: dict, override: dict | None) -> dict:
    if not override:
        return base
    out = dict(base)
    for k, v in override.items():
        if v is None:
            continue
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = merge_dict(out[k], v)
        else:
            out[k] = v
    return out


# ---------------------------------------------------------------------------
# Build resolved profile from preset + explicit config overrides
# ---------------------------------------------------------------------------


def plan_memory_mib(plan: dict) -> int:
    for a in (plan.get("qemu") or {}).get("args") or []:
        if a.get("id") == "m" or a.get("flag") == "-m":
            val = (a.get("value") or "").strip().upper()
            m = re.match(r"^(\d+)([MG]?)$", val)
            if m:
                n = int(m.group(1))
                return n * 1024 if m.group(2) == "G" else n
    return 8192


def plan_boots_uefi(plan: dict) -> bool:
    """Kiln passes the UEFI firmware as the machine's first flash device."""
    for a in (plan.get("qemu") or {}).get("args") or []:
        if a.get("flag") == "-machine":
            return get_opt(split_opts(a.get("value") or ""), "pflash0") is not None
    return False


def memory_tier_for_mib(mib: int) -> str:
    if mib <= 8192:
        return "8g"
    if mib <= 16384:
        return "16g"
    return "32g"


def build_preset_profile(
    preset_name: str, deriver: Deriver, host: dict, plan: dict, preserve_serials: bool
) -> tuple[dict, dict, str | None]:
    if preset_name in ("auto", "random"):
        preset_name = deriver.pick("preset", PRESET_ORDER)
    tmpl = OEM_TEMPLATES[preset_name]
    is_intel = host_is_intel(host)

    rel = deriver.pick("bios_release", tmpl["bios_releases"])
    battery_asset = rel.get("battery_asset") or tmpl.get("battery_asset")
    models = tmpl["intel_models"] if (is_intel and tmpl["intel_models"]) else tmpl["amd_models"]
    boards = tmpl["intel_boards"] if (is_intel and tmpl["intel_boards"]) else tmpl["amd_boards"]
    model = deriver.pick("sys_model", models)
    board_prod = deriver.pick("board_prod", boards)
    subdev = deriver.pick("subdevice", tmpl["subdevice_ids"])

    sys_serial = None
    board_serial = None
    chassis_serial = None
    if not preserve_serials:
        sys_serial, board_serial = deriver.serials_for_style(tmpl["serial_style"])
        chassis_serial = sys_serial

    is_laptop = tmpl["chassis_type"] == 10
    mem_tier = memory_tier_for_mib(plan_memory_mib(plan))
    mem_pool = (LAPTOP_MEM_BY_TIER if is_laptop else DESKTOP_MEM_BY_TIER)[mem_tier]
    mp = deriver.pick("memory", mem_pool)
    mem_serial = deriver.chars("mem_serial", HEX_UPPER, 8)

    host_model = usable_host_cpu_model(host)
    if host_model:
        if is_intel:
            cpu_info = {
                "socket": "BGA1964" if is_laptop else "LGA1700",
                "manufacturer": "Intel(R) Corporation",
                "version": host_model,
                "max_speed": 5400,
                "current_speed": 2200 if is_laptop else 3200,
                "family": 198,
            }
        else:
            cpu_info = {
                "socket": "FP7r2" if is_laptop else "AM5",
                "manufacturer": "Advanced Micro Devices, Inc.",
                "version": host_model,
                "max_speed": 5400,
                "current_speed": 2500 if is_laptop else 4200,
                "family": 107,
            }
    else:
        if is_intel:
            cpu_pool = INTEL_LAPTOP_CPU_PROFILES if is_laptop else INTEL_DESKTOP_CPU_PROFILES
        else:
            cpu_pool = AMD_LAPTOP_CPU_PROFILES if is_laptop else AMD_DESKTOP_CPU_PROFILES
        cp = deriver.pick("cpu", cpu_pool)
        cpu_info = {
            "socket": cp["socket"],
            "manufacturer": cp["mfr"],
            "version": cp["version"],
            "max_speed": cp["max_speed"],
            "current_speed": cp["cur_speed"],
            "family": cp["family"],
        }
    cpu_info.update({"serial": "Unknown", "asset": "Unknown", "part": "Unknown", "characteristics": "auto"})

    if is_intel:
        rp_vid = "0x8086"
        rp_did = deriver.pick("rp_did", ["0x7a38", "0x7a39"])
        xhci_vid = "0x8086"
        xhci_did = deriver.pick("xhci_did", ["0x7a60", "0x51ed"])
        iommu_ids = {}
    else:
        rp_vid = "0x1022"
        rp_did = deriver.pick("rp_did", ["0x14db", "0x14dd", "0x1483"])
        xhci_vid = "0x1022"
        xhci_did = deriver.pick("xhci_did", ["0x15b6", "0x15b7", "0x149c"])
        iommu_ids = {
            "vendor_id": rp_vid,
            "subvendor_id": tmpl["subvendor_id"],
            "subdevice_id": subdev,
        }

    nvme_p = deriver.pick("nvme0", NVME_PROFILES)
    sata_p = deriver.pick("sata0", SATA_PROFILES)

    profile = {
        "smbios": {
            "bios": {
                "vendor": tmpl["bios_vendor"],
                "version": rel["version"],
                "date": rel["date"],
                "release": rel["release"],
                "vm_off": True,
                **({"uefi": True} if plan_boots_uefi(plan) else {}),
            },
            "system": {
                "manufacturer": tmpl["sys_mfr"],
                "product": model["prod"],
                "version": model["ver"],
                "sku": model["sku"],
                "family": model["family"],
            },
            "board": {
                "manufacturer": tmpl["board_mfr"],
                "product": board_prod,
                "version": tmpl["board_ver"],
                "asset": "NO Asset Tag",
                "location": "Chassis",
            },
            "chassis": {
                "manufacturer": tmpl["sys_mfr"],
                "version": model["ver"],
                "asset": "NO Asset Tag",
                "sku": model["sku"],
                "chassis_type": tmpl["chassis_type"],
            },
            "cpu": cpu_info,
            "oem_strings": list(tmpl["oem_strings"]),
            "memory": {
                "locator_prefix": "DIMM 0",
                "bank": "P0 CHANNEL A",
                "manufacturer": mp["mfr"],
                "part": mp["part"],
                "serial": mem_serial,
                "speed": mp["speed"],
                "form_factor": 13 if is_laptop else 9,
                "mem_type": 34,
                "error_correction": 3,
            },
        },
        "acpi": {
            "oem_id": tmpl["oem_id"].strip(),
            "oem_table_id": rel["table_id"].strip(),
            "oem_creator_id": rel["creator_id"].strip(),
            "hide_fwcfg": True,
            "hide_waet": True,
            "disable_tco": True,
            "auto_battery": is_laptop,
            "fw_cfg": True,
            "tables": [],
        },
        "pci": {
            "subvendor_id": tmpl["subvendor_id"],
            "subdevice_id": subdev,
            "root_port": {
                "vendor_id": rp_vid,
                "device_id": rp_did,
                "subvendor_id": tmpl["subvendor_id"],
                "subdevice_id": subdev,
            },
            "xhci": {
                "vendor_id": xhci_vid,
                "device_id": xhci_did,
                "subvendor_id": tmpl["subvendor_id"],
                "subdevice_id": subdev,
            },
            "iommu": iommu_ids,
            "nic": {
                "subvendor_id": tmpl["subvendor_id"],
                "subdevice_id": subdev,
                "rewrite_mac": True,
            },
        },
        "disks": {
            "nvme": {
                "vendor_id": nvme_p["vendor_id"],
                "device_id": nvme_p["device_id"],
                "subvendor_id": tmpl["subvendor_id"],
                "subdevice_id": subdev,
                "model": nvme_p["model"],
                "firmware_version": nvme_p["fw"],
                "use_subsys": True,
                "ioeventfd": True,
                "use_intel_id": True,
            },
            "sata": {
                "model": sata_p["model"],
            },
            "cdrom": {
                "model": "HL-DT-ST DVDRAM GUE1N",
            },
            "by_id": {},
        },
        "cpu": {"mode": "hidden"},
        "virtualization": {},
        "audit": {"enabled": True, "strict": False},
    }
    if sys_serial:
        profile["smbios"]["system"]["serial"] = sys_serial
    if board_serial:
        profile["smbios"]["board"]["serial"] = board_serial
    if chassis_serial:
        profile["smbios"]["chassis"]["serial"] = chassis_serial
    return profile, tmpl, battery_asset


def validate_user_config(config: dict) -> dict:
    check_keys(config, TOP_KEYS, "config")
    out: dict = {}

    if "engine" in config:
        eng = check_str(config["engine"], "config.engine", 32)
        if eng not in ("kiln-qemu", "stock"):
            fail('config.engine 只能是 "kiln-qemu" 或 "stock"')
        out["engine"] = eng

    if "preset" in config:
        pr = check_str(config["preset"], "config.preset", 32)
        valid_presets = set(OEM_TEMPLATES.keys()) | {"auto", "random", "custom"}
        if pr not in valid_presets:
            fail(f"config.preset 不支持「{pr}」，可选：{', '.join(sorted(valid_presets))}")
        out["preset"] = pr

    if "seed" in config:
        out["seed"] = check_str(config["seed"], "config.seed", 128)

    if "preserve_kiln_serials" in config:
        out["preserve_kiln_serials"] = check_bool(
            config["preserve_kiln_serials"], "config.preserve_kiln_serials"
        )

    if "smbios" in config:
        sb_in = config["smbios"]
        check_keys(sb_in, {"bios", "system", "board", "chassis", "cpu", "oem_strings", "memory"}, "config.smbios")
        sb_out: dict = {}
        if "bios" in sb_in:
            b = sb_in["bios"]
            check_keys(b, {"vendor", "version", "date", "release", "uefi", "vm_off"}, "config.smbios.bios")
            bo: dict = {}
            for k in ("vendor", "version", "date"):
                if k in b:
                    bo[k] = check_str(b[k], f"config.smbios.bios.{k}", 64)
            if "release" in b:
                r = check_str(b["release"], "config.smbios.bios.release", 16)
                if not RELEASE_RE.match(r):
                    fail('config.smbios.bios.release 格式应为 "主.次"，例如 "1.59"')
                bo["release"] = r
            if "uefi" in b:
                bo["uefi"] = check_bool(b["uefi"], "config.smbios.bios.uefi")
            if "vm_off" in b:
                bo["vm_off"] = check_bool(b["vm_off"], "config.smbios.bios.vm_off")
            sb_out["bios"] = bo
        if "system" in sb_in:
            s = sb_in["system"]
            check_keys(s, {"manufacturer", "product", "version", "serial", "sku", "family"}, "config.smbios.system")
            sb_out["system"] = {k: check_str(s[k], f"config.smbios.system.{k}", 96) for k in s}
        if "board" in sb_in:
            bd = sb_in["board"]
            check_keys(bd, {"manufacturer", "product", "version", "serial", "asset", "location"}, "config.smbios.board")
            sb_out["board"] = {k: check_str(bd[k], f"config.smbios.board.{k}", 96) for k in bd}
        if "chassis" in sb_in:
            ch = sb_in["chassis"]
            check_keys(ch, {"manufacturer", "version", "serial", "asset", "sku", "chassis_type"}, "config.smbios.chassis")
            cho: dict = {}
            for k in ("manufacturer", "version", "serial", "asset", "sku"):
                if k in ch:
                    cho[k] = check_str(ch[k], f"config.smbios.chassis.{k}", 96)
            if "chassis_type" in ch:
                cho["chassis_type"] = check_int(ch["chassis_type"], "config.smbios.chassis.chassis_type", 1, 255)
            sb_out["chassis"] = cho
        if "cpu" in sb_in:
            cp = sb_in["cpu"]
            check_keys(
                cp,
                {"socket", "manufacturer", "version", "max_speed", "current_speed", "family", "serial", "asset", "part",
                 "characteristics", *CPU_CHARACTERISTICS},
                "config.smbios.cpu",
            )
            cpo: dict = {}
            for k in ("socket", "manufacturer", "version", "serial", "asset", "part"):
                if k in cp:
                    cpo[k] = check_str(cp[k], f"config.smbios.cpu.{k}", 96)
            if "max_speed" in cp:
                cpo["max_speed"] = check_int(cp["max_speed"], "config.smbios.cpu.max_speed", 100, 10000)
            if "current_speed" in cp:
                cpo["current_speed"] = check_int(cp["current_speed"], "config.smbios.cpu.current_speed", 100, 10000)
            if "family" in cp:
                cpo["family"] = check_int(cp["family"], "config.smbios.cpu.family", 1, 65535)
            if "characteristics" in cp:
                if cp["characteristics"] not in ("auto", "off"):
                    fail('config.smbios.cpu.characteristics 只能是 "auto" 或 "off"')
                cpo["characteristics"] = cp["characteristics"]
            for k in CPU_CHARACTERISTICS:
                if k in cp:
                    cpo[k] = check_bool(cp[k], f"config.smbios.cpu.{k}")
            sb_out["cpu"] = cpo
        if "oem_strings" in sb_in:
            arr = sb_in["oem_strings"]
            if not isinstance(arr, list):
                fail("config.smbios.oem_strings 必须是字符串列表")
            sb_out["oem_strings"] = [
                check_str(item, f"config.smbios.oem_strings[{i}]", 64) for i, item in enumerate(arr)
            ]
        if "memory" in sb_in:
            mm = sb_in["memory"]
            check_keys(
                mm,
                {"locator_prefix", "bank", "manufacturer", "part", "serial", "asset", "speed", "form_factor", "mem_type",
                 "total_width", "data_width", "type_detail", "error_correction"},
                "config.smbios.memory",
            )
            mmo: dict = {}
            for k in ("locator_prefix", "bank", "manufacturer", "part", "serial", "asset"):
                if k in mm:
                    mmo[k] = check_str(mm[k], f"config.smbios.memory.{k}", 64)
            if "speed" in mm:
                mmo["speed"] = check_int(mm["speed"], "config.smbios.memory.speed", 400, 20000)
            if "form_factor" in mm:
                mmo["form_factor"] = check_int(mm["form_factor"], "config.smbios.memory.form_factor", 1, 255)
            if "mem_type" in mm:
                mmo["mem_type"] = check_int(mm["mem_type"], "config.smbios.memory.mem_type", 1, 255)
            for k in ("total_width", "data_width", "type_detail"):
                if k in mm:
                    mmo[k] = check_int(mm[k], f"config.smbios.memory.{k}", 1, 65535)
            if "error_correction" in mm:
                mmo["error_correction"] = check_int(
                    mm["error_correction"], "config.smbios.memory.error_correction", 1, 7
                )
            sb_out["memory"] = mmo
        out["smbios"] = sb_out

    if "acpi" in config:
        ac = config["acpi"]
        check_keys(
            ac,
            {
                "oem_id",
                "oem_table_id",
                "oem_creator_id",
                "oem_revision",
                "hide_fwcfg",
                "hide_waet",
                "disable_tco",
                "auto_battery",
                "fw_cfg",
                "tables",
            },
            "config.acpi",
        )
        aco: dict = {}
        if "oem_id" in ac:
            aco["oem_id"] = check_str(ac["oem_id"], "config.acpi.oem_id", 6)
        if "oem_table_id" in ac:
            aco["oem_table_id"] = check_str(ac["oem_table_id"], "config.acpi.oem_table_id", 8)
        if "oem_creator_id" in ac:
            aco["oem_creator_id"] = check_str(ac["oem_creator_id"], "config.acpi.oem_creator_id", 4)
        if "oem_revision" in ac:
            aco["oem_revision"] = check_int(ac["oem_revision"], "config.acpi.oem_revision", 0, 0xFFFFFFFF)
        if "hide_fwcfg" in ac:
            aco["hide_fwcfg"] = check_bool(ac["hide_fwcfg"], "config.acpi.hide_fwcfg")
        if "hide_waet" in ac:
            aco["hide_waet"] = check_bool(ac["hide_waet"], "config.acpi.hide_waet")
        if "disable_tco" in ac:
            aco["disable_tco"] = check_bool(ac["disable_tco"], "config.acpi.disable_tco")
        if "auto_battery" in ac:
            aco["auto_battery"] = check_bool(ac["auto_battery"], "config.acpi.auto_battery")
        if "fw_cfg" in ac:
            aco["fw_cfg"] = check_bool(ac["fw_cfg"], "config.acpi.fw_cfg")
        if "tables" in ac:
            tbls = ac["tables"]
            if not isinstance(tbls, list):
                fail("config.acpi.tables 必须是 assets/ 目录内的文件名列表")
            clean_tbls = []
            for i, name in enumerate(tbls):
                if not isinstance(name, str) or ".." in name or not ASSET_NAME_RE.match(name):
                    fail(
                        f"config.acpi.tables[{i}] 文件名「{name}」不合法：只能是 assets/ 下的单层文件名（不含路径与 ..）"
                    )
                clean_tbls.append(name)
            aco["tables"] = clean_tbls
        out["acpi"] = aco

    if "pci" in config:
        pc = config["pci"]
        check_keys(
            pc,
            {"subvendor_id", "subdevice_id", "root_port", "xhci", "iommu", "nic", "chipset", "by_id"},
            "config.pci",
        )
        pco: dict = {}

        def validate_pci_ids(obj: dict, path: str) -> dict:
            check_keys(obj, set(PCI_ID_OPTS), path)
            return {k: check_hex16(obj[k], f"{path}.{k}") for k in obj}

        if "subvendor_id" in pc:
            pco["subvendor_id"] = check_hex16(pc["subvendor_id"], "config.pci.subvendor_id")
        if "subdevice_id" in pc:
            pco["subdevice_id"] = check_hex16(pc["subdevice_id"], "config.pci.subdevice_id")
        for dev in ("root_port", "xhci", "iommu"):
            if dev in pc:
                pco[dev] = validate_pci_ids(pc[dev], f"config.pci.{dev}")
        if "nic" in pc:
            nc = pc["nic"]
            check_keys(nc, {"model", "subvendor_id", "subdevice_id", "rewrite_mac"}, "config.pci.nic")
            nco: dict = {}
            if "model" in nc:
                nm = check_str(nc["model"], "config.pci.nic.model", 32)
                if nm not in ("e1000e", "igb"):
                    fail('config.pci.nic.model 仅支持 "e1000e" 或 "igb"')
                nco["model"] = nm
            for k in ("subvendor_id", "subdevice_id"):
                if k in nc:
                    nco[k] = check_hex16(nc[k], f"config.pci.nic.{k}")
            if "rewrite_mac" in nc:
                nco["rewrite_mac"] = check_bool(nc["rewrite_mac"], "config.pci.nic.rewrite_mac")
            pco["nic"] = nco
        if "chipset" in pc:
            cs = pc["chipset"]
            check_keys(cs, set(CHIPSET_DRIVERS), "config.pci.chipset")
            pco["chipset"] = {part: validate_pci_ids(cs[part], f"config.pci.chipset.{part}") for part in cs}
            if "device_id" in pco["chipset"].get("host_bridge", {}):
                fail("config.pci.chipset.host_bridge.device_id 不能改：固件靠它识别主板，改了虚拟机启动不了")
        if "by_id" in pc:
            by_id = pc["by_id"]
            if not isinstance(by_id, dict):
                fail("config.pci.by_id 必须是对象（键为设备在计划里的 ID）")
            pco["by_id"] = {did: validate_pci_ids(val, f"config.pci.by_id.{did}") for did, val in by_id.items()}
        out["pci"] = pco

    if "disks" in config:
        dk = config["disks"]
        check_keys(dk, {"nvme", "sata", "cdrom", "by_id"}, "config.disks")
        dko: dict = {}
        nvme_keys = {
            "vendor_id",
            "device_id",
            "subvendor_id",
            "subdevice_id",
            "model",
            "firmware_version",
            "serial",
            "subnqn",
            "use_subsys",
            "ioeventfd",
            "use_intel_id",
        }

        def validate_nvme(obj: dict, path: str) -> dict:
            check_keys(obj, nvme_keys, path)
            res: dict = {}
            for k in PCI_ID_OPTS:
                if k in obj:
                    res[k] = check_hex16(obj[k], f"{path}.{k}")
            for k in ("model", "firmware_version", "serial", "subnqn"):
                if k in obj:
                    res[k] = check_str(obj[k], f"{path}.{k}", 96)
            for k in ("use_subsys", "ioeventfd", "use_intel_id"):
                if k in obj:
                    res[k] = check_bool(obj[k], f"{path}.{k}")
            return res

        if "nvme" in dk:
            dko["nvme"] = validate_nvme(dk["nvme"], "config.disks.nvme")
        for kind in ("sata", "cdrom"):
            if kind in dk:
                obj = dk[kind]
                check_keys(obj, {"model", "serial"}, f"config.disks.{kind}")
                dko[kind] = {k: check_str(obj[k], f"config.disks.{kind}.{k}", 64) for k in obj}
        if "by_id" in dk:
            by_id = dk["by_id"]
            if not isinstance(by_id, dict):
                fail("config.disks.by_id 必须是对象（键为磁盘 ID）")
            dko["by_id"] = {did: validate_nvme(val, f"config.disks.by_id.{did}") for did, val in by_id.items()}
        out["disks"] = dko

    if "cpu" in config:
        cp = config["cpu"]
        check_keys(cp, {"mode", "hide_kvm", "hide_hypervisor", "strip_hyperv"}, "config.cpu")
        cpo: dict = {}
        if "mode" in cp:
            mode = check_str(cp["mode"], "config.cpu.mode", 16)
            if mode not in ("hidden", "keep"):
                fail('config.cpu.mode 只能是 "hidden"（完全隐藏）或 "keep"（保留原配置）')
            cpo["mode"] = mode
        for k in ("hide_kvm", "hide_hypervisor", "strip_hyperv"):
            if k in cp:
                cpo[k] = check_bool(cp[k], f"config.cpu.{k}")
        out["cpu"] = cpo

    if "virtualization" in config:
        vt = config["virtualization"]
        check_keys(vt, {"iommu", "svm_asids"}, "config.virtualization")
        vto: dict = {}
        if "iommu" in vt:
            vto["iommu"] = check_bool(vt["iommu"], "config.virtualization.iommu")
        if "svm_asids" in vt:
            vto["svm_asids"] = check_int(vt["svm_asids"], "config.virtualization.svm_asids", 2, 0xFFFFFFFF)
        out["virtualization"] = vto

    if "audit" in config:
        au = config["audit"]
        check_keys(au, {"enabled", "strict"}, "config.audit")
        out["audit"] = {k: check_bool(au[k], f"config.audit.{k}") for k in au}

    return out


# ---------------------------------------------------------------------------
# Plan mutation helpers
# ---------------------------------------------------------------------------


def apply_smbios(args: list[dict], smbios: dict, plugin_name: str, is_kiln_qemu: bool, skipped_options: list[str]) -> None:
    def upsert_smbios(kiln_id: str | None, new_id: str, smbios_type: int, fields: list[tuple[str, str]], insert_before: str | None = None, insert_after: str | None = None) -> None:
        if not fields:
            return
        idx = find_arg_index(args, kiln_id) if kiln_id else None
        if idx is not None:
            opts = split_opts(args[idx].get("value") or "")
            for k, v in fields:
                opts = set_opt(opts, k, v)
            args[idx]["value"] = join_opts(opts)
            return
        opts = [("type", str(smbios_type))] + fields
        arg = {"id": new_id, "flag": "-smbios", "value": join_opts(opts)}
        if insert_before:
            pos = find_arg_index(args, insert_before)
            if pos is not None:
                args.insert(pos, arg)
                return
        if insert_after:
            pos = find_arg_index(args, insert_after)
            if pos is not None:
                args.insert(pos + 1, arg)
                return
        last_smbios = max((i for i, a in enumerate(args) if a.get("flag") == "-smbios"), default=len(args) - 1)
        args.insert(last_smbios + 1, arg)

    # Type 0: BIOS
    bios = smbios.get("bios") or {}
    t0: list[tuple[str, str]] = []
    for k in ("vendor", "version", "date", "release"):
        if k in bios:
            t0.append((k, bios[k]))
    if "uefi" in bios:
        t0.append(("uefi", "on" if bios["uefi"] else "off"))
    if bios.get("vm_off"):
        t0.append(("vm", "off"))
    upsert_smbios(None, f"{plugin_name}:smbios-type0", 0, t0, insert_before="smbios-type1")

    # Type 1: System (merge into Kiln's smbios-type1)
    sys_cfg = smbios.get("system") or {}
    t1 = [(k, sys_cfg[k]) for k in ("manufacturer", "product", "version", "serial", "sku", "family") if k in sys_cfg]
    upsert_smbios("smbios-type1", f"{plugin_name}:smbios-type1", 1, t1)

    # Type 2: Baseboard (merge into Kiln's smbios-type2)
    bd = smbios.get("board") or {}
    t2 = [(k, bd[k]) for k in ("manufacturer", "product", "version", "serial", "asset", "location") if k in bd]
    upsert_smbios("smbios-type2", f"{plugin_name}:smbios-type2", 2, t2)

    # Type 3: Chassis (merge into Kiln's smbios-type3)
    ch = smbios.get("chassis") or {}
    t3 = [(k, ch[k]) for k in ("manufacturer", "version", "serial", "asset", "sku") if k in ch]
    if "chassis_type" in ch:
        if is_kiln_qemu:
            t3.append(("chassis-type", str(ch["chassis_type"])))
        else:
            skipped_options.append("smbios.chassis.chassis_type (chassis-type)")
    upsert_smbios("smbios-type3", f"{plugin_name}:smbios-type3", 3, t3)

    # Type 4: CPU
    cp = smbios.get("cpu") or {}
    t4: list[tuple[str, str]] = []
    if "socket" in cp:
        t4.append(("sock_pfx", cp["socket"]))
    for k in ("manufacturer", "version", "serial", "asset", "part"):
        if k in cp:
            t4.append((k, cp[k]))
    if "max_speed" in cp:
        t4.append(("max-speed", str(cp["max_speed"])))
    if "current_speed" in cp:
        t4.append(("current-speed", str(cp["current_speed"])))
    if "family" in cp:
        t4.append(("processor-family", str(cp["family"])))
    t4_ext: list[tuple[str, str, str]] = []
    if cp.get("characteristics") == "auto":
        t4_ext.append(("characteristics", "processor-characteristics", "auto"))
    for k, opt in CPU_CHARACTERISTICS.items():
        if k in cp:
            t4_ext.append((k, opt, "on" if cp[k] else "off"))
    for k, opt, val in t4_ext:
        if is_kiln_qemu:
            t4.append((opt, val))
        else:
            skipped_options.append(f"smbios.cpu.{k} ({opt})")
    upsert_smbios(None, f"{plugin_name}:smbios-type4", 4, t4)

    # Type 11: OEM Strings
    oem_strings = smbios.get("oem_strings") or []
    if oem_strings:
        t11 = [("value", s) for s in oem_strings]
        upsert_smbios(None, f"{plugin_name}:smbios-type11", 11, t11)

    # Type 16: Memory error correction
    mm = smbios.get("memory") or {}
    if "error_correction" in mm:
        if is_kiln_qemu:
            t16 = [("error-correction", str(mm["error_correction"]))]
            upsert_smbios(None, f"{plugin_name}:smbios-type16", 16, t16)
        else:
            skipped_options.append("smbios.memory.error_correction (error-correction)")

    # Type 17: Memory
    t17: list[tuple[str, str]] = []
    if "locator_prefix" in mm:
        t17.append(("loc_pfx", mm["locator_prefix"]))
    for k in ("bank", "manufacturer", "part", "serial", "asset"):
        if k in mm:
            t17.append((k, mm[k]))
    if "speed" in mm:
        t17.append(("speed", str(mm["speed"])))
    for k in ("form_factor", "mem_type", "total_width", "data_width", "type_detail"):
        if k in mm:
            if is_kiln_qemu:
                t17.append((k, str(mm[k])))
            else:
                skipped_options.append(f"smbios.memory.{k} ({k})")
    upsert_smbios(None, f"{plugin_name}:smbios-type17", 17, t17)


def apply_machine_and_acpi(
    plan: dict,
    acpi: dict,
    pci: dict,
    plugin_name: str,
    battery_asset: str | None,
    assets_dir: str | None,
    is_kiln_qemu: bool,
    skipped_options: list[str],
) -> None:
    args = plan["qemu"]["args"]
    m_idx = find_arg_index(args, "machine")
    if m_idx is not None:
        opts = split_opts(args[m_idx].get("value") or "")
        if "oem_id" in acpi:
            opts = set_opt(opts, "x-oem-id", acpi["oem_id"])
        if "oem_table_id" in acpi:
            opts = set_opt(opts, "x-oem-table-id", acpi["oem_table_id"])
        if "oem_creator_id" in acpi:
            if is_kiln_qemu:
                opts = set_opt(opts, "x-oem-creator-id", acpi["oem_creator_id"])
            else:
                skipped_options.append("acpi.oem_creator_id (x-oem-creator-id)")
        if acpi.get("hide_fwcfg"):
            if is_kiln_qemu:
                opts = set_opt(opts, "x-fwcfg-acpi", "off")
            else:
                skipped_options.append("acpi.hide_fwcfg (x-fwcfg-acpi=off)")
        if acpi.get("hide_waet"):
            if is_kiln_qemu:
                opts = set_opt(opts, "x-acpi-waet", "off")
            else:
                skipped_options.append("acpi.hide_waet (x-acpi-waet=off)")
        if "subvendor_id" in pci:
            if is_kiln_qemu:
                opts = set_opt(opts, "x-pci-subvendor-id", pci["subvendor_id"])
            else:
                skipped_options.append("pci.subvendor_id (x-pci-subvendor-id)")
        if "subdevice_id" in pci:
            if is_kiln_qemu:
                opts = set_opt(opts, "x-pci-subdevice-id", pci["subdevice_id"])
            else:
                skipped_options.append("pci.subdevice_id (x-pci-subdevice-id)")
        args[m_idx]["value"] = join_opts(opts)

    if acpi.get("disable_tco"):
        tco_id = f"{plugin_name}:ich9-disable-tco"
        if find_arg_index(args, tco_id) is None:
            anchor = find_arg_index(args, "global:ICH9-LPC.disable_s4")
            if anchor is None:
                anchor = find_arg_index(args, "rtc")
            pos = (anchor + 1) if anchor is not None else len(args)
            args.insert(pos, {"id": tco_id, "flag": "-global", "value": "ICH9-LPC.enable_tco=off"})

    tables = list(acpi.get("tables") or [])
    if not tables and acpi.get("auto_battery") and assets_dir:
        has_existing_acpi = any(a.get("flag") == "-acpitable" for a in args)
        if not has_existing_acpi:
            candidates = []
            if battery_asset:
                candidates.append(battery_asset)
            candidates.append("battery.aml")
            for cand in candidates:
                if os.path.isfile(os.path.join(assets_dir, cand)):
                    tables = [cand]
                    break

    if tables:
        if not assets_dir:
            fail("配置了 acpi.tables，但插件目录里没有 assets/ 目录")
        insert_pos = max(
            (i for i, a in enumerate(args) if a.get("flag") in ("-acpitable", "-smbios")),
            default=len(args) - 1,
        ) + 1
        for i, filename in enumerate(tables):
            full_path = os.path.join(assets_dir, filename)
            if not os.path.isfile(full_path):
                fail(f"acpi.tables 指定的资源文件不存在：{filename}（请放入插件的 assets/ 目录）")
            res_id = f"{plugin_name}:acpi-{i}"
            plan["resources"].append({"kind": "file", "id": res_id, "path": full_path})
            args.insert(
                insert_pos,
                {"id": res_id, "flag": "-acpitable", "value": f"file=@{{{res_id}}}"},
            )
            insert_pos += 1


def parse_bios_release_u32(release: str) -> str | None:
    m = RELEASE_RE.match(release.strip())
    if not m:
        return None
    major_s, minor_s = release.strip().split(".", 1)
    major, minor = int(major_s), int(minor_s)
    if not (0 <= major <= 0xFFFF and 0 <= minor <= 0xFFFF):
        return None
    return f"0x{((major << 16) | minor):08x}"


def apply_fwcfg(
    args: list[dict],
    smbios: dict,
    acpi: dict,
    plugin_name: str,
) -> None:
    """Emit standard QEMU -fw_cfg opt/org.kiln/* entries for dynamic kiln-ovmf."""
    if not acpi.get("fw_cfg", True):
        return
    bios = smbios.get("bios") or {}
    entries: list[tuple[str, str, str]] = []
    if "vendor" in bios:
        entries.append(("fwcfg-firmware-vendor", "opt/org.kiln/firmware-vendor", bios["vendor"]))
    if "release" in bios:
        rev_hex = parse_bios_release_u32(bios["release"])
        if rev_hex is not None:
            entries.append(("fwcfg-firmware-revision", "opt/org.kiln/firmware-revision", rev_hex))
    if "oem_id" in acpi:
        entries.append(("fwcfg-acpi-oem-id", "opt/org.kiln/acpi-oem-id", acpi["oem_id"]))
    if "oem_table_id" in acpi:
        entries.append(("fwcfg-acpi-oem-table-id", "opt/org.kiln/acpi-oem-table-id", acpi["oem_table_id"]))
    if "oem_creator_id" in acpi:
        entries.append(("fwcfg-acpi-creator-id", "opt/org.kiln/acpi-creator-id", acpi["oem_creator_id"]))
    if "oem_revision" in acpi:
        entries.append(("fwcfg-acpi-oem-revision", "opt/org.kiln/acpi-oem-revision", f"0x{acpi['oem_revision']:x}"))

    if not entries:
        return

    insert_pos = max(
        (i for i, a in enumerate(args) if a.get("flag") in ("-acpitable", "-smbios")),
        default=len(args) - 1,
    ) + 1
    for suffix, key_name, val in entries:
        arg_id = f"{plugin_name}:{suffix}"
        if find_arg_index(args, arg_id) is not None:
            continue
        args.insert(
            insert_pos,
            {
                "id": arg_id,
                "flag": "-fw_cfg",
                "value": join_opts([("name", key_name), ("string", val)]),
            },
        )
        insert_pos += 1


def is_local_or_virt_mac(mac: str) -> bool:
    parts = mac.lower().split(":")
    if len(parts) != 6:
        return False
    try:
        first_byte = int(parts[0], 16)
    except ValueError:
        return False
    oui = ":".join(parts[:3])
    return (first_byte & 0x02) != 0 or oui in VIRT_MAC_OUIS


def apply_devices(
    args: list[dict],
    pci: dict,
    disks: dict,
    plugin_name: str,
    tmpl: dict | None,
    deriver: Deriver,
    is_kiln_qemu: bool,
    skipped_options: list[str],
) -> None:
    rp_cfg = pci.get("root_port") or {}
    xhci_cfg = pci.get("xhci") or {}
    nic_cfg = pci.get("nic") or {}
    nvme_default = disks.get("nvme") or {}
    sata_default = disks.get("sata") or {}
    cdrom_default = disks.get("cdrom") or {}
    by_id = disks.get("by_id") or {}

    rp_skipped = False
    xhci_skipped = False
    nic_skipped = False
    nvme_pci_skipped = False

    out_args: list[dict] = []
    for arg in args:
        drv = device_driver(arg)
        if drv == "pcie-root-port" and rp_cfg:
            if is_kiln_qemu:
                opts = split_opts(arg.get("value") or "")
                arg["value"] = join_opts(set_pci_ids(opts, rp_cfg))
            else:
                rp_skipped = True
            out_args.append(arg)
            continue

        if drv == "qemu-xhci" and xhci_cfg:
            if is_kiln_qemu:
                opts = split_opts(arg.get("value") or "")
                arg["value"] = join_opts(set_pci_ids(opts, xhci_cfg))
            else:
                xhci_skipped = True
            out_args.append(arg)
            continue

        if drv in NIC_DRIVERS and nic_cfg:
            opts = split_opts(arg.get("value") or "")
            changed = False
            wanted_model = nic_cfg.get("model")
            if wanted_model and wanted_model != drv:
                if opts and opts[0][0] is None:
                    opts[0] = (None, wanted_model)
                else:
                    opts = set_opt(opts, "driver", wanted_model)
                changed = True
            if nic_cfg.get("rewrite_mac"):
                cur_mac = get_opt(opts, "mac") or ""
                if not cur_mac or is_local_or_virt_mac(cur_mac):
                    ouis = tmpl["mac_ouis"] if tmpl else ["68:05:ca", "00:1b:21", "a4:bf:01"]
                    aid = arg.get("id") or "net0"
                    opts = set_opt(opts, "mac", deriver.mac(f"nic_mac:{aid}", ouis))
                    changed = True
            has_nic_pci = "subvendor_id" in nic_cfg or "subdevice_id" in nic_cfg
            if has_nic_pci:
                if is_kiln_qemu:
                    if "subvendor_id" in nic_cfg:
                        opts = set_opt(opts, "x-id-subvendor", nic_cfg["subvendor_id"])
                        changed = True
                    if "subdevice_id" in nic_cfg:
                        opts = set_opt(opts, "x-id-subdevice", nic_cfg["subdevice_id"])
                        changed = True
                else:
                    nic_skipped = True
            if changed:
                arg["value"] = join_opts(opts)
            out_args.append(arg)
            continue

        if drv == "nvme":
            disk_id = arg.get("id") or "disk"
            dcfg = merge_dict(nvme_default, by_id.get(disk_id))
            if not dcfg:
                out_args.append(arg)
                continue
            opts = split_opts(arg.get("value") or "")
            if "serial" in dcfg:
                opts = set_opt(opts, "serial", dcfg["serial"])
            serial = get_opt(opts, "serial") or ""
            if "model" in dcfg:
                opts = set_opt(opts, "model", dcfg["model"])
            model_name = get_opt(opts, "model") or ""
            if "firmware_version" in dcfg:
                opts = set_opt(opts, "firmware-version", dcfg["firmware_version"])
            if dcfg.get("ioeventfd"):
                opts = set_opt(opts, "ioeventfd", "on")

            has_custom_pci = any(k in dcfg for k in PCI_ID_OPTS)
            if has_custom_pci:
                if is_kiln_qemu:
                    opts = set_pci_ids(opts, dcfg)
                else:
                    nvme_pci_skipped = True
                    if dcfg.get("use_intel_id"):
                        opts = set_opt(opts, "use-intel-id", "on")
            elif dcfg.get("use_intel_id"):
                opts = set_opt(opts, "use-intel-id", "on")

            # Optional NVMe subsystem + namespace split for realistic SubNQN.
            drive = get_opt(opts, "drive")
            bootindex = get_opt(opts, "bootindex")
            use_subsys = dcfg.get("use_subsys", bool(dcfg.get("subnqn")))
            subnqn = dcfg.get("subnqn") or (build_nvme_subnqn(model_name, serial) if use_subsys else "")
            if use_subsys and subnqn and drive and get_opt(opts, "subsys") is None:
                q_subsys_id = f"{plugin_name}-subsys-{disk_id}"
                q_ns_id = f"{plugin_name}-ns-{disk_id}"
                opts = remove_opt(opts, "drive")
                opts = remove_opt(opts, "bootindex")
                opts = set_opt(opts, "subsys", q_subsys_id)
                arg["value"] = join_opts(opts)

                subsys_arg = {
                    "id": f"{plugin_name}:nvme-subsys-{disk_id}",
                    "flag": "-device",
                    "value": join_opts([(None, "nvme-subsys"), ("id", q_subsys_id), ("nqn", subnqn)]),
                }
                ns_opts: list[tuple[str | None, str]] = [
                    (None, "nvme-ns"),
                    ("id", q_ns_id),
                    ("bus", disk_id),
                    ("nsid", "1"),
                    ("drive", drive),
                ]
                if bootindex is not None:
                    ns_opts.append(("bootindex", bootindex))
                ns_arg = {
                    "id": f"{plugin_name}:nvme-ns-{disk_id}",
                    "flag": "-device",
                    "value": join_opts(ns_opts),
                }
                out_args.append(subsys_arg)
                out_args.append(arg)
                out_args.append(ns_arg)
            else:
                arg["value"] = join_opts(opts)
                out_args.append(arg)
            continue

        if drv in ("ide-hd", "ide-cd"):
            disk_id = arg.get("id") or "disk"
            base_cfg = cdrom_default if drv == "ide-cd" else sata_default
            dcfg = merge_dict(base_cfg, by_id.get(disk_id))
            if dcfg:
                opts = split_opts(arg.get("value") or "")
                if "model" in dcfg:
                    opts = set_opt(opts, "model", dcfg["model"])
                if "serial" in dcfg:
                    opts = set_opt(opts, "serial", dcfg["serial"])
                arg["value"] = join_opts(opts)
            out_args.append(arg)
            continue

        out_args.append(arg)

    args[:] = out_args

    if rp_skipped:
        skipped_options.append("pci.root_port (x-id-vendor/device)")
    if xhci_skipped:
        skipped_options.append("pci.xhci (x-id-*)")
    if nic_skipped:
        skipped_options.append("pci.nic (x-id-subvendor/subdevice)")
    if nvme_pci_skipped:
        skipped_options.append("disks.nvme PCI ID (x-id-*)")


def apply_cpu(args: list[dict], cpu_cfg: dict, host: dict, warnings: list[str]) -> None:
    if not cpu_cfg:
        return
    idx = find_arg_index(args, "cpu")
    if idx is None:
        return
    mode = cpu_cfg.get("mode")
    if mode == "keep":
        return

    opts = split_opts(args[idx].get("value") or "")
    had_hv = any(k and k.startswith("hv-") for k, _ in opts)

    strip_hv = cpu_cfg.get("strip_hyperv", mode == "hidden")
    hide_kvm = cpu_cfg.get("hide_kvm", mode == "hidden")
    hide_hv = cpu_cfg.get("hide_hypervisor", mode == "hidden")

    if strip_hv:
        opts = [(k, v) for k, v in opts if not (k and k.startswith("hv-"))]
    if hide_kvm:
        opts = set_opt(opts, "kvm", "off")
    if hide_hv:
        opts = set_opt(opts, "hypervisor", "off")
        remaining_hv = [k for k, _ in opts if k and k.startswith("hv-")]
        if remaining_hv:
            warnings.append(
                "已开启 cpu.hide_hypervisor（hypervisor=off），但计划中仍带有 Hyper-V 选项"
                f"（如 {remaining_hv[0]}）；请勿半隐藏，建议设 cpu.mode = \"hidden\" 或在 vm.toml 中设 [hyperv] enable = \"off\""
            )
        elif had_hv and strip_hv:
            # Ensure invtsc is enabled when host supports constant_tsc and stable TSC.
            cpu_flags = set((host.get("cpu") or {}).get("flags") or [])
            clock_avail = (host.get("clock") or {}).get("available") or []
            tsc_ok = "constant_tsc" in cpu_flags and (not clock_avail or "tsc" in clock_avail)
            if get_opt(opts, "invtsc") != "on" and tsc_ok:
                opts = set_opt(opts, "invtsc", "on")
            if get_opt(opts, "invtsc") != "on" and cpu_flags:
                warnings.append(
                    "已启用 CPU 完全隐藏（已移除 hv-* 并设置 kvm=off,hypervisor=off），但宿主机未启用恒定稳定 TSC（invtsc=off），客户机时钟性能可能下降；可参考 docs/HOST_TSC.md"
                )
    args[idx]["value"] = join_opts(opts)


def check_shared_groups(args: list[dict], host: dict, is_kiln_qemu: bool, warnings: list[str]) -> None:
    """
    Behind an IOMMU every device has an address space of its own, but the
    devices of one host group can only use one together.  kiln-qemu lets the
    functions of one slot share it.
    """
    group_of = {d.get("address"): d.get("iommu_group") for d in host.get("pci") or []}
    groups: dict[int, list[tuple[str, tuple]]] = {}
    for a in args:
        opts = split_opts(a.get("value") or "")
        address = get_opt(opts, "host")
        group = group_of.get(address)
        if device_driver(a) == "vfio-pci" and group is not None:
            slot = (get_opt(opts, "bus"), (get_opt(opts, "addr") or "").split(".")[0])
            groups.setdefault(group, []).append((address, slot))
    for group, devices in groups.items():
        one_slot = len({slot for _, slot in devices}) == 1
        if len(devices) == 1 or (one_slot and is_kiln_qemu):
            continue
        warnings.append(
            f"直通设备 {'、'.join(address for address, _ in devices)} 在宿主机上同属 IOMMU 组 {group}，"
            "加上 virtualization.iommu 后 QEMU 会报错退出，虚拟机启动不了；请关闭 virtualization.iommu"
            + ("，或改用 engine = \"kiln-qemu\"" if one_slot else "")
        )


def apply_virtualization(
    args: list[dict],
    virt_cfg: dict,
    pci_cfg: dict,
    host: dict,
    plugin_name: str,
    is_kiln_qemu: bool,
    skipped_options: list[str],
    warnings: list[str],
) -> None:
    """What a hypervisor inside the guest sees of AMD's virtualization hardware."""
    want_iommu = virt_cfg.get("iommu", False)
    asids = virt_cfg.get("svm_asids")
    if not want_iommu and asids is None:
        return
    if host_is_intel(host):
        warnings.append("virtualization 只用于 AMD 处理器，本机是 Intel，已跳过")
        return

    if asids is not None:
        idx = find_arg_index(args, "cpu")
        if not is_kiln_qemu:
            skipped_options.append("virtualization.svm_asids (x-svm-asids)")
        elif idx is None:
            warnings.append("计划里没有 -cpu 参数，virtualization.svm_asids 没有写入")
        else:
            opts = split_opts(args[idx].get("value") or "")
            args[idx]["value"] = join_opts(set_opt(opts, "x-svm-asids", str(asids)))

    if not want_iommu:
        return
    existing = next((a for a in args if device_driver(a) in IOMMU_DRIVERS), None)
    if existing is not None:
        warnings.append(f"计划里已经有 IOMMU（{device_driver(existing)}），virtualization.iommu 不再添加")
        return

    device_id = f"{plugin_name}-iommu"
    pci_opts = [(None, "AMDVI-PCI"), ("id", device_id), ("bus", "pcie.0"), ("addr", IOMMU_SLOT)]
    # Without dma-remap the guest's page tables have no effect on its devices
    iommu_opts = [(None, "amd-iommu"), ("pci-id", device_id), ("dma-remap", "on")]
    ids = dict(pci_cfg.get("iommu") or {})
    if is_kiln_qemu:
        rp_did = (pci_cfg.get("root_port") or {}).get("device_id")
        if ids and rp_did in AMD_IOMMU_DEVICE_IDS:
            ids.setdefault("device_id", AMD_IOMMU_DEVICE_IDS[rp_did])
        pci_opts = set_pci_ids(pci_opts, ids)
        # Lets several functions of one card be passed through together
        iommu_opts.append(("x-slot-alias", "on"))
    else:
        if ids:
            skipped_options.append("pci.iommu (x-id-*)")
        skipped_options.append("virtualization.iommu 的同卡多功能直通 (x-slot-alias)")
    # QEMU connects a passthrough device to the IOMMU when it creates the
    # device, so the IOMMU has to come first.
    pos = next((i for i, a in enumerate(args) if a.get("flag") == "-device"), len(args))
    args[pos:pos] = [
        {"id": f"{plugin_name}:iommu-pci", "flag": "-device", "value": join_opts(pci_opts)},
        {"id": f"{plugin_name}:iommu", "flag": "-device", "value": join_opts(iommu_opts)},
    ]
    check_shared_groups(args, host, is_kiln_qemu, warnings)


def apply_pci_ids(
    args: list[dict],
    pci: dict,
    plugin_name: str,
    is_kiln_qemu: bool,
    skipped_options: list[str],
    warnings: list[str],
) -> None:
    """
    IDs for the parts of the chipset and for single devices.  This runs after
    everything else that writes IDs, so what is set for one device wins.
    """
    chipset = pci.get("chipset") or {}
    by_id = pci.get("by_id") or {}
    if not is_kiln_qemu:
        if chipset:
            skipped_options.append("pci.chipset (x-id-*)")
        if by_id:
            skipped_options.append("pci.by_id (x-id-*)")
        return

    pos = next((i for i, a in enumerate(args) if a.get("flag") == "-device"), len(args))
    for part, ids in chipset.items():
        for key, value in ids.items():
            prop = f"{CHIPSET_DRIVERS[part]}.{PCI_ID_OPTS[key]}"
            args.insert(pos, {"id": f"{plugin_name}:{prop}", "flag": "-global", "value": f"{prop}={value}"})
            pos += 1

    for device_id, ids in by_id.items():
        idx = find_arg_index(args, device_id)
        driver = device_driver(args[idx]) if idx is not None else None
        if driver is None:
            warnings.append(f"计划里没有设备 {device_id}，pci.by_id.{device_id} 没有写入")
        elif driver == "vfio-pci":
            warnings.append(f"{device_id} 是直通的真实设备，使用自己的编号，pci.by_id.{device_id} 没有写入")
        else:
            opts = split_opts(args[idx].get("value") or "")
            args[idx]["value"] = join_opts(set_pci_ids(opts, ids))


# ---------------------------------------------------------------------------
# Built-in single-VM coherence & marker audit
# ---------------------------------------------------------------------------


def find_virt_marker(text: str) -> str | None:
    u = text.upper()
    for m in VIRT_MARKERS:
        if m in u:
            return m
    return None


def run_audit(
    args: list[dict],
    profile: dict,
    tmpl: dict | None,
    deriver: Deriver,
    warnings: list[str],
) -> None:
    if not profile["audit"].get("enabled", True):
        return
    strict = profile["audit"].get("strict", False)
    hard_issues: list[str] = []

    sys_mfr = ""
    cpu_name = ""
    global_subvendor = ""
    has_vfio = False
    has_virtual_vga = False
    for a in args:
        flag = a.get("flag")
        opts = split_opts(a.get("value") or "")
        if flag == "-smbios":
            stype = get_opt(opts, "type")
            if stype == "1":
                sys_mfr = get_opt(opts, "manufacturer") or sys_mfr
            elif stype == "4":
                cpu_name = get_opt(opts, "version") or cpu_name
            for k, v in opts:
                if k in ("vendor", "manufacturer", "product", "version", "sku", "family", "part", "serial"):
                    bad = find_virt_marker(v)
                    if bad:
                        hard_issues.append(f"SMBIOS type={stype} {k} 包含虚拟化字样 {bad}（{v}）")
        elif flag == "-machine":
            for k in ("x-oem-id", "x-oem-table-id", "x-oem-creator-id"):
                val = get_opt(opts, k)
                if val:
                    bad = find_virt_marker(val)
                    if bad:
                        hard_issues.append(f"-machine {k} 包含虚拟化字样 {bad}（{val}）")
            sv = (get_opt(opts, "x-pci-subvendor-id") or "").lower()
            if sv:
                global_subvendor = sv
                if sv in VIRT_PCI_VENDORS:
                    hard_issues.append(f"-machine x-pci-subvendor-id={sv} 为虚拟化默认厂商 ID")
        elif flag == "-global":
            for k, v in opts:
                if k and k.endswith((".x-id-vendor", ".x-id-subvendor")) and v.lower() in VIRT_PCI_VENDORS:
                    hard_issues.append(f"-global {k}={v} 为虚拟化默认厂商 ID")
        elif flag == "-fw_cfg":
            fname = get_opt(opts, "name") or ""
            fval = get_opt(opts, "string")
            if fname.startswith("opt/org.kiln/") and fval:
                bad = find_virt_marker(fval)
                if bad:
                    hard_issues.append(f"-fw_cfg {fname} 包含虚拟化字样 {bad}（{fval}）")
        elif flag == "-cpu":
            has_hv = any(k and k.startswith("hv-") for k, _ in opts)
            kvm_off = get_opt(opts, "kvm") == "off"
            hv_off = get_opt(opts, "hypervisor") == "off"
            if not has_hv and not (kvm_off and hv_off):
                warnings.append(
                    "CPU 处于半隐藏状态（已关闭 Hyper-V，但缺少 kvm=off 或 hypervisor=off），"
                    "客户机 CPUID 会暴露 KVMKVMKVM；建议启用 cpu.mode = \"hidden\""
                )
        elif flag == "-device":
            drv = device_driver(a)
            aid = a.get("id") or ""
            if drv == "vfio-pci":
                has_vfio = True
            if aid == "kiln-vga" or drv in ("VGA", "virtio-vga", "bochs-display"):
                has_virtual_vga = True
            for k in ("x-id-vendor", "x-id-subvendor"):
                val = (get_opt(opts, k) or "").lower()
                if val in VIRT_PCI_VENDORS:
                    hard_issues.append(f"设备 {aid} 的 {k}={val} 为虚拟化默认厂商 ID")
            if drv in ("nvme", "nvme-subsys", "ide-hd", "ide-cd"):
                for k in ("model", "serial", "nqn"):
                    val = get_opt(opts, k)
                    if val:
                        bad = find_virt_marker(val)
                        if bad:
                            hard_issues.append(f"存储设备 {aid} 的 {k} 包含虚拟化字样 {bad}（{val}）")
            if drv in NIC_DRIVERS:
                mac = (get_opt(opts, "mac") or "").lower()
                if mac and is_local_or_virt_mac(mac):
                    ouis = tmpl["mac_ouis"] if tmpl else ["68:05:ca", "00:1b:21", "a4:bf:01"]
                    suggested = deriver.mac(f"nic_mac:{aid}", ouis)
                    warnings.append(
                        f"网卡 {aid} 的 MAC（{mac}）带有本地管理位或虚拟化 OUI；"
                        f"建议开启 pci.nic.rewrite_mac = true 或在 vm.toml 的 [[network]] 中显式设置 mac = \"{suggested}\""
                    )

    if has_vfio and has_virtual_vga:
        warnings.append(
            "检测到同时配置了 PCIe 直通设备与虚拟显卡（kiln-vga）；日常直通独显使用时建议在 vm.toml 中设 [display] type = \"none\""
        )

    # Kind of computer <-> processor coherence, unless the kind was set by hand
    laptop_cpu = is_laptop_cpu(cpu_name)
    if tmpl and laptop_cpu is not None:
        chassis_type = (profile["smbios"].get("chassis") or {}).get("chassis_type")
        laptop = tmpl["chassis_type"] == 10
        if chassis_type == tmpl["chassis_type"] and laptop_cpu != laptop:
            kinds = {True: "笔记本", False: "台式机"}
            warnings.append(
                f"{tmpl['label']} 是{kinds[laptop]}，处理器 {cpu_name} 是{kinds[laptop_cpu]}用的，两者对不上；不影响使用"
            )

    # Brand <-> PCI SubVendor coherence
    if sys_mfr and global_subvendor:
        u_mfr = sys_mfr.upper()
        for brand, want in BRAND_SUBVENDOR_MAP.items():
            if brand in u_mfr:
                if global_subvendor != want:
                    warnings.append(
                        f"品牌一致性提醒：SMBIOS 厂商为 {sys_mfr}，通常对应 PCI SubVendor {want}，当前为 {global_subvendor}"
                    )
                break

    if hard_issues:
        if strict:
            fail("硬件身份严格体检未通过：" + "；".join(hard_issues))
        for issue in hard_issues:
            warnings.append(f"硬件身份体检：{issue}")


# ---------------------------------------------------------------------------
# Entrypoint
# ---------------------------------------------------------------------------


def main() -> None:
    try:
        data = json.load(sys.stdin)
    except Exception as exc:
        fail(f"输入不是有效的 JSON：{exc}")

    if data.get("plan_version") != 2:
        fail(f"不支持的计划格式版本：{data.get('plan_version')}（本插件需要 plan_version = 2）")

    plugin_name = (data.get("plugin") or {}).get("name") or "hardware-profile"
    plan = data["plan"]
    # `[identity] brand`; one that is not in the table is meant for another plugin
    brand_preset = BRAND_PRESETS.get((plan.get("identity") or {}).get("brand"))
    raw_config = data.get("config")
    if raw_config is None and brand_preset:
        raw_config = {}
    if not isinstance(raw_config, dict) or not (raw_config or brand_preset):
        fail(
            '缺少插件配置，例如 config = { preset = "lenovo-legion", engine = "kiln-qemu" }'
        )

    user_cfg = validate_user_config(raw_config)
    has_explicit_sections = any(k in user_cfg for k in ("smbios", "acpi", "pci", "disks", "cpu", "virtualization"))
    preset = brand_preset or user_cfg.get("preset")
    if preset is None:
        if has_explicit_sections:
            preset = "custom"
        else:
            fail(
                '请指定 preset（如 "lenovo-legion"、"asus-rog"、"msi-mpg"、"gigabyte-aorus"、"dell-xps"、"auto"）'
                "或显式提供 smbios/acpi/pci/disks/cpu/virtualization 配置"
            )

    engine = user_cfg.get("engine", "kiln-qemu")
    is_kiln_qemu = engine == "kiln-qemu"

    host = data.get("host") or {}
    assets_dir = data.get("assets_dir")
    warnings: list[str] = []

    seed = user_cfg.get("seed") or (plan.get("identity") or {}).get("uuid") or plan.get("vm") or "kiln"
    deriver = Deriver(seed)

    tmpl = None
    battery_asset = None
    if preset == "custom":
        profile = {
            "smbios": {},
            "acpi": {},
            "pci": {},
            "disks": {"by_id": {}},
            "cpu": {},
            "virtualization": {},
            "audit": {"enabled": True, "strict": False},
        }
    else:
        preserve_serials = user_cfg.get("preserve_kiln_serials", False)
        profile, tmpl, battery_asset = build_preset_profile(preset, deriver, host, plan, preserve_serials)

    for section in ("smbios", "acpi", "pci", "disks", "cpu", "virtualization", "audit"):
        if section in user_cfg:
            profile[section] = merge_dict(profile[section], user_cfg[section])

    skipped_options: list[str] = []
    args = plan["qemu"]["args"]

    apply_smbios(args, profile["smbios"], plugin_name, is_kiln_qemu, skipped_options)
    apply_machine_and_acpi(plan, profile["acpi"], profile["pci"], plugin_name, battery_asset, assets_dir, is_kiln_qemu, skipped_options)
    apply_fwcfg(args, profile["smbios"], profile["acpi"], plugin_name)
    apply_devices(args, profile["pci"], profile["disks"], plugin_name, tmpl, deriver, is_kiln_qemu, skipped_options)
    apply_cpu(args, profile["cpu"], host, warnings)
    apply_virtualization(
        args,
        profile["virtualization"],
        profile["pci"],
        host,
        plugin_name,
        is_kiln_qemu,
        skipped_options,
        warnings,
    )
    apply_pci_ids(args, profile["pci"], plugin_name, is_kiln_qemu, skipped_options, warnings)

    if skipped_options:
        warnings.append(
            "当前 engine = \"stock\"，已跳过仅 kiln-qemu 支持的扩展参数："
            + "、".join(skipped_options)
        )

    run_audit(args, profile, tmpl, deriver, warnings)

    json.dump({"plan": plan, "warnings": warnings}, sys.stdout, ensure_ascii=False)


if __name__ == "__main__":
    main()
