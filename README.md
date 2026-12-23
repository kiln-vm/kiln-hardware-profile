# kiln-hardware-profile

English | [简体中文](README.zh-CN.md)

**`hardware-profile`** is a deterministic [Kiln](https://github.com/kiln-vm/kiln) Plan v2 plugin that synthesizes a coherent OEM hardware identity across SMBIOS, ACPI, dynamic OVMF firmware (`-fw_cfg`), PCI/PCIe/NVMe/SATA/NIC identifiers, vendor OUI MAC addresses, and CPU flags. Designed to pair with [kiln-qemu](https://github.com/kiln-vm/kiln-qemu) and [kiln-ovmf](https://github.com/kiln-vm/kiln-ovmf) while remaining compatible with stock QEMU.

Removing or skipping the plugin (`--skip-plugin hardware-profile`) immediately restores Kiln's default plan with zero residual state.

> **Latest Release:** `v1.2.1` · **Requires:** Kiln Plan v2 (`v0.9.0+`; native `igb` requires `v0.9.2+`) · **Runtime:** Pure Python 3 stdlib (zero external dependencies)

---

## Architecture

![kiln-hardware-profile Architecture](assets/architecture.svg)

---

## How It Works

```mermaid
flowchart LR
    A["kilnd invokes plugin<br/>(NetNS Isolated Sandbox)"] --> B["Resolve Preset &amp;<br/>Deterministic Seed"]
    B --> C["Synthesize 6 Hardware Layers<br/>SMBIOS / ACPI / fw_cfg / PCI / Disk / CPU"]
    C --> D{"engine mode"}
    D -- "qemu-next" --> E["Emit full kiln-qemu<br/>0002-0004 extensions"]
    D -- "stock" --> F["Emit stock QEMU args &amp;<br/>warn skipped extensions"]
    E --> G["Built-in Coherence Auditor"]
    F --> G
    G -- "strict=true &amp; hard error" --> X["Exit Non-Zero<br/>Block VM Start"]
    G -- "OK / Warnings" --> H["Return Plan v2 JSON<br/>to kilnd Whitelist Check"]
```

### Key Features

1. **Coherent SMBIOS & Memory Profile (Type 0/1/2/3/4/11/17)**: Generates matching vendor, product, board, chassis (`chassis-type`), processor, OEM strings, and DDR5 memory module part numbers scaled to the VM's `-m` RAM size (`SODIMM` for laptop presets, `DIMM` for desktop presets).
2. **ACPI Alignment & Dynamic `kiln-ovmf` Sync**: Aligns motherboard ACPI headers, hides `QEMU0002` and `WAET`, disables `ICH9-LPC` TCO, and emits standard QEMU `-fw_cfg name=opt/org.kiln/...,string=...` keys consumed by [kiln-ovmf](https://github.com/kiln-vm/kiln-ovmf) to synchronize `EFI_SYSTEM_TABLE->FirmwareVendor`, `FirmwareRevision`, and `WSMT` / `BGRT` / `TPM2` headers dynamically.
3. **Full Bus PCI/NVMe/SATA/NIC Identity**: Sets Q35 global subvendor/subdevice IDs, PCIe Root Port Type-1 bridge SSVID (clearing default `0x1B36`), host-matched xHCI controller IDs, realistic NVMe model/firmware/`SubNQN`/PCI IDs, SATA/CD-ROM descriptors, and NIC SubVendor IDs.
4. **NIC Models & Authentic Vendor OUI MACs**: Works with Kiln `v0.9.2+` native `[[network]] model = "igb"` as well as plugin-side `pci.nic.model = "e1000e" | "igb"`. Automatically replaces locally-administered (`0x02`) or virtualized MAC prefixes with deterministic real-vendor OUI MACs while preserving explicit valid vendor MACs from `vm.toml`.
5. **Header-Synced ACPI Battery Tables**: Ships precompiled battery SSDT `.aml` assets byte-aligned with each preset's OEM/Table/Creator IDs (including all four Lenovo `LPCN52WW` / `LPCN56WW` / `LPCN59WW` / `LPCN61WW` BIOS revisions). Enabled automatically on laptop presets and opt-in on desktop presets.
6. **CPU Flag Policy & Single-VM Coherence Audit**: Defaults to `cpu.mode = "hidden"` under presets (strips `hv-*`, sets `kvm=off,hypervisor=off`, preserves `invtsc=on`) and validates the final plan for virtual markers, `0x1AF4`/`0x1B36` leaks, brand/SubVendor mismatches, half-hidden CPU flags, and passthrough/virtual GPU conflicts.

---

## Built-in OEM Presets

| Preset | Form Factor | Platform Identity | Default Battery SSDT |
| :--- | :--- | :--- | :--- |
| `lenovo-legion` | Laptop (`chassis-type=10`, `SODIMM`) | Lenovo Legion Pro 7 (`LENOVO` / `LPCN*WW` / `0x17AA`) | Auto-attached |
| `asus-rog` | Desktop (`chassis-type=3`, `DIMM`) | ASUS ROG (`ALASKA` / `A M I` / `0x1043`) | Opt-in (`auto_battery = true`) |
| `msi-mpg` | Desktop (`chassis-type=3`, `DIMM`) | MSI MPG (`ALASKA` / `A M I` / `0x1462`) | Opt-in (`auto_battery = true`) |
| `gigabyte-aorus` | Desktop (`chassis-type=3`, `DIMM`) | Gigabyte AORUS (`ALASKA` / `A M I` / `0x1458`) | Opt-in (`auto_battery = true`) |
| `dell-xps` | Laptop (`chassis-type=10`, `SODIMM`) | Dell XPS (`DELL` / `0x1028`) | Auto-attached |
| `auto` | Seed-selected | Deterministically picks one preset from `seed` / `uuid` | Follows chosen preset |
| `custom` | User-defined | Applies only explicitly configured sections | Opt-in |

---

## Quick Start

### 1. Test & Install

Kiln requires the installed plugin directory name to match `name = "hardware-profile"` in `plugin.toml`, so the plugin payload lives in the `hardware-profile/` subdirectory:

```bash
# Run all 10 fixture tests inside Kiln's sandbox
kiln plugin test hardware-profile

# Install to /usr/lib/kiln/plugins/hardware-profile
sudo kiln plugin install hardware-profile
```

Or download a packaged release directly from [Releases](https://github.com/kiln-vm/kiln-hardware-profile/releases):

```bash
tar -xzf kiln-hardware-profile-v1.2.1.tar.gz
sudo kiln plugin install ./hardware-profile
```

### 2. Enable in `vm.toml`

```toml
[[plugin]]
name = "hardware-profile"
config = { preset = "lenovo-legion", engine = "qemu-next" }
```

Preview the exact resulting QEMU command before booting:

```bash
kiln plan win11
```

---

## Configuration Reference

| Key | Description | Default |
| :--- | :--- | :--- |
| `preset` | `lenovo-legion`, `asus-rog`, `msi-mpg`, `gigabyte-aorus`, `dell-xps`, `auto`, `custom` | `"custom"` when explicit sections exist |
| `engine` | `"qemu-next"` (emits all [kiln-qemu](https://github.com/kiln-vm/kiln-qemu) `0002`–`0004` extensions) or `"stock"` (emits only upstream QEMU args and warns on skipped fields) | `"qemu-next"` |
| `seed` | Deterministic derivation seed | `plan.identity.uuid` |
| `preserve_kiln_serials` | Keep Kiln's native generated serial numbers in preset mode | `false` |
| `smbios` | Override `bios`, `system`, `board`, `chassis` (`chassis_type`), `cpu`, `oem_strings`, `memory` (`form_factor`, `mem_type`) | Preset-generated |
| `acpi` | `oem_id`, `oem_table_id`, `oem_creator_id`, `oem_revision`, `hide_fwcfg`, `hide_waet`, `disable_tco`, `auto_battery`, `fw_cfg` (default `true`), `tables` (`.aml` files in `assets/`) | Preset-generated |
| `pci` | `subvendor_id`, `subdevice_id`, `root_port`, `xhci`, `nic` (`model`, `subvendor_id`, `subdevice_id`, `rewrite_mac`) | Preset & host CPU vendor |
| `disks` | `nvme` (model/firmware/`SubNQN`/`x-id-*`/`ioeventfd`), `sata`, `cdrom`, `by_id.<disk_id>` | Preset-generated |
| `cpu` | `mode = "hidden" \| "keep"`, or granular `hide_kvm`, `hide_hypervisor`, `strip_hyperv` | `"hidden"` in presets; unchanged in `custom` |
| `audit` | `enabled` (coherence check), `strict` (block VM start on hard errors) | `{ enabled = true, strict = false }` |

---

## Repository Structure

```text
kiln-hardware-profile/
├── assets/
│   └── architecture.svg             # Functional architecture diagram
├── hardware-profile/                # Installable Kiln Plan v2 plugin payload
│   ├── plugin.toml                  # Plugin manifest (v1.2.1, plan_version = 2)
│   ├── hardware-profile.py          # Single-file pure Python 3 implementation
│   ├── assets/                      # Precompiled OEM-synced battery .aml tables
│   └── tests/                       # 10 regression fixture cases (vm.toml + expect.json)
├── README.md                        # English documentation (default)
├── README.zh-CN.md                  # Simplified Chinese documentation
└── ROADMAP.md                       # Baseline, hardware alternatives & future phases
```

See [ROADMAP.md](ROADMAP.md) for hardware-level passthrough considerations and planned phases.

---

## License

Licensed under the [Apache License, Version 2.0](LICENSE).
