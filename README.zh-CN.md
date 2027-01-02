<div align="center">

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/banner-zh-dark.svg">
  <source media="(prefers-color-scheme: light)" srcset="docs/images/banner-zh-light.svg">
  <img alt="kiln-hardware-profile — 为 Kiln 启动计划写入一套前后一致的 OEM 硬件身份的确定性插件" src="docs/images/banner-zh-light.svg" width="100%">
</picture>

<p>
  <a href="https://github.com/kiln-vm/kiln-hardware-profile/releases"><img alt="Release" src="https://img.shields.io/github/v/release/kiln-vm/kiln-hardware-profile?style=flat-square&color=6d28d9"></a>
  <a href="LICENSE"><img alt="License" src="https://img.shields.io/github/license/kiln-vm/kiln-hardware-profile?style=flat-square"></a>
  <img alt="Python 3.10+ standard library" src="https://img.shields.io/badge/python-3.10%2B%20stdlib-3776ab?style=flat-square">
  <img alt="Kiln Plan v2 plugin" src="https://img.shields.io/badge/kiln-plan%20v2%20plugin-c2410c?style=flat-square">
</p>

<p><a href="README.md">English</a> · <b>简体中文</b></p>

<p>
  <a href="#概览">概览</a> ·
  <a href="#功能特性">功能特性</a> ·
  <a href="#架构">架构</a> ·
  <a href="#运行效果">运行效果</a> ·
  <a href="#安装">安装</a> ·
  <a href="#配置">配置</a> ·
  <a href="#生态">生态</a>
</p>

</div>

