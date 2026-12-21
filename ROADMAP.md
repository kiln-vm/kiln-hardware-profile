# hardware-profile 插件与硬件身份体系规划

本文档记录 `hardware-profile` 插件在 **不修改 Linux KVM 内核、保持 Kiln 核心解耦、兼顾高性能与稳定性** 的前提下，已经达到的能力边界、常规虚拟化层面仍可完善的收尾项、后续身份中心管理功能规划，以及明确不跨越的客观边界。

---

## 1. 当前已落地的能力基线（v1.0.0）

配合 `qemu-next`（5 补丁标准版）与 Kiln v0.9.0+，以下能力已实现并通过 10 组回归夹具验证：

- **底层引擎（`qemu-next`）**：8K/4K USB 协议合规修复（补丁 1）、SMBIOS `chassis-type`（补丁 2）、ACPI `x-oem-creator-id` 与 `x-fwcfg-acpi=off`（补丁 3）、通用 PCI `x-id-*` 覆写（补丁 4）、Q35 全局 `x-pci-subvendor-id/subdevice-id` 清零 `0x1af4`（补丁 5）。
- **SMBIOS 全表**：Type 0（含 `vm=off`）、Type 1、Type 2、Type 3（含 `chassis-type`）、Type 4（AMD/Intel 与笔记本/台式机插槽匹配）、Type 11（OEM Strings）、Type 17（按实际 `-m` 容量精准匹配 8G/16G/32G DDR5 SO-DIMM / UDIMM 料号）。
- **ACPI 对齐与品牌电池表**：主板表头对齐（`x-oem-id` / `x-oem-table-id` / `x-oem-creator-id`）、隐藏 `QEMU0002`、`ICH9-LPC.enable_tco=off`，以及 5 套预设（含联想 4 个 BIOS 版本 `LPCN52WW/56WW/59WW/61WW`）逐版本表头一致的纯净品牌电池 SSDT。
- **全总线设备标识**：Root Port、xHCI、NVMe（`nvme-subsys` + `nvme` + `nvme-ns` 真实型号/固件/厂商 `SubNQN` 与 PCI ID）、SATA/光驱型号清理、网卡支持 `e1000e`/`igb` 切换并自动覆写 SubVendor 与真实品牌 OUI MAC。
- **CPU 与显示管理**：预设默认 `cpu.mode = "hidden"`（清光 `hv-*` 并加 `kvm=off,hypervisor=off`，保留 `invtsc=on`）；支持 `cpu.mode = "keep"` 切回 Kiln 原生 Hyper-V 优化；内置单机自洽体检（含虚拟化字样、品牌错位、CPU 半隐藏与直通独显/虚拟显卡冲突提醒）。

---

## 2. 常规虚拟化硬件一致性还能补齐的收尾项

除已落地的参数层外，以下属于**标准虚拟化合规与硬件一致性**范围内仍可完善的地方：

### 2.1 固件与平台合规层（软件配置即可完成）

1. **标准 UEFI 安全启动预置密钥（Secure Boot = On）**
   - **现状**：Arch / CachyOS 的 `edk2-ovmf` 仅提供空白变量模板 `OVMF_VARS.4m.fd`，虚拟机安全启动默认处于 `Setup Mode`（Kiln 提示 `firmware.no_enrolled_keys`）。
   - **方案**：用标准工具 `virt-fw-vars`（`python-virt-firmware`）生成预置 Microsoft 密钥的 `/etc/qemu/OVMF_VARS.secboot.4m.fd`，并在 `/etc/qemu/firmware/` 放置带 `"enrolled-keys"` 特征的固件描述 JSON，让 Kiln 为所有新建 Windows 虚拟机自动启用标准安全启动；对已有虚拟机在关机后对 `nvram.fd` 原地写入密钥。
2. **宿主机硬件克隆（`host-clone`）与更高阶 SMBIOS 细节**
   - 若未来 `kiln-hostinfo` 增加只读 `/sys/class/dmi/id` 探测，插件可补充 `host-clone` 预设，直接对齐当前物理宿主机主板与 BIOS 信息。
