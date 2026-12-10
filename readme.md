<div align="center">

# RoboOS

**Open operating system for humanoid robots.**
**System-0 底座 · 六层架构 · MCP 能力接口 · 分布式控制面 · 生产级 OTA**

[![ROS 2](https://img.shields.io/badge/ROS_2-Jazzy-22314E?logo=ros&logoColor=white)](https://ros.org)
[![Debian](https://img.shields.io/badge/Debian-Armbian-A81D33?logo=debian&logoColor=white)](https://www.debian.org)
[![RK3588](https://img.shields.io/badge/SoC-RK3588-0A84FF)](https://www.rock-chips.com)
[![Jetson Orin NX](https://img.shields.io/badge/Compute-Jetson_Orin_NX-76B900?logo=nvidia&logoColor=white)](https://www.nvidia.com)
[![Allwinner A733](https://img.shields.io/badge/SoC-Allwinner_A733-FF6F00)](https://www.allwinnertech.com)
[![PRs Welcome](https://img.shields.io/badge/PRs-welcome-2ea44f)](https://github.com/Roboparty)

[定位](#positioning) · [架构](#architecture) · [核心模块](#modules) · [平台](#platforms) · [快速开始](#quickstart) · [安全](#safety) · [路线图](#roadmap) · [发版与 APT](#release) · [文档](#docs)

</div>

---

> [!NOTE]
> **RoboOS 不是一个新内核。** 它是在 Debian / Armbian、厂商 BSP 和 RoboParty 子仓库之上，定义整机软件边界、启动顺序、控制权、发布与升级方式的操作系统层。

<a id="positioning"></a>
## 定位

RoboOS 是 **AI 原生的分布式机器人生产级 System-0 底座**。

- **不是 DIY 入口，而是能上生产的系统**：驱动、运控、服务、客户端与云端组成一条可交付、可升级、可扩展的链路。
- **System-0 的落点**：最底层实时控制与反射能力落在 MCU 通信/电源、SDK 电机/IMU/BMS 与 inference 控制环；RoboOS 为它提供运行、部署、OTA 与工具链。
- **两条贯穿线**：**MCP** 决定能力怎么被调用，**分布式控制面**决定谁有权调用、谁有权停止。

完整论证见 [RoboOS 总体规划与架构设计](techreport/软件架构/RoboOS总体规划与架构设计.md)。

## 为什么是 RoboOS

<table>
<tr>
<td width="50%" valign="top">

### 控制集中，算力分布
控制权收在一个最小核心（身份、租约、编排、互斥），算力、驱动与服务可以分布在 RoboPi2、Orin NX 与云端。核心越小，攻击面与故障面越小。

### 能力即工具
系统能力统一以 MCP 工具/资源暴露。App、上位机与 AI 客户端用同一套协议接入，能力可发现、可编排、可授权。

</td>
<td width="50%" valign="top">

### 能升级、能回退
子仓库独立打 tag、CI 构建 `.deb`、GitHub Release、`routing.yaml` 自动进 APT；版本组合固定，现场可回退、可追溯。

### 安全默认
开机不使能、输入有有效期、停止有回执、维护有互斥；软件停止不等于硬件急停。

</td>
</tr>
</table>

<a id="architecture"></a>
## 架构

RoboOS 自下而上分六层，每层只解决一类问题，向上提供稳定接口，向下屏蔽差异。横向由 MCP 与分布式控制面贯穿。

| 层 | 定位 | 关键内容 | 向上提供 |
|---|---|---|---|
| 第一层 MCU | 物理连接 | ECAT / ENET / USB→CANFD 通信固件、插件化电源 | 通信与电源接口 |
| 第二层 BSP | 系统运行 | Armbian、多 SOC、PREEMPT_RT、ROS 2、ADB | 可运行的系统镜像 |
| 第三层 SDK | 硬件接口 | motors / imu / bms / hand、485 / 串口 / CAN / CANFD / EtherCAT | 统一设备 API |
| 第四层 推理封装 | 运控能力 | inference、并联解算插件、统一 server、日志 | 运控服务与状态 |
| 第五层 云端应用 | 分发运维 | HF 模型商城、APT OTA + CI/CD、云端日志 | 模型、软件、日志服务 |
| 第六层 用户层 | 交互维护 | App / 上位机、TUI、MCP、文档 Skills、烧录、日志分析 | 交互与维护界面 |

```mermaid
flowchart TB
    subgraph L6["第六层 用户层"]
        APP[App / 上位机]
        TUI[TUI 快速命令]
        MCP[MCP 统一入口]
        SKILLS[文档 Skills]
        FLASH[镜像烧录]
        LOGUI[日志分析]
    end
    subgraph L5["第五层 云端应用"]
        HF[HF 模型商城]
        OTA[APT OTA + CI/CD]
        CLOG[云端日志]
    end
    subgraph L4["第四层 推理封装"]
        INF[inference 控制环]
        SOLVER[并联解算插件]
        SRV[统一 server / start]
        LOG[本地日志]
    end
    subgraph L3["第三层 SDK"]
        DRV[motors · imu · bms · hand]
        BUS[485 · 串口 · CAN · CANFD · ECAT]
    end
    subgraph L2["第二层 BSP"]
        OS[Armbian · 多 SOC]
        RT[PREEMPT_RT]
        ROS[ROS 2 Jazzy]
        ADB[ADB 调试]
    end
    subgraph L1["第一层 MCU"]
        COMM[EtherCANFD · USB-CAN]
        PWR[插件化电源]
    end

    MCP -.-> APP
    MCP -.-> SKILLS
    SRV --- CTRL[分布式控制面]
    MCP --- CTRL
    COMM --> DRV
    PWR --> DRV
    BUS --> DRV
    OS --> DRV
    DRV --> INF
    INF --> SOLVER
    INF --> SRV
    INF --> LOG
    SRV --> APP
    SRV --> TUI
    SRV --> MCP
    OTA --> OS
    HF --> INF
    LOG --> LOGUI
    LOGUI --> CLOG
```

部署原则：

- **RoboPi2 / RoboPi5 = 整机管理节点**：`rp-server`、`start`、`inference`、TUI、诊断、实时 CAN。
- **Orin NX = 计算节点**：感知、语音、对话、技能编排等内部 ROS 2 服务。
- 主节点由部署配置 `manager_node_id` 固定，**不按 IP、上线顺序或算力自动选主**。
- 跨节点控制输入必须带会话与有效期；节点重启或断连后旧会话立即失效。

<a id="modules"></a>
## 核心模块

| 层 | 模块 |
|---|---|
| 系统 | [`roboparty_build`](https://github.com/Roboparty/roboparty_build)（BSP / 镜像 / 内核）、`robopi-addon`、`robopi-firmware` |
| SDK | [`roboparty_motors`](https://github.com/Roboparty/roboparty_motors)、[`roboparty_imu`](https://github.com/Roboparty/roboparty_imu)、[`roboparty_bms`](https://github.com/Roboparty/roboparty_bms)、[`roboparty_camera`](https://github.com/Roboparty/roboparty_camera)、[`roboparty_lidar`](https://github.com/Roboparty/roboparty_lidar)、[`roboparty_dexhand`](https://github.com/Roboparty/roboparty_dexhand)、[`roboparty_rp_head`](https://github.com/Roboparty/roboparty_rp_head) |
| 描述 | [`roboparty_description`](https://github.com/Roboparty/roboparty_description)：RP1 / RPO 的 URDF、Mesh、MJCF |
| 推理封装 | [`roboparty_inference`](https://github.com/Roboparty/roboparty_inference)：ONNX 策略、profile、解算插件；[`roboparty_start`](https://github.com/Roboparty/roboparty_start)；[`roboparty_rp_server`](https://github.com/Roboparty/roboparty_rp_server) |
| 用户层 | [`robopi_TUI`](https://github.com/Roboparty/robopi_TUI)、[`roboparty_joystick`](https://github.com/Roboparty/roboparty_joystick)、[`roboparty_console`](https://github.com/Roboparty/roboparty_console)、[`roboparty_manager`](https://github.com/Roboparty/roboparty_manager)、[`roboparty_mcp`](https://github.com/Roboparty/roboparty_mcp)、[`roboparty_skills`](https://github.com/Roboparty/roboparty_skills) |
| 诊断 | [`roboparty_analyze`](https://github.com/Roboparty/roboparty_analyze)（七维采集与分析）、[`roboparty_log_server`](https://github.com/Roboparty/roboparty_log_server) |

> [!TIP]
> 元包 **`roboparty-all`** 汇总常用模块，并且**已包含两轴头部 `roboparty_rp_head`**。无头部机型可换用精简包清单。

<a id="platforms"></a>
## 平台与 APT suite

| suite | 目标 | 典型设备 |
|---|---|---|
| `common` | 架构无关 / 通用用户态 | 所有整机 |
| `robopi0` | RDK X5（hobot-x5） | 视觉/算力板 |
| `robopi1` | Orange Pi 5 Plus | 开发/验证板 |
| `robopi2` | RoboPi2 / RK3588 | 整机主控 |
| `robopi4` | Jetson Orin NX（L4T39） | 算力背包 |
| `robopi5` | RoboPi5 / A733（sun60iw2） | 整机主控（PREEMPT_RT） |
| `x86` | x86 开发 / 仿真 | 桌面环境 |

机器人构型由 inference profile 区分：

| Profile | 机器人 | 电机 |
|---|---|---|
| `rp1` | RP1 全尺寸 | 28 DOF LRO，CAN-FD |
| `rp1_24dof` | RP1 24 DOF | LRO，CAN-FD |
| `rpo` | Roboto Origin | DM，CAN |

```bash
# 启动时显式选择，不做隐式猜测
start_robot.sh --robot rpo --policy default
start_robot.sh --robot rp1 --policy default
```

<a id="quickstart"></a>
## 快速开始

### 1. 同步源码

```bash
repo init -u https://github.com/Roboparty/roboparty_repo.git -b main -m manifest.xml
repo sync -j4
```

### 2. 安装运行环境

```bash
sudo apt update
sudo apt install roboparty-all
```

最小运行链：

```bash
sudo apt install roboparty-start roboparty-inference roboparty-rp-server
```

### 3. 启动

```bash
# 开机默认启动（只提供服务，不自动使能电机）
systemctl status rp-server

# 显式启动运控；现场须确认支撑、急停可达、电源限流
start_robot.sh rpo default
```

### 4. 客户端

- 手机 / 操作台：[`roboparty_joystick`](https://github.com/Roboparty/roboparty_joystick)
- 桌面诊断与数据：[`roboparty_console`](https://github.com/Roboparty/roboparty_console)
- 分支与仓库状态：[`roboparty_manager`](https://github.com/Roboparty/roboparty_manager)

<a id="safety"></a>
## 安全边界

> [!IMPORTANT]
> 开机不隐式使能电机、不复位关节、不启动策略运动。运控启动、策略执行和交互动作都必须经过 `rp-server` 的控制租约。

> [!WARNING]
> 软件停止与硬件急停分开标识。停止失败必须显示“未知/失败”，不能假成功；网络按钮不具备物理急停的可靠性。

- 连续控制输入带有效期；断网、超时或切换来源后旧指令失效。
- 运动、刷写、标定、TUI 写操作共享 `/dev/shm/roboparty-control.lock`。
- LLM / 交互层只能调用白名单技能，不能直接生成电机指令。

<a id="roadmap"></a>
## 路线图

状态：✅ 已完成 · 🚧 进行中 · 📋 规划中。方向以 [总体规划](techreport/软件架构/RoboOS总体规划与架构设计.md) 为准，本文只列可验收的工程项。

| 阶段 | 目标 | 关键交付 | 状态 |
|---|---|---|---|
| **一、可用底座** | 一套可复现的整机系统 | 多 SOC BSP（RK3588 / Orin NX / A733 / RDK X5）、PREEMPT_RT、ROS 2 Jazzy、ADB over TCP、Wi-Fi AP、PL330/USB3 常开 | ✅ |
| | 一条真实的发布链 | 子仓库 tag → CI 构建 `.deb` → GitHub Release → `routing.yaml` → APT；CI 每次 main 构建回写 changelog | ✅ |
| **二、控制收敛** | 唯一控制入口 | `rp-server` 租约、停止回执、维护互斥、断连失效 | 🚧 |
| | MCP 统一能力入口 | docs / control / system1 三类工具覆盖全部能力，权限可审计 | 🚧 |
| | 分布式控制面 | 跨节点身份、租约与编排；主节点固定，不自动选主 | 🚧 |
| | 多推理后端 | 推理后端可插拔，模型与算力解耦 | 🚧 |
| **三、生产交付** | OTA 闭环 | 版本锁定、升级回执、失败回退、验收门槛 | 🚧 |
| | 认证与合规 | 无线模组（FCE863R / MT7922 / AIC8800）与 RTC 电池认证资料归档 | 🚧 |
| | 量产与售后 | Studio、量产烧录、现场恢复、日志导出 | 📋 |
| **四、云端与生态** | 模型分发 | HF 模型商城接入，模型可版本化、可部署 | 📋 |
| | 云端日志 | 匿名汇总、共性问题分析、报告回传 | 📋 |
| | 生态扩展 | RISC-V 与更多 SOC、多电机 / 多手 / 多电源插件、供应商接入规范 | 📋 |
| | PartyOS 连接 | System One 与 Skills 以 MCP 工具形式接入 | 📋 |

<a id="release"></a>
## 发版与 APT

```mermaid
flowchart LR
    A[子仓库] -->|dch + git tag| B[子仓库 CI]
    B -->|构建 .deb| C[GitHub Release]
    C -->|routing.yaml| D["APT<br/>common / robopiN"]
    D --> E[roboparty-all]
    E --> F[整机 / 开发机]
```

子仓库发版：

```bash
dch -v 2.3.4-1 "fix: ..."
git add .
git commit -m "Bump version to 2.3.4"
git tag v2.3.4
git push origin HEAD --tags
```

main 分支的每次 CI 构建会把 `+ci.<run>-1` 条目回写进 `debian/changelog`（带 `[skip ci]`），保证仓库里的版本与产物一致。根仓库通过 `routing.yaml` 把 Release 资产同步进 APT，完整流程见 [旧版操作说明](scripts/readme.md) 和 [APT 服务器说明](scripts/server.md)。

<details>
<summary><b>展开：仓库结构</b></summary>

```text
roboparty_repo/
├── manifest.xml          # repo 源码清单
├── routing.yaml          # GitHub Release → APT suite 路由
├── .github/workflows/    # APT 同步、看板、量产固件
├── scripts/              # 发版、入库、校验、服务器说明
├── deb/                  # Debian 包源码（驱动、运控、服务、客户端）
├── hex/                  # 固件、工具、客户端、日志服务
├── bsp/                  # 板级 BSP / 内核构建
└── techreport/           # 架构、PRD、认证与现场分析
```

</details>

<a id="docs"></a>
## 文档

| 文档 | 内容 |
|---|---|
| `techreport/软件架构/RoboOS总体规划与架构设计.md` | 六层架构、MCP 与分布式控制面、与 PartyOS 的关系 |
| `techreport/软件架构/上层架构总览.md` | 三个区域、节点关系与主节点规则 |
| `techreport/软件架构/设备连接与运控交互PRD.md` | 配网、配对、启动、控制、停止与异常 |
| `techreport/软件架构/主机侧/无线与电池认证_三平台.md` | 三平台无线模组与 RTC 电池认证 |
| `techreport/软件架构/产品侧/RoboParty-Console-客户端架构.md` | 桌面客户端架构 |
| `techreport/软件架构/纯软件产品化分析与推进路线.md` | 发布阻断项、任务登记与验收门槛 |
| [`roboparty_manager`](https://github.com/Roboparty/roboparty_manager) | 仓库分支监控与废弃分支报告 |

<div align="center">

---

**Open hardware. Open intelligence. Shared possibility.**

[roboparty.com](https://roboparty.com) · [GitHub](https://github.com/Roboparty) · [Discord](https://discord.gg/DTcW6rR3Xa)

</div>

## 许可

各子仓库遵循各自仓库中的 `LICENSE`；本仓库只包含清单、路由和发布脚本，不合并子仓库的授权。
