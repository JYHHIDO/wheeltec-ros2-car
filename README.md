# WHEELTEC ROS 2 小车上位机代码库 (`mini_mec` + LSLidar N10Plus + Nav2 + GM 协议)

本仓库从树莓派 5（Debian 12 Bookworm aarch64 + ROS 2 Humble 容器）完整导出并整理，包含核心定制应用、底盘/雷达/导航/建图源码、实测调优参数与最新地图、CH343 串口驱动、udev 设备规则及容器化复现脚本，支持在全新树莓派或 Ubuntu 22.04 环境中快速复现。

---

## 1. 硬件与系统基线

| 项目 | 当前配置 |
| --- | --- |
| 上位机平台 | Raspberry Pi 5 (`aarch64`, Debian 12 Bookworm) |
| ROS 2 版本 | ROS 2 Humble（原车运行于 Docker 容器 `ros2` 内） |
| 车型配置 | `mini_mec`（在 `turn_on_wheeltec_robot/config/wheeltec_param.yaml` 中指定） |
| 激光雷达 | 镭神 `ls_N10Plus_uart`（460800bps，`/dev/wheeltec_lidar`） |
| 底盘控制板 | STM32（CH343 串口，`/dev/wheeltec_controller`） |
| IMU 模式 | `stm32` 板载 IMU + `ImuProcessor` 滤波（EKF 订阅 `/imu/data_filtered`） |
| 本地语音模块 | 树莓派硬件串口 `/dev/ttyAMA0` @ 9600bps（需开启 `dtparam=uart0=on`） |
| 上位机通信 | `my_app/gm_comm_node`（GuideMap Protocol v1，UDP 8899 + 语音串口） |

---

## 2. 仓库目录结构

```text
.
├── README.md                          # 本文档（环境复现与操作手册）
├── config/
│   └── wheeltec.rviz                  # RViz2 导航可视化配置
├── docker/
│   ├── Dockerfile                     # 标准 ROS 2 Humble 可复现镜像（多架构 arm64/amd64）
│   ├── docker-compose.yml             # 一键启动 ROS 2 容器（挂载 /dev 与工作空间）
│   └── build_container_ros2.sh        # 复用 WHEELTEC 原厂 ros2:wheeltec_V1.1 镜像的启动脚本
├── docs/
│   └── ROS2-V5.0_humble_常用指令.txt   # 常用建图/导航/遥控指令速查
├── drivers/
│   └── ch343ser_linux-main/           # CH343 USB 串口驱动源码
├── scripts/
│   ├── install_deps.sh                # Ubuntu 22.04 / ROS 2 Humble 一键安装系统与 Python 依赖
│   ├── build_workspace.sh             # 一键编译脚本（支持 core / my_app / full）
│   ├── build_my_app.sh                # 树莓派宿主机快捷编译 my_app 脚本
│   └── run_gm_node.sh                 # 树莓派宿主机快捷启动 gm_comm_node 脚本
├── system/
│   ├── udev/                          # /etc/udev/rules.d/ 串口与摄像头设备规则
│   ├── install_udev.sh                # 一键部署 udev 规则脚本
│   ├── install_ch343_driver.sh        # 一键编译安装 CH343 内核驱动脚本
│   ├── RaspberryPi5_AP_STA/           # 树莓派 5 热点/Wi-Fi 切换工具
│   └── ip_serial_sender.c             # 串口 IP 播报工具源码
└── wheeltec_ros2/
    └── src/                           # 完整 ROS 2 工作空间源码（42 个功能包）
```

### 核心定制改动清单（区别于原厂默认）

1. **`wheeltec_ros2/src/my_app/`**（自研核心包）
   - `gm_comm_node.py` / `gm_protocol.py` / `gm_serial_link.py`：GM 协议（UDP 8899）通信节点，负责心跳/位姿/状态上报、坐标换算、Nav2 导航与返航调度、自检及 `/dev/ttyAMA0` 语音播报。
   - `serial_nav2.py`：历史串口导航节点。
   - 已修复 `package.xml` 中的 XML 语法与 `python3-serial`、`tf_transformations` 等依赖声明。
2. **`wheeltec_ros2/src/wheeltec_robot_nav2/`**
   - `param/wheeltec_params/param_mini_mec.yaml`：已针对实车与窄场地调优（`RotationShimController` + `MPPIController` DiffDrive 运动模型、限速与倒车参数、膨胀半径与代价权重）。
   - `launch/wheeltec_nav2.launch.py`：默认禁用会抢占 `/dev/tty` 与导航目标的 `nav2_waypoint_cycle`。
   - `map/WHEELTEC.yaml` 与 `map/WHEELTEC.pgm`：当前生效地图（另附 `WHEELTEC_clean_20261204.*`）。
3. **`wheeltec_ros2/src/turn_on_wheeltec_robot/`**
   - `config/wheeltec_param.yaml`：`car_mode: mini_mec`，`lidar_type: ls_N10Plus_uart`，`imu_mode: stm32`。
   - `config/ekf.yaml`：`imu0` 切换为 `/imu/data_filtered`，抑制原始 IMU 偏航漂移。
   - `src/Quaternion_Solution.cpp`：静止冻结时去掉刷屏日志输出。
4. **`wheeltec_ros2/src/wheeltec_robot_slam/`**
   - `wheeltec_slam_toolbox/config/mapper_params_online_async.yaml`：实测调优的在线异步建图参数。

---

## 3. 换环境完整复现步骤

### 第一步：宿主机硬件准备（仅在真实小车/树莓派上执行）

1. **开启树莓派硬件串口 UART0（供本地语音模块 `/dev/ttyAMA0` 使用）**
   编辑 `/boot/firmware/config.txt`（旧版系统为 `/boot/config.txt`），确保包含：
   ```ini
   dtparam=uart0=on
   ```
   修改后重启树莓派，确认 `/dev/ttyAMA0` 存在。

