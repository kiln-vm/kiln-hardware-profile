<div align="center">

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/banner-dark.svg">
  <source media="(prefers-color-scheme: light)" srcset="docs/images/banner-light.svg">
  <img alt="kiln-hardware-profile — a deterministic Kiln plan plugin that writes one coherent OEM hardware identity" src="docs/images/banner-light.svg" width="100%">
</picture>

<p>
  <a href="https://github.com/kiln-vm/kiln-hardware-profile/releases"><img alt="Release" src="https://img.shields.io/github/v/release/kiln-vm/kiln-hardware-profile?style=flat-square&color=6d28d9"></a>
  <a href="LICENSE"><img alt="License" src="https://img.shields.io/github/license/kiln-vm/kiln-hardware-profile?style=flat-square"></a>
  <img alt="Python 3.10+ standard library" src="https://img.shields.io/badge/python-3.10%2B%20stdlib-3776ab?style=flat-square">
  <img alt="Kiln Plan v2 plugin" src="https://img.shields.io/badge/kiln-plan%20v2%20plugin-c2410c?style=flat-square">
</p>

<p><b>English</b> · <a href="README.zh-CN.md">简体中文</a></p>

<p>
  <a href="#overview">Overview</a> ·
  <a href="#features">Features</a> ·
  <a href="#architecture">Architecture</a> ·
  <a href="#in-action">In action</a> ·
  <a href="#installation">Installation</a> ·
  <a href="#configuration">Configuration</a> ·
  <a href="#ecosystem">Ecosystem</a>
</p>

</div>

