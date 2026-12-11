# my_app — 智能车应用功能包

基于 ROS2 + Nav2 的智能车应用功能包。导航通信层采用 **GM 协议（GuideMap Protocol v1，UDP）** 与导航控制台通信（原串口协议已迁移），通过语音串口驱动本地语音播报模块。

## 目录结构

```
my_app/
├── README.md                     # 本文件
├── LICENSE
├── package.xml                   # ROS2 包清单
├── setup.py / setup.cfg          # 构建与可执行入口
├── resource/my_app               # ament 包资源标记 (勿删)
├── my_app/                       # 源码
│   ├── __init__.py               # Python 包标记
│   ├── gm_protocol.py            # GM 协议 v1 纯 Python 实现 (帧编解码/UDP链路/心跳, 零依赖)
│   ├── gm_comm_node.py           # 通信节点: GM 协议 <-> 导航业务 <-> 语音模块
│   ├── nav_to_pose.py            # 导航测试: 单目标点
│   ├── waypoint_follower.py      # 导航测试: 多路点巡航
│   ├── get_robot_pose.py         # 工具: TF 坐标查询
│   ├── arm_joint_publisher.py    # 机械臂关节测试节点 (与本车通信无关)
│   └── test_serial.py            # 语音串口测试工具
└── test/
    ├── test_gm_protocol.py       # GM 协议单元测试 (23 项, 零依赖)
    └── test_*.py                 # ROS2 标准 linter 模板测试
```

协议规范文档: `../docs/GM通信协议交接文档.md`；移植交付说明: `../docs/my_app_GM协议移植交付说明.md`。

## 依赖

| 依赖 | 用途 |
|---|---|
| ROS2 (Humble 验证) + rclpy / geometry_msgs / tf2 | 节点框架 |
| Nav2 (`nav2_simple_commander` 等) | 导航业务 (仅在测试机部署) |
| `pyserial` | 语音播报模块串口 |
| **无** (标准库 socket/struct/threading) | GM 协议层, 零第三方依赖 |

GM 协议层不依赖 C++ 编译产物，纯 Python 即可运行（ARM64/x86_64 通用，Python 3.6+）。

## 构建安装（测试机）

```bash
cd <工作区>
source /opt/ros/humble/setup.bash
colcon build --symlink-install
source install/setup.bash
```

## 启动链路

### 1. 前置条件

1. **Nav2 导航栈已激活**（map → odom → base_footprint 的 TF 链完整，AMCL 已定位）。注意：导航算法启动时会默认自身位置为地图原点，坐标偏移由节点参数处理（见下文"坐标规范"）。
2. **网络**：本车与控制台在同一局域网（UDP 8899 端口互通）。设备 ID（`device_id`）在局域网内唯一（建议智能车用 0x01~0x0F，需与控制台侧登记一致）。
3. **语音模块**（可选）：接线 `/dev/ttyAMA0`。

### 2. 启动节点

```bash
ros2 run my_app gm_comm_node
```

带参数启动示例：

```bash
ros2 run my_app gm_comm_node --ros-args \
  -p device_id:=1 \
  -p device_name:=智能车-01 \
  -p gm_port:=8899
```

**启动参数覆盖初始偏移量**（调试用）：`map_offset_x` / `map_offset_y` 等参数均可启动时覆盖，
**不传入时使用默认值**，传入时使用传入值（整数值与浮点值写法均可，如 `-p map_offset_y:=1` 或 `:=1.2`）：

```bash
# 用默认初始偏移量 (0.20, 1.25) 启动
ros2 run my_app gm_comm_node

# 调试: 覆盖为 (0.30, 1.20) 启动
ros2 run my_app gm_comm_node --ros-args \
  -p map_offset_x:=0.30 -p map_offset_y:=1.20

# 调试: 连同地图尺寸/上报频率一起覆盖
ros2 run my_app gm_comm_node --ros-args \
  -p map_offset_x:=0.30 -p map_offset_y:=1.20 \
  -p map_width:=3.0 -p map_height:=3.0 -p position_report_hz:=10.0
```

> 注意：参数在节点**启动时读取生效**；运行中修改参数不会即时生效，需重启节点。

启动成功标志（节点日志）：

```
GM 协议链路已启动: ID=0x01 (智能车-01), 端口=8899, 本机IP=192.168.x.x
导航系统已激活
GM 通信节点已启动 (设备ID=0x01, 端口=8899)
```

### 3. 与控制台建立连接

设备**无需任何配置**，启动后自动以 1Hz 广播 HEARTBEAT 心跳帧，控制台（设备 ID 0x00）收到心跳后即在设备列表显示本车——即插即发现。

联调验证步骤（对应协议交接文档 §4.5）：

1. 在控制台主机启动导航控制台 GUI，观察**设备列表出现本车**（名称/类型/状态/电量/IP 实时刷新）；
2. 控制台执行"系统自检"→ 本车回 SELFCHECK_RESP（4 模块）+ 4 条日志，自检界面有应答；
3. 控制台下发"指定坐标"→ 本车回 ACK、开始导航，控制台红点随位置上报移动；
4. 控制台下发"返回基站"→ 本车返航，到达后状态转"待机"；
5. 控制台下发"关闭"→ 本车立即取消导航并回 ACK。

### 4. 坐标规范（重要）

智能车启动时 **HOME 点默认为自身坐标系原点 (0, 0)**（AMCL 启动原点），但 HOME 在**控制台地图坐标系**中的实际位置是 **(0.20, 1.25) 米**，即初始偏移量。