2. **编译安装 CH343 串口驱动**
   ```bash
   sudo chmod +x system/install_ch343_driver.sh
   sudo ./system/install_ch343_driver.sh
   ```
   确认 `lsmod | grep ch343` 有输出且生成 `/dev/ttyCH343USB*`。

3. **部署 udev 设备规则**
   ```bash
   sudo chmod +x system/install_udev.sh
   sudo ./system/install_udev.sh
   ```
   验证设备映射：
   ```bash
   ls -la /dev/wheeltec_controller /dev/wheeltec_lidar /dev/wheeltec_mic
   ```
   > **注意**：如果更换了新的 STM32 底盘控制板，CH343 芯片序列号会改变。请执行：
   > `udevadm info -a -n /dev/ttyCH343USB0 | grep -m1 '{serial}'`
   > 并将查到的序列号填入 `/etc/udev/rules.d/wheeltec_controller_*.rules` 后重新执行 `sudo udevadm control --reload-rules && sudo udevadm trigger`。

---

### 第二步：搭建 ROS 2 Humble 运行环境（三选一）

#### 方式 A（推荐，通用换环境复现）：使用标准 Dockerfile 构建容器
适用于任意全新树莓派 5（Debian 12）或 x86/ARM Linux 宿主机，无需依赖 9.7GB 原厂镜像：
```bash
cd docker
docker compose up -d --build
docker exec -it ros2 bash
```

#### 方式 B：在已有原厂 `ros2:wheeltec_V1.1` 镜像的树莓派上复用
将本仓库的 `wheeltec_ros2` 放到 `/home/wheeltec/wheeltec_ros2`（或修改 `docker/build_container_ros2.sh` 中的 `SHARED_ROBOT_HOST_DIR`），执行：
```bash
bash docker/build_container_ros2.sh
docker exec -it ros2 bash
```

#### 方式 C：Ubuntu 22.04 原生安装（不使用 Docker）
在已安装 ROS 2 Humble 的 Ubuntu 22.04 机器上：
```bash
./scripts/install_deps.sh
```

---

### 第三步：编译 ROS 2 工作空间

进入 ROS 2 Humble 容器或原生终端后：
```bash
# 推荐：编译完整核心功能闭环（底盘/IMU/EKF + N10Plus 雷达 + Nav2 + SLAM + mini_mec URDF + 键盘/RViz + my_app）
./scripts/build_workspace.sh core

# 后续仅修改 my_app 时可快速增量编译
./scripts/build_workspace.sh my_app

# 如需尝试编译其余可选原厂扩展包
./scripts/build_workspace.sh full
```

编译完成后加载环境：
```bash
source /opt/ros/humble/setup.bash
source wheeltec_ros2/install/setup.bash
```

---

## 4. 常用运行命令

在 ROS 2 环境内（已 `source install/setup.bash`）：

1. **启动导航全套（底盘 + IMU 滤波 + N10Plus 雷达 + AMCL + Nav2）**
   ```bash
   ros2 launch wheeltec_nav2 wheeltec_nav2.launch.py
   ```
   > 注意：不要重复手动启动 `turn_on_wheeltec_robot` 或雷达驱动，否则会争抢串口导致雷达 CRC 报错。

2. **启动 GM 协议通信与任务调度节点**
   ```bash
   ros2 run my_app gm_comm_node
   ```
   （在原车宿主机上也可直接执行 `./scripts/run_gm_node.sh`）

3. **仅启动底盘（调试/遥控）**
   ```bash
   ros2 launch turn_on_wheeltec_robot turn_on_wheeltec_robot.launch.py
   ```

4. **键盘遥控**
   ```bash
   ros2 run wheeltec_robot_keyboard wheeltec_keyboard
   ```

5. **SLAM 建图与保存地图**
   ```bash
   # Gmapping 建图
   ros2 launch slam_gmapping slam_gmapping.launch.py
   # 或 Slam Toolbox 在线异步建图
   ros2 launch wheeltec_slam_toolbox online_async_launch.py

   # 保存地图到 wheeltec_robot_nav2/map/WHEELTEC.{yaml,pgm}
   ros2 launch wheeltec_nav2 save_map.launch.py
   ```

6. **RViz2 可视化**
   ```bash
   rviz2 -d config/wheeltec.rviz
   ```

---

## 5. 仓库清理与安全脱敏说明

为保证公开仓库安全且易于克隆推送，导入时做了如下处理：
- **已脱敏第三方密钥**：`largemodel/config/model_config.yaml`、`largemodel/resources_file/qwen3-vl-2d.py`、`wheeltec_mic_aiui/AIUI/cfg/aiui.cfg` 中的 API Key / Secret 已替换为占位符（如 `YOUR_DASHSCOPE_API_KEY`），如需使用对应云端语音/大模型扩展包请自行填入个人密钥。
- **已排除运行产物与大体积无关二进制**：
  - 排除了 `build/`、`install/`、`log/`、`__pycache__/`、临时 `.bak_*` 备份文件及 `core` 崩溃转储文件（共 450MB+）。
  - `wheeltec_robot_urdf/meshes/` 仅保留当前车型 `mini_mec_robot_meshes/`（约 12MB，排除了其余 50+ 无关车型的 1.2GB STL 模型；所有 `.urdf` 文件仍完整保留）。
  - 排除了超过 45MB 的非核心示例数据与闭源二进制：`gps_data.bag` (65MB)、`AIUI/assets/esr/esr.jet` (86MB)、`libOrbbecBodyTracking.so` (49MB) 及 `readme.gif` (22MB)。