`hardware-profile` is a plan plugin for [Kiln](https://github.com/kiln-vm/kiln). Before a VM starts, it takes Kiln's
QEMU plan and writes one consistent OEM hardware identity into it: SMBIOS, ACPI table headers, firmware identity keys
for [kiln-ovmf](https://github.com/kiln-vm/kiln-ovmf), PCI subsystem IDs, NVMe/SATA/NIC descriptors and CPU flags all
describe the same vendor and model, picked deterministically from a seed. It is meant for Kiln users who want every
hardware descriptor of a VM to agree with every other one, without writing dozens of QEMU options by hand, and it checks
the result with a built-in coherence audit.

> [!TIP]
> **Recommended setup: the full kiln-vm stack.** Run VMs with [Kiln](https://github.com/kiln-vm/kiln), use
> [kiln-qemu](https://github.com/kiln-vm/kiln-qemu) as the QEMU binary and [kiln-ovmf](https://github.com/kiln-vm/kiln-ovmf) as the UEFI
> firmware, add [kiln-hardware-profile](https://github.com/kiln-vm/kiln-hardware-profile) for a coherent OEM hardware
> identity, and check the result inside Windows with [kiln-vm-check](https://github.com/kiln-vm/kiln-vm-check). Each
> part also works on its own with stock QEMU and OVMF, but only together does one identity reach
> SMBIOS, ACPI, PCI and the firmware: kiln-qemu patch 0002 adds the QEMU options
> kiln-hardware-profile writes, and kiln-ovmf applies the identity to the tables the firmware
> builds itself.

## Overview

The plugin is a single Python file with no dependencies outside the standard library. Kiln runs it in its plugin
sandbox on every `kiln plan` and every start; the plugin reads the plan as JSON on stdin and writes the edited plan back
on stdout. It keeps no state: the same VM and configuration always produce the same identity, and
`--skip-plugin hardware-profile` (or removing the `[[plugin]]` entry) gives Kiln's own plan again.

| | |
| :--- | :--- |
| Version | `v1.5.0` (`hardware-profile/plugin.toml`) |
| Kind | Kiln plan plugin, `plan_version = 2`, `timeout_ms = 5000` |
| Language | Python 3.10+, standard library only (`hardware-profile/hardware-profile.py`) |
| Platform | Kiln on Linux, x86_64 `q35` guests |
| Pairs with | [kiln-qemu](https://github.com/kiln-vm/kiln-qemu) patch `0002` for `engine = "kiln-qemu"`, plus `0004` for `virtualization`; upstream QEMU for `engine = "stock"`; [kiln-ovmf](https://github.com/kiln-vm/kiln-ovmf) reads the `-fw_cfg` keys |
| Tested baseline | Kiln `v0.11.0` + kiln-qemu `v1.2.2` + kiln-ovmf `v1.1.0` ([ROADMAP.md](ROADMAP.md)), 22/22 fixtures |
| License | [Apache-2.0](LICENSE) |

## Features

### Identity layers

- **SMBIOS Types 0, 1, 2, 3, 4, 11, 16 and 17.** The plugin adds Type 0 (BIOS vendor, version, date, release,
  `vm=off`, and `uefi=on` for a VM that boots UEFI firmware), merges vendor, product, version, SKU, family and serials
  into Kiln's own Type 1/2/3 entries, and adds Type 4 (socket, CPU manufacturer and version, speeds,
  `processor-family`), Type 11 OEM strings and Type 17 memory. With `engine = "kiln-qemu"` it also writes
  `chassis-type` (10 for laptop presets, 3 for desktop presets), Type 4 `processor-characteristics=auto` (from the CPU
  the VM gets), Type 16 `error-correction=3` (memory without error correction) and Type 17 `form_factor`
  (13 = SODIMM, 9 = DIMM) and `mem_type=34` (DDR5).
- **Vendor-style serials.** System, board and chassis serials follow the pattern of the preset's vendor (for example
  `PF4…` / `L1HF…` for Lenovo, `CN0…-A00` boards for Dell). Set `preserve_kiln_serials = true` to keep the serials
  Kiln generated instead.
- **Memory that matches the VM.** The Type 17 part number comes from a DDR5 pool chosen by the VM's `-m` size
  (up to 8 GiB, up to 16 GiB, larger) and by form factor: SODIMM parts such as `M425R…` or `HMCG66MEBSA092N` on
  laptops, DIMM parts such as `M323R…`, `KF560C36-16` or `CMK32GX5M2B5600C36` on desktops.
- **CPU description from the host.** Type 4 `version` uses the host's CPU model name when it is a plain printable name;
  otherwise the plugin picks a matching CPU for the host vendor and form factor (Ryzen 9 7945HX, Ryzen 7 7800X3D,
  Core i9-13900HX, Core i7-13700K and others). The socket (`FP7r2`, `AM5`, `BGA1964`, `LGA1700`) follows the same rule.
- **ACPI table headers.** `-machine x-oem-id` and `x-oem-table-id` are set from the preset; with `kiln-qemu` the plugin
  also sets `x-oem-creator-id`, `x-fwcfg-acpi=off` (omits the `QEMU0002` fw_cfg ACPI device) and `x-acpi-waet=off`
  (omits the `WAET` table). `-global ICH9-LPC.enable_tco=off` turns off the ICH9 TCO watchdog when `disable_tco` is on.
- **Firmware identity through `-fw_cfg`.** Standard `-fw_cfg name=opt/org.kiln/…,string=…` entries carry the firmware
  vendor, the firmware revision (`release` `1.59` becomes `0x0001003b`), and the ACPI OEM ID, table ID, creator ID and
  OEM revision. kiln-ovmf reads them to set `FirmwareVendor`, `FirmwareRevision` and the headers of the ACPI tables it
  builds, so one firmware image serves every preset.
- **ACPI battery tables.** Eight precompiled AC + battery SSDTs live in `hardware-profile/assets/`, each with the same
  OEM ID, table ID and creator ID as its preset (one per Lenovo BIOS revision `LPCN52WW`, `LPCN56WW`, `LPCN59WW`,
  `LPCN61WW`). Laptop presets attach theirs automatically as a Kiln `file` resource; desktop presets do so only with
  `acpi.auto_battery = true`. The automatic table is skipped when the plan already has an `-acpitable`; `acpi.tables`
  attaches your own list instead.
- **PCI subsystem IDs.** With `kiln-qemu` the plugin sets the q35 global `x-pci-subvendor-id` / `x-pci-subdevice-id`
  and `x-id-*` on every `pcie-root-port`, on `qemu-xhci` and on the NIC. Root-port and xHCI vendor/device IDs follow the
  host CPU vendor (`0x1022` AMD or `0x8086` Intel parts).
- **PCI IDs of single devices (optional).** `pci.chipset` sets the IDs of the parts that belong to the mainboard (host
  bridge, LPC, SATA, SMBus), `pci.by_id.<argument id>` those of one device, also of a sound card you added yourself.
  Neither is written by default.
- **NVMe, SATA and CD-ROM descriptors.** NVMe gets a model, firmware version and PCI IDs from a pool of six drives
  (Samsung, WD_BLACK, SK hynix, KIOXIA, Crucial), `ioeventfd=on`, and an `nvme-subsys` + `nvme-ns` split so the
  controller reports a SubNQN such as `nqn.2018-01.com.samsung:<serial>`. SATA disks (`ide-hd`) get one of three
  models, CD-ROMs get `HL-DT-ST DVDRAM GUE1N`. `disks.by_id.<id>` overrides a single disk.
- **NIC model and MAC.** `pci.nic.model` switches the NIC driver to `e1000e` or `igb` (Kiln `v0.9.2+` also offers
  `[[network]] model = "igb"` natively). With `rewrite_mac` (on in presets) a MAC that is empty, has the
  locally-administered bit set, or uses a hypervisor OUI (`52:54:00`, `00:0c:29`, `00:50:56`, `08:00:27`, `00:15:5d`)
  is replaced by a deterministic one under one of the preset's vendor OUIs. A vendor MAC written in `vm.toml` is kept.
- **CPU flags.** `cpu.mode = "hidden"` (the preset default) removes all `hv-*` options and sets `kvm=off,hypervisor=off`
  on `-cpu`; when it removed `hv-*` options it also sets `invtsc=on` if the host reports `constant_tsc` and a `tsc`
  clocksource. `cpu.mode = "keep"` leaves `-cpu` alone; `hide_kvm`, `hide_hypervisor` and `strip_hyperv` control each
  part separately.

### AMD virtualization (optional)

For running virtual machines inside the guest. Both parts are off by default and are for AMD hosts; on an Intel host
they are skipped with a warning:

- **AMD IOMMU.** `virtualization.iommu = true` adds QEMU's `AMDVI-PCI` and `amd-iommu` (`dma-remap=on`) in slot `0x1e` of
  `pcie.0`, before all other devices. With `engine = "kiln-qemu"` it also sets `x-slot-alias`, which lets several
  functions of one card, such as graphics and HDMI audio, be passed through together. Presets fill in its PCI IDs: the
  device is from the same chip as the root ports, the subsystem ID is that of the other devices.
- **Number of ASIDs.** `virtualization.svm_asids` sets how many virtual machines AMD-V can tell apart; without it QEMU
  uses `16`. kiln-qemu's
  [PARAMETERS.md](https://github.com/kiln-vm/kiln-qemu/blob/main/docs/kiln-qemu/PARAMETERS.md) shows how to read the
  host's own number.

Limits:

- With `engine = "stock"`, functions that share an IOMMU group on the host cannot be passed through together with the
  IOMMU: QEMU stops with an error. Devices in different slots that share a group do not work with either engine. The
  plugin warns in both cases.
- With `engine = "stock"` the IOMMU needs QEMU 10.2 or later, the first version with `dma-remap`.
- The guest's IOMMU does not remap interrupts, because Kiln leaves QEMU's interrupt controller in the kernel. A Linux
  guest can then pass a device on to its own virtual machines only with VFIO's `allow_unsafe_interrupts` set.
- Once the guest translates addresses through the IOMMU, small disk reads and writes get slower (4K reads fell to about
  30 % in a small Linux guest with an emulated disk).

### Presets and determinism

- **Five OEM presets** (`lenovo-legion`, `asus-rog`, `msi-mpg`, `gigabyte-aorus`, `dell-xps`) plus `auto` (alias
  `random`), which picks one of them from the seed, and `custom`, which starts empty and applies only the sections you
  write. See the [preset gallery](#presets) below.
- **Brand by command.** The plugin offers Kiln the brands `lenovo`, `asus`, `msi`, `gigabyte` and `dell`, so
  `kiln vm identity create <vm> --brand dell` gives a VM new numbers and that brand's preset, and
  `kiln vm identity use <vm> <number>` brings an earlier computer back.
- **One seed, one identity.** Every choice is `SHA-256(seed ‖ 0x00 ‖ "kiln-hardware-profile-v1:" ‖ label)`. The seed
  is `config.seed`, else the plan's `identity.uuid`. No random numbers, clock or network are used, and
  `kiln plugin test` runs every fixture twice to confirm it.
- **Explicit sections win.** `smbios`, `acpi`, `pci`, `disks`, `cpu`, `virtualization` and `audit` tables are merged over
  the preset, so a preset can be adjusted one key at a time.

### Engines and safety

- **Two engine modes.** `engine = "kiln-qemu"` (default) writes every option, including those added by kiln-qemu
  patch `0002`, and by `0004` when `virtualization` is set. `engine = "stock"` writes only options
  upstream QEMU understands, falls back to `use-intel-id=on` for NVMe, and names every skipped option in one warning. The
  [layer map](#layer-map) shows which is which.
- **Strict input checking.** Unknown keys, non-ASCII or path-like strings, over-long ACPI IDs (6/8/4 bytes), IDs
  outside `0x0001`–`0xfffe` and asset names with `/` or `..` stop the plugin with exit code 1 and a message, so a typo
  never starts a half-configured VM.
- **Coherence audit.** After all layers are written, the plugin checks the final plan for strings and PCI IDs that
  contradict the identity and for inconsistent combinations. Findings are warnings; with `audit.strict = true`, hard
  issues make the plugin exit 1 and the VM does not start. See [Coherence audit](#coherence-audit).
- **Kiln stays in charge.** The plugin only proposes a plan. kilnd checks it against the plugin option whitelist,
  allows `file` resources only from the plugin's own `assets/`, and tags every argument the plugin added or changed.

## Architecture

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/architecture-dark.svg">
  <source media="(prefers-color-scheme: light)" srcset="docs/images/architecture-light.svg">
  <img alt="Architecture: kilnd sends plan, config and host info; the plugin resolves a preset and seed, writes six layers and the optional AMD virtualization, applies the engine mode, audits, and returns a Plan v2" src="docs/images/architecture-light.svg" width="100%">
</picture>

1. **Input.** kilnd starts `hardware-profile.py` without network access and passes one JSON object: the plan
   (`qemu.args`, `identity`, `resources`), the `[[plugin]]` `config` table, read-only host information (CPU vendor,
   model, flags, clocksources) and the path of `assets/`.
2. **Resolve.** The config is validated, the preset is chosen (`auto` uses the seed), and the preset's catalogue is
   turned into one profile. Explicit config sections are merged on top.
3. **Layers.** SMBIOS, ACPI, firmware keys, PCI, disks and CPU are written into the existing arguments by ID
   (`machine`, `cpu`, `smbios-type1`, `disk0`, …) or added with `hardware-profile:`-prefixed IDs. If `virtualization` is
   set, its options are added last.
4. **Engine.** In `stock` mode options that need kiln-qemu are left out and listed in a warning.
5. **Audit and output.** The audit runs on the final argument list; the plugin prints `{ "plan": …, "warnings": […] }`.
   kilnd shows each warning as a note in `kiln plan` and marks the plugin's arguments `added by` / `changed by`.

## How it works

```mermaid
flowchart LR
    A["kilnd runs the plugin<br/>(no network, own user)"] --> B{"config valid?"}
    B -- "no" --> X["exit 1<br/>plan HAS ERRORS"]
    B -- "yes" --> C["preset + seed<br/>SHA-256 deriver"]
    C --> D["SMBIOS · ACPI · fw_cfg<br/>PCI · disks · CPU<br/>AMD virtualization (optional)"]
    D --> E{"engine"}
    E -- "kiln-qemu" --> F["all options incl.<br/>those of kiln-qemu"]
    E -- "stock" --> G["upstream options<br/>+ skipped-list warning"]
    F --> H["coherence audit"]
    G --> H
    H -- "strict &amp; hard issue" --> X
    H -- "ok / warnings" --> I["Plan v2 JSON<br/>back to kilnd"]
```

How the seed becomes an identity:

```mermaid
flowchart TB
    S["config.seed<br/>or plan.identity.uuid"] --> P{"preset = auto?"}
    P -- "yes" --> Q["pick(preset)"]
    P -- "no" --> T["named preset"]
    Q --> T
    T --> R["pick(bios_release) → BIOS version,<br/>ACPI table ID, battery SSDT"]
    T --> M["pick(sys_model, board_prod, subdevice)"]
    T --> N["pick(memory, nvme0, sata0, rp_did, xhci_did)"]
    T --> O["serials in the vendor style<br/>NIC MAC under a vendor OUI"]
```

### Presets

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/presets-dark.svg">
  <source media="(prefers-color-scheme: light)" srcset="docs/images/presets-light.svg">
  <img alt="The five built-in OEM presets with their BIOS, ACPI, PCI, MAC OUI and battery data, plus auto and custom" src="docs/images/presets-light.svg" width="100%">
</picture>

| Preset | Form factor | System / board | ACPI OEM · table · creator | PCI SubVendor | Battery SSDT |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `lenovo-legion` | Laptop, `chassis-type=10`, SODIMM | `LENOVO` Legion Pro 5 / Pro 7, R9000P, Y9000P | `LENOVO` · `LPCN52WW`…`LPCN61WW` · `LPCN` | `0x17aa` | auto, `L22C4PC0` (one file per BIOS revision) |
| `asus-rog` | Desktop, `chassis-type=3`, DIMM | `ASUS` / `ASUSTeK COMPUTER INC.` ROG STRIX, TUF GAMING | `ALASKA` · `A M I` · `AMI` | `0x1043` | opt-in, `C41N2101` |
| `msi-mpg` | Desktop, `chassis-type=3`, DIMM | `Micro-Star International Co., Ltd.` MS-7D75 / 7D70 / 7D91 | `ALASKA` · `A M I` · `AMI` | `0x1462` | opt-in, `BTY-M6M` |
| `gigabyte-aorus` | Desktop, `chassis-type=3`, DIMM | `Gigabyte Technology Co., Ltd.` X670 / B650 / Z790 AORUS | `ALASKA` · `A M I` · `AMI` | `0x1458` | opt-in, `GAG-N4A` |
| `dell-xps` | Laptop, `chassis-type=10`, SODIMM | `Alienware` m16 / m18, XPS 15 9530 | `DELL` · `CBX3` · `ASL` | `0x1028` | auto, `DELL 8WRCR` |
| `auto` / `random` | from the chosen preset | one of the five, picked from the seed | | | |
| `custom` | only what you set | only the sections you write | | | `acpi.tables` |

Models and boards are chosen per host CPU vendor (AMD or Intel lists). The battery tables are described in
[hardware-profile/assets/README.md](hardware-profile/assets/README.md).

`[identity] brand` in the VM configuration, which `kiln vm identity` writes, picks one of the five by brand and wins
over `preset`: `lenovo` → `lenovo-legion`, `asus` → `asus-rog`, `msi` → `msi-mpg`, `gigabyte` → `gigabyte-aorus`,
`dell` → `dell-xps`. Your other `config` keys still apply.

### Layer map

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/layer-map-dark.svg">
  <source media="(prefers-color-scheme: light)" srcset="docs/images/layer-map-light.svg">
  <img alt="Layer map: options written per layer, marking those that need a kiln-qemu patch" src="docs/images/layer-map-light.svg" width="100%">
</picture>

Options with a badge exist only in kiln-qemu: patch `0002` adds `chassis-type`, `processor-characteristics`,
`error-correction`, `form_factor`, `mem_type` and more to `-smbios`, `x-oem-creator-id`, `x-fwcfg-acpi` and
`x-acpi-waet` to `-machine`, `x-id-*` to PCI devices, and `x-pci-subvendor-id` / `x-pci-subdevice-id` to q35; `0004`
adds `x-slot-alias` to `amd-iommu` and `x-svm-asids` to `-cpu`. These are the patch numbers since kiln-qemu `v1.2.1`.
Everything else is upstream QEMU syntax and is written with either engine.

### Coherence audit

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/audit-dark.svg">
  <source media="(prefers-color-scheme: light)" srcset="docs/images/audit-light.svg">
  <img alt="Coherence audit: hard issues versus warnings, and when strict mode stops the VM" src="docs/images/audit-light.svg" width="100%">
</picture>

Hard issues are values that contradict an OEM identity: the strings `QEMU`, `BOCHS`, `BXPC`, `SEABIOS`, `RED HAT`,
`REDHAT`, `VIRTIO` or `OVMF` in SMBIOS fields, ACPI OEM IDs, `opt/org.kiln/*` values or storage model/serial/NQN, and the
PCI vendor IDs `0x1af4`, `0x1b36`, `0x1234` in subsystem or `x-id-*` overrides. Warnings flag combinations that do not
fit together, such as a Lenovo Type 1 manufacturer with a non-`0x17aa` SubVendor, a desktop preset with the name of a
laptop processor, or a `vfio-pci` passthrough device next to Kiln's virtual VGA. The plugin's messages are written in
Chinese.

## In action

All pictures below are real output from Kiln `v0.11.0` and this plugin `v1.5.0` (lines cut where marked `…`, long
lines wrapped at the terminal width, scratch paths replaced with the installed paths).

**Fixture tests**: run from the repository root; every case runs twice in Kiln's plugin sandbox.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/term-plugin-test-dark.svg">
  <source media="(prefers-color-scheme: light)" srcset="docs/images/term-plugin-test-light.svg">
  <img alt="kiln plugin test hardware-profile: 22 passed, 0 failed" src="docs/images/term-plugin-test-light.svg">
</picture>

**Plan preview** of a Windows VM with `preset = "lenovo-legion"`, `engine = "kiln-qemu"`. The `set by plugins`
section lists each argument the plugin added or changed; `identity` shows the computer the guest sees. Its MAC
`c8:5b:76:…` is in a Lenovo OUI from the preset; the one Kiln itself generated, `7a:43:9b:…`, has the
locally-administered bit set.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/term-plan-dark.svg">
  <source media="(prefers-color-scheme: light)" srcset="docs/images/term-plan-light.svg">
  <img alt="kiln plan win11 with hardware-profile (preset lenovo-legion)" src="docs/images/term-plan-light.svg">
</picture>

The same VM with `kiln plan win11 --skip-plugin hardware-profile` and without:

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/before-after-dark.svg">
  <source media="(prefers-color-scheme: light)" srcset="docs/images/before-after-light.svg">
  <img alt="The win11 demo VM plan with hardware-profile skipped and applied, side by side" src="docs/images/before-after-light.svg" width="100%">
</picture>

**Stock engine**: `preset = "asus-rog"`, `engine = "stock"`. `chassis-type`, `processor-characteristics`,
`error-correction`, `form_factor`/`mem_type` and the `x-*` options are not written, NVMe falls back to `use-intel-id=on`, and one warning lists what was skipped.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/term-stock-dark.svg">
  <source media="(prefers-color-scheme: light)" srcset="docs/images/term-stock-light.svg">
  <img alt="kiln plan with engine = stock: skipped options listed in a warning" src="docs/images/term-stock-light.svg">
</picture>

**Audit**: two fixtures planned directly. The first gets two warnings (a `hypervisor=off` with `hv-*` still present,
and a Lenovo manufacturer with the ASUS SubVendor `0x1043`); the second sets `audit.strict = true` with a
`QEMU Standard` manufacturer and the vendor ID `0x1af4`, so the plan cannot start.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/term-audit-dark.svg">
  <source media="(prefers-color-scheme: light)" srcset="docs/images/term-audit-light.svg">
  <img alt="Audit warnings and a strict-mode failure in kiln plan" src="docs/images/term-audit-light.svg">
</picture>

## Requirements

| Component | Version | Notes |
| :--- | :--- | :--- |
| [Kiln](https://github.com/kiln-vm/kiln) | `v0.11.0`+ | older versions do not know `brands` in `plugin.toml` and refuse the plugin: update Kiln first; they work with `v1.4.0` of this plugin |
| Python | 3.10+ on the host | standard library only; started via `#!/usr/bin/env python3` |
| QEMU | recommended: [kiln-qemu](https://github.com/kiln-vm/kiln-qemu) `v1.1.4`+, required for `engine = "kiln-qemu"` (the default) | older kiln-qemu versions reject `processor-characteristics` and `error-correction`, so the VM does not start; `virtualization` needs `v1.2.0`+; upstream QEMU works with `engine = "stock"`, which skips the patched options |
| Firmware | recommended: [kiln-ovmf](https://github.com/kiln-vm/kiln-ovmf) `v1.1.0`+ | reads the `opt/org.kiln/*` keys; set `acpi.fw_cfg = false` to omit them |
| Machine | x86_64, `q35` | the plugin edits Kiln's `machine`, `cpu` and device arguments |

When kilnd runs as root under systemd, its unit must allow the plugin sandbox. The unit shipped with Kiln does; a
drop-in of your own must keep it that way, see [ROADMAP.md §4](ROADMAP.md#4-部署运维注意) (Chinese).

## Installation

Kiln requires the plugin directory name to match `name = "hardware-profile"` in `plugin.toml`, so the installable
plugin is the `hardware-profile/` subdirectory.

**From a release** (each release ships a tarball and `SHA256SUMS.txt`):

```bash
gh release download v1.5.0 -R kiln-vm/kiln-hardware-profile
sha256sum -c SHA256SUMS.txt
tar -xzf kiln-hardware-profile-v1.5.0.tar.gz
sudo kiln plugin install ./hardware-profile
```

**From source:**

```bash
git clone https://github.com/kiln-vm/kiln-hardware-profile.git
cd kiln-hardware-profile
kiln plugin test hardware-profile          # 22 fixtures, no root and no kilnd needed
sudo kiln plugin install hardware-profile  # → /usr/lib/kiln/plugins/hardware-profile
kiln plugin list                           # check that kilnd accepts it
```

Updating is the same `sudo kiln plugin install`; kilnd uses the new version on the next plan without a restart.

## Quick start

Add the plugin to a VM configuration:

```toml
[[plugin]]
name = "hardware-profile"
config = { preset = "lenovo-legion", engine = "kiln-qemu" }
```

Store the configuration and preview the result before booting:

```bash
kiln vm apply win11.toml
kiln plan win11                                   # full plan with "set by plugins"
kiln plan win11 --argv                            # only the QEMU command line
kiln plan win11 --skip-plugin hardware-profile    # Kiln's plan without the plugin
```

Change the whole computer later, also while the VM runs; it applies from the next start:

```bash
kiln vm identity list win11                       # every identity it has had, and the brands
kiln vm identity create win11 --brand dell        # new numbers, another brand
kiln vm identity use win11 1                      # back to the first one
```

Common variations:

```toml
# Upstream QEMU: only stock options, one warning lists what was skipped
config = { preset = "asus-rog", engine = "stock" }

# Pick a preset from the seed, and fix the seed so the numbers stay whatever the VM's identity is
config = { preset = "auto", seed = "office-pc-07" }

# To run virtual machines inside the guest: an AMD IOMMU, and as many ASIDs as the host has
config = { preset = "lenovo-legion", virtualization = { iommu = true, svm_asids = 32768 } }

# Desktop preset with its battery SSDT, keep Kiln's own serials, block the start on hard audit issues
[[plugin]]
name = "hardware-profile"
[plugin.config]
preset = "msi-mpg"
preserve_kiln_serials = true
acpi = { auto_battery = true }
audit = { strict = true }
```

A `custom` profile writes only what you give it (shortened from the `custom-override-and-cpu` fixture):

```toml
[[plugin]]
name = "hardware-profile"
[plugin.config]
engine = "kiln-qemu"
[plugin.config.smbios.system]
manufacturer = "Micro-Star International Co., Ltd."
product = "MS-7D75"
[plugin.config.acpi]
oem_id = "ALASKA"
oem_table_id = "A M I"
oem_creator_id = "AMI"
hide_fwcfg = true
[plugin.config.pci]
subvendor_id = "0x1462"
subdevice_id = "0x7d75"
[plugin.config.disks.by_id.disk0]
model = "Samsung SSD 990 PRO 1TB"
vendor_id = "0x144d"
device_id = "0xa80c"
[plugin.config.cpu]
hide_kvm = true
hide_hypervisor = true
strip_hyperv = true
```

## Configuration

All keys live in the `[[plugin]]` `config` table. Unknown keys are errors. "Preset" in the default column is the value
a named preset (or `auto`) uses; in `custom` mode a section has no effect unless you write it.

### Top level

| Key | Values | Default |
| :--- | :--- | :--- |
| `preset` | `lenovo-legion`, `asus-rog`, `msi-mpg`, `gigabyte-aorus`, `dell-xps`, `auto`, `random`, `custom` | `custom` if any of `smbios`/`acpi`/`pci`/`disks`/`cpu`/`virtualization` is given, otherwise required, unless `[identity] brand` is set, which wins |
| `engine` | `"kiln-qemu"`, `"stock"` | `"kiln-qemu"` |
| `seed` | printable ASCII, up to 128 chars; with one set here, `kiln vm identity` changes the brand but not the numbers | the plan's `identity.uuid` |
| `preserve_kiln_serials` | `true` / `false`: keep Kiln's system, board and chassis serials | `false` |

### `smbios`

| Key | Fields | Written as |
| :--- | :--- | :--- |
| `bios` | `vendor`, `version`, `date`, `release` (`"major.minor"`), `uefi` (preset: `true` with UEFI firmware), `vm_off` (preset: `true`) | `-smbios type=0`; `vm=off`, `uefi=on/off` |
| `system` | `manufacturer`, `product`, `version`, `serial`, `sku`, `family` | merged into Kiln's `smbios-type1` |
| `board` | `manufacturer`, `product`, `version`, `serial`, `asset`, `location` | merged into `smbios-type2` |
| `chassis` | `manufacturer`, `version`, `serial`, `asset`, `sku`, `chassis_type` (1–255) | merged into `smbios-type3`; `chassis-type` needs `kiln-qemu` |
| `cpu` | `socket`, `manufacturer`, `version`, `max_speed`, `current_speed`, `family`, `serial`, `asset`, `part` | `-smbios type=4` (`sock_pfx`, `max-speed`, `current-speed`, `processor-family`) |
| `cpu` (characteristics) | `characteristics` (`"auto"`: from the VM's CPU, `"off"`: not written; preset: `"auto"`); one by one `64bit`, `multi_core`, `hw_thread`, `nx`, `virt`, `power_control` (`true` / `false`, win over `auto`) | `processor-characteristics` and `processor-*` on `-smbios type=4`; need `kiln-qemu` |
| `oem_strings` | list of strings | `-smbios type=11,value=…` |
| `memory` | `locator_prefix`, `bank`, `manufacturer`, `part`, `serial`, `asset`, `speed`, `form_factor`, `mem_type`, `total_width`, `data_width`, `type_detail` | `-smbios type=17`; the five from `form_factor` on need `kiln-qemu` |
| `memory` (error correction) | `error_correction` (1–7: `3` none, `5` single-bit ECC, `6` multi-bit ECC; preset: `3`) | `-smbios type=16,error-correction=…`; needs `kiln-qemu` |

### `acpi`

| Key | Effect | Preset default |
| :--- | :--- | :--- |
| `oem_id` (≤ 6), `oem_table_id` (≤ 8) | `-machine x-oem-id`, `x-oem-table-id`; also sent as `-fw_cfg` keys | from the preset |
| `oem_creator_id` (≤ 4) | `-machine x-oem-creator-id` (`kiln-qemu`); `-fw_cfg` key | from the preset |
| `oem_revision` | `-fw_cfg opt/org.kiln/acpi-oem-revision` only | unset |
| `hide_fwcfg` | `x-fwcfg-acpi=off`: omits the `QEMU0002` fw_cfg ACPI device (`kiln-qemu`) | `true` |
| `hide_waet` | `x-acpi-waet=off`: omits the `WAET` table (`kiln-qemu`) | `true` |
| `disable_tco` | `-global ICH9-LPC.enable_tco=off` | `true` |
| `auto_battery` | attach the preset's battery SSDT from `assets/` | `true` on laptops, `false` on desktops |
| `fw_cfg` | write the `opt/org.kiln/*` keys | `true` (also in `custom`) |
| `tables` | list of `.aml` file names in `assets/`, attached instead of the automatic battery | `[]` |

### `pci`

| Key | Effect |
| :--- | :--- |
| `subvendor_id`, `subdevice_id` | q35 global `x-pci-subvendor-id` / `x-pci-subdevice-id` (`kiln-qemu`) |
| `root_port` | `vendor_id`, `device_id`, `subvendor_id`, `subdevice_id` → `x-id-*` on every `pcie-root-port` (`kiln-qemu`) |
| `xhci` | same four keys → `x-id-*` on `qemu-xhci` (`kiln-qemu`) |
| `iommu` | same four keys → `x-id-*` on `AMDVI-PCI` (`kiln-qemu`), the device that `virtualization.iommu = true` adds; `device_id` follows `root_port.device_id` when that is `0x14db`, `0x14dd` or `0x1483` |
| `nic` | `model` (`e1000e` \| `igb`), `subvendor_id`, `subdevice_id` (`kiln-qemu`), `rewrite_mac` (preset: `true`) |
| `chipset` | the same four keys for each of `host_bridge`, `lpc`, `sata` and `smbus` → `-global <driver>.x-id-*` on the parts that belong to the mainboard (`kiln-qemu`); `host_bridge` takes no `device_id`, because the firmware recognizes the mainboard by it |
| `by_id.<argument id>` | same four keys → `x-id-*` on this one device (`kiln-qemu`); wins over the keys above and over `disks` |

IDs are written as `"0x17aa"` (or an integer) between `0x0001` and `0xfffe`.

The argument ID in `by_id` is the `id` of the device in the plan; list them with
`kiln plan <vm> --json | jq -r '.qemu.args[] | select(.flag == "-device") | .id'`. It works for Kiln's own devices and
for those you add in `[qemu] extra_args`:

```toml
[plugin.config.pci.chipset]
sata = { subvendor_id = "0x17aa", subdevice_id = "0x3820" }
[plugin.config.pci.by_id]
net0 = { vendor_id = "0x8086", device_id = "0x15fa" }
"extra:1" = { subdevice_id = "0x1004" }    # the second argument in extra_args
```

- A device that is not in the plan, or a real device that is passed through, is left alone with a warning.
- USB devices, SATA disks and the TPM have no such IDs: QEMU rejects the option and the VM does not start.
- With another `vendor_id` or `device_id` the guest may not find a driver for the device.

### `disks`

| Key | Effect |
| :--- | :--- |
| `nvme` | `model`, `firmware_version`, `serial`, `subnqn`, `use_subsys`, `ioeventfd`, `use_intel_id`, and `vendor_id` / `device_id` / `subvendor_id` / `subdevice_id` (`x-id-*`, `kiln-qemu`) |
| `sata` | `model`, `serial` for `ide-hd` disks |
| `cdrom` | `model`, `serial` for `ide-cd` drives |
| `by_id.<disk id>` | the `nvme` keys for one disk, merged over the defaults above |

### `virtualization`

For AMD hosts only. With the `kiln-qemu` engine it needs kiln-qemu `v1.2.0`+: older versions reject the two options, so
the VM does not start.

| Key | Effect | Default |
| :--- | :--- | :--- |
| `iommu` | `true`: add an AMD IOMMU; if the plan already has an IOMMU, none is added and a warning says so | `false` |
| `svm_asids` | `-cpu x-svm-asids`: the number of AMD-V ASIDs, 2 to 4294967295, whatever `cpu.mode` is (`kiln-qemu`) | unset, QEMU uses `16` |

### `cpu` and `audit`

| Key | Effect | Default |
| :--- | :--- | :--- |
| `cpu.mode` | `"hidden"`: remove `hv-*`, set `kvm=off,hypervisor=off`; `"keep"`: leave `-cpu` unchanged | `"hidden"` in presets, unset in `custom` |
| `cpu.hide_kvm`, `cpu.hide_hypervisor`, `cpu.strip_hyperv` | the three parts of `hidden`, one at a time | follow `cpu.mode` |
| `audit.enabled` | run the coherence audit | `true` |
| `audit.strict` | exit 1 on hard issues, so the VM does not start | `false` |

## Ecosystem

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/ecosystem-dark.svg">
  <source media="(prefers-color-scheme: light)" srcset="docs/images/ecosystem-light.svg">
  <img alt="The Kiln ecosystem: kiln-hardware-profile, kiln, kiln-qemu, kiln-ovmf, kiln-vm-check" src="docs/images/ecosystem-light.svg" width="100%">
</picture>

| Repository | Role | Latest | Language |
| :--- | :--- | :--- | :--- |
| [kiln](https://github.com/kiln-vm/kiln) | Orchestrator: `kilnd` daemon + `kiln` CLI | v0.11.1 | Rust |
| [kiln-qemu](https://github.com/kiln-vm/kiln-qemu) | QEMU 11.1.4 + patches by category | v1.2.2 | C |
| [kiln-ovmf](https://github.com/kiln-vm/kiln-ovmf) | Dynamic OEM UEFI firmware (edk2-stable202611) | v1.1.1 | EDK II / Python |
| [kiln-hardware-profile](https://github.com/kiln-vm/kiln-hardware-profile) | Plan v2 plugin: coherent OEM hardware identity | v1.5.0 | Python |
| [kiln-vm-check](https://github.com/kiln-vm/kiln-vm-check) | Windows guest identity & consistency inspector | v1.2.0 | Go |

## Documentation

- [ROADMAP.md](ROADMAP.md): version history, hardware-level options outside a plugin's reach, planned phases (Chinese).
- [hardware-profile/assets/README.md](hardware-profile/assets/README.md): the bundled battery SSDT tables.
- Kiln [PLUGINS.md](https://github.com/kiln-vm/kiln/blob/main/docs/PLUGINS.md): plugin protocol, sandbox, whitelist,
  testing and installation (Chinese).
- Kiln [CONFIG.md](https://github.com/kiln-vm/kiln/blob/main/docs/CONFIG.md#插件): the `[[plugin]]` table (Chinese).
- Kiln [HOST_TSC.md](https://github.com/kiln-vm/kiln/blob/main/docs/HOST_TSC.md): host TSC, referenced by the
  plugin's `invtsc` warning (Chinese).

## Development

The plugin has no build step. Tests are Kiln fixtures in `hardware-profile/tests/<case>/` (`vm.toml`, optional
`host.json`, `expect.json` with the expected diff):

```bash
kiln plugin test hardware-profile                                              # all fixtures
kiln plugin test hardware-profile --fixture hardware-profile/tests/asus-stock  # one fixture
kiln plugin test hardware-profile --bless                                      # rewrite expect.json after a deliberate change
kiln plugin input hardware-profile --fixture hardware-profile/tests/brand-mismatch-warn \
  | ./hardware-profile/hardware-profile.py | jq '.warnings'                     # run by hand, outside the sandbox
```

| Fixture | Checks |
| :--- | :--- |
| `lenovo-kiln-qemu` | full `lenovo-legion` identity on an AMD host; explicit vendor MAC kept; CD-ROM model |
| `asus-stock` | `asus-rog` on an Intel host with `engine = "stock"`; skipped-options warning |
| `dell-laptop-battery` | `dell-xps` with its automatic battery SSDT |
| `igb-16g-ram` | `pci.nic.model = "igb"` and the 16 GiB memory tier |
| `custom-override-and-cpu` | `custom` profile with explicit SMBIOS, ACPI, PCI, `by_id` disk and CPU keys |
| `preset-smbios-override` | your own values replace the preset's `uefi`, processor characteristics, memory widths and error correction |
| `brand-over-preset` | `[identity] brand = "dell"` wins over `preset = "lenovo-legion"`; the other `config` keys still apply |
| `brand-laptop-cpu-in-desktop` | a brand without any `config`; a desktop brand on a host with a laptop processor warns |
| `passthrough-vga-warn` | `cpu.mode = "keep"`; VFIO passthrough next to a virtual VGA warns |
| `brand-mismatch-warn` | Lenovo manufacturer with ASUS SubVendor; `hide_hypervisor` with `hv-*` left |
| `strict-audit-fail` | with `audit.strict = true` a `QEMU` string or the vendor ID of a virtual platform fails |
| `pci-by-id` | `pci.chipset` and `pci.by_id`: NIC, root port, a sound card added by hand; a passed-through or missing device only warns |
| `virtualization-passthrough` | IOMMU and ASID count next to a passed-through card with two functions; the IOMMU comes before them |
| `virtualization-stock` | the same card and a single device with `engine = "stock"`; warnings about the skipped options and the shared IOMMU group |
| `virtualization-split-group` | devices of one IOMMU group in two slots; a warning with `kiln-qemu` too |
| `virtualization-pci-ids` | the IOMMU's device ID follows a `pci.root_port` ID set by hand; `pci.iommu` overrides the preset |
| `virtualization-intel-host` | `virtualization` is skipped with a warning on an Intel host; on its own the section means `custom` |
| `virtualization-own-iommu` | no second IOMMU when the plan has one; the ASID count is written with `cpu.mode = "keep"` too |
| `invalid-svm-asids` | `svm_asids = 1` is rejected |
| `invalid-host-bridge-id` | `pci.chipset.host_bridge.device_id` is rejected |
| `invalid-hex` | `subvendor_id = "0x0000"` is rejected |
| `missing-config` | a `[[plugin]]` without `config` is rejected |

The pictures in `docs/images/` are generated by `tools/readme-art/kiln-hardware-profile.py` in the Kiln workspace.

## Project layout

```text
kiln-hardware-profile/
├── hardware-profile/              installable plugin (directory name = plugin name)
│   ├── plugin.toml                manifest: version 1.5.0, plan_version 2, timeout 5000 ms
│   ├── hardware-profile.py        the whole plugin: catalogues, layers, engine modes, audit
│   ├── assets/                    8 battery SSDTs (.aml) + README.md
│   └── tests/                     22 fixtures (vm.toml, host.json, expect.json)
├── docs/images/                   README pictures (light and dark)
├── README.md                      English (this file)
├── README.zh-CN.md                简体中文
├── ROADMAP.md                     baseline and roadmap (Chinese)
└── LICENSE                        Apache License 2.0
```

## License

Licensed under the [Apache License, Version 2.0](LICENSE).