3. **外设最小化原则**
   - 日常直通独显时保持 `[display] type = "none"`，不挂虚拟显卡与 `usb-tablet`；
   - 不挂载多余虚拟声卡和虚拟光驱（音频走直通 GPU HDMI/DP 或物理 USB 音频设备）。

### 2.2 物理硬件级替代与差异项（所需条件）

5. **网卡物理直通（可选）**
   - **当前状态**：插件已支持模拟 `e1000e`（Win11 免驱）与可选 `igb`（Intel 82576 多队列），均已覆写品牌 SubVendor 与真实 OUI MAC；
   - **所需条件**：如需真实 Wi-Fi（如 AX211）或瑞昱 2.5G 网卡，需宿主机有空闲独立物理 PCIe 网卡或 USB 网卡直通给客户机并安装对应 Windows 驱动。
6. **独立物理 NVMe SSD 直通**
   - **当前状态**：模拟 NVMe 控制器（已对齐品牌型号、固件、`SubNQN` 与 PCI ID）；
   - **所需条件**：需宿主机有空闲的独立物理 NVMe 控制器（独立 IOMMU 组）直通给客户机，获得原生硬件控制器与 I/O 链路。
7. **TPM 2.0 硬件证明差异**
   - **当前状态**：使用独立 `swtpm` 软件模拟 TPM 2.0（满足 Windows 11 系统合规与常规使用，后续 Phase 3 通过 `reset-state` 支持随身份重置重建独立 EK / 平台证书）；
   - **所需条件**：软件模拟不具备芯片厂商根 CA 签发的硬件 EK 私钥证明链；如场景明确要求物理硬件 TPM 证明，需要真实物理硬件 TPM 环境支持。

---

## 3. 后续工程规划：路线 A 身份中心与运维闭环

以下功能不属于计划插件的沙箱职责，规划在 Kiln 平台层按「小核心 + 外置扩展」逐步补齐：

| 阶段 | 模块 | 核心内容 |
| :--- | :--- | :--- |
| **Phase 1（已完成）** | 计划插件本体 | `hardware-profile/` 完整实现、5 套品牌电池表与 10 组回归测试 |
| **Phase 2** | 预设库数据化 | 将 `hardware-profile.py` 内的 OEM / CPU / 内存 / NVMe 模板抽成同目录 `presets.json`，供插件、CLI 与前端共用同一份规范数据 |
| **Phase 3** | `kilnd` 状态重置原语 | 为 `kilnd` 新增关机态 `POST /v1/vms/{name}/reset-state`：归档并重建 `tpm/`（`swtpm_setup` 全新 EK / 平台证书）、从模板重建干净 `nvram.fd`、可选刷新 `[identity] seed` 与 `[[network]] mac` |
| **Phase 4** | 身份档案库与跨机查重 | 新增 `/var/lib/kiln/identity-profiles/` 持久化管理接口（保存/列表/套用/删除）与跨虚拟机 UUID / MAC / 序列号冲突检测 |
| **Phase 5** | 前端「硬件身份中心」 | 在虚拟机侧栏「配置」分组新增「硬件身份」页：预设选择、字段精调、自洽与跨机体检、档案切换、每台机独立的「一键重置身份」按钮 |
| **运维部署记录** | `kilnd.service` Drop-in | 正式通过 systemd 运行 root `kilnd` 并启用插件时，需通过 `systemctl edit kilnd` 为沙箱放行插件断网命名空间所需的 `CAP_SYS_ADMIN`、`RestrictNamespaces=net` 与 `SystemCallFilter=unshare` |

---

## 4. 项目定位与范围说明

- 本插件定位为标准化的 OEM 硬件配置与设备身份一致性工具，保持 Kiln 核心零侵入、可回滚、可维护。
- 涉及硬件安全隔离（如物理 TPM 私钥与宿主机 `/dev/tpm0` 独占冲突）的场景不在插件修改范围内，按第 2.2 节所需条件评估部署形态。
