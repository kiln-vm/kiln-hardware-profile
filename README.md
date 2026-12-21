# kiln-hardware-profile

Kiln Plan v2 的 `hardware-profile` 硬件身份插件：将整机 OEM 硬件身份（SMBIOS、ACPI、PCI/NVMe/SATA/网卡设备 ID、真实厂商 OUI MAC 与完整 CPU 隐藏）以 **100% 确定性** 注入 Kiln Plan v2，配合 `qemu-next`（补丁 2–5）或原版 QEMU 使用。取消或跳过插件即瞬间完全恢复 Kiln 默认参数，零残留。

## 快速启用

在虚拟机配置 `vm.toml` 中添加：

```toml
[[plugin]]
name = "hardware-profile"
config = { preset = "lenovo-legion", engine = "qemu-next" }
```

## 默认行为（预设模式）

1. **完整硬件身份**：自动生成自洽的 SMBIOS Type 0/1/2/3（含 `chassis-type`）/4/11/17（按实际 `-m` 内存容量匹配真实 8G/16G/32G DDR5 料号，并自动设置笔记本 `SODIMM` / 台式机 `DIMM` 与 `DDR5` 类型）、ACPI OEM 表头、隐藏 `QEMU0002` 与 `WAET`、通过标准 `-fw_cfg`（`opt/org.kiln/*`）动态向万能 `kiln-ovmf` 同步固件厂商/版本与 ACPI 表头、Q35 全局及各 PCIe Root Port（含桥 SSVID）/xHCI/NVMe/网卡 ID、NVMe 型号/固件/`SubNQN`、SATA/光驱型号清理。
2. **网卡型号可选 + 自动替换真实 OUI MAC**：默认沿用 `e1000e`（Win11 免驱），可选 `pci.nic.model = "igb"` 切换 Intel 82576 多队列网卡；若当前 MAC 带有 `0x02` 本地管理位（Kiln 默认派生）或虚拟化 OUI，自动替换为匹配当前品牌的真实厂商 OUI MAC；若 `vm.toml` 已填合法厂商 MAC 则原样保留。
3. **CPU 完整隐藏（`cpu.mode = "hidden"`）**：默认清掉 `hv-*` 并加上 `kvm=off,hypervisor=off`（不留 `KVMKVMKVM` 半隐藏状态）；如需保留 Kiln 原生 Hyper-V 优化，设 `cpu = { mode = "keep" }`。
4. **品牌与 BIOS 版本严格同步的 ACPI 电池表**：已为全部 5 套预设（含联想全部 4 个 BIOS 版本 `LPCN52WW/56WW/59WW/61WW`）内置表头逐字节对齐的电池 SSDT；笔记本预设在 `vm.toml` 未手动配置 `[[acpi_table]]` 时自动挂载对应版本电池表；台式机预设默认不挂，需要规避笔记本独显 Error 43 时设 `acpi = { auto_battery = true }` 即可自动挂载。
5. **单机自洽体检**：检查虚拟化字样、`0x1af4` 厂商残留、品牌与 SubVendor 对齐、CPU 半隐藏、以及直通设备与虚拟显卡（`kiln-vga`）同时启用提醒。

## 主要配置项

| 字段 | 说明 | 默认值 |
| :--- | :--- | :--- |
| `preset` | `lenovo-legion`、`asus-rog`、`msi-mpg`、`gigabyte-aorus`、`dell-xps`、`auto`、`custom` | 有显式分节时为 `custom` |
| `engine` | `"qemu-next"`（输出补丁 2–5 全部扩展参数）或 `"stock"`（仅输出原版 QEMU 支持的参数并提示跳过项） | `"qemu-next"` |
| `seed` | 预设派生种子；省略时默认取 `plan.identity.uuid` | `plan.identity.uuid` |
| `preserve_kiln_serials` | 预设模式下是否保留 Kiln 原生生成的序列号 | `false` |
| `smbios` | 可覆盖 `bios`、`system`、`board`、`chassis`（含 `chassis_type`）、`cpu`、`oem_strings`、`memory` | 按预设生成 |
| `acpi` | `oem_id`、`oem_table_id`、`oem_creator_id`、`oem_revision`、`hide_fwcfg`、`hide_waet`、`disable_tco`、`auto_battery`、`fw_cfg`（默认 `true`，输出 `opt/org.kiln/*` 给动态 `kiln-ovmf`）、`tables`（引用 `assets/` 下的 `.aml` 文件名） | 按预设生成 |
| `pci` | `subvendor_id`、`subdevice_id`、`root_port`、`xhci`、`nic`（含 `model = "e1000e" \| "igb"` 与 `rewrite_mac`） | 按预设与宿主机 CPU 厂商生成 |
| `disks` | `nvme`（型号/固件/`SubNQN`/`x-id-*`/`ioeventfd`）、`sata`、`cdrom`、`by_id.<磁盘ID>` | 按预设生成 |
| `cpu` | `mode = "hidden" \| "keep"`，或精细字段 `hide_kvm`、`hide_hypervisor`、`strip_hyperv` | 预设默认 `"hidden"`；`custom` 默认不改动 |
| `audit` | `enabled`（单机体检）、`strict`（发现虚拟化残留直接阻止启动） | `{ enabled = true, strict = false }` |

## 安装与测试

> Kiln 要求插件目录名与 `plugin.toml` 中的 `name` 一致，因此插件本体位于仓库的 `hardware-profile/` 子目录中。

```bash
kiln plugin test hardware-profile
sudo kiln plugin install hardware-profile
```

完整的能力边界、剩余可补项与后续身份中心规划见 [ROADMAP.md](ROADMAP.md)。
