# kiln-hardware-profile

Kiln Plan v2 的 `hardware-profile` 硬件身份插件：以 **100% 确定性** 为虚拟机注入自洽的整机 OEM 硬件身份（SMBIOS、ACPI、`-fw_cfg` 动态固件标识、PCI/NVMe/SATA/网卡设备 ID、真实厂商 OUI MAC 与 CPU 标志控制），配合 [kiln-qemu](https://github.com/Renolis-Lyle/kiln-qemu) 与 [kiln-ovmf](https://github.com/Renolis-Lyle/kiln-ovmf) 使用（也兼容原版 QEMU）。取消或跳过插件即恢复 Kiln 默认参数，零残留。

## 快速启用

在虚拟机配置 `vm.toml` 中添加：

```toml
[[plugin]]
name = "hardware-profile"
config = { preset = "lenovo-legion", engine = "qemu-next" }
```

## 默认行为（预设模式）

1. **SMBIOS 与内存形态对齐**：生成自洽的 SMBIOS Type 0/1/2/3（含 `chassis-type`）/4/11/17，按 `-m` 实际内存容量匹配 8G/16G/32G DDR5 料号，并自动设置笔记本 `SODIMM` / 台式机 `DIMM` 与 `DDR5` 类型。
2. **ACPI 与动态 OVMF 固件同步**：对齐主板 ACPI 表头、隐藏 `QEMU0002` 与 `WAET`、关闭 `ICH9-LPC` TCO，并通过标准 QEMU `-fw_cfg`（`opt/org.kiln/*`）动态向通用 `kiln-ovmf` 同步 UEFI `FirmwareVendor` / `FirmwareRevision` 及 `WSMT` / `BGRT` / `TPM2` 表头。
3. **全总线设备标识**：覆写 Q35 全局子厂商 ID、全部 PCIe Root Port（含 Type 1 桥 SSVID）、xHCI、NVMe（真实型号/固件/`SubNQN`/PCI ID）、SATA/光驱型号及网卡 SubVendor。
4. **网卡与真实 OUI MAC**：支持 Kiln `v0.9.2+` 原生 `[[network]] model = "igb"` 与插件侧 `pci.nic.model = "e1000e" | "igb"`；若 MAC 带有 `0x02` 本地管理位或虚拟化 OUI，自动替换为匹配当前品牌的真实厂商 OUI MAC；`vm.toml` 已填合法厂商 MAC 则原样保留。
5. **按品牌与 BIOS 版本同步的 ACPI 电池表**：内置 5 套预设（含联想 `LPCN52WW/56WW/59WW/61WW` 全部 4 个版本）表头逐字节对齐的电池 SSDT；笔记本预设默认自动挂载，台式机预设默认不挂（需要时设 `acpi = { auto_battery = true }`）。
6. **CPU 隐藏与单机自洽体检**：预设默认 `cpu.mode = "hidden"`（移除 `hv-*` 并加 `kvm=off,hypervisor=off`，保留 `invtsc=on`）；内置单机一致性检查（虚拟化字样、`0x1af4`/`0x1b36` 残留、品牌与 SubVendor 错位、CPU 半隐藏、直通显卡与虚拟显卡冲突提醒）。

## 配置项参考

| 字段 | 说明 | 默认值 |
| :--- | :--- | :--- |
| `preset` | `lenovo-legion`、`asus-rog`、`msi-mpg`、`gigabyte-aorus`、`dell-xps`、`auto`、`custom` | 有显式分节时为 `custom` |
| `engine` | `"qemu-next"`（启用 `kiln-qemu` 补丁 `0002`–`0004` 全部扩展参数）或 `"stock"`（仅输出原版 QEMU 支持的参数并提示跳过项） | `"qemu-next"` |
| `seed` | 预设派生种子；省略时取 `plan.identity.uuid` | `plan.identity.uuid` |
| `preserve_kiln_serials` | 预设模式下是否保留 Kiln 原生生成的序列号 | `false` |
| `smbios` | 可覆盖 `bios`、`system`、`board`、`chassis`（含 `chassis_type`）、`cpu`、`oem_strings`、`memory`（含 `form_factor`、`mem_type`） | 按预设生成 |
| `acpi` | `oem_id`、`oem_table_id`、`oem_creator_id`、`oem_revision`、`hide_fwcfg`、`hide_waet`、`disable_tco`、`auto_battery`、`fw_cfg`（默认 `true`）、`tables`（`assets/` 下 `.aml` 文件名） | 按预设生成 |
| `pci` | `subvendor_id`、`subdevice_id`、`root_port`、`xhci`、`nic`（`model`、`subvendor_id`、`subdevice_id`、`rewrite_mac`） | 按预设与宿主机 CPU 厂商生成 |
| `disks` | `nvme`（型号/固件/`SubNQN`/`x-id-*`/`ioeventfd`）、`sata`、`cdrom`、`by_id.<磁盘ID>` | 按预设生成 |
| `cpu` | `mode = "hidden" \| "keep"`，或精细控制 `hide_kvm`、`hide_hypervisor`、`strip_hyperv` | 预设默认 `"hidden"`；`custom` 不改动 |
| `audit` | `enabled`（单机体检）、`strict`（发现硬错误时阻止启动） | `{ enabled = true, strict = false }` |

## 测试与安装

> Kiln 要求插件目录名与 `plugin.toml` 中的 `name` 一致，因此插件本体位于 `hardware-profile/` 子目录。

```bash
kiln plugin test hardware-profile
sudo kiln plugin install hardware-profile
```

硬件级扩展条件与后续演进方向见 [ROADMAP.md](ROADMAP.md)。