换算规则：**X 轴平移 + Y 轴取反（朝向随 Y 轴一并取反）**，由参数 `map_offset_x` / `map_offset_y` 描述：

```
智能车 -> 控制台 (POSITION_REPORT):    map_x = offset_x + car_x    map_y = offset_y - car_y    map_θ = -car_θ
控制台 -> 智能车 (GOTO_COORD 逆映射):  car_x = map_x - offset_x    car_y = offset_y - map_y    car_θ = -map_θ
```

旧的串口偏移方案（接收 `x-0.15`、`-y+0.2`；发送 `x*100+20cm`、`-y*100+15cm`）为**废案，已全部去除**。

**首次部署校准**（若现场 HOME 位置与默认不符时）：

1. 实车停放在 HOME（启动点），观察控制台红点位置；
2. 红点不在 (0.20, 1.25)（即地图原点右 20cm、上 1.25m）处时，按偏差调整 `map_offset_x` / `map_offset_y`（该参数即 HOME 在控制台地图中的坐标）；
3. 下发"指定坐标"验证：红点最终到达点与下发点重合即校准完成。

### 5. 任务点配置

任务点定义在 [gm_comm_node.py](my_app/gm_comm_node.py) 顶部常量，坐标为**智能车坐标系**（米）：

| 任务点 | 智能车坐标 | 控制台地图坐标 | 判定半径 | 到达朝向 |
|---|---|---|---|---|
| 返航点（HOME） | (0.0, 0.0) | (0.20, 1.25) | — | yaw = 0（朝 +x） |
| 青山村 | (1.63, 1.0) | (1.83, 0.25) | ±0.08 | yaw = −π/2（朝 −y） |
| 石桥村 | (1.63, −1.0) | (1.83, 2.25) | ±0.08 | yaw = +π/2（朝 +y） |

（控制台地图坐标 = X 加偏移 0.20、Y 用 1.25 取反；两点均落在 0~2.5m 地图范围内。到达朝向为车体坐标系，与地图映射无关。）

行为：出发时按目标点判定任务点并播报（青山村 0x07 / 石桥村 0x08）；到达后仅在导航成功
（TaskResult.SUCCEEDED）时播报（青山村 0x05 / 石桥村 0x06），并输出到达偏差日志
（目标/实际/偏差/距离/yaw）供校准核对；返航"近家"（|x|≤0.4 且 |y|≤0.4）时不播报返航语音。

## 节点参数

| 参数 | 类型 | 默认 | 说明 |
|---|---|---|---|
| `device_id` | int | 1 | 本车设备 ID (1~253 局域网唯一, 需登记) |
| `gm_port` | int | 8899 | GM 协议 UDP 端口 (全网一致) |
| `device_name` | str | 智能车-01 | 心跳携带名称 (UTF-8, ≤20 字符) |
| `heartbeat_interval_ms` | int | 1000 | 心跳周期 |
| `offline_timeout_ms` | int | 3000 | 离线判定超时 |
| `also_send_loopback` | bool | false | 同机多进程/WSL2 联调时置 true |
| `map_width` / `map_height` | float | 2.5 | 控制台地图尺寸 (米), GOTO 超界回 NACK |
| `map_offset_x` / `map_offset_y` | float | 0.20 / 1.25 | 初始偏移量 (米): HOME 在控制台地图中的坐标; X 平移 + Y 轴取反, 公式见 §4 |
| （浮点参数说明） | — | — | 上表中的浮点参数启动时可用整数或浮点写法覆盖（未传入用默认值），便于调试 |
| `enable_continuous_report` | bool | true | 位置持续上报 (协议要求静止也上报); false 恢复"仅导航时上报" |
| `position_report_hz` | float | 5.0 | 位置上报频率 (协议要求 ≥2Hz) |
| `voice_port` / `voice_baudrate` | str/int | /dev/ttyAMA0 / 9600 | 语音模块串口 |

## 通信行为

- **上报**：HEARTBEAT 1Hz（类型/状态/电量/名称）、POSITION_REPORT 5Hz（x/y/θ）、状态变化时补发 STATUS_REPORT；
- **指令**：GOTO_COORD（范围校验，超界 NACK）、RETURN_BASE、START_DEVICE（回 ACK）、STOP_DEVICE（急停+ACK）、SELFCHECK_REQ（RESP+LOG）、未支持指令回 NACK；
- **协议规则**：只处理发给本车/广播的帧；指令幂等执行；CRC16-MODBUS 校验。

## 测试

```bash
# GM 协议单元测试 (零依赖, 无需 ROS)
python3 test/test_gm_protocol.py
```

本机（无 nav2 环境）已通过的验证：协议单元测试 23 项、与 C++ 参考实现字节级互通、行为级集成测试 25 项（含任务点判定/播报/返航/成功判定）。测试机（ARM64 实车）需额外验证：节点完整启动、控制台联调五步、坐标校准、任务点落图核对、语音实播（详见交付说明 §8）。

## 历史与回滚

原串口版本源码备份于 `~/trash/my_app_cleanup_20260905/`（`serial_nav2.py.bak` 及两个 zip），最新版串口源码备份于 `~/trash/my_app_cleanup_20260911/`。回滚：从对应目录取回 `serial_nav2.py.bak`（或最新版）覆盖 `my_app/gm_comm_node.py`（需同步改回 setup.py entry point），并删除 `gm_protocol.py`。