`hardware-profile` 是 [Kiln](https://github.com/kiln-vm/kiln) 的计划插件。虚拟机启动前，它读取 Kiln 生成的
QEMU 启动计划，把一套前后一致的 OEM 硬件身份写进去：SMBIOS、ACPI 表头、交给 [kiln-ovmf](https://github.com/kiln-vm/kiln-ovmf)
的固件身份键、PCI 子系统 ID、NVMe/SATA/网卡描述和 CPU 标志，全部指向同一个厂商和型号，并由种子确定性地选出。
它面向希望虚拟机各处硬件描述彼此对得上、又不想手写几十个 QEMU 参数的 Kiln 用户，最后还会用内置的一致性审计检查结果。

> [!TIP]
> **推荐搭配：完整的 kiln-vm 组件。** 用 [Kiln](https://github.com/kiln-vm/kiln) 管理虚拟机，用 [kiln-qemu](https://github.com/kiln-vm/kiln-qemu) 作为 QEMU、[kiln-ovmf](https://github.com/kiln-vm/kiln-ovmf) 作为 UEFI 固件，加上 [kiln-hardware-profile](https://github.com/kiln-vm/kiln-hardware-profile) 生成一致的 OEM 硬件身份，最后在 Windows 里用 [kiln-vm-check](https://github.com/kiln-vm/kiln-vm-check) 核对。各组件也能单独搭配原版 QEMU 和 OVMF 使用，但只有整套配合，同一份身份才能贯穿 SMBIOS、ACPI、PCI 和固件：kiln-qemu 的 0002 补丁提供 kiln-hardware-profile 写入的 QEMU 参数，kiln-ovmf 把身份写进固件自己生成的表。

## 概览

插件只有一个 Python 文件，只用标准库。Kiln 在每次 `kiln plan` 和每次启动时，都在插件沙箱里运行它：插件从 stdin
读入 JSON 形式的计划，把修改后的计划写回 stdout。插件不保存任何状态：同一台虚拟机、同一份配置总是得到同一套身份；
`--skip-plugin hardware-profile`（或删掉 `[[plugin]]` 条目）就回到 Kiln 自己的计划。

| | |
| :--- | :--- |
| 版本 | `v1.5.0`（`hardware-profile/plugin.toml`） |
| 类型 | Kiln 计划插件，`plan_version = 2`，`timeout_ms = 5000` |
| 语言 | Python 3.10+，只用标准库（`hardware-profile/hardware-profile.py`） |
| 平台 | Linux 上的 Kiln，x86_64 `q35` 客户机 |
| 配套 | `engine = "kiln-qemu"` 用 [kiln-qemu](https://github.com/kiln-vm/kiln-qemu) 补丁 `0002`，`virtualization` 另用 `0004`；`engine = "stock"` 用上游 QEMU；[kiln-ovmf](https://github.com/kiln-vm/kiln-ovmf) 读取 `-fw_cfg` 键 |
| 验证基线 | Kiln `v0.11.0` + kiln-qemu `v1.2.2` + kiln-ovmf `v1.1.0`（见 [ROADMAP.md](ROADMAP.md)），22/22 个测试用例通过 |
| 许可证 | [Apache-2.0](LICENSE) |

## 功能特性

### 身份层

- **SMBIOS Type 0、1、2、3、4、11、16、17。** 新增 Type 0（BIOS 厂商、版本、日期、release、`vm=off`，用 UEFI 固件
  启动的虚拟机还有 `uefi=on`）；把厂商、产品、版本、SKU、系列和序列号合并进 Kiln 自己的 Type 1/2/3；新增 Type 4
  （插槽、CPU 厂商与型号、频率、`processor-family`）、Type 11 OEM 字符串和 Type 17 内存。`engine = "kiln-qemu"`
  时还会写入 `chassis-type`（笔记本预设为 10，台式机预设为 3）、Type 4 的 `processor-characteristics=auto`
  （按虚拟机的 CPU 填写处理器特征）、Type 16 的 `error-correction=3`（内存不带纠错）以及 Type 17 的
  `form_factor`（13 = SODIMM，9 = DIMM）和 `mem_type=34`（DDR5）。
- **按厂商格式生成序列号。** 整机、主板、机箱序列号沿用预设厂商的格式（例如联想的 `PF4…` / `L1HF…`，
  戴尔主板的 `CN0…-A00`）。设 `preserve_kiln_serials = true` 则保留 Kiln 生成的序列号。
- **内存与虚拟机大小匹配。** Type 17 料号从 DDR5 料号池中选取，按虚拟机 `-m` 大小分档（8 GiB 以内、16 GiB 以内、
  更大）并区分形态：笔记本用 `M425R…`、`HMCG66MEBSA092N` 等 SODIMM 料号，台式机用 `M323R…`、`KF560C36-16`、
  `CMK32GX5M2B5600C36` 等 DIMM 料号。
- **CPU 描述取自宿主机。** 宿主机 CPU 型号名是普通可打印字符串时，Type 4 的 `version` 直接用它；否则按宿主机厂商和
  机身形态选一个对应型号（Ryzen 9 7945HX、Ryzen 7 7800X3D、Core i9-13900HX、Core i7-13700K 等）。插槽
  （`FP7r2`、`AM5`、`BGA1964`、`LGA1700`）按同样规则选取。
- **ACPI 表头。** 按预设设置 `-machine x-oem-id` 和 `x-oem-table-id`；`kiln-qemu` 下还会设置 `x-oem-creator-id`、
  `x-fwcfg-acpi=off`（不生成 `QEMU0002` fw_cfg ACPI 设备）和 `x-acpi-waet=off`（不生成 `WAET` 表）。
  开启 `disable_tco` 时写入 `-global ICH9-LPC.enable_tco=off`，关闭 ICH9 的 TCO 看门狗。
- **通过 `-fw_cfg` 传递固件身份。** 标准的 `-fw_cfg name=opt/org.kiln/…,string=…` 条目携带固件厂商、固件版本
  （`release` 为 `1.59` 时写成 `0x0001003b`）以及 ACPI 的 OEM ID、表 ID、Creator ID 和 OEM Revision。kiln-ovmf
  读取它们来设置 `FirmwareVendor`、`FirmwareRevision` 和它自己生成的 ACPI 表的表头，一份固件即可适配所有预设。
- **ACPI 电池表。** `hardware-profile/assets/` 内有 8 个预编译的 AC + 电池 SSDT，表头的 OEM ID、表 ID 和
  Creator ID 与各自预设一致（联想每个 BIOS 版本 `LPCN52WW`、`LPCN56WW`、`LPCN59WW`、`LPCN61WW` 各一份）。
  笔记本预设自动以 Kiln `file` 资源的形式挂载；台式机预设只在 `acpi.auto_battery = true` 时挂载。计划里已有
  `-acpitable` 时不自动挂载；设置 `acpi.tables` 则改为挂载你指定的列表。
- **PCI 子系统 ID。** `kiln-qemu` 下设置 q35 全局 `x-pci-subvendor-id` / `x-pci-subdevice-id`，并在每个
  `pcie-root-port`、`qemu-xhci` 和网卡上设置 `x-id-*`。Root Port 和 xHCI 的厂商/设备 ID 跟随宿主机 CPU 厂商
  （AMD 用 `0x1022`，Intel 用 `0x8086` 的型号）。
- **单个设备的 PCI ID（可选）。** `pci.chipset` 设置主板自带部件（主桥、LPC、SATA、SMBus）的 ID，
  `pci.by_id.<参数 ID>` 设置某一个设备的 ID，自己加的声卡也可以。默认都不写。
- **NVMe、SATA 与光驱描述。** NVMe 从 6 款硬盘（三星、WD_BLACK、SK hynix、铠侠、英睿达）中取型号、固件版本和
  PCI ID，开启 `ioeventfd=on`，并拆成 `nvme-subsys` + `nvme-ns`，让控制器报告形如
  `nqn.2018-01.com.samsung:<序列号>` 的 SubNQN。SATA 磁盘（`ide-hd`）取三种型号之一，光驱为
  `HL-DT-ST DVDRAM GUE1N`。`disks.by_id.<id>` 可单独覆盖某一块盘。
- **网卡型号与 MAC。** `pci.nic.model` 把网卡驱动换成 `e1000e` 或 `igb`（Kiln `v0.9.2+` 也可直接写
  `[[network]] model = "igb"`）。开启 `rewrite_mac`（预设默认开启）时，MAC 为空、带本地管理位，或使用虚拟化平台
  OUI（`52:54:00`、`00:0c:29`、`00:50:56`、`08:00:27`、`00:15:5d`）的，会换成预设厂商 OUI 下的确定性 MAC；
  `vm.toml` 里手写的厂商 MAC 原样保留。
- **CPU 标志。** `cpu.mode = "hidden"`（预设默认）移除全部 `hv-*` 选项，并在 `-cpu` 上设置 `kvm=off,hypervisor=off`；
  移除过 `hv-*` 时，若宿主机报告 `constant_tsc` 且有 `tsc` 时钟源，还会设置 `invtsc=on`。`cpu.mode = "keep"`
  不改 `-cpu`；`hide_kvm`、`hide_hypervisor`、`strip_hyperv` 可分别控制每一项。

### AMD 虚拟化（可选）

给要在客户机里再开虚拟机的人用。两项默认都不开，只用于 AMD 宿主机，在 Intel 宿主机上跳过并警告：

- **AMD IOMMU。** `virtualization.iommu = true` 加上 QEMU 的 `AMDVI-PCI` 和 `amd-iommu`（`dma-remap=on`），放在
  `pcie.0` 的 `0x1e` 槽，写在其他设备之前。`engine = "kiln-qemu"` 时还会打开 `x-slot-alias`，一张卡的几个功能（例如
  显卡的画面和声音）才能一起直通；预设会填上它的 PCI ID：型号与 Root Port 属于同一款芯片，子系统 ID 与其他设备一致。
- **ASID 数量。** `virtualization.svm_asids` 设置 AMD-V 能同时区分多少台虚拟机，不写时是 QEMU 的 `16`。宿主机自己的数量见
  kiln-qemu 的 [PARAMETERS.md](https://github.com/kiln-vm/kiln-qemu/blob/main/docs/kiln-qemu/PARAMETERS.md)。

限制：

- `engine = "stock"` 时，宿主机上同属一个 IOMMU 组的几个功能不能和 IOMMU 一起直通，QEMU 会报错退出；不同插槽的设备同属一个组时，
  两种引擎都不行。这两种情况插件都会警告。
- `engine = "stock"` 时，IOMMU 需要 QEMU 10.2 或更高版本，`dma-remap` 从这一版才有。
- 客户机里的 IOMMU 不做中断重映射，因为 Kiln 让 QEMU 的中断控制器留在内核里。Linux 客户机要把设备再直通给自己的虚拟机，
  需要打开 VFIO 的 `allow_unsafe_interrupts`。
- 客户机让 IOMMU 做地址转换后，小块磁盘读写会变慢（小型 Linux 客户机、模拟磁盘上，4K 读取降到约三成）。

### 预设与确定性

- **5 套 OEM 预设**（`lenovo-legion`、`asus-rog`、`msi-mpg`、`gigabyte-aorus`、`dell-xps`），外加按种子从中挑选一套的
  `auto`（别名 `random`），以及从空白开始、只应用你写的分节的 `custom`。详见下方[预设一览](#预设一览)。
- **用命令换品牌。** 插件向 Kiln 提供 `lenovo`、`asus`、`msi`、`gigabyte`、`dell` 五个品牌：
  `kiln vm identity create <虚拟机> --brand dell` 生成一套新编号并换成这个品牌的预设，
  `kiln vm identity use <虚拟机> <序号>` 换回以前的那台电脑。
- **一个种子，一套身份。** 每一次选择都是 `SHA-256(seed ‖ 0x00 ‖ "kiln-hardware-profile-v1:" ‖ label)`。种子取
  `config.seed`，没有时取计划的 `identity.uuid`。不用随机数、时钟和网络；`kiln plugin test` 会把每个用例跑两遍来确认。
- **显式分节优先。** `smbios`、`acpi`、`pci`、`disks`、`cpu`、`virtualization`、`audit` 会合并覆盖在预设之上，可以逐个键微调预设。

### 引擎与安全

- **两种引擎模式。** `engine = "kiln-qemu"`（默认）写入全部参数，包括 kiln-qemu 补丁 `0002` 新增的参数；
  写了 `virtualization` 时还有 `0004` 的。
  `engine = "stock"` 只写上游 QEMU 认识的参数，NVMe 退回 `use-intel-id=on`，并在一条警告里列出所有跳过的参数。
  哪些参数属于哪一类见[层映射](#层映射)。
- **严格的输入检查。** 未知字段、非 ASCII 或类似路径的字符串、超长的 ACPI ID（6/8/4 字节）、超出
  `0x0001`–`0xfffe` 的 ID，以及带 `/` 或 `..` 的资源文件名，都会让插件以退出码 1 报错，不会因为拼写错误启动一台
  只配了一半的虚拟机。
- **一致性审计。** 所有层写完后，插件检查最终计划里与身份矛盾的字符串和 PCI ID，以及彼此不搭的组合。发现的问题
  默认作为警告；`audit.strict = true` 时，硬错误会让插件退出 1，虚拟机不能启动。详见[一致性审计](#一致性审计)。
- **由 Kiln 把关。** 插件只提出计划。kilnd 按插件选项白名单检查，只接受来自插件自身 `assets/` 的 `file` 资源，并给
  插件新增或修改的每个参数标注来源。

## 架构

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/architecture-zh-dark.svg">
  <source media="(prefers-color-scheme: light)" srcset="docs/images/architecture-zh-light.svg">
  <img alt="架构：kilnd 传入计划、配置和宿主机信息；插件确定预设与种子，写入六层身份和可选的 AMD 虚拟化，按引擎模式取舍，审计后返回 Plan v2" src="docs/images/architecture-zh-light.svg" width="100%">
</picture>

1. **输入。** kilnd 在断网环境中启动 `hardware-profile.py`，传入一个 JSON 对象：计划（`qemu.args`、`identity`、
   `resources`）、`[[plugin]]` 的 `config` 表、只读的宿主机信息（CPU 厂商、型号、标志、时钟源）以及 `assets/` 路径。
2. **解析。** 校验配置，选定预设（`auto` 由种子决定），把预设目录展开成一份身份档案，再把显式配置分节合并上去。
3. **写入各层。** SMBIOS、ACPI、固件键、PCI、磁盘和 CPU 按 ID 写进已有参数（`machine`、`cpu`、`smbios-type1`、
   `disk0`……），新参数使用 `hardware-profile:` 前缀的 ID。写了 `virtualization` 时，最后加上它的参数。
4. **引擎。** `stock` 模式下，需要 kiln-qemu 的参数不写入，并在警告里列出。
5. **审计与输出。** 审计针对最终的参数列表运行；插件输出 `{ "plan": …, "warnings": […] }`。kilnd 把每条警告显示为
   `kiln plan` 中的提示，并把插件的参数标成 `added by` / `changed by`。

## 工作原理

```mermaid
flowchart LR
    A["kilnd 运行插件<br/>（断网、专用用户）"] --> B{"配置合法？"}
    B -- "否" --> X["退出码 1<br/>计划 HAS ERRORS"]
    B -- "是" --> C["预设 + 种子<br/>SHA-256 派生"]
    C --> D["SMBIOS · ACPI · fw_cfg<br/>PCI · 磁盘 · CPU<br/>AMD 虚拟化（可选）"]
    D --> E{"engine"}
    E -- "kiln-qemu" --> F["全部参数，含<br/>kiln-qemu 新增的"]
    E -- "stock" --> G["上游参数<br/>+ 跳过项警告"]
    F --> H["一致性审计"]
    G --> H
    H -- "strict 且有硬错误" --> X
    H -- "通过 / 仅警告" --> I["Plan v2 JSON<br/>交回 kilnd"]
```

种子如何变成一套身份：

```mermaid
flowchart TB
    S["config.seed<br/>或 plan.identity.uuid"] --> P{"preset = auto？"}
    P -- "是" --> Q["pick(preset)"]
    P -- "否" --> T["指定的预设"]
    Q --> T
    T --> R["pick(bios_release) → BIOS 版本、<br/>ACPI 表 ID、电池 SSDT"]
    T --> M["pick(sys_model, board_prod, subdevice)"]
    T --> N["pick(memory, nvme0, sata0, rp_did, xhci_did)"]
    T --> O["厂商格式的序列号<br/>厂商 OUI 下的网卡 MAC"]
```

### 预设一览

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/presets-zh-dark.svg">
  <source media="(prefers-color-scheme: light)" srcset="docs/images/presets-zh-light.svg">
  <img alt="5 套内置 OEM 预设的 BIOS、ACPI、PCI、MAC OUI 与电池数据，以及 auto 和 custom" src="docs/images/presets-zh-light.svg" width="100%">
</picture>

| 预设 | 机身形态 | 整机 / 主板 | ACPI OEM · 表 · Creator | PCI SubVendor | 电池 SSDT |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `lenovo-legion` | 笔记本，`chassis-type=10`，SODIMM | `LENOVO` Legion Pro 5 / Pro 7、R9000P、Y9000P | `LENOVO` · `LPCN52WW`…`LPCN61WW` · `LPCN` | `0x17aa` | 自动，`L22C4PC0`（每个 BIOS 版本一份） |
| `asus-rog` | 台式机，`chassis-type=3`，DIMM | `ASUS` / `ASUSTeK COMPUTER INC.` ROG STRIX、TUF GAMING | `ALASKA` · `A M I` · `AMI` | `0x1043` | 按需，`C41N2101` |
| `msi-mpg` | 台式机，`chassis-type=3`，DIMM | `Micro-Star International Co., Ltd.` MS-7D75 / 7D70 / 7D91 | `ALASKA` · `A M I` · `AMI` | `0x1462` | 按需，`BTY-M6M` |
| `gigabyte-aorus` | 台式机，`chassis-type=3`，DIMM | `Gigabyte Technology Co., Ltd.` X670 / B650 / Z790 AORUS | `ALASKA` · `A M I` · `AMI` | `0x1458` | 按需，`GAG-N4A` |
| `dell-xps` | 笔记本，`chassis-type=10`，SODIMM | `Alienware` m16 / m18、XPS 15 9530 | `DELL` · `CBX3` · `ASL` | `0x1028` | 自动，`DELL 8WRCR` |
| `auto` / `random` | 随所选预设 | 由种子从 5 套中挑一套 | | | |
| `custom` | 只用你设置的 | 只应用你写的分节 | | | `acpi.tables` |

整机型号和主板按宿主机 CPU 厂商分 AMD、Intel 两组选取。电池表说明见
[hardware-profile/assets/README.md](hardware-profile/assets/README.md)。

虚拟机配置里的 `[identity] brand`（由 `kiln vm identity` 写入）按品牌选用其中一套，优先于 `preset`：
`lenovo` → `lenovo-legion`、`asus` → `asus-rog`、`msi` → `msi-mpg`、`gigabyte` → `gigabyte-aorus`、
`dell` → `dell-xps`。`config` 里的其他字段照常生效。

### 层映射

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/layer-map-zh-dark.svg">
  <source media="(prefers-color-scheme: light)" srcset="docs/images/layer-map-zh-light.svg">
  <img alt="层映射：每一层写入的参数，标出需要 kiln-qemu 补丁的部分" src="docs/images/layer-map-zh-light.svg" width="100%">
</picture>

带角标的参数只有 kiln-qemu 才有：补丁 `0002` 给 `-smbios` 加了 `chassis-type`、`processor-characteristics`、
`error-correction`、`form_factor`、`mem_type` 等，给 `-machine` 加了 `x-oem-creator-id`、`x-fwcfg-acpi` 和
`x-acpi-waet`，给 PCI 设备加了 `x-id-*`，给 q35 加了 `x-pci-subvendor-id` / `x-pci-subdevice-id`；
`0004` 给 `amd-iommu` 加了 `x-slot-alias`，给 `-cpu` 加了 `x-svm-asids`。这里用的是 kiln-qemu `v1.2.1` 起的补丁编号。
其余都是上游 QEMU 的写法，两种引擎都会写入。

### 一致性审计

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/audit-zh-dark.svg">
  <source media="(prefers-color-scheme: light)" srcset="docs/images/audit-zh-light.svg">
  <img alt="一致性审计：硬错误与警告的区别，以及严格模式何时阻止启动" src="docs/images/audit-zh-light.svg" width="100%">
</picture>

硬错误是与 OEM 身份矛盾的值：SMBIOS 字段、ACPI OEM ID、`opt/org.kiln/*` 的值或存储设备的型号/序列号/NQN 中出现
`QEMU`、`BOCHS`、`BXPC`、`SEABIOS`、`RED HAT`、`REDHAT`、`VIRTIO`、`OVMF` 字样，以及子系统或 `x-id-*` 覆写中出现
PCI 厂商 ID `0x1af4`、`0x1b36`、`0x1234`。警告指出彼此不搭的组合，例如 Type 1 厂商是联想而 SubVendor 不是 `0x17aa`，
台式机预设配了笔记本处理器的名字，或 `vfio-pci` 直通设备与 Kiln 的虚拟显卡同时存在。插件的提示信息为中文。

## 运行效果

以下画面都是 Kiln `v0.11.0` 与本插件 `v1.5.0` 的真实输出（标 `…` 处有删节，长行按终端宽度折行，临时路径替换成了
安装路径）。

**测试用例**：在仓库根目录运行，每个用例在 Kiln 的插件沙箱里跑两遍。

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/term-plugin-test-dark.svg">
  <source media="(prefers-color-scheme: light)" srcset="docs/images/term-plugin-test-light.svg">
  <img alt="kiln plugin test hardware-profile：22 个通过，0 个失败" src="docs/images/term-plugin-test-light.svg">
</picture>

**计划预览**：一台使用 `preset = "lenovo-legion"`、`engine = "kiln-qemu"` 的 Windows 虚拟机。`set by plugins` 一节列出
插件新增或修改的每个参数；`identity` 一节是客户机看到的那台电脑。其中的 MAC `c8:5b:76:…` 用的是预设里联想的 OUI，
Kiln 自己生成的是 `7a:43:9b:…`，带本地管理位。

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/term-plan-dark.svg">
  <source media="(prefers-color-scheme: light)" srcset="docs/images/term-plan-light.svg">
  <img alt="启用 hardware-profile（预设 lenovo-legion）时的 kiln plan win11" src="docs/images/term-plan-light.svg">
</picture>

同一台虚拟机在 `kiln plan win11 --skip-plugin hardware-profile` 与正常运行时的对比：

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/before-after-zh-dark.svg">
  <source media="(prefers-color-scheme: light)" srcset="docs/images/before-after-zh-light.svg">
  <img alt="win11 演示虚拟机跳过与启用 hardware-profile 时的计划对比" src="docs/images/before-after-zh-light.svg" width="100%">
</picture>

**stock 引擎**：`preset = "asus-rog"`、`engine = "stock"`。不写 `chassis-type`、`processor-characteristics`、
`error-correction`、`form_factor`/`mem_type` 和各个 `x-*` 参数，NVMe 退回 `use-intel-id=on`，并用一条警告列出跳过的内容。

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/term-stock-dark.svg">
  <source media="(prefers-color-scheme: light)" srcset="docs/images/term-stock-light.svg">
  <img alt="engine = stock 时的 kiln plan：警告中列出跳过的参数" src="docs/images/term-stock-light.svg">
</picture>

**审计**：直接规划两个测试用例。第一个得到两条警告（设了 `hypervisor=off` 但 `hv-*` 仍在；厂商是联想而 SubVendor
是华硕的 `0x1043`）；第二个设了 `audit.strict = true`，厂商写成 `QEMU Standard`，
还用了厂商 ID `0x1af4`，计划不能启动。

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/term-audit-dark.svg">
  <source media="(prefers-color-scheme: light)" srcset="docs/images/term-audit-light.svg">
  <img alt="kiln plan 中的审计警告与严格模式失败" src="docs/images/term-audit-light.svg">
</picture>

## 环境要求

| 组件 | 版本 | 说明 |
| :--- | :--- | :--- |
| [Kiln](https://github.com/kiln-vm/kiln) | `v0.11.0`+ | 更早的版本不认识 `plugin.toml` 里的 `brands`，会拒绝这个插件，所以先升级 Kiln；它们可以用本插件的 `v1.4.0` |
| Python | 宿主机 3.10+ | 只用标准库；通过 `#!/usr/bin/env python3` 启动 |
| QEMU | 推荐 [kiln-qemu](https://github.com/kiln-vm/kiln-qemu) `v1.1.4` 及以上，默认的 `engine = "kiln-qemu"` 需要它 | 更早的 kiln-qemu 不认识 `processor-characteristics` 和 `error-correction`，虚拟机启动不了；`virtualization` 需要 `v1.2.0` 及以上；`engine = "stock"` 可用上游 QEMU，但会跳过补丁新增的参数 |
| 固件 | 推荐 [kiln-ovmf](https://github.com/kiln-vm/kiln-ovmf) `v1.1.0` 及以上 | 读取 `opt/org.kiln/*` 键；设 `acpi.fw_cfg = false` 可不写这些键 |
| 机型 | x86_64，`q35` | 插件修改 Kiln 的 `machine`、`cpu` 和设备参数 |

以 root 身份通过 systemd 运行 kilnd 时，服务单元要放行插件沙箱。Kiln 自带的单元已经放行，自己写 drop-in 时要保留，
见 [ROADMAP.md §4](ROADMAP.md#4-部署运维注意)。

## 安装

Kiln 要求插件目录名与 `plugin.toml` 中的 `name = "hardware-profile"` 一致，因此可安装的插件本体是
`hardware-profile/` 子目录。

**从发行包安装**（每个版本附带压缩包和 `SHA256SUMS.txt`）：

```bash
gh release download v1.5.0 -R kiln-vm/kiln-hardware-profile
sha256sum -c SHA256SUMS.txt
tar -xzf kiln-hardware-profile-v1.5.0.tar.gz
sudo kiln plugin install ./hardware-profile
```

**从源码安装：**

```bash
git clone https://github.com/kiln-vm/kiln-hardware-profile.git
cd kiln-hardware-profile
kiln plugin test hardware-profile          # 22 个用例，不需要 root，也不需要 kilnd
sudo kiln plugin install hardware-profile  # → /usr/lib/kiln/plugins/hardware-profile
kiln plugin list                           # 确认 kilnd 接受它
```

更新时同样执行 `sudo kiln plugin install`；不必重启 kilnd，下一次生成计划就会用新版本。

## 快速开始

在虚拟机配置里加入插件：

```toml
[[plugin]]
name = "hardware-profile"
config = { preset = "lenovo-legion", engine = "kiln-qemu" }
```

保存配置，开机前先预览结果：

```bash
kiln vm apply win11.toml
kiln plan win11                                   # 完整计划，含 "set by plugins"
kiln plan win11 --argv                            # 只看 QEMU 命令行
kiln plan win11 --skip-plugin hardware-profile    # 不跑插件时 Kiln 自己的计划
```

以后要换一整台电脑，虚拟机开着也能执行，下次启动生效：

```bash
kiln vm identity list win11                       # 用过的所有身份，和可以选的品牌
kiln vm identity create win11 --brand dell        # 一套新编号，换成另一个品牌
kiln vm identity use win11 1                      # 换回第一套
```

常见写法：

```toml
# 上游 QEMU：只写 stock 参数，一条警告列出跳过的内容
config = { preset = "asus-rog", engine = "stock" }

# 由种子挑选预设，并固定种子，虚拟机换了身份编号也不变
config = { preset = "auto", seed = "office-pc-07" }

# 要在客户机里再开虚拟机：加上 AMD IOMMU，ASID 数量按宿主机的写
config = { preset = "lenovo-legion", virtualization = { iommu = true, svm_asids = 32768 } }

# 台式机预设挂上它的电池 SSDT，保留 Kiln 的序列号，审计发现硬错误时阻止启动
[[plugin]]
name = "hardware-profile"
[plugin.config]
preset = "msi-mpg"
preserve_kiln_serials = true
acpi = { auto_battery = true }
audit = { strict = true }
```

`custom` 档案只写入你给出的内容（摘自 `custom-override-and-cpu` 测试用例）：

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

## 配置

所有字段都写在 `[[plugin]]` 的 `config` 表里，未知字段一律报错。默认值一列中的「预设」指具名预设（或 `auto`）使用的值；
`custom` 模式下没写的分节不起作用。

### 顶层

| 字段 | 取值 | 默认值 |
| :--- | :--- | :--- |
| `preset` | `lenovo-legion`、`asus-rog`、`msi-mpg`、`gigabyte-aorus`、`dell-xps`、`auto`、`random`、`custom` | 写了 `smbios`/`acpi`/`pci`/`disks`/`cpu`/`virtualization` 任一分节时为 `custom`，否则必填；有 `[identity] brand` 时以它为准，可以不写 |
| `engine` | `"kiln-qemu"`、`"stock"` | `"kiln-qemu"` |
| `seed` | 可打印 ASCII，最长 128 字符；在这里写了之后，`kiln vm identity` 能换品牌，换不了编号 | 计划的 `identity.uuid` |
| `preserve_kiln_serials` | `true` / `false`：保留 Kiln 的整机、主板、机箱序列号 | `false` |

### `smbios`

| 字段 | 子字段 | 写成 |
| :--- | :--- | :--- |
| `bios` | `vendor`、`version`、`date`、`release`（`"主.次"`）、`uefi`（预设：用 UEFI 固件时 `true`）、`vm_off`（预设：`true`） | `-smbios type=0`；`vm=off`、`uefi=on/off` |
| `system` | `manufacturer`、`product`、`version`、`serial`、`sku`、`family` | 合并进 Kiln 的 `smbios-type1` |
| `board` | `manufacturer`、`product`、`version`、`serial`、`asset`、`location` | 合并进 `smbios-type2` |
| `chassis` | `manufacturer`、`version`、`serial`、`asset`、`sku`、`chassis_type`（1–255） | 合并进 `smbios-type3`；`chassis-type` 需 `kiln-qemu` |
| `cpu` | `socket`、`manufacturer`、`version`、`max_speed`、`current_speed`、`family`、`serial`、`asset`、`part` | `-smbios type=4`（`sock_pfx`、`max-speed`、`current-speed`、`processor-family`） |
| `cpu`（处理器特征） | `characteristics`（`"auto"` 按虚拟机的 CPU 填写，`"off"` 不写；预设：`"auto"`）；逐项的 `64bit`、`multi_core`、`hw_thread`、`nx`、`virt`、`power_control`（`true` / `false`，优先于 `auto`） | `-smbios type=4` 的 `processor-characteristics` 与 `processor-*`；需 `kiln-qemu` |
| `oem_strings` | 字符串列表 | `-smbios type=11,value=…` |
| `memory` | `locator_prefix`、`bank`、`manufacturer`、`part`、`serial`、`asset`、`speed`、`form_factor`、`mem_type`、`total_width`、`data_width`、`type_detail` | `-smbios type=17`；从 `form_factor` 起的五项需 `kiln-qemu` |
| `memory`（纠错） | `error_correction`（1–7：`3` 无、`5` 单比特 ECC、`6` 多比特 ECC；预设：`3`） | `-smbios type=16,error-correction=…`；需 `kiln-qemu` |

### `acpi`

| 字段 | 作用 | 预设默认值 |
| :--- | :--- | :--- |
| `oem_id`（≤ 6）、`oem_table_id`（≤ 8） | `-machine x-oem-id`、`x-oem-table-id`；同时作为 `-fw_cfg` 键写入 | 取自预设 |
| `oem_creator_id`（≤ 4） | `-machine x-oem-creator-id`（`kiln-qemu`）；`-fw_cfg` 键 | 取自预设 |
| `oem_revision` | 只写入 `-fw_cfg opt/org.kiln/acpi-oem-revision` | 不设置 |
| `hide_fwcfg` | `x-fwcfg-acpi=off`：不生成 `QEMU0002` fw_cfg ACPI 设备（`kiln-qemu`） | `true` |
| `hide_waet` | `x-acpi-waet=off`：不生成 `WAET` 表（`kiln-qemu`） | `true` |
| `disable_tco` | `-global ICH9-LPC.enable_tco=off` | `true` |
| `auto_battery` | 挂载 `assets/` 中该预设的电池 SSDT | 笔记本 `true`，台式机 `false` |
| `fw_cfg` | 写入 `opt/org.kiln/*` 键 | `true`（`custom` 下同样） |
| `tables` | `assets/` 中的 `.aml` 文件名列表，取代自动电池表挂载 | `[]` |

### `pci`

| 字段 | 作用 |
| :--- | :--- |
| `subvendor_id`、`subdevice_id` | q35 全局 `x-pci-subvendor-id` / `x-pci-subdevice-id`（`kiln-qemu`） |
| `root_port` | `vendor_id`、`device_id`、`subvendor_id`、`subdevice_id` → 每个 `pcie-root-port` 上的 `x-id-*`（`kiln-qemu`） |
| `xhci` | 同样四个字段 → `qemu-xhci` 上的 `x-id-*`（`kiln-qemu`） |
| `iommu` | 同样四个字段 → `AMDVI-PCI` 上的 `x-id-*`（`kiln-qemu`）；`virtualization.iommu = true` 时才有这个设备；`root_port.device_id` 是 `0x14db`、`0x14dd`、`0x1483` 时，`device_id` 跟随它 |
| `nic` | `model`（`e1000e` \| `igb`）、`subvendor_id`、`subdevice_id`（`kiln-qemu`）、`rewrite_mac`（预设：`true`） |
| `chipset` | `host_bridge`、`lpc`、`sata`、`smbus` 各写同样四个字段 → 主板自带部件的 `-global <驱动>.x-id-*`（`kiln-qemu`）；`host_bridge` 不能写 `device_id`，固件靠它识别主板 |
| `by_id.<参数 ID>` | 同样四个字段 → 这一个设备上的 `x-id-*`（`kiln-qemu`），优先于上面各项和 `disks` |

ID 写成 `"0x17aa"`（或整数），范围 `0x0001` 到 `0xfffe`。

`by_id` 的参数 ID 就是设备在计划里的 `id`，用
`kiln plan <虚拟机> --json | jq -r '.qemu.args[] | select(.flag == "-device") | .id'` 列出。Kiln 的设备和
`[qemu] extra_args` 里自己加的设备都可以写：

```toml
[plugin.config.pci.chipset]
sata = { subvendor_id = "0x17aa", subdevice_id = "0x3820" }
[plugin.config.pci.by_id]
net0 = { vendor_id = "0x8086", device_id = "0x15fa" }
"extra:1" = { subdevice_id = "0x1004" }    # extra_args 里的第二个参数
```

- 计划里没有这个设备，或它是直通的真实设备时，不写入，只警告。
- USB 设备、SATA 硬盘和 TPM 没有这类 ID，写了 QEMU 会报错，虚拟机启动不了。
- 改了 `vendor_id` 或 `device_id`，客户机可能找不到这个设备的驱动。

### `disks`

| 字段 | 作用 |
| :--- | :--- |
| `nvme` | `model`、`firmware_version`、`serial`、`subnqn`、`use_subsys`、`ioeventfd`、`use_intel_id`，以及 `vendor_id` / `device_id` / `subvendor_id` / `subdevice_id`（`x-id-*`，`kiln-qemu`） |
| `sata` | `ide-hd` 磁盘的 `model`、`serial` |
| `cdrom` | `ide-cd` 光驱的 `model`、`serial` |
| `by_id.<磁盘 ID>` | 单块盘的 `nvme` 字段，合并覆盖上面的默认值 |

### `virtualization`

只用于 AMD 宿主机。`kiln-qemu` 引擎下需要 kiln-qemu `v1.2.0` 及以上：更早的版本不认识这两个参数，虚拟机启动不了。

| 字段 | 作用 | 默认值 |
| :--- | :--- | :--- |
| `iommu` | `true`：加上 AMD IOMMU；计划里已有 IOMMU 时不再添加，只警告 | `false` |
| `svm_asids` | `-cpu x-svm-asids`：AMD-V 的 ASID 数量，2 到 4294967295，与 `cpu.mode` 无关（`kiln-qemu`） | 不写，QEMU 用 `16` |

### `cpu` 与 `audit`

| 字段 | 作用 | 默认值 |
| :--- | :--- | :--- |
| `cpu.mode` | `"hidden"`：移除 `hv-*`，设置 `kvm=off,hypervisor=off`；`"keep"`：不改 `-cpu` | 预设为 `"hidden"`，`custom` 不设置 |
| `cpu.hide_kvm`、`cpu.hide_hypervisor`、`cpu.strip_hyperv` | 分别控制 `hidden` 的三项 | 跟随 `cpu.mode` |
| `audit.enabled` | 运行一致性审计 | `true` |
| `audit.strict` | 发现硬错误时退出 1，虚拟机不能启动 | `false` |

## 生态

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/ecosystem-zh-dark.svg">
  <source media="(prefers-color-scheme: light)" srcset="docs/images/ecosystem-zh-light.svg">
  <img alt="Kiln 生态：kiln-hardware-profile、kiln、kiln-qemu、kiln-ovmf、kiln-vm-check" src="docs/images/ecosystem-zh-light.svg" width="100%">
</picture>

| 仓库 | 角色 | 最新版本 | 语言 |
| :--- | :--- | :--- | :--- |
| [kiln](https://github.com/kiln-vm/kiln) | 编排器：`kilnd` 守护进程 + `kiln` 命令行 | v0.11.1 | Rust |
| [kiln-qemu](https://github.com/kiln-vm/kiln-qemu) | QEMU 11.1.4 + 按类别划分的补丁 | v1.2.2 | C |
| [kiln-ovmf](https://github.com/kiln-vm/kiln-ovmf) | 动态 OEM UEFI 固件（edk2-stable202611） | v1.1.1 | EDK II / Python |
| [kiln-hardware-profile](https://github.com/kiln-vm/kiln-hardware-profile) | Plan v2 插件：一致的 OEM 硬件身份 | v1.5.0 | Python |
| [kiln-vm-check](https://github.com/kiln-vm/kiln-vm-check) | Windows 客户机身份与一致性检查工具 | v1.2.0 | Go |

## 文档

- [ROADMAP.md](ROADMAP.md)：版本历史、插件之外的硬件级选项、后续规划。
- [hardware-profile/assets/README.md](hardware-profile/assets/README.md)：内置电池 SSDT 表（英文）。
- Kiln [PLUGINS.md](https://github.com/kiln-vm/kiln/blob/main/docs/PLUGINS.md)：插件协议、沙箱、白名单、测试与安装。
- Kiln [CONFIG.md](https://github.com/kiln-vm/kiln/blob/main/docs/CONFIG.md#插件)：`[[plugin]]` 配置。
- Kiln [HOST_TSC.md](https://github.com/kiln-vm/kiln/blob/main/docs/HOST_TSC.md)：宿主机 TSC，插件的 `invtsc` 警告引用此文。

## 开发

插件无需构建。测试是放在 `hardware-profile/tests/<用例>/` 下的 Kiln 测试用例（`vm.toml`、可选的 `host.json`，以及
记录预期差异的 `expect.json`）：

```bash
kiln plugin test hardware-profile                                              # 全部用例
kiln plugin test hardware-profile --fixture hardware-profile/tests/asus-stock  # 单个用例
kiln plugin test hardware-profile --bless                                      # 有意修改后重写 expect.json
kiln plugin input hardware-profile --fixture hardware-profile/tests/brand-mismatch-warn \
  | ./hardware-profile/hardware-profile.py | jq '.warnings'                     # 在沙箱外手工运行
```

| 用例 | 检查内容 |
| :--- | :--- |
| `lenovo-kiln-qemu` | AMD 宿主机上完整的 `lenovo-legion` 身份；保留手写的厂商 MAC；光驱型号 |
| `asus-stock` | Intel 宿主机上 `engine = "stock"` 的 `asus-rog`；跳过项警告 |
| `dell-laptop-battery` | `dell-xps` 自动挂载电池 SSDT |
| `igb-16g-ram` | `pci.nic.model = "igb"` 与 16 GiB 内存档 |
| `custom-override-and-cpu` | 显式给出 SMBIOS、ACPI、PCI、`by_id` 磁盘和 CPU 字段的 `custom` 档案 |
| `preset-smbios-override` | 用自己的值覆盖预设的 `uefi`、处理器特征、内存位宽和纠错类型 |
| `brand-over-preset` | `[identity] brand = "dell"` 优先于 `preset = "lenovo-legion"`；`config` 里的其他字段照常生效 |
| `brand-laptop-cpu-in-desktop` | 只有品牌、没有 `config`；宿主机是笔记本处理器时，台式机品牌给出警告 |
| `passthrough-vga-warn` | `cpu.mode = "keep"`；VFIO 直通与虚拟显卡并存时警告 |
| `brand-mismatch-warn` | 联想厂商配华硕 SubVendor；`hide_hypervisor` 时仍有 `hv-*` |
| `strict-audit-fail` | `audit.strict = true` 时，出现 `QEMU` 字样或虚拟化平台的厂商 ID 就失败 |
| `pci-by-id` | `pci.chipset` 与 `pci.by_id`：网卡、Root Port、自己加的声卡；直通设备和不存在的设备只警告 |
| `virtualization-passthrough` | 显卡两个功能直通时加上 IOMMU 和 ASID 数量；IOMMU 写在直通设备之前 |
| `virtualization-stock` | `engine = "stock"` 时直通同一张显卡，再加一个单独的设备；跳过项警告和 IOMMU 组警告 |
| `virtualization-split-group` | 同一个 IOMMU 组的设备在两个插槽里；用 `kiln-qemu` 也警告 |
| `virtualization-pci-ids` | IOMMU 的设备 ID 跟随手写的 `pci.root_port`；`pci.iommu` 覆盖预设 |
| `virtualization-intel-host` | Intel 宿主机上跳过 `virtualization` 并警告；只写这一个分节时为 `custom` |
| `virtualization-own-iommu` | 计划里已有 IOMMU 时不再添加；`cpu.mode = "keep"` 时仍写入 ASID 数量 |
| `invalid-svm-asids` | 拒绝 `svm_asids = 1` |
| `invalid-host-bridge-id` | 拒绝 `pci.chipset.host_bridge.device_id` |
| `invalid-hex` | 拒绝 `subvendor_id = "0x0000"` |
| `missing-config` | 拒绝没有 `config` 的 `[[plugin]]` |

`docs/images/` 中的图片由 Kiln 工作区的 `tools/readme-art/kiln-hardware-profile.py` 生成。

## 目录结构

```text
kiln-hardware-profile/
├── hardware-profile/              可安装的插件（目录名 = 插件名）
│   ├── plugin.toml                清单：版本 1.5.0、plan_version 2、超时 5000 ms
│   ├── hardware-profile.py        插件全部代码：目录数据、各层、引擎模式、审计
│   ├── assets/                    8 个电池 SSDT（.aml）+ README.md
│   └── tests/                     22 个测试用例（vm.toml、host.json、expect.json）
├── docs/images/                   README 图片（浅色与深色）
├── README.md                      English
├── README.zh-CN.md                简体中文（本文件）
├── ROADMAP.md                     基线与规划
└── LICENSE                        Apache License 2.0
```

## 许可证

本项目采用 [Apache License 2.0](LICENSE) 许可证。
