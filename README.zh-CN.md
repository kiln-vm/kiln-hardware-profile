# kiln-hardware-profile

[English](README.md) | 简体中文

**`hardware-profile`** 是面向 [Kiln](https://github.com/kiln-vm/kiln) Plan v2 的确定性硬件身份插件：以单一随机种子自动生成整机自洽的 OEM 硬件身份（覆盖 SMBIOS、ACPI、`-fw_cfg` 动态固件标识、PCI/PCIe/NVMe/SATA/网卡 ID、真实厂商 OUI MAC 与 CPU 标志策略），与 [kiln-qemu](https://github.com/kiln-vm/kiln-qemu) 及 [kiln-ovmf](https://github.com/kiln-vm/kiln-ovmf) 深度协同，同时也兼容原版 QEMU。

移除配置或启动时传入 `--skip-plugin hardware-profile` 即可立即恢复 Kiln 默认启动计划，零残留。

> **最新版本：** `v1.2.1` · **协议要求：** Kiln Plan v2（`v0.9.0+`，原生 `igb` 需 `v0.9.2+`）· **运行环境：** 纯 Python 3 标准库（零第三方依赖）

---

## 功能架构

![kiln-hardware-profile 功能架构图](assets/architecture.svg)

---

## 工作原理与执行流程

```mermaid
flowchart LR
    A["kilnd 在断网沙箱中<br/>拉起插件进程"] --> B["解析 OEM 预设与<br/>确定性种子 (seed/uuid)"]
    B --> C["合成 6 层自洽硬件身份<br/>SMBIOS / ACPI / fw_cfg / PCI / 磁盘 / CPU"]
    C --> D{"engine 模式"}
    D -- "qemu-next" --> E["输出完整 kiln-qemu<br/>0002–0004 扩展参数"]
    D -- "stock" --> F["仅输出原版 QEMU 参数<br/>并提示已跳过扩展项"]
    E --> G["单机交叉一致性审计"]
    F --> G
    G -- "strict=true 且存在硬错误" --> X["非零退出<br/>阻止虚拟机启动"]
    G -- "通过 / 仅提示" --> H["输出 Plan v2 JSON<br/>交由 kilnd 白名单校验"]
```

### 核心功能

1. **SMBIOS 与内存形态对齐（Type 0/1/2/3/4/11/17）**：自动生成品牌一致的 BIOS、整机、主板、机箱（含 `chassis-type`）、处理器、OEM 字符串与内存条信息；按 `-m` 实际内存容量匹配 8G/16G/32G DDR5 料号，并自动区分笔记本 `SODIMM` 与台式机 `DIMM`。
2. **ACPI 对齐与 `kiln-ovmf` 动态同步**：对齐主板 ACPI 表头、隐藏 `QEMU0002` 与 `WAET`、关闭 `ICH9-LPC` TCO，并通过标准 QEMU `-fw_cfg name=opt/org.kiln/...,string=...` 动态向通用 [kiln-ovmf](https://github.com/kiln-vm/kiln-ovmf) 同步 UEFI `FirmwareVendor` / `FirmwareRevision` 以及 `WSMT` / `BGRT` / `TPM2` 表头。
3. **全总线 PCI / NVMe / SATA / 网卡标识**：覆写 Q35 全局子厂商 ID、全部 PCIe Root Port（含 Type 1 桥 SSVID 清除 `0x1B36`）、按宿主机 CPU 厂商匹配的 xHCI、真实 NVMe 型号/固件/`SubNQN`/PCI ID、SATA/光驱型号及网卡 SubVendor。
4. **网卡模型与真实 OUI MAC**：支持 Kiln `v0.9.2+` 原生 `[[network]] model = "igb"` 以及插件侧 `pci.nic.model = "e1000e" | "igb"`；遇到带 `0x02` 本地管理位或虚拟化 OUI 的 MAC 时自动替换为对应品牌的真实厂商 OUI MAC，配置中已手填合法厂商 MAC 则原样保留。
5. **表头逐字节对齐的 ACPI 电池表**：内置 5 套品牌预设（含联想 `LPCN52WW` / `LPCN56WW` / `LPCN59WW` / `LPCN61WW` 全部 4 个 BIOS 版本）的预编译电池 `.aml`；笔记本预设默认自动挂载，台式机预设默认不挂（按需设 `acpi = { auto_battery = true }`）。
6. **CPU 标志策略与单机自洽审计**：预设模式下默认 `cpu.mode = "hidden"`（移除 `hv-*`、附加 `kvm=off,hypervisor=off`、保留 `invtsc=on`），并在输出前自动扫描虚拟化字样、`0x1AF4`/`0x1B36` 残留、品牌与 SubVendor 错位、CPU 半隐藏以及直通显卡与虚拟显卡冲突。

---

## 内置 OEM 预设一览

| 预设名 | 机身形态 | 平台标识 | 默认电池 SSDT |
| :--- | :--- | :--- | :--- |
| `lenovo-legion` | 笔记本（`chassis-type=10`、`SODIMM`） | 联想 Legion Pro 7（`LENOVO` / `LPCN*WW` / `0x17AA`） | 自动挂载 |
| `asus-rog` | 台式机（`chassis-type=3`、`DIMM`） | 华硕 ROG（`ALASKA` / `A M I` / `0x1043`） | 按需开启（`auto_battery = true`） |
| `msi-mpg` | 台式机（`chassis-type=3`、`DIMM`） | 微星 MPG（`ALASKA` / `A M I` / `0x1462`） | 按需开启（`auto_battery = true`） |
| `gigabyte-aorus` | 台式机（`chassis-type=3`、`DIMM`） | 技嘉 AORUS（`ALASKA` / `A M I` / `0x1458`） | 按需开启（`auto_battery = true`） |
| `dell-xps` | 笔记本（`chassis-type=10`、`SODIMM`） | 戴尔 XPS（`DELL` / `0x1028`） | 自动挂载 |
| `auto` | 按种子确定性挑选 | 从 `seed` / `uuid` 稳定派生一套预设 | 跟随所选预设 |
| `custom` | 完全自定义 | 仅应用显式配置的分节 | 按需开启 |

---

## 快速上手

### 1. 测试与安装

> Kiln 要求插件目录名与 `plugin.toml` 中的 `name` 一致，因此可安装插件本体位于 `hardware-profile/` 子目录。

```bash
# 在与 kilnd 相同的断网沙箱中运行全部 10 组回归测试
kiln plugin test hardware-profile

# 安装到 /usr/lib/kiln/plugins/hardware-profile
sudo kiln plugin install hardware-profile
```

或直接从 [Releases](https://github.com/kiln-vm/kiln-hardware-profile/releases) 下载发行包安装：

```bash
tar -xzf kiln-hardware-profile-v1.2.1.tar.gz
sudo kiln plugin install ./hardware-profile
```

### 2. 在 `vm.toml` 中启用

```toml
[[plugin]]
name = "hardware-profile"
config = { preset = "lenovo-legion", engine = "qemu-next" }
```

开机前预览实际生成的 QEMU 参数与插件变更摘要：

```bash
kiln plan win11
```

---

## 配置项参考

| 字段 | 说明 | 默认值 |
| :--- | :--- | :--- |
| `preset` | `lenovo-legion`、`asus-rog`、`msi-mpg`、`gigabyte-aorus`、`dell-xps`、`auto`、`custom` | 有显式分节时为 `"custom"` |
| `engine` | `"qemu-next"`（启用 [kiln-qemu](https://github.com/kiln-vm/kiln-qemu) 补丁 `0002`–`0004` 全部扩展参数）或 `"stock"`（仅输出原版 QEMU 支持的参数并提示跳过项） | `"qemu-next"` |
| `seed` | 预设派生种子；省略时取 `plan.identity.uuid` | `plan.identity.uuid` |
| `preserve_kiln_serials` | 预设模式下是否保留 Kiln 原生生成的序列号 | `false` |
| `smbios` | 可覆盖 `bios`、`system`、`board`、`chassis`（含 `chassis_type`）、`cpu`、`oem_strings`、`memory`（含 `form_factor`、`mem_type`） | 按预设生成 |
| `acpi` | `oem_id`、`oem_table_id`、`oem_creator_id`、`oem_revision`、`hide_fwcfg`、`hide_waet`、`disable_tco`、`auto_battery`、`fw_cfg`（默认 `true`）、`tables`（`assets/` 下 `.aml` 文件名） | 按预设生成 |
| `pci` | `subvendor_id`、`subdevice_id`、`root_port`、`xhci`、`nic`（`model`、`subvendor_id`、`subdevice_id`、`rewrite_mac`） | 按预设与宿主机 CPU 厂商生成 |
| `disks` | `nvme`（型号/固件/`SubNQN`/`x-id-*`/`ioeventfd`）、`sata`、`cdrom`、`by_id.<磁盘ID>` | 按预设生成 |
| `cpu` | `mode = "hidden" \| "keep"`，或精细控制 `hide_kvm`、`hide_hypervisor`、`strip_hyperv` | 预设默认 `"hidden"`；`custom` 不改动 |
| `audit` | `enabled`（单机体检）、`strict`（发现硬错误时阻止启动） | `{ enabled = true, strict = false }` |

---

## 仓库目录结构

```text
kiln-hardware-profile/
├── assets/
│   └── architecture.svg             # 功能架构图
├── hardware-profile/                # 可安装的 Kiln Plan v2 插件本体
│   ├── plugin.toml                  # 插件清单（v1.2.1，plan_version = 2）
│   ├── hardware-profile.py          # 单文件纯 Python 3 实现
│   ├── assets/                      # 各品牌/BIOS 版本同步电池 .aml 表
│   └── tests/                       # 10 组回归测试夹具（vm.toml + expect.json）
├── README.md                        # 英文主文档（默认）
├── README.zh-CN.md                  # 简体中文文档
└── ROADMAP.md                       # 当前基线、硬件级替代条件与演进规划
```

硬件级扩展条件与后续规划见 [ROADMAP.md](ROADMAP.md)。

---

## 许可证

本项目采用 [Apache License 2.0](LICENSE) 许可证。
