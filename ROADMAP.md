# hardware-profile 演进规划

本文档记录 `hardware-profile` 插件的当前版本基线、硬件级替代条件以及后续规划。具体配置用法与默认行为见 [README.zh-CN.md](README.zh-CN.md)（[English](README.md)）。

---

## 1. 当前基线（v1.5.0）

已配套 **Kiln `v0.11.0` + `kiln-qemu v1.2.2`（补丁 `0001`、`0002`、`0004`）+ `kiln-ovmf v1.1.0`** 完成全链路闭环（22/22 回归夹具通过）：

- **`v1.0.0`**：SMBIOS Type 0/1/2/3/4/11/17、ACPI 表头与 5 套品牌同步电池 SSDT、PCI/NVMe/SATA/网卡标识与真实 OUI MAC、CPU 标志控制与单机自洽审计。
- **`v1.1.0`**：补齐 PCIe Root Port 桥设备 SSVID 覆写（清除 `0x1B36`）、SMBIOS Type 17 `form_factor`（`SODIMM`/`DIMM`）与 `mem_type`（`DDR5`）、以及关闭 `WAET` 表（`x-acpi-waet=off`）。
- **`v1.2.0`**：自动输出标准 QEMU `-fw_cfg`（`opt/org.kiln/*`），配合 `kiln-ovmf` 动态同步 UEFI `FirmwareVendor` / `FirmwareRevision` 以及 `WSMT` / `BGRT` / `TPM2` 表头，切换任意 OEM 预设无需重编固件。
- **`v1.2.1`**：整理项目文档体系，对齐 `kiln-qemu` / `kiln-ovmf` 链路说明与版本基线。
- **`v1.2.2`**：`engine` 取值统一为 `"kiln-qemu"`（默认）与 `"stock"`，生成的启动参数不变。
- **`v1.3.0`**：预设写入处理器特征（`processor-characteristics=auto`）、内存纠错类型（`error-correction=3`，不带纠错）与 UEFI 标志（`uefi=on`）；处理器特征、内存位宽和纠错类型可在 `config.smbios` 里逐项设置。需要 `kiln-qemu v1.1.4` 及以上。
- **`v1.4.0`**：新增 `virtualization` 分节，默认不开：`iommu` 给客户机加 AMD IOMMU，`svm_asids` 设置 AMD-V 的 ASID 数量；IOMMU 的 PCI ID 由预设填写，可用 `pci.iommu` 改；直通设备的 IOMMU 组和它冲突时警告。新增 `pci.chipset` 与 `pci.by_id`，单独设置主板自带部件或某一个设备的 PCI ID，默认不写。`virtualization` 需要 `kiln-qemu v1.2.0` 及以上。测试用例增加到 20 个。2026-12-29 起和直通的真实显卡一起用在 Windows 11 客户机上，能正常进系统。
- **`v1.5.0`**：通过清单的 `brands` 向 Kiln 提供 `lenovo`、`asus`、`msi`、`gigabyte`、`dell` 五个品牌，用 `kiln vm identity create <虚拟机> --brand <品牌>` 选；`[identity] brand` 优先于 `preset`，只写品牌时可以没有 `config`。预设是台式机、处理器是笔记本的（或反过来）给出警告。已有配置生成的身份不变。需要 Kiln `v0.11.0` 及以上，先升级 Kiln 再装插件。测试用例增加到 22 个。

---

## 2. 硬件级替代条件（超出纯软件插件范围）

在纯软件与固件配置已经对齐的基础上，以下项目如需进一步贴近物理机，取决于宿主机硬件条件：

1. **网卡物理直通（可选）**
   - **现状**：支持 Kiln 原生 `e1000e` / `igb` 并已对齐品牌 SubVendor 与真实 OUI MAC。
   - **所需条件**：如需独立物理 Wi-Fi（如 AX211）或 2.5G 有线网卡，需宿主机提供空闲物理 PCIe 网卡或 USB 网卡直通并安装对应 Windows 驱动。
2. **独立物理 NVMe SSD 直通（可选）**
   - **现状**：模拟 NVMe 控制器已对齐厂商型号、固件、`SubNQN` 与 PCI ID。
   - **所需条件**：需宿主机有独立 IOMMU 组的空闲物理 NVMe 控制器直接透传。
3. **TPM 2.0 硬件证明（可选）**
   - **现状**：使用独立 `swtpm` 满足 Windows 11 合规与常规使用。
   - **所需条件**：软件模拟不具备芯片厂根 CA 签发的硬件 EK 私钥证明链；需要硬件级远程证明时需物理硬件 TPM 环境支持。

---

## 3. 后续工程规划

| 阶段 | 模块 | 核心内容 |
| :--- | :--- | :--- |
| **Phase 1（已完成）** | 计划插件与动态固件联动 | `hardware-profile v1.5.0`、5 套品牌电池表、`-fw_cfg` 动态同步 `kiln-ovmf`、22 组回归测试 |
| **Phase 2** | 预设库数据化 | 将 `hardware-profile.py` 内的 OEM / CPU / 内存 / NVMe 模板抽为同目录 `presets.json`，便于维护和供 CLI 复用 |
| **Phase 3** | 宿主机硬件对齐（`host-clone`） | 若 `kiln-hostinfo` 后续暴露宿主机只读 `/sys/class/dmi/id`，补充 `host-clone` 预设直接读取宿主机主板与 BIOS 信息 |
| **Phase 4（部分完成）** | CLI 状态重置与档案管理 | 换整套身份和品牌、换回以前的，已由 Kiln `v0.11.0` 的 `kiln vm identity` 完成；还差重建独立的 `tpm/` 与 `nvram.fd`，以及跨虚拟机查重 |

---

## 4. 部署运维注意

- 通过 systemd 运行 root `kilnd` 并启用插件时，`kilnd.service` 要放行插件的断网沙箱。Kiln 自带的单元已经放行；用 `sudo systemctl edit kilnd` 重写过这两项的，要保留下面几行：

  ```ini
  [Service]
  CapabilityBoundingSet=CAP_SYS_ADMIN
  RestrictNamespaces=
  RestrictNamespaces=net
  ```

- 日常独显直通保持 `[display] type = "none"`，不额外挂载虚拟显卡、`usb-tablet` 或多余虚拟声卡/光驱。
