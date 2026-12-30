#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# ============================================================================
#  gm_comm_node.py — GM 协议通信节点
#
#  本节点原通过导航串口(/dev/ttyACM0)与上位机通信, 现已迁移至 GM 协议
#  (GuideMap Protocol v1, UDP 8899)。协议实现见同目录 gm_protocol.py,
#  规范见 docs/GM通信协议交接文档.md。
#
#  导航业务逻辑 (目标点导航 / 返航 / 语音播报 / Nav2 调用) 与原版保持一致;
#  按用户确认, 已废弃的分拣播报业务 (原 0xD0~0xD3 指令) 已移除。
#
#  通信职责:
#    - 周期上报: HEARTBEAT (默认2Hz) / POSITION_REPORT ≥2Hz (默认5Hz) /
#                状态变化时 STATUS_REPORT
#    - 指令应答: GOTO_COORD / RETURN_BASE / START_DEVICE / STOP_DEVICE
#                -> ACK/NACK (单播回控制台)
#    - 自检应答: SELFCHECK_REQ -> SELFCHECK_RESP + 若干 SELFCHECK_LOG
#    - 异常上报: 定位坐标 (TF) 不可用 -> 状态置"故障"+错误码, 恢复后自动清除;
#                导航任务失败 -> 状态回期望值 + 错误码(其他)
#  语音串口(/dev/ttyAMA0)仍用于本地语音播报模块, 该子协议未变。
#
#  坐标规范 (重要):
#    智能车启动时 HOME 点默认为自身坐标系原点 (0,0) (AMCL 启动原点),
#    但 HOME 在控制台地图坐标系中的实际位置为 (0.20, 1.25) 米, 即初始偏移量。
#    坐标换算 (X 平移 + Y 轴取反, 朝向随 Y 轴一并取反):
#      智能车 -> 控制台:  map_x = offset_x + car_x;  map_y = offset_y - car_y
#                         map_θ = -car_θ
#      控制台 -> 智能车:  car_x = map_x - offset_x;  car_y = offset_y - map_y
#                         car_θ = -map_θ
#    任务点 (青山村/石桥村/返航点) 配置见下方 POINT_* 常量 (车体坐标系);
#    对应 2.5m x 2.5m 大图，例如青山村 (1.63, 1.0) 在控制台地图上为 (1.83, 0.25)。
#    旧的串口偏移方案 (接收 x-0.15 / -y+0.2, 发送 +20cm/+15cm) 为废案, 已全部去除。
# ============================================================================
import math
import os
import queue
import re
import subprocess
import threading
import time

import rclpy
from rclpy.node import Node
from rclpy.qos import QoSProfile, ReliabilityPolicy, DurabilityPolicy
from geometry_msgs.msg import PoseStamped, Twist
from nav_msgs.msg import OccupancyGrid, Path
from sensor_msgs.msg import LaserScan
try:
    from nav2_simple_commander.robot_navigator import BasicNavigator, TaskResult
except ImportError:                      # 兼容旧版：拿不到 TaskResult 时按“到达即成功”处理
    from nav2_simple_commander.robot_navigator import BasicNavigator
    TaskResult = None
from lifecycle_msgs.srv import GetState                             # 异步检测 Nav2 生命周期状态
from rcl_interfaces.msg import ParameterDescriptor                  # 参数声明
from tf2_ros import TransformListener, Buffer                       # 坐标监听器
from tf_transformations import euler_from_quaternion                # 四元数转欧拉角
import serial                                                       # 语音模块串口

from my_app.gm_protocol import (BATTERY_UNKNOWN, CONTROL_CMD_MAX, CONTROL_CMD_MIN,
                                DEV_STATUS_FAULT, DEV_STATUS_IDLE, DEV_STATUS_RUNNING,
                                DEVICE_TYPE_CAR, ERR_FAULT, ERR_OTHER,
                                ERR_BAD_PARAM, ERR_BUSY, ERR_UNSUPPORTED, ID_BROADCAST,
                                SELFCHECK_OK, SELFCHECK_UNKNOWN, SELFCHECK_WARN,
                                Control, GmLink, Packet, control_name, parse_goto)
from my_app.gm_serial_link import GmSerialLink

# 语音帧常量 (语音模块子协议, 未变)
VOICE_FRAME_HEADER = 0x7E
VOICE_FRAME_TAIL = 0xEF


def declare_float_param(node, name, default):
    """声明浮点参数并返回生效取值。

    启动参数覆盖规则: 未传入时使用 default, 传入时使用传入值。
    采用动态类型声明, 使调试时整数写法 (如 -p map_offset_y:=1) 同样生效
    —— 否则 ROS2 会因 INT→DOUBLE 类型不匹配抛异常导致节点启动失败。
    """
    node.declare_parameter(name, default, ParameterDescriptor(dynamic_typing=True))
    value = node.get_parameter(name).value
    return float(default if value is None else value)

# ========== 任务点配置 (智能车坐标系, 米) ==========
# 说明: 此处坐标为智能车自身坐标系 (HOME=(0,0), AMCL 启动原点), 与
#       GOTO_COORD 经 to_car_coord() 换算后的目标点同系; 对应 2.5m x 2.5m 大图。
#       换算到控制台地图坐标系 (X 平移 + Y 轴取反, offset=(0.20, 1.25)):
#         返航点   (0.0, 0.0)   -> 控制台 (0.20, 1.25)
#         青山村   (1.63, 1.0)  -> 控制台 (1.83, 0.25)
#         石桥村   (1.63, -1.0) -> 控制台 (1.83, 2.25)
POINT_HOME     = (0.0, 0.0)      # 返航点（AMCL/Nav2 起点，控制台转换后为 0.20, 1.25）
POINT_QINGSHAN = (1.63, 1.0)     # 青山村（控制台 1.83, 0.25 对应的 Nav2 目标）
POINT_SHIQIAO  = (1.63, -1.0)    # 石桥村（控制台 1.83, 2.25 对应的 Nav2 目标）

POINT_RADIUS = 0.20              # v2.8.4: 任务点判定半径 0.08->0.20m(20cm)，控制台点偏几厘米也能稳定命中村落倒车入库

# M07 语音播报区域配置 (智能车坐标系, 米)
# 富强镇（GuideMap 底图“小镇”区域: 放宽至 X∈[1.49,1.96], Y∈[-1.25,-0.80] 覆盖新图居中车位，避免点偏右丢失倒车识别）
FUQIANG_X_MIN = 1.49
FUQIANG_X_MAX = 1.96
FUQIANG_Y_MIN = -1.25
FUQIANG_Y_MAX = -0.80
# v2.9.24: 富强镇车位基于 /map 的自适应横向居中参数与村落预瞄横向门禁（无写死偏移，重扫地图自动跟随居中）
FUQIANG_BAY_SCAN_X_MIN = 1.35          # 扫描车位左右静态障碍的 X 下界 (m)
FUQIANG_BAY_SCAN_X_MAX = 2.25          # 扫描车位左右静态障碍的 X 上界 (m)
FUQIANG_BAY_CORE_X_MIN = 1.55          # 有效车位通道重叠校验 X 下界 (m)
FUQIANG_BAY_CORE_X_MAX = 1.98          # 有效车位通道重叠校验 X 上界 (m)
FUQIANG_BAY_MIN_WIDTH = 0.26           # 最小有效停车走廊宽度 (m，车宽 0.232m + 裕量)
FUQIANG_BAY_MAX_BOTH_WIDTH = 0.65      # 超过该宽视为单侧开放，不盲拉向空地中心
FUQIANG_BAY_SINGLE_WALL_MARGIN = 0.186 # 单侧障碍安全偏置 (半车宽 0.116 + 7cm 裕量)
FUQIANG_BAY_MIN_SIDE_SAFE = 0.130      # v2.9.26: 0.151->0.130 (半车宽 0.116 + 1.4cm 5cm栅格余量，实测摄像头侧仍留 ~4~6cm 净空)
FUQIANG_BAY_ARM_CLEARANCE_BIAS = -0.045 # v2.9.26: -0.020->-0.045m，富强镇自适应中轴相对机械臂(+X侧)再退让 2.5cm (db47: 1.805->1.780m)
FUQIANG_BAY_CLAMP_X_MIN = 1.54         # 自适应中轴 X 安全下限 (m)
FUQIANG_BAY_CLAMP_X_MAX = 1.92         # 自适应中轴 X 安全上限 (m)
VILLAGE_PRE_MAX_LATERAL = 0.06         # 村落预瞄到位最大允许横向偏差 (6cm)，超限拒绝斜倒并重对中轴
HOME_ANNOUNCE_RADIUS = 0.30
M07_AUDIO_DEFAULT_DIR = "/home/wheeltec/wheeltec_ros2/src/my_app/audio"

# 倒车入库参数（v2.8 默认对石桥村、青山村、基站 P 全部启用开阔处掉头朝外 + 直线倒车入库）：
# 先到目标/返航点正前方开阔处对正朝外，再直线倒车进入中心，全程带实时激光后防撞保护。
REVERSE_PRE_OFFSET = 0.43        # v2.8.5: 0.40->0.43m，基站 P 前方 43cm 开阔点 (0.43, +0.06)，确保 Nav2 12cm 到位圈全程保持在 x>=0.31m
HOME_REVERSE_PRE_Y = 0.06        # v2.9.20: 0.08->0.06m 居中防偏左8.5cm，同时保留y<+0.005硬门禁与0.035m右侧急停护栏防蹭传送带
HOME_CENTERLINE_Y = 0.01         # v2.8.4: 0.02->0.01m，既贴近基站中心提高回库精度，又保留 1cm 避让传送带裕量
SHIQIAO_REVERSE_PRE_OFFSET = 0.38   # v2.8: 石桥村前 38cm 开阔广场 (1.68, -0.60)，净空 ~38cm
QINGSHAN_REVERSE_PRE_OFFSET = 0.35  # v2.8: 青山村前 35cm 开阔处 (1.63, +0.65)，净空 ~37cm
REVERSE_TRIGGER_RADIUS = 0.15
SHIQIAO_APPROACH_YAW = math.pi / 2.0
QINGSHAN_APPROACH_YAW = -math.pi / 2.0

# v2.8.8 / v2.9.10 三段式 AMCL 闭环精倒车 + 杜绝 STM32 积分残留连环互窜（无固定偏移补丁）
REVERSE_ALIGN_TOL = 0.044            # 阶段1摆正容差 (~2.5°)，配合自适应破静摩擦起转不卡滞不过冲
REVERSE_ALIGN_SETTLE_TICKS = 5       # 停转后静置 0.25s (5×50ms) 等 AMCL 稳住再复核/取距
REVERSE_RECHECK_MIN = 0.061          # v2.9.10: 2.5°->3.5° 避免180°掉头刚停立刻反方向微调撞上STM32旋转积分残留致12s超时
REVERSE_RECHECK_MAX = 0.50           # AMCL 复核上限 (~28.6°)，防止异常跳变乱转
REVERSE_STRAIGHT_DIST = 0.16         # v2.9.10: 0.12->0.16m 延长倒车末端纯锁航向拉直段，倒车一次停正减少收尾原地转
REVERSE_CRUISE_SPEED = 0.11          # 阶段2倒车巡航速度 (m/s)
REVERSE_DECEL_DIST = 0.18            # 阶段2末端 18cm 连续比例减速，取代恒速硬刹
REVERSE_BASE_CREEP_SPEED = 0.036     # 阶段2末端基础爬行速度 (m/s)，卡滞时按实测车速自适应抬升
REVERSE_LONG_TRIM_BASE_SPEED = 0.054 # v2.9.8: 阶段3b纯直进起步速度 (m/s)，四轮同步破静摩擦且 wz=0
REVERSE_MAX_CREEP_SPEED = 0.072      # 阶段2/3b自适应爬行速度上限 (m/s)
REVERSE_BRAKE_LEAD_SEC = 0.26        # v2.9.19: 0.45->0.26s 温和速度自适应提前刹停(避免0.45s在3.6cm早刹触发二次long_trim微退)
REVERSE_STOP_MARGIN = 0.004          # 预测刹停余量 (4mm)
REVERSE_FINAL_TRIM_START = 0.052     # v2.9.10: 2.0°->3.0° 仅在真正明显偏斜(>3°)时才触发单次原地摆直，<=3° 零耗时直接到位
REVERSE_FINAL_TRIM_TOL = 0.035       # v2.9.10: 1.7°->2.0° 匹配轻柔原地微摆直无过冲
REVERSE_FINAL_TRIM_MAX_ERR = 0.35    # 阶段3a最大允许原地修角 (~20°)
REVERSE_FINAL_TRIM_TIMEOUT = 2.0     # v2.9.12: 1.5->2.0s 配合0.36rad/s上限，给带车斗单次破静摩擦留足裕量（绝不连切long_trim）
REVERSE_FINAL_TRIM_MIN_CLEAR = 0.04  # 阶段3a雷达侧/后最低安全净空 (4cm)
REVERSE_LONG_TRIM_START = 0.025      # v2.9.10: 1.2->2.5cm 仅在未做原地旋转且纵偏确实 >2.5cm 时才做单次纯直进修距
REVERSE_LONG_TRIM_TOL = 0.004        # 阶段3b双向纵向微调目标容差 (4mm)
REVERSE_LONG_TRIM_MAX_ERR = 0.08     # 阶段3b最大允许修距 (8cm)，防 AMCL 异常跳变
REVERSE_LONG_TRIM_TIMEOUT = 1.8      # 阶段3b双向纵向微调硬超时 (s)
REVERSE_LONG_TRIM_FRONT_STOP = 0.08  # 阶段3b偏深微进时车头实时激光安全净空 (8cm)

# 激光雷达安装外参 (mini_mec.base_to_laser) 与倒车防撞保护 (v2.8)
LASER_OFFSET_X = 0.03163
LASER_OFFSET_Y = 0.00009
LASER_OFFSET_YAW = -0.4200007617
CAR_FRONT_X = 0.140              # base_footprint 到车头边缘距离 (m)
CAR_REAR_X = -0.140              # base_footprint 到车尾边缘距离 (m)
CAR_HALF_WIDTH = 0.130           # 后防撞检测半宽 (车半宽 0.116 + 1.4cm 余量)
REVERSE_REAR_STOP_DIST = 0.06    # 车尾距后方障碍 < 6cm 时平稳提前刹停
REVERSE_RIGHT_STOP_DIST = 0.035  # v2.9.17: 0.025->0.035m，基站P倒车右侧距传送带/栏杆<3.5cm提前急停防蹭柱子
REVERSE_REAR_MIN_POINTS = 3      # 侧/前至少 3 个有效激光点触发，过滤单/双点杂波
REVERSE_REAR_MIN_CLUSTER_POINTS = 5  # v2.8.9: 车尾后防撞要求连续有效射线簇 >=5 束(>=3.3°)，彻底免疫底盘细缝/细线鬼影，真栏杆(15~50束)不受影响
# v2.9.1: 静态地图(/map)虚拟后防撞墙 + 物理堵转防硬推双保险（弥补车尾电池仓 60° 水平盲区与车斗/机械爪高度盲区）
REVERSE_MAP_REAR_HALF_WIDTH = 0.140  # 地图后防撞检查半宽(m): 覆盖车宽0.116+车斗余量，同时严格避开基站P右侧传送带像素
REVERSE_MAP_REAR_STOP_DIST = 0.08    # 车尾距地图静态障碍(如机械臂底座/墙体) <8cm 平稳刹停（给车斗后沿留 ~4~5cm 净空，不干扰P点11cm后墙）
REVERSE_MAP_REAR_MAX_CHECK = 0.60    # 地图后防撞最大前瞻距离 (m)
REVERSE_STALL_MIN_SPEED = 0.032      # v2.9.4: 0.065->0.032 覆盖末端低速爬行段(0.036~0.064m/s)，防末端轻顶盲区机械臂不触发堵转停机
REVERSE_STALL_HARD_WINDOW = 1.1      # 强指令下里程计硬堵转(<1.2cm)即停窗口 (s)
REVERSE_STALL_SLIP_WINDOW = 1.5      # 强指令下轮子打滑但AMCL零进展(<1.2cm)即停窗口 (s)
REVERSE_STALL_MIN_PROGRESS = 0.012   # 堵转判定最小有效位移阈值 (1.2cm)

# v2.8.3 / v2.9.4 导航失败死锁重试前的双保险微移脱困参数（实时激光 + /map 静态障碍 + 硬堵转停机；平时正常行驶 0 干预）
ESCAPE_MIN_REAR_START = 0.13     # 允许微退脱困的最小车尾净空 (m)
ESCAPE_REAR_STOP_DIST = 0.07     # 微退过程实时车尾/地图防撞刹停阈值 (m)
ESCAPE_MIN_FRONT_START = 0.15    # 允许微进脱困的最小车头净空 (m)
ESCAPE_FRONT_STOP_DIST = 0.08    # 微进过程实时车头/地图防撞刹停阈值 (m)
ESCAPE_FWD_PREF_CLEAR = 0.25     # v2.9.4: 车头净空>=25cm且前角未顶死时优先微进驶离（车头0盲区，严禁往60°后盲区乱退）
ESCAPE_MAP_REAR_SAFE_PREF = 0.22 # v2.9.4: 车尾静态地图净空<22cm时优先微进脱离车位/机械臂
ESCAPE_FRONT_CORNER_JAM = 0.045  # v2.9.4: 前角净空<4.5cm(贴角顶住)且后方激光+地图均安全时才优先微退
ESCAPE_BACK_DIST = 0.12          # 单次微退最大距离 (m)
ESCAPE_FWD_DIST = 0.18           # v2.9.4: 0.08->0.18m 一次平稳前移即可从最深村位完整驶出 11.6cm 内切致命占用区
ESCAPE_BACK_SPEED = 0.08         # 微退速度 (m/s)
ESCAPE_FWD_SPEED = 0.08          # v2.9.4: 0.07->0.08m/s 适配带车斗起步破静摩擦
ESCAPE_SENSE_SEC = 0.30          # 脱困前采集实时激光帧窗口 (s)
ESCAPE_MAX_MOVE_SEC = 2.6        # v2.9.4: 2.2->2.6s 覆盖 18cm@0.08m/s 平稳微进时限
ESCAPE_STALL_WINDOW = 1.3        # v2.9.5: 0.9->1.3s 给带车斗起步破静摩擦留足裕量，防空旷微退0.9cm时误掐断，同时保留防顶臂安全
ESCAPE_STALL_MIN_PROGRESS = 0.010  # v2.9.4: 脱困窗口内最小有效位移 (1.0cm)
ESCAPE_POST_WAIT_SEC = 0.6       # 脱困停稳后等待 local_costmap(6Hz) 刷新时间 (s)

# v2.9.21: 离开紧贴车位（基站 P / 石桥村 / 青山村）前的安全直出离位参数（先脱出高代价紧区再交 Nav2，杜绝起步 Optimizer fail）
UNDOCK_DOCK_RADIUS = 0.22         # 距已知车位中心 <=22cm 视为停在紧贴车位内
UNDOCK_YAW_TOL = 0.61             # 车头朝向与该车位出库方向偏差 <=35° (0.61rad) 才启用直出
UNDOCK_MIN_GOAL_DIST = 0.35       # 目标点距当前位姿 >35cm 才需要直出离位
UNDOCK_SENSE_SEC = 0.25           # 直出前采集实时激光帧窗口 (s)
UNDOCK_MIN_FRONT_START = 0.32     # 允许直出离位的车头最小实时激光净空 (m)
UNDOCK_MIN_MAP_FRONT_START = 0.25 # 允许直出离位的车头最小静态地图净空 (m)
UNDOCK_FRONT_STOP_DIST = 0.18     # 直出过程中车头实时激光防撞急停阈值 (m)
UNDOCK_MAP_FRONT_STOP_DIST = 0.15 # 直出过程中车头静态地图防撞急停阈值 (m)
UNDOCK_DIST = 0.16                # 安全直出离位目标距离 (16cm)
UNDOCK_SPEED = 0.15               # v2.9.22: 0.12->0.15m/s 加快带车斗静止起步破静摩擦（仍低于 Nav2 0.17m/s）
UNDOCK_MAX_MOVE_SEC = 2.6         # v2.9.22: 2.2->2.6s 留足起步与 16cm 平稳直出时限
UNDOCK_STALL_WINDOW = 1.4         # v2.9.22: 0.8->1.4s 对齐脱困段 1.3s 起步窗口，避免刚挪 0.4cm 误判堵转
UNDOCK_STALL_MIN_PROGRESS = 0.012 # 直出窗口内最小有效位移 (1.2cm)
UNDOCK_MAP_FRONT_HALF_WIDTH = 0.105  # v2.9.22: 直出静态地图仅查车头正前窄走廊(10.5cm<车半宽11.6cm)，不被车位侧墙误拦截
UNDOCK_MAP_FRONT_BX_OFFSET = 0.02    # v2.9.22: 严格从车头前沿前方 +2cm 起算，不把轮旁侧墙算作正前障碍
UNDOCK_POST_WAIT_SEC = 0.25       # 直出停稳后等待速度归零与定位稳定再交 Nav2 (s)

# ========== 异常上报 (状态如实汇报, 不介入底层控制) ==========
HEALTH_CHECK_PERIOD = 1.0        # 定位健康检查周期 (秒)
FAULT_CONFIRM_COUNT = 3          # 连续 N 次检查失败才判定故障 (1Hz 下约 3 秒, 抑制瞬时抖动)


class GmCommNode(Node):
    def __init__(self):
        super().__init__('gm_comm_node')

        # 成员提前初始化: 保证启动失败路径下 destroy_node() 仍可安全执行
        self.gm_link = None
        self.voice_serial = None
        self.current_x = 0.0
        self.current_y = 0.0
        self.navigating = False         # 导航状态标志
        self.tf_timer = None
        self.nav_monitor_timer = None
        self.retry_timer = None
        self.nav_retry_count = 0
        self.active_goal_pose = None
        self.current_task_name = None   # 当前任务点名称(青山村/石桥村/None)
        self.nav_goal = None            # 本次语义导航目标(x,y)，用于到达记录
        self.nav_completed = False      # 导航成功完成标志（到达才记录位姿）
        # 石桥村倒车入库状态
        self.cmd_vel_pub = self.create_publisher(Twist, '/cmd_vel', 10)
        self.reverse_goal = None
        self.reversing = False
        self.reverse_timer = None
        self.reverse_elapsed = 0.0
        self.reverse_start_pose = None
        self.reverse_odom_start = None
        self.reverse_odom_yaw_start = 0.0
        self.reverse_odom_target_yaw = 0.0
        self.reverse_target_distance = 0.0
        self.reverse_approach_yaw = None
        self.reverse_phase = 'idle'
        self.reverse_aligned = False
        self.reverse_align_ok_count = 0
        self.reverse_align_recheck_count = 0
        self.reverse_align_stall_yaw = None
        self.reverse_align_stall_ticks = 0
        self.reverse_align_boost = 0.0
        self.reverse_align_stalled = False
        self.reverse_align_prev_err = None
        self.reverse_align_pause_ticks = 0
        self.reverse_trim_elapsed = 0.0
        self.reverse_trim_settle_ticks = 0
        self.reverse_trim_active = False
        self.reverse_trim_ok_count = 0
        self.reverse_trim_odom_target_yaw = 0.0
        self.reverse_trim_stall_yaw = None
        self.reverse_trim_stall_ticks = 0
        self.reverse_trim_boost = 0.0
        self.reverse_post_long_trimmed = False
        self.reverse_vel_est = 0.0
        self.reverse_travel_hist = []
        self.reverse_stall_ticks = 0
        self.reverse_speed_boost = 0.0
        self.reverse_stall_hist = []
        self.reverse_long_settle_ticks = 0
        self.reverse_long_active = False
        self.reverse_long_elapsed = 0.0
        self.reverse_long_dir = 0
        self.reverse_long_init_err = 0.0
        self.reverse_long_odom_start = None
        self.reverse_long_vel_est = 0.0
        self.reverse_long_hist = []
        self.reverse_long_stall_ticks = 0
        self.reverse_long_boost = 0.0
        self.reverse_long_done_ticks = 0
        self.reverse_line_yaw = None
        self.reverse_pre_goal = None
        self.reverse_align_elapsed = 0.0
        self.reverse_lat0 = 0.0
        # 倒车后防撞与基站右侧防撞雷达状态 (v2.8) + 重试前微退脱困状态 (v2.8.3) + 静态地图虚拟后防撞 (v2.9.1)
        self.scan_sub = None
        self.map_sub = None
        self.plan_sub = None
        self._nav_session_id = 0
        self._nav_start_time = 0.0
        self._last_plan_pts = None
        self._last_plan_len = 0.0
        self._baseline_plan_pts = None
        self._baseline_plan_len = 0.0
        self._obstacle_plan_shift_hits = 0
        self._obstacle_jump_since = None
        self._obstacle_pausing = False
        self._obstacle_last_announce_time = 0.0
        self._obstacle_announced_session = -1
        self._nav_min_dist_remaining = None
        self._nav_last_recoveries = 0
        self._map_occ_cells = []
        self._map_half_res = 0.025
        self._laser_tf_cached = None
        self.front_min_clearance = float('inf')
        self.rear_min_clearance = float('inf')
        self.left_min_clearance = float('inf')
        self.right_min_clearance = float('inf')
        self.fl_min_clearance = float('inf')
        self.fr_min_clearance = float('inf')
        self.rl_min_clearance = float('inf')
        self.rr_min_clearance = float('inf')
        self.rear_scan_stamp = 0.0
        self.escaping = False
        self.escape_timer = None
        self.escape_phase = 'idle'
        self.escape_elapsed = 0.0
        self.escape_scan_count = 0
        self.escape_odom_start = None
        self.escape_odom_yaw_start = 0.0
        self.escape_dir = 0
        self.escape_target_dist = 0.0
        self.escape_wz_bias = 0.0
        self.escape_stall_hist = []
        # v2.9.21: 离开已知车位前的安全直出离位状态
        self.undocking = False
        self.undock_timer = None
        self.undock_phase = 'idle'
        self.undock_elapsed = 0.0
        self.undock_scan_count = 0
        self.undock_odom_start = None
        self.undock_odom_yaw_start = 0.0
        self.undock_stall_hist = []
        self.undock_dock_name = ''
        self._active_nav_yaw = 0.0
        # 异常上报状态: fault_code=None 表示无故障; 故障期间状态保持"故障",
        # 期望状态暂存于 _desired_status, 待故障恢复后自动生效
        self.fault_code = None
        self._desired_status = DEV_STATUS_IDLE
        self._last_error_code = 0
        self._tf_fail_count = 0         # 定位检查连续失败次数
        self.health_timer = None

        # ---- 参数: GM 协议链路 ----
        self.declare_parameter('device_id', 1)                     # 本车设备ID (1~253, 局域网内唯一)
        self.declare_parameter('gm_port', 8899)                    # GM 协议 UDP 端口
        self.declare_parameter('device_name', '智能车-01')          # 设备名称 (心跳携带, ≤20字符)
        # 心跳默认 500ms(2Hz): 控制台 3s 超时下丢包容忍度 5 个, 降低误判掉线
        self.declare_parameter('heartbeat_interval_ms', 500)        # 心跳周期
        self.declare_parameter('offline_timeout_ms', 3000)          # 离线判定超时
        self.declare_parameter('also_send_loopback', False)         # WSL2/同机联调时向 127.0.0.1 补发
        self.declare_parameter('subnet_broadcast', True)            # 额外发各网卡子网定向广播
        self.declare_parameter('static_peers', '')                  # 静态对端 IP(逗号分隔, 建议填控制台IP)
        # 传输方式: udp(默认) / serial(串口后备, 网络不可用时使用)
        self.declare_parameter('transport', 'udp')
        self.declare_parameter('serial_port', '/dev/ttyUSB0')       # 串口设备节点
        self.declare_parameter('serial_baud', 115200)               # 串口波特率(8N1)
        # 远程启停门控(默认开): 控制台"启动设备"后才执行 GOTO/RETURN_BASE 任务;
        # "关闭设备"取消导航回待机。无控制台单独调试传 remote_gate:=false。
        self.declare_parameter('remote_gate', True)
        # 导航任务失败后的自动重试次数与等待时间；手动停机不会触发任何拉起。
        self.declare_parameter('nav_max_retries', 2)
        self.declare_parameter('nav_retry_delay_sec', 2.0)
        # 倒车入库开关(v2.8 默认全部开启：石桥村/青山村与基站 P 均先在开阔处掉头朝外再直线倒车入库)
        # home_reverse_pre_offset / home_reverse_pre_y 由下方 declare_float_param() 声明并读取
        self.declare_parameter('enable_reverse_parking', True)
        self.declare_parameter('enable_home_reverse_parking', True)
        # v2.9.2: 静态地图虚拟后防撞默认关闭（严格按控制台下发坐标倒到位，保留物理硬堵转/打滑即停防硬推兜底）
        self.declare_parameter('enable_map_rear_bumper', False)
        # v2.9.23: 车位直出离位默认关闭（基站P直出易受放车偏角推向右侧传送带，直接交 Nav2 实时避障出站更稳）
        self.declare_parameter('enable_dock_undock', False)
        # v2.9.24: 富强镇车位基于 /map 障碍边界自适应居中（默认开启；重扫地图或挪动摄像头自动重新算中轴）
        self.declare_parameter('enable_fuqiang_auto_center', True)

        # ---- 参数: 地图与坐标映射 ----
        # 坐标规范: 智能车 HOME 点默认为自身坐标系原点 (0,0), 其在控制台地图
        # 坐标系中的实际位置为 map_offset (默认 (0.20, 1.25) 米), 即初始偏移量。
        # 换算: X 平移 + Y 轴取反 (含朝向), 公式见 to_map_coord / to_car_coord。
        # 浮点参数 (map_width / map_height / map_offset_x / map_offset_y /
        # position_report_hz) 由 declare_float_param() 声明并读取, 见下方注释。

        # ---- 参数: 位置上报 ----
        self.declare_parameter('enable_continuous_report', True)   # True=始终上报 (协议要求, 静止也上报)

        # ---- 参数: 语音串口 ----
        self.declare_parameter('voice_port', '/dev/ttyAMA0')       # 语音模块串口
        self.declare_parameter('voice_baudrate', 9600)             # 语音模块波特率
        # ---- 参数: M07 USB 喇叭到位播报 ----
        self.declare_parameter('m07_audio_enable', True)
        self.declare_parameter('m07_audio_device', 'plughw:CARD=Device,DEV=0')
        self.declare_parameter('m07_audio_card', 'Device')
        self.declare_parameter('m07_audio_volume', 100)
        self.declare_parameter('m07_audio_dir', M07_AUDIO_DEFAULT_DIR)
        self.declare_parameter('m07_obstacle_replan_enable', True)

        # 获取参数值
        self.device_id = self.get_parameter('device_id').value
        self.gm_port = self.get_parameter('gm_port').value
        self.device_name = self.get_parameter('device_name').value
        self.heartbeat_interval_ms = self.get_parameter('heartbeat_interval_ms').value
        self.offline_timeout_ms = self.get_parameter('offline_timeout_ms').value
        self.also_send_loopback = self.get_parameter('also_send_loopback').value
        self.subnet_broadcast = self.get_parameter('subnet_broadcast').value
        self.static_peers = [s.strip() for s in
                             str(self.get_parameter('static_peers').value).split(',')
                             if s.strip()]
        self.transport = str(self.get_parameter('transport').value).lower()
        self.serial_port = self.get_parameter('serial_port').value
        self.serial_baud = self.get_parameter('serial_baud').value
        # 远程启停门控: 上电默认未启动, 等待控制台"启动设备"指令
        self.remote_gate = bool(self.get_parameter('remote_gate').value)
        self.nav_max_retries = int(self.get_parameter('nav_max_retries').value)
        self.nav_retry_delay_sec = float(self.get_parameter('nav_retry_delay_sec').value)
        self.enable_reverse_parking = bool(
            self.get_parameter('enable_reverse_parking').value)
        self.enable_home_reverse_parking = bool(
            self.get_parameter('enable_home_reverse_parking').value)
        self.enable_map_rear_bumper = bool(
            self.get_parameter('enable_map_rear_bumper').value)
        self.enable_dock_undock = bool(
            self.get_parameter('enable_dock_undock').value)
        self.enable_fuqiang_auto_center = bool(
            self.get_parameter('enable_fuqiang_auto_center').value)
        self.fuqiang_bay_x_bias = declare_float_param(
            self, 'fuqiang_bay_x_bias', FUQIANG_BAY_ARM_CLEARANCE_BIAS)
        self.home_reverse_pre_offset = declare_float_param(
            self, 'home_reverse_pre_offset', REVERSE_PRE_OFFSET)
        self.home_reverse_pre_y = declare_float_param(
            self, 'home_reverse_pre_y', HOME_REVERSE_PRE_Y)
        self._remote_enabled = not self.remote_gate   # 门控关闭时视为已放行(旧行为)
        # 浮点参数: 未传入用默认值, 传入时用传入值 (整数/浮点写法均可)
        self.map_width = declare_float_param(self, 'map_width', 2.5)         # 地图宽 (米)
        self.map_height = declare_float_param(self, 'map_height', 2.5)       # 地图高 (米)
        self.map_offset_x = declare_float_param(self, 'map_offset_x', 0.20)  # 初始偏移 X (米)
        self.map_offset_y = declare_float_param(self, 'map_offset_y', 1.25)  # 初始偏移 Y (米)
        self.enable_continuous_report = self.get_parameter('enable_continuous_report').value
        self.position_report_hz = declare_float_param(self, 'position_report_hz', 5.0)  # 上报频率
        self.voice_port = self.get_parameter('voice_port').value
        self.voice_baudrate = self.get_parameter('voice_baudrate').value
        self.m07_audio_enable = bool(self.get_parameter('m07_audio_enable').value)
        self.m07_audio_device = str(self.get_parameter('m07_audio_device').value)
        self.m07_audio_card = str(self.get_parameter('m07_audio_card').value)
        self.m07_audio_volume = int(self.get_parameter('m07_audio_volume').value)
        self.m07_audio_dir = str(self.get_parameter('m07_audio_dir').value)
        self.m07_stop_settle_sec = declare_float_param(self, 'm07_stop_settle_sec', 0.6)
        self.fuqiang_x_min = declare_float_param(self, 'fuqiang_x_min', FUQIANG_X_MIN)
        self.fuqiang_x_max = declare_float_param(self, 'fuqiang_x_max', FUQIANG_X_MAX)
        self.fuqiang_y_min = declare_float_param(self, 'fuqiang_y_min', FUQIANG_Y_MIN)
        self.fuqiang_y_max = declare_float_param(self, 'fuqiang_y_max', FUQIANG_Y_MAX)
        self.home_announce_radius = declare_float_param(
            self, 'home_announce_radius', HOME_ANNOUNCE_RADIUS)
        self.m07_obstacle_replan_enable = bool(
            self.get_parameter('m07_obstacle_replan_enable').value)
        self.obstacle_replan_shift_m = declare_float_param(
            self, 'obstacle_replan_shift_m', 0.45)
        self.obstacle_dist_jump_m = declare_float_param(
            self, 'obstacle_dist_jump_m', 0.45)
        self.obstacle_replan_min_nav_sec = declare_float_param(
            self, 'obstacle_replan_min_nav_sec', 1.2)
        self.obstacle_replan_cooldown_sec = declare_float_param(
            self, 'obstacle_replan_cooldown_sec', 15.0)
        self._audio_lock = threading.Lock()

        # ---- 启动 GM 协议链路 (先于导航激活, 使设备尽快可被控制台发现) ----
        self.gm_link = None
        self.start_gm_link()
        if self.gm_link is None:
            return

        # 指令队列: GmLink 接收线程 -> 执行器线程 (避免跨线程调用 ROS 接口)
        self.data_queue = queue.Queue()
        self.gm_link.set_packet_callback(
            lambda pkt, ip: self.data_queue.put((pkt, ip)))

        # 在线/离线诊断日志: 定位"掉线又上线"是设备侧广播未达还是网络抖动
        self.gm_link.set_device_online_callback(
            lambda d: self.data_queue.put(('__online__', d)))
        self.gm_link.set_device_offline_callback(
            lambda d: self.data_queue.put(('__offline__', d)))

        # 数据处理定时器
        self.process_timer = self.create_timer(0.01, self.process_gm_packets)  # 10ms

        # 创建导航器（改为同线程异步检测，允许先启动 GM 上线，后续再启动 Nav2 导航节点）
        self.navigator = BasicNavigator()
        self._nav2_ready = False
        self._amcl_state_client = self.create_client(GetState, '/amcl/get_state')
        self._bt_state_client = self.create_client(GetState, '/bt_navigator/get_state')
        self._amcl_state_future = None
        self._bt_state_future = None
        self._amcl_active = False
        self._bt_active = False
        self._nav2_missing_ticks = 0
        self._nav2_watch_timer = None
        self.get_logger().info("GM 上线与导航已解耦：等待 Nav2 导航节点激活...")

        # TF监听器初始化
        self.buffer_ = Buffer()
        self.listener_ = TransformListener(self.buffer_, self)

        # 激光雷达订阅：仅在直线倒车入库阶段计算车尾净空，平时零计算开销
        scan_qos = QoSProfile(depth=5, reliability=ReliabilityPolicy.BEST_EFFORT)
        self.scan_sub = self.create_subscription(
            LaserScan, '/scan', self._on_scan, scan_qos)

        # v2.9.4: 始终订阅 /map (TRANSIENT_LOCAL 启动仅下发1次，<5ms零运行开销)，
        # 供失败脱困自检规避 60° 车尾雷达盲区内的静态障碍/机械臂；倒车常规虚拟后防撞仍受 enable_map_rear_bumper(默认关) 控制
        map_qos = QoSProfile(
            depth=1,
            reliability=ReliabilityPolicy.RELIABLE,
            durability=DurabilityPolicy.TRANSIENT_LOCAL)
        self.map_sub = self.create_subscription(
            OccupancyGrid, '/map', self._on_map, map_qos)
        # 订阅 Nav2 全局规划路径 /plan，用于检测前方堵死触发的大幅改道（如切桥绕行）
        self.plan_sub = self.create_subscription(
            Path, '/plan', self._on_global_plan, 10)

        # 定位健康检查 (1Hz): 定位/里程计链路异常时如实上报"故障"状态
        self.health_timer = self.create_timer(HEALTH_CHECK_PERIOD,
                                              self.check_position_health)

        # 位置上报定时器
        if self.enable_continuous_report:
            # 协议要求位置持续上报 (控制台依赖此维持红点), 频率默认 5Hz
            self.tf_timer = self.create_timer(1.0 / self.position_report_hz,
                                              self.publish_tf_odom)
            self.get_logger().info("位置上报已开启 (持续 %g Hz)" % self.position_report_hz)

        # 打开语音串口
        self.open_voice_serial()
        # 添加串口状态检查
        if self.voice_serial is None:
            self.get_logger().error("语音串口初始化失败！")
        else:
            self.get_logger().info(f"语音串口状态: {self.voice_serial.is_open}")

        self.send_voice_command(0x00, 0x01)  # 发送语音指令1
        self._init_m07_audio()
        self._play_m07_wav_async('car_online.wav', '智能车已上线', delay_sec=0.0, require_idle=False)
        self._start_nav2_watcher()
        self.get_logger().info(
            "GM 通信节点已启动 (设备ID=0x%02X, 端口=%d, 地图=%.2fx%.2fm, 偏移=(%.2f,%.2f), 村落倒车=%s, 返航倒车回P=%s@(%.2f,%+.2f), 地图虚拟后防撞=%s)"
            % (self.device_id, self.gm_port, self.map_width, self.map_height,
               self.map_offset_x, self.map_offset_y,
               "开" if self.enable_reverse_parking else "关",
               "开" if (self.enable_home_reverse_parking or self.enable_reverse_parking) else "关",
               self.home_reverse_pre_offset, self.home_reverse_pre_y,
               "开" if self.enable_map_rear_bumper else "关"))

    # ------------------------------------------------------------------ #
    #  GM 协议链路
    # ------------------------------------------------------------------ #
    def start_gm_link(self):
        """启动 GM 协议链路 (网络/串口, 由 transport 参数选择)"""
        if not (1 <= self.device_id <= 0xFD):
            self.get_logger().warning(
                "device_id=%d 为保留值, 请通过参数指定 1~253 的合法ID" % self.device_id)
        if self.transport not in ('udp', 'serial'):
            self.get_logger().warning(
                "未知 transport=%s, 回退为 udp (可用: udp/serial)" % self.transport)
            self.transport = 'udp'

        if self.transport == 'serial':
            opt = GmSerialLink.Options()
            opt.serial_port = self.serial_port
            opt.serial_baud = self.serial_baud
        else:
            opt = GmLink.Options()
            opt.port = self.gm_port
            opt.also_send_loopback = self.also_send_loopback
            opt.enable_subnet_broadcast = bool(self.subnet_broadcast)
        opt.device_id = self.device_id
        opt.device_type = DEVICE_TYPE_CAR
        opt.device_status = DEV_STATUS_IDLE
        opt.device_name = self.device_name
        opt.heartbeat_interval = self.heartbeat_interval_ms / 1000.0
        opt.offline_timeout = self.offline_timeout_ms / 1000.0
        opt.static_peers = list(self.static_peers)

        link = GmSerialLink(opt) if self.transport == 'serial' else GmLink(opt)
        ok, err = link.start()
        if not ok:
            self.get_logger().error("GM 协议链路启动失败: %s" % err)
            rclpy.shutdown()
            return
        self.gm_link = link

        if self.transport == 'serial':
            self.get_logger().info(
                "GM 协议链路已启动(串口): ID=0x%02X (%s), %s @ %d 8N1" %
                (opt.device_id, opt.device_name, self.serial_port,
                 self.serial_baud))
        else:
            self.get_logger().info(
                "GM 协议链路已启动: ID=0x%02X (%s), 端口=%d, 本机IP=%s" %
                (opt.device_id, opt.device_name, opt.port, link.local_ip()))
            subnet = link.subnet_broadcasts() if hasattr(link, 'subnet_broadcasts') else []
            if subnet:
                self.get_logger().info("子网定向广播: %s" % ', '.join(subnet))
            if self.static_peers:
                self.get_logger().info("静态对端单播: %s" % ', '.join(self.static_peers))
        if self.remote_gate:
            self.get_logger().info(
                "启停门控: 等待控制台\"启动设备\"指令后才会执行导航任务 "
                "(无控制台调试请用 remote_gate:=false)")

    def process_gm_packets(self):
        """处理指令队列 (执行器线程): 指令帧 + 设备在线/离线事件"""
        if self.data_queue.empty():     # 检查数据队列是否为空，避免无效操作
            return
        # 取出并处理队列中的所有指令
        while not self.data_queue.empty():
            item = self.data_queue.get()
            try:
                if item[0] == '__online__':
                    d = item[1]
                    self.get_logger().info(
                        "设备上线: 0x%02X %s (%s)" % (d.id, d.name, d.ip))
                    continue
                if item[0] == '__offline__':
                    d = item[1]
                    self.get_logger().warning(
                        "设备离线: 0x%02X %s (%s) — 若频繁出现请检查网络/用 static_peers"
                        % (d.id, d.name, d.ip))
                    continue
                if item[0] == '__resume_after_obstacle__':
                    self._resume_after_obstacle(item[1])
                    continue
                pkt, from_ip = item
                self.dispatch_packet(pkt, from_ip)
            except Exception as e:
                # 单帧处理异常不应中断后续指令的处理
                self.get_logger().error("处理指令帧异常: %s" % e)

    def dispatch_packet(self, pkt, from_ip):
        """按 GM 协议行为规则分发收到的帧"""
        # 过滤规则: 只处理 dst 为自己(或广播)的帧; 忽略自己广播的回环
        if pkt.dst != self.device_id and pkt.dst != ID_BROADCAST:
            return
        if pkt.src == self.device_id:
            return

        control = pkt.control
        if control == Control.GOTO_COORD:
            self.on_goto_coord(pkt)
        elif control == Control.RETURN_BASE:
            self.on_return_base(pkt)
        elif control == Control.START_DEVICE:
            # 启停门控: "启动设备" -> 放行导航任务(幂等: 重复启动直接再 ACK)
            was_enabled = self._remote_enabled
            if self.remote_gate:
                self._remote_enabled = True
                self.set_status(DEV_STATUS_RUNNING)
            self.send_ack(pkt, Control.START_DEVICE)
            self.get_logger().info("收到启动指令, 进入运行状态 (门控已放行)")
            if not was_enabled or not self.remote_gate:
                self._play_m07_wav_async('car_started.wav', '智能车已启动', delay_sec=0.0, require_idle=False)
        elif control == Control.STOP_DEVICE:
            # 启停门控: "关闭设备" -> 收回门控 + 取消当前导航回待机(幂等)
            if self.remote_gate:
                self._remote_enabled = False
                if self.navigating:
                    self.cancel_navigation()      # 内含 set_status(IDLE)
                else:
                    self.set_status(DEV_STATUS_IDLE)
            elif self.navigating:
                self.cancel_navigation()          # 门控关闭: 保持旧行为(仅急停)
            self.send_ack(pkt, Control.STOP_DEVICE)
            self.get_logger().info("收到停止指令, 回待机 (门控已收回)")
        elif control == Control.SELFCHECK_REQ:
            self.send_selfcheck(pkt.src)
        elif CONTROL_CMD_MIN <= control <= CONTROL_CMD_MAX:
            # 指令类中未支持的控制码: 按规范回 NACK, 不静默丢弃
            self.send_nack(pkt, pkt.control, ERR_UNSUPPORTED)
            self.get_logger().warning("收到未支持的指令: %s" % control_name(control))
        # 上报类/应答类帧不处理

    # ------------------------------------------------------------------ #
    #  指令业务 (与原串口版 handle_received_data 逻辑一致)
    # ------------------------------------------------------------------ #
    def on_goto_coord(self, pkt):
        """GOTO_COORD: 导航到指定坐标 (原 flag 0xB1 业务)"""
        if self.remote_gate and not self._remote_enabled:
            # 启停门控: 控制台未"启动设备", 拒绝导航任务
            self.send_nack(pkt, pkt.control, ERR_BUSY)
            self.get_logger().warning(
                "设备未启动(等待控制台\"启动设备\"), 拒绝导航指令")
            return
        target = parse_goto(pkt)
        if target is None:
            self.send_nack(pkt, pkt.control, ERR_BAD_PARAM)
            self.get_logger().warning("坐标指令数据格式错误")
            return
        map_x, map_y = target
        # 协议参数合法性校验: 超出地图范围回 NACK (协议文档 §3.2)
        if not (0.0 <= map_x <= self.map_width and 0.0 <= map_y <= self.map_height):
            self.send_nack(pkt, pkt.control, ERR_BAD_PARAM)
            self.get_logger().warning("坐标指令超出地图范围: (%.2f, %.2f)" % (map_x, map_y))
            return
        if not self._nav2_ready:
            self.send_nack(pkt, pkt.control, ERR_BUSY)
            self.get_logger().warning("Nav2 导航节点尚未上线，拒绝导航指令")
            return
        if not self.tf_available():
            self.send_nack(pkt, pkt.control, ERR_BUSY)
            self.get_logger().error("map->base_footprint 不可用，拒绝导航指令")
            return
        # 地图坐标 -> 车体运动坐标 (协议文档 §2.7)
        target_x, target_y = self.to_car_coord(map_x, map_y)

        # 检查是否正在导航
        if self.navigating:
            self.get_logger().warning("当前已有导航任务进行中，取消前一个任务")
            self.cancel_navigation()
        name = self.point_name(target_x, target_y)
        if name == '青山村':
            self.send_voice_command(0x00, 0x07)  # 语音：出发去青山村
        elif name == '石桥村':
            self.send_voice_command(0x00, 0x08)  # 语音：出发去石桥村
        if self._in_fuqiang_zone(target_x, target_y):
            self._play_m07_wav_async('goto_fuqiang.wav', '正在前往富强镇', delay_sec=0.0, require_idle=False)
        elif math.hypot(target_x - POINT_HOME[0], target_y - POINT_HOME[1]) <= self.home_announce_radius:
            pose = self.get_current_pose()
            near_home = pose is not None and math.hypot(pose[0] - POINT_HOME[0], pose[1] - POINT_HOME[1]) <= 0.4
            if not near_home:
                self._play_m07_wav_async('return_home.wav', '正在返回基站', delay_sec=0.0, require_idle=False)
        self.get_logger().info(
            f"小车执行导航到目标点 ({target_x:.2f}, {target_y:.2f}) 任务点={name}")
        self.navigate_to_goal(target_x, target_y)
        self.send_ack(pkt, pkt.control)

    def on_return_base(self, pkt):
        """RETURN_BASE: 结束任务返回基站 (原 flag 0xCF 业务)"""
        if self.remote_gate and not self._remote_enabled:
            # 启停门控: 控制台未"启动设备", 拒绝返航任务
            self.send_nack(pkt, pkt.control, ERR_BUSY)
            self.get_logger().warning(
                "设备未启动(等待控制台\"启动设备\"), 拒绝返航指令")
            return
        if not self._nav2_ready:
            self.send_nack(pkt, pkt.control, ERR_BUSY)
            self.get_logger().warning("Nav2 导航节点尚未上线，拒绝返航指令")
            return
        if not self.tf_available():
            self.send_nack(pkt, pkt.control, ERR_BUSY)
            self.get_logger().error("map->base_footprint 不可用，拒绝返航指令")
            return
        # 检查是否正在导航
        if self.navigating:
            self.get_logger().warning("当前已有导航任务进行中，取消前一个任务")
            self.cancel_navigation()
        pose = self.get_current_pose()
        near_home = pose is not None and abs(pose[0]) <= 0.4 and abs(pose[1]) <= 0.4
        if not near_home:
            self.send_voice_command(0x00, 0x09)  # 语音：开始返航
            self._play_m07_wav_async('return_home.wav', '正在返回基站', delay_sec=0.0, require_idle=False)
        self.get_logger().info("结束任务，开始返航")
        self.navigate_to_goal(POINT_HOME[0], POINT_HOME[1])
        self.send_ack(pkt, pkt.control)

    # ------------------------------------------------------------------ #
    #  任务点判定与位姿查询
    # ------------------------------------------------------------------ #
    def point_name(self, x, y):
        """返回任务点名称(青山村/石桥村)，不在任务点范围内返回 None"""
        for name, (cx, cy) in (('青山村', POINT_QINGSHAN), ('石桥村', POINT_SHIQIAO)):
            if abs(x - cx) <= POINT_RADIUS and abs(y - cy) <= POINT_RADIUS:
                return name
        if self._in_fuqiang_zone(x, y):
            return '石桥村'
        return None

    def get_odom_pose(self):
        """返回 odom_combined 下位姿，用于短距离倒车计程。"""
        try:
            t = self.buffer_.lookup_transform('odom_combined', 'base_footprint',
                                              rclpy.time.Time(seconds=0),
                                              timeout=rclpy.time.Duration(seconds=0.05))
            transform = t.transform
            _, _, yaw = euler_from_quaternion([
                transform.rotation.x, transform.rotation.y,
                transform.rotation.z, transform.rotation.w])
            return (transform.translation.x, transform.translation.y, yaw)
        except Exception:
            return None

    def get_current_pose(self):
        """返回 map 系下当前位姿 (x, y, yaw)，失败返回 None"""
        try:
            t = self.buffer_.lookup_transform('map', 'base_footprint',
                                              rclpy.time.Time(seconds=0),
                                              timeout=rclpy.time.Duration(seconds=0.05))
            transform = t.transform
            _, _, yaw = euler_from_quaternion([
                transform.rotation.x, transform.rotation.y,
                transform.rotation.z, transform.rotation.w])
            return (transform.translation.x, transform.translation.y, yaw)
        except Exception:
            return None

    def _get_laser_to_base_tf(self, frame_id):
        """获取并缓存 base_footprint -> laser 外参 (tx, ty, tyaw)，失败回退到 mini_mec 标称值"""
        if self._laser_tf_cached is not None:
            return self._laser_tf_cached
        try:
            t = self.buffer_.lookup_transform(
                'base_footprint', frame_id or 'laser',
                rclpy.time.Time(seconds=0),
                timeout=rclpy.time.Duration(seconds=0.02))
            tr = t.transform
            _, _, tyaw = euler_from_quaternion([
                tr.rotation.x, tr.rotation.y, tr.rotation.z, tr.rotation.w])
            self._laser_tf_cached = (tr.translation.x, tr.translation.y, tyaw)
            return self._laser_tf_cached
        except Exception:
            return (LASER_OFFSET_X, LASER_OFFSET_Y, LASER_OFFSET_YAW)

    def _on_scan(self, msg):
        """仅在倒车入库、脱困或直出离位阶段计算实时净空（平时正常行驶直接返回，零 CPU 开销）"""
        if not (self.reversing or self.escaping or self.undocking):
            return
        tx, ty, tyaw = self._get_laser_to_base_tf(msg.header.frame_id)
        ranges = msg.ranges
        n_rays = len(ranges)
        if n_rays == 0:
            self.rear_scan_stamp = time.monotonic()
            return
        angle = msg.angle_min
        inc = msg.angle_increment
        rear_candidates = []
        right_clearances = []
        front_clearances = []
        left_clearances = []
        fl_clearances = []
        fr_clearances = []
        rl_clearances = []
        rr_clearances = []
        r_min = 0.13
        r_max = 0.70 if (self.escaping or self.undocking) else 0.60
        side_rear_r_min = 0.13 if self.escaping else 0.15

        # v2.8.9: 统计每束射线所在连续有效段长度（含首尾环绕），自动识别被双侧盲区夹住的 1~4 束内部细缝漏光鬼影
        valid_mask = [math.isfinite(r) and r >= side_rear_r_min for r in ranges]
        valid_run_len = [0] * n_rays
        idx = 0
        first_run = None
        last_run = None
        while idx < n_rays:
            if not valid_mask[idx]:
                idx += 1
                continue
            start = idx
            while idx < n_rays and valid_mask[idx]:
                idx += 1
            run_len = idx - start
            for k in range(start, idx):
                valid_run_len[k] = run_len
            if start == 0:
                first_run = (start, idx)
            if idx == n_rays:
                last_run = (start, idx)
        if first_run is not None and last_run is not None and first_run != last_run:
            merged_len = (first_run[1] - first_run[0]) + (last_run[1] - last_run[0])
            for k in range(first_run[0], first_run[1]):
                valid_run_len[k] = merged_len
            for k in range(last_run[0], last_run[1]):
                valid_run_len[k] = merged_len

        for i, r in enumerate(ranges):
            if r_min <= r <= r_max and math.isfinite(r):
                th = angle + tyaw
                bx = tx + r * math.cos(th)
                by = ty + r * math.sin(th)
                if bx > CAR_FRONT_X + 0.005 and abs(by) <= CAR_HALF_WIDTH:
                    front_clearances.append(bx - CAR_FRONT_X)
                if r >= side_rear_r_min:
                    if (bx < CAR_REAR_X - 0.005 and abs(by) <= CAR_HALF_WIDTH and
                            valid_run_len[i] >= REVERSE_REAR_MIN_CLUSTER_POINTS):
                        rear_candidates.append((i, CAR_REAR_X - bx))
                    right_lim = -0.35 if self.escaping else -0.22
                    if -0.145 <= bx <= 0.145 and right_lim <= by < -0.116:
                        right_clearances.append(-0.116 - by)
                    left_lim = 0.35 if self.escaping else 0.22
                    if -0.145 <= bx <= 0.145 and 0.116 < by <= left_lim:
                        left_clearances.append(by - 0.116)
                if self.escaping:
                    # 仅统计车体物理轮廓外侧的四角点，避免车身内部干扰
                    ex = max(0.0, abs(bx) - 0.140)
                    ey = max(0.0, abs(by) - 0.116)
                    if ex > 0.003 or ey > 0.003:
                        hd = math.hypot(ex, ey)
                        if bx > 0.02 and by > 0.05:
                            fl_clearances.append(hd)
                        elif bx > 0.02 and by < -0.05:
                            fr_clearances.append(hd)
                        elif bx < -0.02 and by > 0.05:
                            rl_clearances.append(hd)
                        elif bx < -0.02 and by < -0.05:
                            rr_clearances.append(hd)
            angle += inc

        # v2.8.9: 后向障碍进一步按角度连续成簇过滤（允许单点跳空，含首尾环绕），过滤细线/窄缝孤立杂波
        rear_clearances = []
        if rear_candidates:
            clusters = [[rear_candidates[0]]]
            for item in rear_candidates[1:]:
                if item[0] - clusters[-1][-1][0] <= 2:
                    clusters[-1].append(item)
                else:
                    clusters.append([item])
            if (len(clusters) > 1 and
                    (clusters[0][0][0] + n_rays - clusters[-1][-1][0]) <= 2):
                clusters[0] = clusters[-1] + clusters[0]
                clusters.pop()
            for cl in clusters:
                if len(cl) >= REVERSE_REAR_MIN_CLUSTER_POINTS:
                    rear_clearances.extend(c for _, c in cl)

        def _robust_min(arr):
            if len(arr) >= REVERSE_REAR_MIN_POINTS:
                arr.sort()
                return arr[1]
            return float('inf')

        self.front_min_clearance = _robust_min(front_clearances)
        self.rear_min_clearance = _robust_min(rear_clearances)
        self.right_min_clearance = _robust_min(right_clearances)
        self.left_min_clearance = _robust_min(left_clearances)
        if self.escaping:
            self.fl_min_clearance = _robust_min(fl_clearances)
            self.fr_min_clearance = _robust_min(fr_clearances)
            self.rl_min_clearance = _robust_min(rl_clearances)
            self.rr_min_clearance = _robust_min(rr_clearances)
            self.escape_scan_count += 1
        if self.undocking:
            self.undock_scan_count += 1
        self.rear_scan_stamp = time.monotonic()

    def _on_map(self, msg):
        """v2.9.1: 缓存静态地图场地内成簇占用格，用于倒车时弥补车尾雷达 60° 硬件盲区"""
        try:
            res = float(msg.info.resolution)
            w = int(msg.info.width)
            h = int(msg.info.height)
            data = msg.data
            if res <= 0.0 or w <= 0 or h <= 0 or len(data) < w * h:
                return
            ox = float(msg.info.origin.position.x)
            oy = float(msg.info.origin.position.y)
            # 仅索引场地及周边 1m 范围，单次建表 <5ms，倒车查询仅 ~200 个点 (<0.05ms)
            x_lo = -1.0
            x_hi = max(3.5, float(getattr(self, 'map_width', 2.5)) + 1.0)
            y_lo = -max(2.5, float(getattr(self, 'map_height', 2.5)))
            y_hi = max(2.5, float(getattr(self, 'map_height', 2.5)))
            gx_min = max(0, int(math.floor((x_lo - ox) / res)))
            gx_max = min(w - 1, int(math.ceil((x_hi - ox) / res)))
            gy_min = max(0, int(math.floor((y_lo - oy) / res)))
            gy_max = min(h - 1, int(math.ceil((y_hi - oy) / res)))
            occ_set = set()
            for gy in range(gy_min, gy_max + 1):
                row_off = gy * w
                for gx in range(gx_min, gx_max + 1):
                    if data[row_off + gx] >= 65:
                        occ_set.add((gx, gy))
            # 过滤孤立 1 像素建图杂点，要求至少有 1 个 8 邻域占用格（真实墙体/机械臂底座均为成块像素）
            cells = []
            for gx, gy in occ_set:
                has_nb = False
                for dx in (-1, 0, 1):
                    for dy in (-1, 0, 1):
                        if (dx != 0 or dy != 0) and (gx + dx, gy + dy) in occ_set:
                            has_nb = True
                            break
                    if has_nb:
                        break
                if has_nb:
                    cells.append((ox + (gx + 0.5) * res, oy + (gy + 0.5) * res))
            self._map_occ_cells = cells
            self._map_half_res = 0.5 * res
            bay_msg = ""
            bay_info = self._resolve_fuqiang_bay_center_x(POINT_SHIQIAO[0], -0.87)
            if bay_info is not None:
                xc, lo, hi, _, _ = bay_info
                bay_msg = (
                    f"，富强镇自适应中轴 X={xc:.3f}m "
                    f"(走廊 [{lo:.2f},{hi:.2f}] 宽{(hi - lo) * 100:.1f}cm)"
                )
            self.get_logger().info(
                f"静态地图后防撞缓存已更新: 场地成簇障碍格={len(cells)} "
                f"(res={res:.3f}m){bay_msg}")
        except Exception as e:
            self.get_logger().warning(f"解析静态地图 /map 异常: {e}")

    @staticmethod
    def _scan_fuqiang_bay_gap(cells, half_res, y_lo, y_hi):
        """扫描指定 Y 深度带内富强镇车位的最大无障碍 X 走廊 (lo, hi)。"""
        intervals = []
        for cx, cy in cells:
            if (cy + half_res) >= y_lo and (cy - half_res) <= y_hi:
                if ((cx + half_res) >= FUQIANG_BAY_SCAN_X_MIN and
                        (cx - half_res) <= FUQIANG_BAY_SCAN_X_MAX):
                    intervals.append((
                        max(FUQIANG_BAY_SCAN_X_MIN, cx - half_res),
                        min(FUQIANG_BAY_SCAN_X_MAX, cx + half_res),
                    ))
        intervals.sort()
        merged = []
        for a, b in intervals:
            if not merged or a > merged[-1][1] + 1e-6:
                merged.append([a, b])
            else:
                merged[-1][1] = max(merged[-1][1], b)
        free_gaps = []
        cur = FUQIANG_BAY_SCAN_X_MIN
        for a, b in merged:
            if a > cur + 1e-6:
                free_gaps.append((cur, a))
            cur = max(cur, b)
        if cur < FUQIANG_BAY_SCAN_X_MAX - 1e-6:
            free_gaps.append((cur, FUQIANG_BAY_SCAN_X_MAX))
        bay_gaps = []
        for lo, hi in free_gaps:
            overlap = min(hi, FUQIANG_BAY_CORE_X_MAX) - max(lo, FUQIANG_BAY_CORE_X_MIN)
            if overlap >= 0.15 and (hi - lo) >= FUQIANG_BAY_MIN_WIDTH:
                bay_gaps.append((lo, hi))
        if not bay_gaps:
            return None
        return max(bay_gaps, key=lambda g: min(g[1], 2.05) - max(g[0], 1.45))

    def _resolve_fuqiang_bay_center_x(self, target_x, target_y):
        """v2.9.24: 基于当前 /map 成簇静态障碍自适应计算富强镇车位居中 X（无写死偏移）。

        返回 (centered_x, gap_lo, gap_hi, has_left_wall, has_right_wall) 或 None。
        """
        cells = getattr(self, '_map_occ_cells', None)
        if not cells:
            return None
        half_res = float(getattr(self, '_map_half_res', 0.025))
        # 优先按目标停车深度对应的车身两侧带扫描（止于 target_y-0.08 避开紧贴车尾的后墙/机械臂底座）
        y_lo = max(-1.02, target_y - 0.08)
        y_hi = min(-0.68, target_y + 0.16)
        gap = self._scan_fuqiang_bay_gap(cells, half_res, y_lo, y_hi)
        # 若点选过深导致局部深度带被后墙截断，回退到车位入口两侧壁带 [-0.92, -0.72]
        if gap is None:
            gap = self._scan_fuqiang_bay_gap(cells, half_res, -0.92, -0.72)
        if gap is None:
            return None
        lo, hi = gap
        has_left = lo > FUQIANG_BAY_SCAN_X_MIN + 0.01
        has_right = hi < FUQIANG_BAY_SCAN_X_MAX - 0.01
        if not has_left and not has_right:
            return None
        bias = float(getattr(self, 'fuqiang_bay_x_bias', FUQIANG_BAY_ARM_CLEARANCE_BIAS))
        if has_left and has_right and (hi - lo) <= FUQIANG_BAY_MAX_BOTH_WIDTH:
            mid = 0.5 * (lo + hi)
            safe_lo = lo + FUQIANG_BAY_MIN_SIDE_SAFE
            safe_hi = hi - FUQIANG_BAY_MIN_SIDE_SAFE
            if safe_lo <= safe_hi:
                xc = max(safe_lo, min(safe_hi, mid + bias))
            else:
                xc = mid
        elif has_left and not has_right:
            xc = max(target_x, lo + FUQIANG_BAY_SINGLE_WALL_MARGIN)
        elif has_right and not has_left:
            arm_extra = max(0.0, -bias)
            xc = min(target_x, hi - (FUQIANG_BAY_SINGLE_WALL_MARGIN + arm_extra))
        else:
            arm_extra = max(0.0, -bias)
            xc = max(
                lo + FUQIANG_BAY_SINGLE_WALL_MARGIN,
                min(hi - (FUQIANG_BAY_SINGLE_WALL_MARGIN + arm_extra), target_x),
            )
        xc = max(FUQIANG_BAY_CLAMP_X_MIN, min(FUQIANG_BAY_CLAMP_X_MAX, xc))
        return (xc, lo, hi, has_left, has_right)

    def _calc_map_rear_clearance(self, mx, my, yaw, force=False):
        """v2.9.1/v2.9.4: 计算车尾(CAR_REAR_X)距静态地图后方成簇障碍的最近净空(m)。
        force=False 时遵循 enable_map_rear_bumper(默认关)；force=True 用于脱困自检强制防盲区倒退撞臂。"""
        if not force and not getattr(self, 'enable_map_rear_bumper', False):
            return float('inf')
        cells = self._map_occ_cells
        if not cells:
            return float('inf')
        c = math.cos(yaw)
        s = math.sin(yaw)
        half_res = self._map_half_res
        best = float('inf')
        lo_bx = CAR_REAR_X - REVERSE_MAP_REAR_MAX_CHECK
        hi_bx = CAR_REAR_X + 0.04
        for cx, cy in cells:
            dx = cx - mx
            dy = cy - my
            bx = dx * c + dy * s
            by = -dx * s + dy * c
            if abs(by) <= REVERSE_MAP_REAR_HALF_WIDTH:
                front_edge_bx = bx + half_res
                if lo_bx <= front_edge_bx <= hi_bx:
                    clr = max(0.0, CAR_REAR_X - front_edge_bx)
                    if clr < best:
                        best = clr
        return best

    def _calc_map_front_clearance(self, mx, my, yaw,
                                  half_width=REVERSE_MAP_REAR_HALF_WIDTH,
                                  min_bx_offset=-0.04):
        """v2.9.4/v2.9.22: 计算车头(CAR_FRONT_X)距静态地图前方成簇障碍的最近净空(m)，支持窄前向走廊参数避免侧墙误判。"""
        cells = self._map_occ_cells
        if not cells:
            return float('inf')
        c = math.cos(yaw)
        s = math.sin(yaw)
        half_res = self._map_half_res
        best = float('inf')
        lo_bx = CAR_FRONT_X + min_bx_offset
        hi_bx = CAR_FRONT_X + REVERSE_MAP_REAR_MAX_CHECK
        for cx, cy in cells:
            dx = cx - mx
            dy = cy - my
            bx = dx * c + dy * s
            by = -dx * s + dy * c
            if abs(by) <= half_width:
                back_edge_bx = bx - half_res
                if lo_bx <= back_edge_bx <= hi_bx:
                    clr = max(0.0, back_edge_bx - CAR_FRONT_X)
                    if clr < best:
                        best = clr
        return best

    # ------------------------------------------------------------------ #
    #  GM 协议应答辅助
    # ------------------------------------------------------------------ #
    def send_ack(self, pkt, for_control):
        """向指令源单播 ACK (指令源必在在线表中: 收到帧时已登记)"""
        if not self.gm_link.send_to_id(
                Packet.ack(self.device_id, pkt.src, for_control), pkt.src):
            self.get_logger().warning("ACK 发送失败 (目标 0x%02X 不在线)" % pkt.src)

    def send_nack(self, pkt, for_control, err_code):
        if not self.gm_link.send_to_id(
                Packet.nack(self.device_id, pkt.src, for_control, err_code), pkt.src):
            self.get_logger().warning("NACK 发送失败 (目标 0x%02X 不在线)" % pkt.src)

    # ------------------------------------------------------------------ #
    #  状态上报与异常上报 (只做状态如实汇报, 不介入底层控制)
    # ------------------------------------------------------------------ #
    def _apply_status(self, status, error_code=0):
        """实际更新运行状态: 同步进心跳(控制台设备列表显示), 状态或错误码
        变化时补发一次 STATUS_REPORT (控制台日志显示)"""
        if (status == self.gm_link.device_status()
                and error_code == self._last_error_code):
            return
        self._last_error_code = error_code
        self.gm_link.set_device_status(status)
        self.gm_link.send_broadcast(
            Packet.status_report(self.device_id, status, BATTERY_UNKNOWN,
                                 error_code))

    def set_status(self, status, error_code=0):
        """更新运行状态; 故障期间保持"故障"态, 期望状态暂存待恢复后生效"""
        self._desired_status = status
        if self.fault_code is not None:
            return
        self._apply_status(status, error_code)

    def report_fault(self, error_code, reason):
        """异常上报: 状态置"故障"并携带错误码 (同类故障不重复发送)"""
        if self.fault_code == error_code:
            return
        self.fault_code = error_code
        self.get_logger().error(
            "异常上报: %s (状态=故障, 错误码=0x%02X)" % (reason, error_code))
        self._apply_status(DEV_STATUS_FAULT, error_code)

    def clear_fault(self, reason):
        """故障恢复: 回到期望状态并清除错误码"""
        if self.fault_code is None:
            return
        self.fault_code = None
        self.get_logger().info("故障恢复: %s" % reason)
        self._apply_status(self._desired_status, 0)

    def check_position_health(self):
        """定位健康检查 (1Hz): 连续失败判定为故障并上报, 恢复后自动清除。

        对应实机曾出现的故障: 底盘里程计/TF 链中断 -> odom 坐标系消失 ->
        Nav2 无法规划与恢复 -> 导航必然失败。本节点不介入底层控制,
        只把该状态如实上报给控制台。
        """
        if not self._nav2_ready:
            self._tf_fail_count = 0
            return
        try:
            self.buffer_.lookup_transform('map', 'base_footprint',
                                          rclpy.time.Time(seconds=0),
                                          timeout=rclpy.time.Duration(seconds=0.02))
            ok = True
        except Exception:
            ok = False
        if ok:
            self._tf_fail_count = 0
            self.clear_fault('定位坐标 (TF map->base_footprint) 已恢复')
        else:
            self._tf_fail_count += 1
            if self._tf_fail_count >= FAULT_CONFIRM_COUNT:
                self.report_fault(
                    ERR_FAULT, '定位坐标 (TF map->base_footprint) 不可用')

    def send_selfcheck(self, dst):
        """自检应答: 总体结果 + 模块列表 + 若干日志 (协议文档 §2.6)"""
        # 传感器模块: 以 TF 地图坐标是否可查为判据; 电机/电池无采集接口, 如实报未知
        tf_ok = self.tf_available()
        sensor_status = SELFCHECK_OK if tf_ok else SELFCHECK_WARN
        items = [
            (0x11, SELFCHECK_UNKNOWN),      # 电机: 无状态采集接口
            (0x12, SELFCHECK_UNKNOWN),      # 电池: 无电量采集接口
            (0x13, sensor_status),          # 传感器: TF 地图坐标
            (0x14, SELFCHECK_OK),           # 通信: GM 链路正常
        ]
        resp = Packet.selfcheck_resp(self.device_id, dst, SELFCHECK_OK, items)
        self.gm_link.send_to_id(resp, dst)

        logs = [
            "[电机] 无电机状态采集接口, 未接入检测",
            "[电池] 无电量采集接口, 未接入检测",
            "[传感器] TF 地图坐标%s" % ("可用" if tf_ok else "暂不可用"),
            "[通信] GM 协议链路正常",
        ]
        for line in logs:
            self.gm_link.send_to_id(
                Packet.selfcheck_log(self.device_id, dst, line), dst)
        self.get_logger().info("自检完成, 已应答 0x%02X" % dst)

    def tf_available(self):
        """检查 map->base_footprint 坐标变换是否可用"""
        try:
            self.buffer_.lookup_transform('map', 'base_footprint',
                                          rclpy.time.Time(seconds=0),
                                          timeout=rclpy.time.Duration(seconds=0.2))
            return True
        except Exception:
            return False

    # ------------------------------------------------------------------ #
    #  坐标映射 (协议文档 §2.7: 地图坐标 <-> 车体运动坐标)
    #
    #  坐标规范: 智能车 HOME 点默认为自身坐标系原点 (0,0), 其在控制台地图
    #  坐标系中的实际位置为 map_offset (默认 (0.20, 1.25) 米), 即初始偏移量。
    #  换算: X 轴平移 + Y 轴取反 (朝向随 Y 轴一并取反):
    #    智能车 -> 控制台:  map_x = offset_x + car_x;  map_y = offset_y - car_y
    #                       map_θ = -car_θ
    #    控制台 -> 智能车:  car_x = map_x - offset_x;  car_y = offset_y - map_y
    #                       car_θ = -map_θ
    # ------------------------------------------------------------------ #
    def to_map_coord(self, car_x, car_y, car_theta):
        """车体坐标 -> 控制台地图坐标 (X 加初始偏移量, Y 轴取反)"""
        map_x = car_x + self.map_offset_x
        map_y = self.map_offset_y - car_y
        return map_x, map_y, -car_theta

    def to_car_coord(self, map_x, map_y):
        """控制台地图坐标 -> 车体坐标 (X 减初始偏移量, Y 轴取反)"""
        car_x = map_x - self.map_offset_x
        car_y = self.map_offset_y - map_y
        return car_x, car_y

    # ------------------------------------------------------------------ #
    #  语音模块 (子协议未变)
    # ------------------------------------------------------------------ #
    def open_voice_serial(self):
        """打开语音模块串口"""
        try:
            self.voice_serial = serial.Serial(port=self.voice_port,
                                              baudrate=self.voice_baudrate,
                                              timeout=1, rtscts=False, dsrdtr=False)
            self.get_logger().info(f"语音串口开启成功: {self.voice_port} @ {self.voice_baudrate}bps")
        except serial.SerialException as e:
            self.get_logger().error(f"开启语音串口失败: {str(e)}")
            self.voice_serial = None

    def send_voice_command(self, counter_high, counter_low):
        """
        发送语音播报指令到语音模块
        参数:   counter_high: 计数器高字节 (0-255)
                counter_low: 计数器低字节 (0-255)
        """
        # 确保语音串口已打开
        if self.voice_serial is None or not self.voice_serial.is_open:
            self.get_logger().warning("语音串口未打开，无法发送语音指令")
            return False

        try:
            # 构建语音指令数据帧
            length_byte = 0x05       # 长度
            function_byte = 0x41     # 功能码
            checksum = length_byte ^ function_byte ^ counter_high ^ counter_low

            data_packet = bytearray([
                VOICE_FRAME_HEADER,  # 帧头
                length_byte,         # 长度
                function_byte,       # 功能码
                counter_high,        # 计数器高字节
                counter_low,         # 计数器低字节
                checksum,            # 校验和
                VOICE_FRAME_TAIL     # 帧尾
            ])
            # 发送数据
            self.voice_serial.write(data_packet)
            # 记录发送的指令
            hex_str = ' '.join([f"{b:02X}" for b in data_packet])
            self.get_logger().info(f"已发送语音指令: {hex_str}")
            return True

        except serial.SerialException as e:
            self.get_logger().error(f"发送语音指令失败: {e}")
            return False

    def _init_m07_audio(self):
        """初始化 M07 USB 声卡播报音量。"""
        if not self.m07_audio_enable:
            return
        try:
            vol = max(0, min(100, self.m07_audio_volume))
            res = subprocess.run(
                ['amixer', '-c', self.m07_audio_card, 'sset', 'Speaker', f'{vol}%', 'unmute'],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=2,
            )
            if res.returncode == 0:
                self.get_logger().info(
                    f"M07 语音播报已就绪: device={self.m07_audio_device}, 音量={vol}%, "
                    f"富强镇范围=([{self.fuqiang_x_min:.2f},{self.fuqiang_x_max:.2f}], "
                    f"[{self.fuqiang_y_min:.2f},{self.fuqiang_y_max:.2f}])"
                )
            else:
                self.get_logger().warning(
                    f"M07 声卡 ({self.m07_audio_card}) 暂未就绪，将在到位播报时自动重试"
                )
        except Exception as e:
            self.get_logger().warning(f"初始化 M07 音量失败: {e}")

    def _in_fuqiang_zone(self, x, y):
        """判断车体坐标 (x, y) 是否落在富强镇（小镇）区域内。"""
        x_min = getattr(self, 'fuqiang_x_min', FUQIANG_X_MIN)
        x_max = getattr(self, 'fuqiang_x_max', FUQIANG_X_MAX)
        y_min = getattr(self, 'fuqiang_y_min', FUQIANG_Y_MIN)
        y_max = getattr(self, 'fuqiang_y_max', FUQIANG_Y_MAX)
        return (x_min <= x <= x_max and y_min <= y <= y_max)

    def _start_nav2_watcher(self):
        """在主执行器线程用 1Hz 定时器异步监听 Nav2 上线/重启（避免跨线程 spin 冲突）。"""
        if self._nav2_watch_timer is None:
            self._nav2_watch_timer = self.create_timer(1.0, self._check_nav2_ready)

    def _check_nav2_ready(self):
        """1Hz 异步检测 amcl + bt_navigator 均进入 active 且 TF 可用。"""
        try:
            amcl_srv = self._amcl_state_client.service_is_ready()
            bt_srv = self._bt_state_client.service_is_ready()
            if not self._nav2_ready:
                if not (amcl_srv and bt_srv):
                    self._amcl_active = False
                    self._bt_active = False
                    self._amcl_state_future = None
                    self._bt_state_future = None
                    return

                # 收集已完成的异步状态查询
                if self._amcl_state_future is not None and self._amcl_state_future.done():
                    try:
                        res = self._amcl_state_future.result()
                        self._amcl_active = (res is not None and res.current_state.label == 'active')
                    except Exception:
                        self._amcl_active = False
                    self._amcl_state_future = None

                if self._bt_state_future is not None and self._bt_state_future.done():
                    try:
                        res = self._bt_state_future.result()
                        self._bt_active = (res is not None and res.current_state.label == 'active')
                    except Exception:
                        self._bt_active = False
                    self._bt_state_future = None

                # 发起未激活节点的异步查询（不阻塞、不调用全局 executor）
                if not self._amcl_active and self._amcl_state_future is None:
                    self._amcl_state_future = self._amcl_state_client.call_async(GetState.Request())
                if not self._bt_active and self._bt_state_future is None:
                    self._bt_state_future = self._bt_state_client.call_async(GetState.Request())

                if self._amcl_active and self._bt_active and self.tf_available():
                    self._nav2_ready = True
                    self._nav2_missing_ticks = 0
                    self.get_logger().info("Nav2 导航节点已激活就绪（amcl/bt_navigator=active 且 TF 可用）！")
                    self._play_m07_wav_async(
                        'nav_online.wav',
                        '智能车导航节点已上线',
                        delay_sec=0.0,
                        require_idle=False,
                    )
            else:
                if not (amcl_srv and bt_srv):
                    self._nav2_missing_ticks += 1
                    if self._nav2_missing_ticks >= 3:
                        self._nav2_ready = False
                        self._amcl_active = False
                        self._bt_active = False
                        self._amcl_state_future = None
                        self._bt_state_future = None
                        self.get_logger().warning("检测到 Nav2 导航节点已离线，等待重新上线...")
                else:
                    self._nav2_missing_ticks = 0
        except Exception as e:
            self.get_logger().warning(f"Nav2 上线监测异常: {e}")

    def _detect_m07_usb_audio(self):
        """v2.9.21: 动态解析 aplay -l，在 USB 声卡瞬时掉线重枚举后自动回退查找有效 USB Audio 设备。"""
        try:
            res = subprocess.run(
                ['aplay', '-l'],
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                timeout=2,
            )
            if res.returncode != 0:
                return None, None
            out = res.stdout.decode('utf-8', errors='ignore')
            for line in out.splitlines():
                m = re.search(
                    r'card\s+(\d+):\s+([^\s\[]+)\s+\[([^\]]*)\].*device\s+(\d+):',
                    line,
                )
                if not m:
                    continue
                card_num, card_id, card_desc, dev_num = m.groups()
                combined = f"{card_id} {card_desc} {line}".lower()
                if 'usb' in combined or card_id == self.m07_audio_card:
                    return card_num, f"plughw:{card_num},{dev_num}"
        except Exception:
            pass
        return None, None

    def _play_m07_wav_async(self, filename, label, delay_sec=None, require_idle=True, on_done=None):
        """在后台线程通过 M07 自带喇叭播报 WAV（到达类播报默认等待停稳并检查空闲；失败时自动重检 USB 声卡重试一次）。"""
        if not self.m07_audio_enable:
            if on_done is not None:
                on_done()
            return
        wav_path = os.path.join(self.m07_audio_dir, filename)
        if not os.path.isfile(wav_path):
            self.get_logger().error(f"M07 播报音频不存在: {wav_path}")
            if on_done is not None:
                on_done()
            return
        wait_sec = self.m07_stop_settle_sec if delay_sec is None else float(delay_sec)

        def _run_aplay(card, device, vol):
            subprocess.run(
                ['amixer', '-c', str(card), 'sset', 'Speaker', f'{vol}%', 'unmute'],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=2,
            )
            return subprocess.run(
                ['aplay', '-q', '-D', device, wav_path],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.PIPE,
                timeout=15,
            )

        def _worker():
            try:
                if wait_sec > 0:
                    time.sleep(wait_sec)
                if require_idle and (self.navigating or self.reversing or self.undocking):
                    self.get_logger().info(f"小车已开始新任务，取消滞后播报: {label}")
                    return
                with self._audio_lock:
                    vol = max(0, min(100, self.m07_audio_volume))
                    res = _run_aplay(self.m07_audio_card, self.m07_audio_device, vol)
                    if res.returncode == 0:
                        self.get_logger().info(f"M07 语音播报完成: {label}")
                        return
                    err = res.stderr.decode('utf-8', errors='ignore').strip()
                    self.get_logger().warning(
                        f"M07 语音播报首次失败 ({label}): {err}，0.35s 后重检 USB 声卡重试"
                    )
                    time.sleep(0.35)
                    det_card, det_dev = self._detect_m07_usb_audio()
                    retry_card = det_card if det_card is not None else self.m07_audio_card
                    retry_dev = det_dev if det_dev is not None else self.m07_audio_device
                    res2 = _run_aplay(retry_card, retry_dev, vol)
                    if res2.returncode == 0:
                        self.get_logger().info(
                            f"M07 语音播报重试完成: {label} (device={retry_dev})"
                        )
                    else:
                        err2 = res2.stderr.decode('utf-8', errors='ignore').strip()
                        self.get_logger().error(f"M07 语音播报失败 ({label}): {err2}")
            except Exception as e:
                self.get_logger().error(f"M07 语音播报异常 ({label}): {e}")
            finally:
                if on_done is not None:
                    try:
                        on_done()
                    except Exception:
                        pass

        threading.Thread(target=_worker, daemon=True).start()

    @staticmethod
    def _sample_path_points(poses, n=15):
        """沿路径弧长均匀采样 n 个 (x, y) 点并返回 (points, total_length)。"""
        if not poses or len(poses) < 2:
            return None, 0.0
        raw = [(p.pose.position.x, p.pose.position.y) for p in poses]
        cum = [0.0]
        for i in range(1, len(raw)):
            d = math.hypot(raw[i][0] - raw[i - 1][0], raw[i][1] - raw[i - 1][1])
            cum.append(cum[-1] + d)
        total = cum[-1]
        if total < 0.35:
            return None, total
        pts = []
        j = 0
        for k in range(n):
            target_s = total * k / (n - 1)
            while j < len(cum) - 2 and cum[j + 1] < target_s:
                j += 1
            seg = cum[j + 1] - cum[j]
            if seg <= 1e-9:
                pts.append(raw[j])
            else:
                t = max(0.0, min(1.0, (target_s - cum[j]) / seg))
                pts.append((
                    raw[j][0] + t * (raw[j + 1][0] - raw[j][0]),
                    raw[j][1] + t * (raw[j + 1][1] - raw[j][1]),
                ))
        return pts, total

    @staticmethod
    def _mid_path_deviation(new_pts, old_pts):
        """计算新路径中段 (20%~80%) 到旧路径最近点的最大横向偏移距离（抗前进纵漂）。"""
        if not new_pts or not old_pts or len(new_pts) < 5:
            return 0.0
        mid = new_pts[2:-2]
        max_dev = 0.0
        for px, py in mid:
            dmin = min(math.hypot(px - qx, py - qy) for qx, qy in old_pts)
            if dmin > max_dev:
                max_dev = dmin
        return max_dev

    def _on_global_plan(self, msg):
        """v2.9.21 (Plan A): 仅由 Nav2 全局规划器 /plan 连续确认此路不通大幅改道时，才停车播报障碍改道语音。"""
        if not (self.m07_audio_enable and self.m07_obstacle_replan_enable and
                self.navigating and not self.reversing and not self.escaping and
                not self.undocking and
                not self._obstacle_pausing and self.active_goal_pose is not None):
            return
        pts, plen = self._sample_path_points(msg.poses)
        if pts is None or plen <= 0.60 or plen > 6.0:
            return
        # 仅接受终点与当前激活目标一致的路径，防止混入旧目标残留路径
        gx = self.active_goal_pose.pose.position.x
        gy = self.active_goal_pose.pose.position.y
        if math.hypot(pts[-1][0] - gx, pts[-1][1] - gy) > 0.35:
            return

        if self._baseline_plan_pts is None:
            self._baseline_plan_pts = pts
            self._baseline_plan_len = plen
            self._last_plan_pts = pts
            self._last_plan_len = plen
            self._obstacle_plan_shift_hits = 0
            self.get_logger().info(
                f"[/plan监测] 基准全局路线已锁定: 长度={plen:.2f}m, "
                f"目标=({gx:.2f},{gy:.2f})"
            )
            return

        base_pts = self._baseline_plan_pts
        base_len = self._baseline_plan_len
        max_dev = self._mid_path_deviation(pts, base_pts)
        self._last_plan_pts = pts
        self._last_plan_len = plen

        # v2.9.21 (Plan A): 必须连续 >=2 次 1Hz 全局规划确认真正改道(长度明显增加>=0.45m且中段偏离>=shift_m)；
        # 仅当路线仍在原走廊正常推进(plen <= base_len + 0.15 且 max_dev < 0.35)时更新基准，
        # 一旦出现变长或偏移即锁定原基准，彻底修复两步温水煮青蛙拉高基准导致漏报的问题。
        if plen >= base_len + 0.45 and max_dev >= self.obstacle_replan_shift_m:
            self._obstacle_plan_shift_hits += 1
            self.get_logger().info(
                f"[/plan监测] 持续改道确认 {self._obstacle_plan_shift_hits}/2: "
                f"中段最大偏离={max_dev:.2f}m, 长度 {base_len:.2f}m->{plen:.2f}m"
            )
            if (self._obstacle_plan_shift_hits >= 2 and
                    self._can_trigger_obstacle_announce()):
                self._trigger_obstacle_pause_and_announce(
                    f"全局路径改道(中段最大偏离={max_dev:.2f}m, 长度 {base_len:.2f}m->{plen:.2f}m)"
                )
        else:
            self._obstacle_plan_shift_hits = 0
            if plen <= base_len + 0.15 and max_dev < 0.35:
                self._baseline_plan_pts = pts
                self._baseline_plan_len = plen

    def _can_trigger_obstacle_announce(self):
        """判断是否满足障碍重规划语音播报的前置条件（非倒车/脱困/离位、过起步缓冲、未重复、过冷却）。"""
        if not (self.m07_audio_enable and self.m07_obstacle_replan_enable and
                self.navigating and not self.reversing and not self.escaping and
                not self.undocking and
                not self._obstacle_pausing and self.active_goal_pose is not None):
            return False
        now = time.time()
        if (now - self._nav_start_time) < self.obstacle_replan_min_nav_sec:
            return False
        if self._obstacle_announced_session == self._nav_session_id:
            return False
        if (now - self._obstacle_last_announce_time) < self.obstacle_replan_cooldown_sec:
            return False
        return True

    def _check_obstacle_feedback(self, feedback):
        """v2.9.21 (Plan A): 禁用 distance_remaining 触发障碍改道语音，完全交由全局规划器 /plan 唯一判定。"""
        return

    def _trigger_obstacle_pause_and_announce(self, reason):
        """合法暂停 Nav2 -> 停稳播报“前方发现障碍，正在重新规划路线” -> 播完切回主线程重发目标。"""
        self._obstacle_pausing = True
        self._obstacle_last_announce_time = time.time()
        self._obstacle_announced_session = self._nav_session_id
        session_id = self._nav_session_id

        # 先停监控定时器再 cancelTask，避免被 check_nav_status 误判为导航失败
        if self.nav_monitor_timer and not self.nav_monitor_timer.is_canceled():
            self.nav_monitor_timer.cancel()
        try:
            self.navigator.cancelTask()
        except Exception as e:
            self.get_logger().warning(f"障碍暂停取消当前 Nav2 任务异常: {e}")
        if self.cmd_vel_pub is not None:
            self.cmd_vel_pub.publish(Twist())

        self.get_logger().info(
            f"前方发现障碍（{reason}）：已停车播报语音，播报结束后按新规划路线继续前进"
        )
        self._play_m07_wav_async(
            'obstacle_replan.wav',
            '前方发现障碍，正在重新规划路线',
            delay_sec=0.0,
            require_idle=False,
            on_done=lambda: self.data_queue.put(('__resume_after_obstacle__', session_id)),
        )

    def _resume_after_obstacle(self, session_id):
        """主线程回调：障碍语音播报结束后，用原目标重新下发 goToPose 沿新路线出发。"""
        if (session_id != self._nav_session_id or not self.navigating or
                not self._obstacle_pausing or self.active_goal_pose is None):
            return
        self._obstacle_pausing = False
        self._last_plan_pts = None
        self._last_plan_len = 0.0
        self._baseline_plan_pts = None
        self._baseline_plan_len = 0.0
        self._obstacle_plan_shift_hits = 0
        self._obstacle_jump_since = None
        self._nav_min_dist_remaining = None
        self._nav_last_recoveries = 0
        self._nav_start_time = time.time()
        self.active_goal_pose.header.stamp = self.navigator.get_clock().now().to_msg()
        self.navigator.goToPose(self.active_goal_pose)
        self.start_nav_monitoring()
        self.get_logger().info("障碍播报结束，已重新下发导航目标沿新路线前进")
        if self.nav_goal is not None:
            gx, gy = self.nav_goal
            if math.hypot(gx - POINT_HOME[0], gy - POINT_HOME[1]) <= self.home_announce_radius:
                self._play_m07_wav_async(
                    'replan_done_home.wav',
                    '新路线规划完成，正在返回基站',
                    delay_sec=0.0,
                    require_idle=False,
                )
            elif self._in_fuqiang_zone(gx, gy):
                self._play_m07_wav_async(
                    'replan_done_fuqiang.wav',
                    '新路线规划完成，继续前往富强镇',
                    delay_sec=0.0,
                    require_idle=False,
                )
            else:
                self._play_m07_wav_async(
                    'replan_done_generic.wav',
                    '新路线规划完成，继续前行',
                    delay_sec=0.0,
                    require_idle=False,
                )

    def _announce_arrival_m07(self, pose, goal):
        """导航成功彻底停稳后，按区域判定通过 M07 播报到达语音。"""
        if not self.m07_audio_enable or goal is None:
            return
        gx, gy = goal
        goal_dist_home = math.hypot(gx - POINT_HOME[0], gy - POINT_HOME[1])
        pose_dist_home = (
            math.hypot(pose[0] - POINT_HOME[0], pose[1] - POINT_HOME[1])
            if pose is not None else float('inf')
        )
        is_home = (goal_dist_home <= self.home_announce_radius or
                   pose_dist_home <= self.home_announce_radius)

        if is_home:
            self._play_m07_wav_async('arrive_home.wav', '智能车已到达基站')
            return

        in_fuqiang_pose = pose is not None and self._in_fuqiang_zone(pose[0], pose[1])
        in_fuqiang_goal = (
            self._in_fuqiang_zone(gx, gy) and
            (pose is None or math.hypot(pose[0] - gx, pose[1] - gy) <= 0.25)
        )
        if in_fuqiang_pose or in_fuqiang_goal:
            self._play_m07_wav_async('arrive_fuqiang.wav', '已到达富强镇')

    # ------------------------------------------------------------------ #
    #  位置上报
    # ------------------------------------------------------------------ #
    def start_tf_publishing(self):
        """启动位置发布定时器 (非连续上报模式下由导航任务启停)"""
        if self.enable_continuous_report:
            return          # 持续上报模式下定时器常驻, 导航启停不影响位置上报
        if self.tf_timer is None or self.tf_timer.is_canceled():
            self.tf_timer = self.create_timer(1.0 / self.position_report_hz,
                                              self.publish_tf_odom)
            self.get_logger().info("启动位置发布")

    def stop_tf_publishing(self):
        """停止位置发布定时器"""
        if self.enable_continuous_report:
            return          # 持续上报模式下定时器常驻, 导航启停不影响位置上报
        if self.tf_timer is not None and not self.tf_timer.is_canceled():
            self.tf_timer.cancel()
            self.get_logger().info("停止位置发布")

    def publish_tf_odom(self):
        """从TF获取位置并上报 POSITION_REPORT"""
        if not self._nav2_ready:
            return
        try:
            # 获取map到base_footprint的变换
            result = self.buffer_.lookup_transform('map', 'base_footprint',
                                                   rclpy.time.Time(seconds=0),
                                                   timeout=rclpy.time.Duration(seconds=0.1))
            transform = result.transform

            # 填充位置信息
            self.current_x = transform.translation.x
            self.current_y = transform.translation.y
            _, _, yaw = euler_from_quaternion([
                transform.rotation.x,
                transform.rotation.y,
                transform.rotation.z,
                transform.rotation.w])

            # 车体坐标 -> 协议地图坐标后广播上报
            map_x, map_y, map_theta = self.to_map_coord(self.current_x,
                                                        self.current_y, yaw)
            self.gm_link.send_broadcast(
                Packet.position_report(self.device_id, map_x, map_y, map_theta))

        except Exception as e:
            self.get_logger().warn(f'TF获取失败: {str(e)}', throttle_duration_sec=5)

    # ------------------------------------------------------------------ #
    #  导航业务 (与原版一致)
    # ------------------------------------------------------------------ #
    def navigate_to_goal(self, x, y):
        """非阻塞方式启动导航"""
        # 启动位置发布定时器
        self.start_tf_publishing()
        self.navigating = True
        self.set_status(DEV_STATUS_RUNNING)
        self.current_task_name = self.point_name(x, y)
        self.nav_goal = (x, y)            # 语义目标（石桥记录中心点）
        self.nav_completed = False
        self.nav_retry_count = 0
        self._nav_session_id += 1
        self._nav_start_time = time.time()
        self._last_plan_pts = None
        self._last_plan_len = 0.0
        self._baseline_plan_pts = None
        self._baseline_plan_len = 0.0
        self._obstacle_plan_shift_hits = 0
        self._obstacle_jump_since = None
        self._nav_min_dist_remaining = None
        self._nav_last_recoveries = 0
        self._obstacle_pausing = False
        if self.retry_timer is not None and not self.retry_timer.is_canceled():
            self.retry_timer.cancel()
        if self.escaping:
            self._stop_escape()
        if self.undocking:
            self._stop_undock()
        self.reverse_goal = None
        self.reverse_approach_yaw = None
        self.reverse_pre_goal = None
        self.reverse_odom_start = None
        self.reverse_odom_yaw_start = 0.0
        self.reverse_odom_target_yaw = 0.0
        self.reverse_target_distance = 0.0
        self.reverse_align_elapsed = 0.0
        self.reverse_phase = 'idle'
        self.reverse_align_recheck_count = 0
        self.reverse_align_stall_yaw = None
        self.reverse_align_stall_ticks = 0
        self.reverse_align_boost = 0.0
        self.reverse_align_stalled = False
        self.reverse_align_prev_err = None
        self.reverse_align_pause_ticks = 0
        self.reverse_trim_elapsed = 0.0
        self.reverse_trim_settle_ticks = 0
        self.reverse_trim_active = False
        self.reverse_trim_ok_count = 0
        self.reverse_trim_odom_target_yaw = 0.0
        self.reverse_trim_stall_yaw = None
        self.reverse_trim_stall_ticks = 0
        self.reverse_trim_boost = 0.0
        self.reverse_post_long_trimmed = False

        # 创建目标位姿
        goal_pose = PoseStamped()
        goal_pose.header.frame_id = 'map'
        goal_pose.header.stamp = self.get_clock().now().to_msg()
        goal_pose.pose.position.x = x
        goal_pose.pose.position.y = y

        nav_yaw = None
        if abs(x - POINT_HOME[0]) < 1e-6 and abs(y - POINT_HOME[1]) < 1e-6:
            yaw = 0.0   # 返航点，最终车头朝前 +x
            pose_now = self.get_current_pose()
            already_in_home = (
                pose_now is not None and
                math.hypot(pose_now[0] - x, pose_now[1] - y) <= 0.15 and
                abs(math.atan2(math.sin(pose_now[2] - yaw),
                               math.cos(pose_now[2] - yaw))) <= 0.25)
            use_home_reverse = (
                (self.enable_home_reverse_parking or self.enable_reverse_parking)
                and not already_in_home)
            if use_home_reverse:
                # v2.8.1 返航两段式回库：第一段 Nav2 按顺向到达角(默认π朝-x)直冲进开阔点 (0.40,+0.08)，
                # 避免 GoalAngleCritic 在距预瞄50cm内的桥口提前强行拧180°；进12cm后由本节点原地摆正到0°再直线倒车回P
                pre_off = self.home_reverse_pre_offset
                self.reverse_goal = (x, y)
                self.reverse_approach_yaw = yaw
                goal_pose.pose.position.x = x + pre_off * math.cos(yaw)
                goal_pose.pose.position.y = y + pre_off * math.sin(yaw) + self.home_reverse_pre_y
                self.reverse_pre_goal = (goal_pose.pose.position.x, goal_pose.pose.position.y)
                if pose_now is not None and pose_now[0] < goal_pose.pose.position.x - 0.10:
                    nav_yaw = 0.0
                else:
                    nav_yaw = math.pi
                self.get_logger().info(
                    f"返航两段式回库：先顺向开进开阔预瞄点 ({goal_pose.pose.position.x:.2f}, "
                    f"{goal_pose.pose.position.y:+.2f}) (一段yaw={math.degrees(nav_yaw):.0f}°)，"
                    f"到位后再原地掉头朝前(0°)并直线倒车回基站 P")
        elif self.current_task_name == '石桥村':
            # 石桥村(富强镇)固定朝向：车头朝 +y（朝外面向主道/青山村方向）
            yaw = SHIQIAO_APPROACH_YAW
            if self.enable_reverse_parking:
                if getattr(self, 'enable_fuqiang_auto_center', True):
                    bay_info = self._resolve_fuqiang_bay_center_x(x, y)
                    if bay_info is not None:
                        centered_x, lo, hi, _, _ = bay_info
                        if abs(centered_x - x) >= 0.005:
                            self.get_logger().info(
                                f"富强镇车位自适应居中：/map 测得障碍走廊=[{lo:.2f}, {hi:.2f}] "
                                f"(宽{(hi - lo) * 100:.1f}cm)，目标 X 由 {x:.2f} -> {centered_x:.3f}m")
                            x = centered_x
                            self.nav_goal = (x, y)
                            goal_pose.pose.position.x = x
                self.reverse_goal = (x, y)
                self.reverse_approach_yaw = yaw
                goal_pose.pose.position.x = x + SHIQIAO_REVERSE_PRE_OFFSET * math.cos(yaw)
                goal_pose.pose.position.y = y + SHIQIAO_REVERSE_PRE_OFFSET * math.sin(yaw)
                self.reverse_pre_goal = (goal_pose.pose.position.x, goal_pose.pose.position.y)
                # v2.8.1: 第一段 Nav2 采用顺着来向的自然到达角直进村口开阔广场，避免提前90°拧身
                pose_now = self.get_current_pose()
                if (pose_now is not None and
                        math.hypot(goal_pose.pose.position.x - pose_now[0],
                                   goal_pose.pose.position.y - pose_now[1]) > 0.25):
                    nav_yaw = math.atan2(goal_pose.pose.position.y - pose_now[1],
                                         goal_pose.pose.position.x - pose_now[0])
                else:
                    nav_yaw = yaw
                self.get_logger().info(
                    f"石桥村两段式倒车入库：先顺向开进村口开阔点 ({goal_pose.pose.position.x:.2f}, "
                    f"{goal_pose.pose.position.y:.2f}) (一段yaw={math.degrees(nav_yaw):.0f}°)，"
                    f"到位后再掉头朝外(+90°)并直线倒车入库")
        elif self.current_task_name == '青山村':
            # 青山村固定朝向：车头朝 -y（朝外面向主道/石桥村方向）
            yaw = QINGSHAN_APPROACH_YAW
            if self.enable_reverse_parking:
                self.reverse_goal = (x, y)
                self.reverse_approach_yaw = yaw
                goal_pose.pose.position.x = x + QINGSHAN_REVERSE_PRE_OFFSET * math.cos(yaw)
                goal_pose.pose.position.y = y + QINGSHAN_REVERSE_PRE_OFFSET * math.sin(yaw)
                self.reverse_pre_goal = (goal_pose.pose.position.x, goal_pose.pose.position.y)
                pose_now = self.get_current_pose()
                if (pose_now is not None and
                        math.hypot(goal_pose.pose.position.x - pose_now[0],
                                   goal_pose.pose.position.y - pose_now[1]) > 0.25):
                    nav_yaw = math.atan2(goal_pose.pose.position.y - pose_now[1],
                                         goal_pose.pose.position.x - pose_now[0])
                else:
                    nav_yaw = yaw
                self.get_logger().info(
                    f"青山村两段式倒车入库：先顺向开进村口开阔点 ({goal_pose.pose.position.x:.2f}, "
                    f"{goal_pose.pose.position.y:.2f}) (一段yaw={math.degrees(nav_yaw):.0f}°)，"
                    f"到位后再掉头朝外(-90°)并直线倒车入库")
        else:
            # 自定义点：车头朝向目标点的方向
            pose = self.get_current_pose()
            if pose is not None:
                yaw = math.atan2(y - pose[1], x - pose[0])
            else:
                yaw = math.atan2(y, x)

        if nav_yaw is None:
            nav_yaw = yaw

        # 转换为四元数（第一段 Nav2 导航使用 nav_yaw，第二段倒车摆正仍使用 self.reverse_approach_yaw）
        goal_pose.pose.orientation.z = math.sin(nav_yaw / 2)
        goal_pose.pose.orientation.w = math.cos(nav_yaw / 2)
        self.active_goal_pose = goal_pose
        self._active_nav_yaw = nav_yaw

        # v2.9.21: 若当前停在紧贴车位（基站 P / 石桥村 / 青山村）且车头朝外，先实时激光自检直出 16cm 再移交 Nav2
        dock_name = self._should_undock_before_nav(goal_pose)
        if dock_name is not None:
            self._start_undock(dock_name)
            return

        self._dispatch_active_goal()

    def _dispatch_active_goal(self):
        """v2.9.21: 实际向 Nav2 下发 active_goal_pose 并启动导航监控与 /plan 基准追踪。"""
        if not self.navigating or self.active_goal_pose is None:
            return
        goal_pose = self.active_goal_pose
        goal_pose.header.stamp = self.get_clock().now().to_msg()
        # 每次实际启动 Nav2 时重置 /plan 基准与起步缓冲计时
        self._nav_start_time = time.time()
        self._last_plan_pts = None
        self._last_plan_len = 0.0
        self._baseline_plan_pts = None
        self._baseline_plan_len = 0.0
        self._obstacle_plan_shift_hits = 0
        self._obstacle_jump_since = None
        self._nav_min_dist_remaining = None
        self._nav_last_recoveries = 0

        self.navigator.goToPose(goal_pose)
        nav_yaw = getattr(self, '_active_nav_yaw', 0.0)
        if self.reverse_approach_yaw is not None:
            self.get_logger().info(
                f"已发送导航目标: ({goal_pose.pose.position.x:.2f}, "
                f"{goal_pose.pose.position.y:.2f}) nav_yaw={nav_yaw:.2f} "
                f"(倒车目标yaw={self.reverse_approach_yaw:.2f})")
        else:
            self.get_logger().info(
                f"已发送导航目标: ({goal_pose.pose.position.x:.2f}, "
                f"{goal_pose.pose.position.y:.2f}) yaw={nav_yaw:.2f}")

        # 启动导航状态监控定时器（非阻塞）
        self.start_nav_monitoring()

    def _should_undock_before_nav(self, goal_pose):
        """v2.9.23: 车位直出默认关闭 (enable_dock_undock=False)，由 Nav2 实时避障直接出站。"""
        if not getattr(self, 'enable_dock_undock', False) or goal_pose is None:
            return None
        pose_now = self.get_current_pose()
        if pose_now is None:
            return None
        gx = goal_pose.pose.position.x
        gy = goal_pose.pose.position.y
        if math.hypot(gx - pose_now[0], gy - pose_now[1]) <= UNDOCK_MIN_GOAL_DIST:
            return None
        if self.nav_goal is not None:
            if math.hypot(self.nav_goal[0] - pose_now[0],
                          self.nav_goal[1] - pose_now[1]) <= UNDOCK_MIN_GOAL_DIST:
                return None
        docks = (
            ('基站P', POINT_HOME, 0.0),
            ('石桥村/富强镇', POINT_SHIQIAO, SHIQIAO_APPROACH_YAW),
            ('青山村', POINT_QINGSHAN, QINGSHAN_APPROACH_YAW),
        )
        for dock_name, (dx, dy), out_yaw in docks:
            if math.hypot(pose_now[0] - dx, pose_now[1] - dy) <= UNDOCK_DOCK_RADIUS:
                yaw_diff = abs(math.atan2(
                    math.sin(pose_now[2] - out_yaw),
                    math.cos(pose_now[2] - out_yaw)))
                if yaw_diff <= UNDOCK_YAW_TOL:
                    return dock_name
        return None

    def _start_undock(self, dock_name):
        """v2.9.21: 启动非阻塞车位安全直出离位状态机 (sense -> move -> settle -> _dispatch_active_goal)。"""
        self._stop_undock()
        self.undocking = True
        self.undock_dock_name = dock_name
        self.undock_phase = 'sense'
        self.undock_elapsed = 0.0
        self.undock_scan_count = 0
        self.undock_odom_start = None
        self.undock_odom_yaw_start = 0.0
        self.undock_stall_hist = []
        self.front_min_clearance = float('inf')
        self.rear_min_clearance = float('inf')
        self.left_min_clearance = float('inf')
        self.right_min_clearance = float('inf')
        self.rear_scan_stamp = 0.0
        if self.cmd_vel_pub is not None:
            self.cmd_vel_pub.publish(Twist())
        self.get_logger().info(
            f"检测到位于紧贴车位({dock_name})且车头朝外：先执行车头激光自检并安全直出 {UNDOCK_DIST*100:.0f}cm 再移交 Nav2"
        )
        self.undock_timer = self.create_timer(0.05, self._undock_control)

    def _stop_undock(self):
        """v2.9.21: 停止直出离位定时器并下发零速度。"""
        if self.undock_timer is not None and not self.undock_timer.is_canceled():
            self.undock_timer.cancel()
        if self.undocking and self.cmd_vel_pub is not None:
            self.cmd_vel_pub.publish(Twist())
        self.undocking = False
        self.undock_phase = 'idle'
        self.undock_elapsed = 0.0
        self.undock_scan_count = 0
        self.undock_odom_start = None
        self.undock_odom_yaw_start = 0.0
        self.undock_stall_hist = []
        self.undock_dock_name = ''

    def _undock_control(self):
        """v2.9.21: 20Hz 安全直出离位控制（实时激光+静态地图+物理堵转三重保护）。"""
        if not self.undocking or not self.navigating or self.active_goal_pose is None:
            self._stop_undock()
            return

        self.undock_elapsed += 0.05
        if self.undock_phase == 'sense':
            if self.undock_scan_count < 2 and self.undock_elapsed < 0.6:
                return
            if self.undock_elapsed < UNDOCK_SENSE_SEC and self.undock_scan_count < 3:
                return
            if self.undock_scan_count == 0:
                self.get_logger().warning("离位自检：未收到实时激光帧，跳过直出直接移交 Nav2")
                self._stop_undock()
                self._dispatch_active_goal()
                return
            odom = self.get_odom_pose()
            if odom is None:
                self.get_logger().warning("离位自检：odom_combined 不可用，跳过直出直接移交 Nav2")
                self._stop_undock()
                self._dispatch_active_goal()
                return
            f_c = self.front_min_clearance
            map_pose = self.get_current_pose()
            map_f_c = (
                self._calc_map_front_clearance(
                    map_pose[0], map_pose[1], map_pose[2],
                    half_width=UNDOCK_MAP_FRONT_HALF_WIDTH,
                    min_bx_offset=UNDOCK_MAP_FRONT_BX_OFFSET,
                )
                if map_pose is not None else float('inf')
            )
            if f_c < UNDOCK_MIN_FRONT_START or map_f_c < UNDOCK_MIN_MAP_FRONT_START:
                self.get_logger().info(
                    f"离位自检：车头净空不足(前={min(f_c,9.99):.2f}m 图前={min(map_f_c,9.99):.2f}m)，"
                    f"跳过直出直接移交 Nav2"
                )
                self._stop_undock()
                self._dispatch_active_goal()
                return
            self.undock_odom_start = odom
            self.undock_odom_yaw_start = odom[2]
            self.undock_stall_hist = [(0.0, 0.0)]
            self.undock_phase = 'move'
            self.undock_elapsed = 0.0
            self.get_logger().info(
                f"离位自检通过({self.undock_dock_name})：开始平稳直出 {UNDOCK_DIST*100:.0f}cm "
                f"(前={min(f_c,9.99):.2f}m 图前={min(map_f_c,9.99):.2f}m)"
            )
            return

        if self.undock_phase == 'move':
            twist = Twist()
            odom = self.get_odom_pose()
            if odom is None or self.undock_odom_start is None:
                self.cmd_vel_pub.publish(twist)
                self.undock_phase = 'settle'
                self.undock_elapsed = 0.0
                return
            dx = odom[0] - self.undock_odom_start[0]
            dy = odom[1] - self.undock_odom_start[1]
            travelled = max(
                0.0,
                dx * math.cos(self.undock_odom_yaw_start) +
                dy * math.sin(self.undock_odom_yaw_start),
            )
            scan_fresh = (time.monotonic() - self.rear_scan_stamp) < 0.5
            map_pose = self.get_current_pose()
            map_f_c = (
                self._calc_map_front_clearance(
                    map_pose[0], map_pose[1], map_pose[2],
                    half_width=UNDOCK_MAP_FRONT_HALF_WIDTH,
                    min_bx_offset=UNDOCK_MAP_FRONT_BX_OFFSET,
                )
                if map_pose is not None else float('inf')
            )

            self.undock_stall_hist.append((self.undock_elapsed, travelled))
            while (len(self.undock_stall_hist) > 2 and
                   self.undock_elapsed - self.undock_stall_hist[0][0] > UNDOCK_STALL_WINDOW + 0.15):
                self.undock_stall_hist.pop(0)
            stall_ref = None
            for entry in self.undock_stall_hist:
                if (self.undock_elapsed - entry[0]) >= UNDOCK_STALL_WINDOW:
                    stall_ref = entry

            stop_reason = None
            if not scan_fresh:
                stop_reason = "实时激光帧超时"
            elif self.front_min_clearance < UNDOCK_FRONT_STOP_DIST:
                stop_reason = f"车头激光防撞({self.front_min_clearance:.2f}m)"
            elif map_f_c < UNDOCK_MAP_FRONT_STOP_DIST:
                stop_reason = f"车头地图防撞({map_f_c:.2f}m)"
            elif stall_ref is not None and (travelled - stall_ref[1]) < UNDOCK_STALL_MIN_PROGRESS:
                stop_reason = f"离位物理堵转停机({(travelled - stall_ref[1])*100:.1f}cm)"
            elif travelled >= UNDOCK_DIST:
                stop_reason = "达到安全直出位移"
            elif self.undock_elapsed >= UNDOCK_MAX_MOVE_SEC:
                stop_reason = "到达离位安全时限"

            if stop_reason is not None:
                self.cmd_vel_pub.publish(Twist())
                self.get_logger().info(
                    f"安全直出停稳（{stop_reason}，实际位移={travelled*100:.1f}cm），"
                    f"静置 {UNDOCK_POST_WAIT_SEC:.2f}s 后移交 Nav2"
                )
                self.undock_phase = 'settle'
                self.undock_elapsed = 0.0
                return

            twist.linear.x = UNDOCK_SPEED
            yaw_err = math.atan2(
                math.sin(self.undock_odom_yaw_start - odom[2]),
                math.cos(self.undock_odom_yaw_start - odom[2]),
            )
            twist.angular.z = max(-0.15, min(0.15, 0.6 * yaw_err))
            self.cmd_vel_pub.publish(twist)
            return

        if self.undock_phase == 'settle':
            self.cmd_vel_pub.publish(Twist())
            if self.undock_elapsed >= UNDOCK_POST_WAIT_SEC:
                self._stop_undock()
                self._dispatch_active_goal()
            return

    def start_nav_monitoring(self):
        """启动导航状态监控定时器"""
        # 如果已有定时器，先取消
        if self.nav_monitor_timer and not self.nav_monitor_timer.is_canceled():
            self.nav_monitor_timer.cancel()

        # 创建新定时器（100ms检查一次）
        self.nav_monitor_timer = self.create_timer(0.1, self.check_nav_status)
        self.get_logger().info("启动导航状态监控")

    def _retry_navigation(self, reason, skip_escape=False):
        """导航失败时保留原目标并重试；v2.8.3 先执行激光保护微退脱困打破贴角死锁，再重发任务。
        v2.9.24: skip_escape=True 用于开阔区预瞄横偏超限重对中轴，跳过盲移直接刷新重发。"""
        if (not self.navigating or self.active_goal_pose is None or
                self.nav_retry_count >= self.nav_max_retries):
            return False
        if not self.tf_available():
            self.get_logger().error("定位 TF 不可用，停止导航重试")
            return False
        self.nav_retry_count += 1
        if self.nav_monitor_timer and not self.nav_monitor_timer.is_canceled():
            self.nav_monitor_timer.cancel()
        if self.retry_timer is not None and not self.retry_timer.is_canceled():
            self.retry_timer.cancel()
        try:
            self.navigator.cancelTask()
        except Exception as e:
            self.get_logger().warning(f"取消失败任务时异常: {e}")
        if skip_escape:
            self.get_logger().warning(
                f"预瞄中轴未对正（{reason}），刷新重发预瞄导航 "
                f"({self.nav_retry_count}/{self.nav_max_retries})，目标保持不变")
            self.retry_timer = self.create_timer(0.3, self._do_retry)
            return True
        self.get_logger().warning(
            f"导航失败（{reason}），启动重试前激光净空自检与微退脱困 "
            f"({self.nav_retry_count}/{self.nav_max_retries})，目标保持不变")
        self._start_retry_escape()
        return True

    def _start_retry_escape(self):
        """v2.8.3: 导航失败重试前的非阻塞激光保护微退/微进脱困。"""
        self._stop_escape()
        self.escaping = True
        self.escape_phase = 'sense'
        self.escape_elapsed = 0.0
        self.escape_scan_count = 0
        self.escape_odom_start = None
        self.escape_odom_yaw_start = 0.0
        self.escape_dir = 0
        self.escape_target_dist = 0.0
        self.escape_wz_bias = 0.0
        self.escape_stall_hist = []
        self.front_min_clearance = float('inf')
        self.rear_min_clearance = float('inf')
        self.left_min_clearance = float('inf')
        self.right_min_clearance = float('inf')
        self.fl_min_clearance = float('inf')
        self.fr_min_clearance = float('inf')
        self.rl_min_clearance = float('inf')
        self.rr_min_clearance = float('inf')
        if self.cmd_vel_pub is not None:
            self.cmd_vel_pub.publish(Twist())
        self.escape_timer = self.create_timer(0.05, self._escape_control)

    def _stop_escape(self):
        """停止脱困定时器并下发零速度。"""
        if self.escape_timer is not None and not self.escape_timer.is_canceled():
            self.escape_timer.cancel()
        if self.escaping and self.cmd_vel_pub is not None:
            self.cmd_vel_pub.publish(Twist())
        self.escaping = False
        self.escape_phase = 'idle'
        self.escape_elapsed = 0.0
        self.escape_scan_count = 0
        self.escape_odom_start = None
        self.escape_dir = 0
        self.escape_target_dist = 0.0
        self.escape_wz_bias = 0.0
        self.escape_stall_hist = []

    def _escape_control(self):
        """20Hz 脱困状态机：sense(采集激光) -> move(限距+实时激光防撞微移) -> settle(等局部代价地图刷新) -> _do_retry。"""
        if not self.escaping or not self.navigating or self.active_goal_pose is None:
            self._stop_escape()
            return

        self.escape_elapsed += 0.05
        if self.escape_phase == 'sense':
            if self.escape_scan_count < 2 and self.escape_elapsed < 0.8:
                return
            if self.escape_elapsed < ESCAPE_SENSE_SEC and self.escape_scan_count < 3:
                return
            if self.escape_scan_count == 0:
                self.get_logger().warning("脱困自检：未收到实时激光帧，跳过微退直接按原计划重试")
                self._stop_escape()
                self.retry_timer = self.create_timer(1.0, self._do_retry)
                return

            f_c = self.front_min_clearance
            r_c = self.rear_min_clearance
            l_c = self.left_min_clearance
            ri_c = self.right_min_clearance
            fl_c = self.fl_min_clearance
            fr_c = self.fr_min_clearance
            rl_c = self.rl_min_clearance
            rr_c = self.rr_min_clearance
            front_corner_min = min(fl_c, fr_c)
            odom = self.get_odom_pose()
            if odom is None:
                self.get_logger().warning("脱困自检：odom_combined 不可用，跳过微退直接重试")
                self._stop_escape()
                self.retry_timer = self.create_timer(1.0, self._do_retry)
                return

            # v2.9.4: 联合实时激光 + /map 静态障碍判定前后真实净空，彻底杜绝 60° 车尾雷达盲区把机械臂误判成 9.99m 而倒退撞臂
            map_pose = self.get_current_pose()
            map_r_c = (
                self._calc_map_rear_clearance(map_pose[0], map_pose[1], map_pose[2], force=True)
                if map_pose is not None else float('inf'))
            map_f_c = (
                self._calc_map_front_clearance(
                    map_pose[0], map_pose[1], map_pose[2],
                    half_width=UNDOCK_MAP_FRONT_HALF_WIDTH,
                    min_bx_offset=UNDOCK_MAP_FRONT_BX_OFFSET)
                if map_pose is not None else float('inf'))
            eff_r_c = min(r_c, map_r_c)
            eff_f_c = min(f_c, map_f_c)
            can_fwd = eff_f_c >= ESCAPE_MIN_FRONT_START
            can_back = eff_r_c >= ESCAPE_MIN_REAR_START
            # 车头 0 盲区优先原则：正前畅通且(后方受限/近静态障碍 或 前方开阔>=25cm且前角未顶死<4.5cm)时优先平稳微进驶离；
            # 仅当前方受阻或前角贴障(<4.5cm)且后方激光+地图均确认安全时，才执行平稳微退
            prefer_fwd = can_fwd and (
                (not can_back) or
                (map_r_c < ESCAPE_MAP_REAR_SAFE_PREF) or
                (eff_f_c >= ESCAPE_FWD_PREF_CLEAR and front_corner_min >= ESCAPE_FRONT_CORNER_JAM)
            )

            if prefer_fwd:
                self.escape_dir = 1
                self.escape_target_dist = min(
                    ESCAPE_FWD_DIST, max(0.05, eff_f_c - ESCAPE_FRONT_STOP_DIST))
                self.escape_wz_bias = 0.0
                self.escape_odom_start = odom
                self.escape_odom_yaw_start = odom[2]
                self.escape_stall_hist = [(0.0, 0.0)]
                self.escape_phase = 'move'
                self.escape_elapsed = 0.0
                self.get_logger().info(
                    f"激光脱困启动：前方畅通优先平稳微进 {self.escape_target_dist*100:.1f}cm "
                    f"(前={min(f_c,9.99):.2f}m 图前={min(map_f_c,9.99):.2f}m "
                    f"后={min(r_c,9.99):.2f}m 图后={min(map_r_c,9.99):.2f}m "
                    f"左前={min(fl_c,9.99):.2f}m 右前={min(fr_c,9.99):.2f}m)")
            elif can_back:
                self.escape_dir = -1
                self.escape_target_dist = min(
                    ESCAPE_BACK_DIST, max(0.06, eff_r_c - ESCAPE_REAR_STOP_DIST))
                # 第 1 次重试保持纯直线后退（绝不甩尾蹭墙）；若第 2 次仍卡且一侧空旷，叠加轻柔撇头角速度
                self.escape_wz_bias = 0.0
                if self.nav_retry_count >= 2:
                    if min(fr_c, ri_c) < 0.06 and l_c > 0.16 and rr_c >= 0.06:
                        self.escape_wz_bias = 0.18
                    elif min(fl_c, l_c) < 0.06 and ri_c > 0.16 and rl_c >= 0.06:
                        self.escape_wz_bias = -0.18
                self.escape_odom_start = odom
                self.escape_odom_yaw_start = odom[2]
                self.escape_stall_hist = [(0.0, 0.0)]
                self.escape_phase = 'move'
                self.escape_elapsed = 0.0
                self.get_logger().info(
                    f"激光脱困启动：平稳微退 {self.escape_target_dist*100:.1f}cm "
                    f"(前={min(f_c,9.99):.2f}m 图前={min(map_f_c,9.99):.2f}m "
                    f"后={min(r_c,9.99):.2f}m 图后={min(map_r_c,9.99):.2f}m "
                    f"左前={min(fl_c,9.99):.2f}m 右前={min(fr_c,9.99):.2f}m "
                    f"wz={self.escape_wz_bias:+.2f})")
            elif can_fwd:
                self.escape_dir = 1
                self.escape_target_dist = min(
                    ESCAPE_FWD_DIST, max(0.05, eff_f_c - ESCAPE_FRONT_STOP_DIST))
                self.escape_wz_bias = 0.0
                self.escape_odom_start = odom
                self.escape_odom_yaw_start = odom[2]
                self.escape_stall_hist = [(0.0, 0.0)]
                self.escape_phase = 'move'
                self.escape_elapsed = 0.0
                self.get_logger().info(
                    f"激光脱困启动：车尾空间偏紧，平稳微进 {self.escape_target_dist*100:.1f}cm "
                    f"(前={min(f_c,9.99):.2f}m 图前={min(map_f_c,9.99):.2f}m "
                    f"后={min(r_c,9.99):.2f}m 图后={min(map_r_c,9.99):.2f}m)")
            else:
                self.get_logger().warning(
                    f"脱困自检：前后净空均不足(前={min(eff_f_c,9.99):.2f}m 后={min(eff_r_c,9.99):.2f}m)，"
                    f"跳过微移直接按原计划重试")
                self._stop_escape()
                self.retry_timer = self.create_timer(1.0, self._do_retry)
            return

        if self.escape_phase == 'move':
            twist = Twist()
            odom = self.get_odom_pose()
            if odom is None or self.escape_odom_start is None:
                self.cmd_vel_pub.publish(twist)
                self.escape_phase = 'settle'
                self.escape_elapsed = 0.0
                return
            dx = odom[0] - self.escape_odom_start[0]
            dy = odom[1] - self.escape_odom_start[1]
            along = (dx * math.cos(self.escape_odom_yaw_start) +
                     dy * math.sin(self.escape_odom_yaw_start))
            travelled = max(0.0, self.escape_dir * along)
            scan_fresh = (time.monotonic() - self.rear_scan_stamp) < 0.5
            map_pose = self.get_current_pose()
            map_r_c = (
                self._calc_map_rear_clearance(map_pose[0], map_pose[1], map_pose[2], force=True)
                if (map_pose is not None and self.escape_dir < 0) else float('inf'))
            map_f_c = (
                self._calc_map_front_clearance(
                    map_pose[0], map_pose[1], map_pose[2],
                    half_width=UNDOCK_MAP_FRONT_HALF_WIDTH,
                    min_bx_offset=UNDOCK_MAP_FRONT_BX_OFFSET)
                if (map_pose is not None and self.escape_dir > 0) else float('inf'))

            self.escape_stall_hist.append((self.escape_elapsed, travelled))
            while (len(self.escape_stall_hist) > 2 and
                   self.escape_elapsed - self.escape_stall_hist[0][0] > ESCAPE_STALL_WINDOW + 0.15):
                self.escape_stall_hist.pop(0)
            stall_ref = None
            for entry in self.escape_stall_hist:
                if (self.escape_elapsed - entry[0]) >= ESCAPE_STALL_WINDOW:
                    stall_ref = entry

            stop_reason = None
            if scan_fresh and self.escape_dir < 0 and self.rear_min_clearance < ESCAPE_REAR_STOP_DIST:
                stop_reason = f"车尾激光防撞({self.rear_min_clearance:.2f}m)"
            elif self.escape_dir < 0 and map_r_c < ESCAPE_REAR_STOP_DIST:
                stop_reason = f"车尾地图防撞({map_r_c:.2f}m)"
            elif scan_fresh and self.escape_dir > 0 and self.front_min_clearance < ESCAPE_FRONT_STOP_DIST:
                stop_reason = f"车头激光防撞({self.front_min_clearance:.2f}m)"
            elif self.escape_dir > 0 and map_f_c < ESCAPE_FRONT_STOP_DIST:
                stop_reason = f"车头地图防撞({map_f_c:.2f}m)"
            elif scan_fresh and self.escape_wz_bias != 0.0 and (
                    self.right_min_clearance < 0.025 or self.left_min_clearance < 0.025):
                stop_reason = "侧边激光防撞(<2.5cm)"
            elif stall_ref is not None and (travelled - stall_ref[1]) < ESCAPE_STALL_MIN_PROGRESS:
                stop_reason = f"脱困物理堵转停机({(travelled - stall_ref[1])*100:.1f}cm)"
            elif travelled >= self.escape_target_dist:
                stop_reason = "达到目标脱困位移"
            elif self.escape_elapsed >= ESCAPE_MAX_MOVE_SEC:
                stop_reason = "到达脱困安全时限"

            if stop_reason is not None:
                self.cmd_vel_pub.publish(Twist())
                self.get_logger().info(
                    f"激光脱困停稳（{stop_reason}，实际位移={travelled*100:.1f}cm），"
                    f"等待 {ESCAPE_POST_WAIT_SEC:.1f}s 刷新局部代价地图后重发导航")
                self.escape_phase = 'settle'
                self.escape_elapsed = 0.0
                return

            if self.escape_dir < 0:
                twist.linear.x = -ESCAPE_BACK_SPEED
            else:
                twist.linear.x = ESCAPE_FWD_SPEED
            if self.escape_wz_bias != 0.0:
                twist.angular.z = self.escape_wz_bias
            else:
                yaw_err = math.atan2(
                    math.sin(self.escape_odom_yaw_start - odom[2]),
                    math.cos(self.escape_odom_yaw_start - odom[2]))
                twist.angular.z = max(-0.15, min(0.15, 0.6 * yaw_err))
            self.cmd_vel_pub.publish(twist)
            return

        if self.escape_phase == 'settle':
            self.cmd_vel_pub.publish(Twist())
            if self.escape_elapsed >= ESCAPE_POST_WAIT_SEC:
                self._stop_escape()
                self._do_retry()
            return

    def _do_retry(self):
        if self.retry_timer is not None and not self.retry_timer.is_canceled():
            self.retry_timer.cancel()
        if not self.navigating or self.active_goal_pose is None:
            return
        self.reverse_aligned = False
        self.reverse_align_ok_count = 0
        self.reverse_elapsed = 0.0
        self.reverse_align_elapsed = 0.0
        self._nav_start_time = time.time()
        self._last_plan_pts = None
        self._last_plan_len = 0.0
        self._baseline_plan_pts = None
        self._baseline_plan_len = 0.0
        self._obstacle_plan_shift_hits = 0
        self._obstacle_jump_since = None
        self.active_goal_pose.header.stamp = self.get_clock().now().to_msg()
        self.get_logger().info(
            f"重新下发导航任务，目标=({self.active_goal_pose.pose.position.x:.2f}, "
            f"{self.active_goal_pose.pose.position.y:.2f})")
        self.navigator.goToPose(self.active_goal_pose)
        self.start_nav_monitoring()

    def check_nav_status(self):
        """检查导航状态（非阻塞, 100ms 周期）

        反馈日志节流到 1Hz: 该回调每 100ms 执行一次, 若每次都打印会形成
        10 条/秒的日志洪泛, 在车载 ARM 板上带来明显的格式化与终端 I/O 负担。
        到达/失败判定与状态上报不受节流影响, 仍按 100ms 周期执行。
        """
        # 预瞄点均位于 37~48cm 开阔区：进入 12cm 即接管做流畅原地掉头与直线倒车，不等 Nav2 末端磨蹭
        if self.reverse_goal is not None and not self.reversing and self.reverse_pre_goal is not None:
            pose_now = self.get_current_pose()
            if pose_now is not None:
                gx, gy = self.reverse_pre_goal
                pre_distance = math.hypot(pose_now[0] - gx, pose_now[1] - gy)
                # v2.9.20: 返回基站 P 收紧双边走廊 (0.015 <= y <= 0.085 且 x >= 0.34)，
                # 配合 HOME_REVERSE_PRE_Y=0.06，既严守传送带硬防线(+0.015)又杜绝y=+0.127早接管导致偏左8.5cm
                # v2.9.4: 村落(石桥村/青山村)早接管中轴对正门限收紧 0.05->0.025m(2.5cm)，
                # 避免从左侧斜桥进村刚到 gx-4.7cm 就过早接管导致初始横偏 5~6cm、倒车歪斜贴障
                # v2.9.12: 村落已正中对准中轴(|x-gx|<=2.5cm)且在预瞄点外侧开阔广场(距终<=56cm)时，
                # 早接管半径放宽 0.12->0.16m，杜绝停在距预瞄14cm外干等50s（更深村内仍保持0.12m不放宽）
                handoff_radius = 0.12
                if self.reverse_goal == POINT_HOME:
                    pre_pose_ready = (0.015 <= pose_now[1] <= 0.085 and pose_now[0] >= 0.34)
                else:
                    pre_pose_ready = (abs(pose_now[0] - gx) <= 0.025)
                    if pre_pose_ready:
                        ay = self.reverse_approach_yaw if self.reverse_approach_yaw is not None else 0.0
                        open_side = ((pose_now[1] - gy) * math.sin(ay) >= 0.0)
                        along_to_goal = (
                            (pose_now[0] - self.reverse_goal[0]) * math.cos(ay) +
                            (pose_now[1] - self.reverse_goal[1]) * math.sin(ay)
                        )
                        if open_side and along_to_goal <= 0.56:
                            handoff_radius = 0.16
                if pre_distance <= handoff_radius and pre_pose_ready:
                    self.get_logger().info(
                        f"已达开阔预瞄点附近 ({pose_now[0]:.2f},{pose_now[1]:+.2f}, 距预瞄 {pre_distance:.3f}m)，"
                        f"立即接管精摆正并直线倒车入库")
                    try:
                        self.navigator.cancelTask()
                    except Exception as e:
                        self.get_logger().warning(f"取消第一段导航异常: {e}")
                    self.start_reversing()
                    return

        if not self.navigator.isTaskComplete():
            # 获取并处理导航反馈
            feedback = self.navigator.getFeedback()
            if feedback and hasattr(feedback, 'distance_remaining'):
                self.get_logger().info(
                    f"剩余距离: {feedback.distance_remaining:.2f}米",
                    throttle_duration_sec=1.0)
            self._check_obstacle_feedback(feedback)
            return

        # 导航完成
        result = self.navigator.getResult()
        self.get_logger().info(f"导航结果: {result}")

        nav_ok = TaskResult is None or result == TaskResult.SUCCEEDED
        if not nav_ok and self.active_goal_pose is not None:
            pose_now = self.get_current_pose()
            if pose_now is not None:
                gp = self.active_goal_pose.pose.position
                active_distance = math.hypot(pose_now[0] - gp.x, pose_now[1] - gp.y)
                if active_distance <= 0.08:
                    nav_ok = True
                    self.get_logger().warning(
                        f"Nav2 任务失败，但距目标仅 {active_distance:.3f} m，按到达处理")
        if self.reverse_goal is not None:
            pose = self.get_current_pose()
            pre_ok = False
            home_right_unsafe = False
            village_lat_unsafe = False
            pre_distance = float('inf')
            pre_lateral = float('inf')
            if pose is not None and self.reverse_pre_goal is not None:
                gx, gy = self.reverse_pre_goal
                pre_distance = math.hypot(pose[0] - gx, pose[1] - gy)
                dx = pose[0] - gx
                dy = pose[1] - gy
                ay = self.reverse_approach_yaw or 0.0
                pre_lateral = abs(-dx * math.sin(ay) + dy * math.cos(ay))
                if self.reverse_goal == POINT_HOME:
                    # v2.9.17/v2.9.21: 硬门禁——仅在基站预瞄附近(<=0.30m)且偏右(y<+0.005m)靠近传送带时拒倒，
                    # 避免在富强镇(y=-0.88m)起步失败时误报“靠近传送带”
                    home_right_unsafe = (pre_distance <= 0.30 and pose[1] < 0.005)
                    pre_ok = (pre_distance <= 0.12 and
                              0.015 <= pose[1] <= 0.095 and
                              pose[0] >= 0.32)
                else:
                    # v2.9.24: 村落预瞄横向强门禁——即使 Nav2 提前报 SUCCEEDED，横偏 >6cm 也拒绝斜倒，先重对中轴
                    village_lat_unsafe = (pre_lateral > VILLAGE_PRE_MAX_LATERAL)
                    pre_ok = (pre_distance <= 0.15 and not village_lat_unsafe)
            if (nav_ok or pre_ok) and not home_right_unsafe and not village_lat_unsafe:
                if not nav_ok:
                    self.get_logger().warning(
                        f"Nav2 未报成功，但距预瞄点仅 {pre_distance:.3f} m，继续倒车流程")
                self.get_logger().info(
                    f"已到预瞄点附近（误差 {pre_distance:.3f} m），开始摆正并倒车")
                self.start_reversing()
            else:
                if home_right_unsafe and pose is not None:
                    fail_reason = (
                        f"基站预瞄偏右靠近传送带 (y={pose[1]:+.3f}m < +0.005m)，拒绝盲目倒车"
                    )
                elif village_lat_unsafe:
                    fail_reason = (
                        f"村落预瞄横向偏差过大 ({pre_lateral*100:.1f}cm > "
                        f"{VILLAGE_PRE_MAX_LATERAL*100:.0f}cm)，拒绝斜倒"
                    )
                else:
                    fail_reason = f"预瞄点误差 {pre_distance:.3f} m"
                if self._retry_navigation(
                        fail_reason, skip_escape=(nav_ok and village_lat_unsafe)):
                    return
                self.get_logger().warning(
                    f"未到达安全预瞄点（{fail_reason}），重试已用尽")
                self.reverse_goal = None
                self._finish_navigation()
                self.set_status(DEV_STATUS_IDLE, ERR_OTHER)
            return
        if nav_ok:
            self.nav_completed = True
            # 按出发时判定的任务点名称播报 (判定半径 8cm, 用目标点名称更可靠)
            if self.current_task_name == '青山村':
                self.send_voice_command(0x00, 0x05)  # 语音播报：青山村
                self.get_logger().info("语音播报：青山村")
            elif self.current_task_name == '石桥村':
                self.send_voice_command(0x00, 0x06)  # 语音播报：石桥村
                self.get_logger().info("语音播报：石桥村")
            else:
                self.get_logger().info("到达，无语音播报")
        else:
            if self._retry_navigation(str(result)):
                return
            self.get_logger().warning("导航未成功且重试已用尽，不播报到达")
        self._finish_navigation()
        # 如实上报: 导航失败时携带错误码(其他); 成功则清除错误码
        # (若当前处于故障态, set_status 不会覆盖故障状态)
        self.set_status(DEV_STATUS_IDLE, 0 if nav_ok else ERR_OTHER)

    def start_reversing(self):
        """v2.8.8: 启动自适应全闭环精倒车入库 (align -> reverse -> final_trim -> long_trim)。"""
        if self.nav_monitor_timer and not self.nav_monitor_timer.is_canceled():
            self.nav_monitor_timer.cancel()
        self.reversing = True
        self.reverse_phase = 'align'
        self.reverse_aligned = False
        self.reverse_align_ok_count = 0
        self.reverse_align_recheck_count = 0
        self.reverse_align_stall_yaw = None
        self.reverse_align_stall_ticks = 0
        self.reverse_align_boost = 0.0
        self.reverse_align_stalled = False
        self.reverse_align_prev_err = None
        self.reverse_align_pause_ticks = 0
        self.reverse_trim_elapsed = 0.0
        self.reverse_trim_settle_ticks = 0
        self.reverse_trim_active = False
        self.reverse_trim_ok_count = 0
        self.reverse_trim_odom_target_yaw = 0.0
        self.reverse_trim_stall_yaw = None
        self.reverse_trim_stall_ticks = 0
        self.reverse_trim_boost = 0.0
        self.reverse_post_long_trimmed = False
        self.reverse_vel_est = 0.0
        self.reverse_travel_hist = []
        self.reverse_stall_ticks = 0
        self.reverse_speed_boost = 0.0
        self.reverse_stall_hist = []
        self.reverse_long_settle_ticks = 0
        self.reverse_long_active = False
        self.reverse_long_elapsed = 0.0
        self.reverse_long_dir = 0
        self.reverse_long_init_err = 0.0
        self.reverse_long_odom_start = None
        self.reverse_long_vel_est = 0.0
        self.reverse_long_hist = []
        self.reverse_long_stall_ticks = 0
        self.reverse_long_boost = 0.0
        self.reverse_long_done_ticks = 0
        self.reverse_elapsed = 0.0
        self.reverse_align_elapsed = 0.0
        self.reverse_lat0 = 0.0
        self.front_min_clearance = float('inf')
        self.rear_min_clearance = float('inf')
        self.right_min_clearance = float('inf')
        self.left_min_clearance = float('inf')
        self.rear_scan_stamp = 0.0
        odom = self.get_odom_pose()
        map_pose = self.get_current_pose()
        if odom is None:
            self.get_logger().error("odom_combined 不可用，无法倒车")
            self._stop_reverse()
            self.set_status(DEV_STATUS_IDLE, ERR_OTHER)
            return
        approach_yaw = self.reverse_approach_yaw
        # v2.8: 用 map 实时朝向差换算 odom 目标角，彻底消除往返后 odom 航向漂移
        if approach_yaw is not None and map_pose is not None:
            yaw_diff = math.atan2(math.sin(approach_yaw - map_pose[2]),
                                  math.cos(approach_yaw - map_pose[2]))
            self.reverse_odom_target_yaw = math.atan2(
                math.sin(odom[2] + yaw_diff),
                math.cos(odom[2] + yaw_diff))
        else:
            self.reverse_odom_target_yaw = approach_yaw if approach_yaw is not None else odom[2]

        if map_pose is not None and self.reverse_goal is not None:
            ay = approach_yaw if approach_yaw is not None else 0.0
            along_dist = ((map_pose[0] - self.reverse_goal[0]) * math.cos(ay) +
                          (map_pose[1] - self.reverse_goal[1]) * math.sin(ay))
            distance = max(0.0, min(0.60, along_dist))
        else:
            if self.current_task_name == '石桥村':
                distance = SHIQIAO_REVERSE_PRE_OFFSET
            elif self.current_task_name == '青山村':
                distance = QINGSHAN_REVERSE_PRE_OFFSET
            else:
                distance = self.home_reverse_pre_offset

        self.reverse_target_distance = distance
        self.reverse_start_pose = map_pose
        map_yaw_deg = math.degrees(map_pose[2]) if map_pose is not None else float('nan')
        self.get_logger().info(
            f"开始精摆正并直线倒车：当前map=({map_pose[0]:.3f},{map_pose[1]:.3f},yaw={map_yaw_deg:.1f}deg) "
            f"odom目标角={math.degrees(self.reverse_odom_target_yaw):.1f}deg "
            f"目标倒车距离={self.reverse_target_distance:.3f}m"
            if map_pose is not None else
            f"开始精摆正并直线倒车：odom目标角={self.reverse_odom_target_yaw:.3f}rad "
            f"目标倒车距离={self.reverse_target_distance:.3f}m")
        if self.reverse_timer is None or self.reverse_timer.is_canceled():
            self.reverse_timer = self.create_timer(0.05, self.reverse_control)

    def _stop_reverse(self):
        """停止倒车并持续发送零速度。"""
        if self.cmd_vel_pub is not None:
            self.cmd_vel_pub.publish(Twist())
        if self.reverse_timer and not self.reverse_timer.is_canceled():
            self.reverse_timer.cancel()
        self.reversing = False
        self.reverse_phase = 'idle'
        self.reverse_aligned = False
        self.reverse_align_ok_count = 0
        self.reverse_align_recheck_count = 0
        self.reverse_align_stall_yaw = None
        self.reverse_align_stall_ticks = 0
        self.reverse_align_boost = 0.0
        self.reverse_align_stalled = False
        self.reverse_align_prev_err = None
        self.reverse_align_pause_ticks = 0
        self.reverse_trim_elapsed = 0.0
        self.reverse_trim_settle_ticks = 0
        self.reverse_trim_active = False
        self.reverse_trim_ok_count = 0
        self.reverse_trim_odom_target_yaw = 0.0
        self.reverse_trim_stall_yaw = None
        self.reverse_trim_stall_ticks = 0
        self.reverse_trim_boost = 0.0
        self.reverse_post_long_trimmed = False
        self.reverse_vel_est = 0.0
        self.reverse_travel_hist = []
        self.reverse_stall_ticks = 0
        self.reverse_speed_boost = 0.0
        self.reverse_stall_hist = []
        self.reverse_long_settle_ticks = 0
        self.reverse_long_active = False
        self.reverse_long_elapsed = 0.0
        self.reverse_long_dir = 0
        self.reverse_long_init_err = 0.0
        self.reverse_long_odom_start = None
        self.reverse_long_vel_est = 0.0
        self.reverse_long_hist = []
        self.reverse_long_stall_ticks = 0
        self.reverse_long_boost = 0.0
        self.reverse_long_done_ticks = 0
        self.reverse_line_yaw = None
        self.reverse_odom_start = None
        self.reverse_odom_yaw_start = 0.0
        self.reverse_odom_target_yaw = 0.0
        self.reverse_target_distance = 0.0

    def _complete_reverse_arrival(self):
        """倒车入库收尾：停稳、播报到达语音并切回待机。"""
        self._stop_reverse()
        self.nav_completed = True
        if self.current_task_name == '青山村':
            self.send_voice_command(0x00, 0x05)
        elif self.current_task_name == '石桥村':
            self.send_voice_command(0x00, 0x06)
        self.reverse_goal = None
        self._finish_navigation()
        self.set_status(DEV_STATUS_IDLE, 0)

    def _enter_long_trim(self):
        """进入阶段 3b：停稳后双向纵向闭环微调（仅在偏深/偏浅 >1.2cm 时自适应轻修）。"""
        self.reverse_phase = 'long_trim'
        self.reverse_long_settle_ticks = 0
        self.reverse_long_active = False
        self.reverse_long_elapsed = 0.0
        self.reverse_long_dir = 0
        self.reverse_long_init_err = 0.0
        self.reverse_long_odom_start = None
        self.reverse_long_vel_est = 0.0
        self.reverse_long_hist = []
        self.reverse_long_stall_ticks = 0
        self.reverse_long_boost = 0.0
        self.reverse_long_done_ticks = 0

    def reverse_control(self):
        """v2.8.8 自适应闭环精倒车：align(0.22起转+2.5°摆正) -> reverse(比例减速+速度自适应预测刹停) -> final_trim(<=1.7°精摆直) -> long_trim(双向纵向闭环微调至<=1cm)。"""
        if not self.reversing or self.reverse_goal is None:
            return
        twist = Twist()
        odom = self.get_odom_pose()
        if odom is None:
            self.cmd_vel_pub.publish(twist)
            return

        scan_fresh = (time.monotonic() - self.rear_scan_stamp) < 0.5
        ay = self.reverse_approach_yaw if self.reverse_approach_yaw is not None else 0.0

        # -------- 阶段 1：开阔区原地精摆正 + 0.30s 停稳 AMCL 复核 --------
        if self.reverse_phase == 'align':
            self.reverse_align_elapsed += 0.05
            err = math.atan2(math.sin(self.reverse_odom_target_yaw - odom[2]),
                             math.cos(self.reverse_odom_target_yaw - odom[2]))
            if abs(err) <= REVERSE_ALIGN_TOL or self.reverse_align_elapsed >= 12.0:
                self.reverse_align_stall_yaw = None
                self.reverse_align_stall_ticks = 0
                self.reverse_align_boost = 0.0
                self.reverse_align_stalled = False
                self.reverse_align_prev_err = None
                self.reverse_align_pause_ticks = 0
                if self.reverse_align_elapsed >= 12.0:
                    self.get_logger().warning(
                        f"摆正超时(12s, 残余误差={math.degrees(err):.1f}deg)，按当前朝向进入直线倒车")
                    self.reverse_align_ok_count = REVERSE_ALIGN_SETTLE_TICKS
                else:
                    self.reverse_align_ok_count += 1
                twist.angular.z = 0.0
                if self.reverse_align_ok_count >= REVERSE_ALIGN_SETTLE_TICKS:
                    map_now = self.get_current_pose()
                    if (self.reverse_align_recheck_count < 2 and
                            self.reverse_align_elapsed < 10.0 and
                            map_now is not None and
                            self.reverse_approach_yaw is not None):
                        map_yaw_err = math.atan2(
                            math.sin(ay - map_now[2]),
                            math.cos(ay - map_now[2]))
                        if REVERSE_RECHECK_MIN < abs(map_yaw_err) <= REVERSE_RECHECK_MAX:
                            self.reverse_align_recheck_count += 1
                            self.reverse_align_ok_count = 0
                            self.reverse_align_stall_yaw = None
                            self.reverse_align_stall_ticks = 0
                            self.reverse_align_boost = 0.0
                            self.reverse_align_stalled = False
                            self.reverse_align_prev_err = None
                            self.reverse_align_pause_ticks = 0
                            self.reverse_odom_target_yaw = math.atan2(
                                math.sin(odom[2] + map_yaw_err),
                                math.cos(odom[2] + map_yaw_err))
                            self.get_logger().info(
                                f"摆正停稳后 AMCL 航向复核偏差 {math.degrees(map_yaw_err):+.1f}deg "
                                f"(第{self.reverse_align_recheck_count}次)，精调至 "
                                f"odom目标角={math.degrees(self.reverse_odom_target_yaw):.1f}deg")
                            self.cmd_vel_pub.publish(twist)
                            return
                    self.reverse_odom_start = odom
                    self.reverse_odom_yaw_start = odom[2]
                    self.reverse_aligned = True
                    self.reverse_phase = 'reverse'
                    self.reverse_elapsed = 0.0
                    self.reverse_vel_est = 0.0
                    self.reverse_travel_hist = [(0.0, 0.0)]
                    self.reverse_stall_ticks = 0
                    self.reverse_speed_boost = 0.0
                    # 停稳后用最新收敛的 map 位姿刷新精确纵向倒车距离与相对目标中轴线的初始横向偏移
                    if map_now is not None and self.reverse_goal is not None:
                        along_dist = ((map_now[0] - self.reverse_goal[0]) * math.cos(ay) +
                                      (map_now[1] - self.reverse_goal[1]) * math.sin(ay))
                        self.reverse_target_distance = max(0.0, min(0.60, along_dist))
                        tx_line = self.reverse_goal[0]
                        ty_line = (HOME_CENTERLINE_Y if self.reverse_goal == POINT_HOME
                                   else self.reverse_goal[1])
                        self.reverse_lat0 = (-(map_now[0] - tx_line) * math.sin(ay) +
                                             (map_now[1] - ty_line) * math.cos(ay))
                        map_yaw_deg = math.degrees(map_now[2])
                    else:
                        self.reverse_lat0 = 0.0
                        map_yaw_deg = float('nan')
                    self.get_logger().info(
                        f"车头已稳定摆正 odom_yaw={math.degrees(odom[2]):.1f}deg "
                        f"map_yaw={map_yaw_deg:.1f}deg (用时{self.reverse_align_elapsed:.1f}s)，"
                        f"倒车距离={self.reverse_target_distance:.3f}m "
                        f"初始中轴横向偏移={self.reverse_lat0:+.3f}m，开始闭环倒车")
            else:
                self.reverse_align_ok_count = 0
                # v2.9.22: 主动平滑减速 + 跨零 0.25s 停稳消积分 + 仅真卡滞才温和补推（不做惯性预测断电）
                # 1) 检测跨零过冲（避开 ±180° 跳变）：先停稳 0.25s 让车体与 STM32 PID 积分清零，彻底杜绝来回拉锯
                if (self.reverse_align_prev_err is not None and
                        abs(self.reverse_align_prev_err) < 1.0 and abs(err) < 1.0 and
                        (self.reverse_align_prev_err * err) < 0.0):
                    self.reverse_align_pause_ticks = 5
                    self.reverse_align_stalled = False
                    self.reverse_align_boost = 0.0
                    self.reverse_align_stall_yaw = None
                    self.reverse_align_stall_ticks = 0
                self.reverse_align_prev_err = err
                if self.reverse_align_pause_ticks > 0:
                    self.reverse_align_pause_ticks -= 1
                    twist.angular.z = 0.0
                    self.cmd_vel_pub.publish(twist)
                    return

                # 2) 检测是否真正卡停（连续 0.25s 转角 <0.7°）：转动中绝不强顶 min_w，让 STM32 主动平滑减速
                if self.reverse_align_stall_yaw is None:
                    self.reverse_align_stall_yaw = odom[2]
                    self.reverse_align_stall_ticks = 0
                else:
                    dyaw_prog = abs(math.atan2(
                        math.sin(odom[2] - self.reverse_align_stall_yaw),
                        math.cos(odom[2] - self.reverse_align_stall_yaw)))
                    if dyaw_prog >= 0.012:
                        # 仅当转动较快(>=2.3°/0.1s)或本未卡滞时清零补推回归平滑减速；
                        # 若刚破高静摩擦缓慢蠕动，则保持温和补推(<=0.38)一次滑入 ±2.5°，避免反复停-启耗时
                        if (not self.reverse_align_stalled) or (
                                dyaw_prog >= 0.040 and self.reverse_align_stall_ticks <= 2):
                            self.reverse_align_stalled = False
                            self.reverse_align_boost = 0.0
                        self.reverse_align_stall_yaw = odom[2]
                        self.reverse_align_stall_ticks = 0
                    else:
                        self.reverse_align_stall_ticks += 1
                        if self.reverse_align_stall_ticks >= 5:
                            if not self.reverse_align_stalled:
                                self.reverse_align_stalled = True
                                self.reverse_align_boost = 0.0
                            else:
                                self.reverse_align_boost = min(0.14, self.reverse_align_boost + 0.04)
                            self.reverse_align_stall_ticks = 0

                raw_w = max(-0.70, min(0.70, 1.2 * err))
                if self.reverse_align_stalled:
                    min_w = min(0.38, 0.24 + self.reverse_align_boost)
                    if abs(raw_w) < min_w:
                        raw_w = math.copysign(min_w, err)
                twist.angular.z = raw_w
            self.cmd_vel_pub.publish(twist)
            return

        # -------- 阶段 3a：到点后单次收尾判定（停稳 0.45s 后二选一，绝不 T1->long_trim->T2 连切触发 STM32 积分残留互窜） --------
        if self.reverse_phase == 'final_trim':
            if not self.reverse_trim_active:
                self.reverse_trim_settle_ticks += 1
                self.cmd_vel_pub.publish(twist)
                if self.reverse_trim_settle_ticks < 9:
                    return
                map_now = self.get_current_pose()
                if map_now is None or self.reverse_approach_yaw is None:
                    self._complete_reverse_arrival()
                    return
                map_yaw_err = math.atan2(
                    math.sin(ay - map_now[2]),
                    math.cos(ay - map_now[2]))
                if (abs(map_yaw_err) <= REVERSE_FINAL_TRIM_START or
                        abs(map_yaw_err) > REVERSE_FINAL_TRIM_MAX_ERR):
                    # 未做原地旋转（STM32 无旋转积分残留）：仅在纵偏确实 >2.5cm 时才做单次纯直进微调，否则 0 耗时直接到位
                    self._enter_long_trim()
                    self.reverse_long_settle_ticks = 5
                    return
                side_clear = min(self.rear_min_clearance, self.left_min_clearance,
                                 self.right_min_clearance)
                if scan_fresh and side_clear < REVERSE_FINAL_TRIM_MIN_CLEAR:
                    self.get_logger().info(
                        f"收尾精摆直跳过：侧/后净空 {side_clear:.3f}m "
                        f"(<{REVERSE_FINAL_TRIM_MIN_CLEAR:.2f}m)，保持安全停位")
                    self._complete_reverse_arrival()
                    return
                # 起步用 AMCL 偏差换算一次 odom 目标角，旋转全程走连续无滞后的 odom_yaw 闭环
                self.reverse_trim_odom_target_yaw = math.atan2(
                    math.sin(odom[2] + map_yaw_err),
                    math.cos(odom[2] + map_yaw_err))
                self.reverse_trim_active = True
                self.reverse_trim_elapsed = 0.0
                self.reverse_trim_ok_count = 0
                self.reverse_trim_stall_yaw = None
                self.reverse_trim_stall_ticks = 0
                self.reverse_trim_boost = 0.0
                self.get_logger().info(
                    f"启动到点单次收尾精摆直：AMCL航向偏差={math.degrees(map_yaw_err):+.1f}deg "
                    f"(odom目标角={math.degrees(self.reverse_trim_odom_target_yaw):.1f}deg)")
                return

            self.reverse_trim_elapsed += 0.05
            side_clear = min(self.rear_min_clearance, self.left_min_clearance,
                             self.right_min_clearance)
            if scan_fresh and side_clear < REVERSE_FINAL_TRIM_MIN_CLEAR:
                self.get_logger().warning(
                    f"收尾精摆直中侧/后净空偏紧 ({side_clear:.3f}m)，立即平稳停车")
                self._complete_reverse_arrival()
                return
            odom_yaw_err = math.atan2(
                math.sin(self.reverse_trim_odom_target_yaw - odom[2]),
                math.cos(self.reverse_trim_odom_target_yaw - odom[2]))
            if (abs(odom_yaw_err) <= REVERSE_FINAL_TRIM_TOL or
                    self.reverse_trim_elapsed >= REVERSE_FINAL_TRIM_TIMEOUT):
                self.reverse_trim_stall_yaw = None
                self.reverse_trim_stall_ticks = 0
                self.reverse_trim_boost = 0.0
                self.cmd_vel_pub.publish(twist)
                if self.reverse_trim_elapsed >= REVERSE_FINAL_TRIM_TIMEOUT:
                    self.reverse_trim_ok_count = 2
                else:
                    self.reverse_trim_ok_count += 1
                if self.reverse_trim_ok_count >= 2:
                    map_now = self.get_current_pose()
                    amcl_str = ""
                    if map_now is not None and self.reverse_approach_yaw is not None:
                        amcl_err = math.atan2(
                            math.sin(ay - map_now[2]),
                            math.cos(ay - map_now[2]))
                        amcl_str = f" AMCL={math.degrees(amcl_err):+.1f}deg"
                    self.get_logger().info(
                        f"到点单次收尾精摆直完成，残余航向偏差={math.degrees(odom_yaw_err):+.1f}deg"
                        f"{amcl_str}，用时={self.reverse_trim_elapsed:.1f}s")
                    # v2.9.10: 摆直完成直接结束，绝不紧接启动 long_trim（杜绝 STM32 旋转积分残留引发单轮先动甩偏 6°~17°）
                    self._complete_reverse_arrival()
                return
            self.reverse_trim_ok_count = 0
            if self.reverse_trim_stall_yaw is None:
                self.reverse_trim_stall_yaw = odom[2]
                self.reverse_trim_stall_ticks = 0
            else:
                dyaw_prog = abs(math.atan2(
                    math.sin(odom[2] - self.reverse_trim_stall_yaw),
                    math.cos(odom[2] - self.reverse_trim_stall_yaw)))
                if dyaw_prog >= 0.012:
                    self.reverse_trim_stall_yaw = odom[2]
                    self.reverse_trim_stall_ticks = 0
                    self.reverse_trim_boost = 0.0
                else:
                    self.reverse_trim_stall_ticks += 1
                    if self.reverse_trim_stall_ticks >= 5:
                        self.reverse_trim_boost = min(0.12, self.reverse_trim_boost + 0.04)
                        self.reverse_trim_stall_ticks = 0
            raw_w = max(-0.36, min(0.36, 1.8 * odom_yaw_err))
            min_trim_w = min(0.36, 0.24 + self.reverse_trim_boost)
            if abs(raw_w) < min_trim_w:
                raw_w = math.copysign(min_trim_w, odom_yaw_err)
            twist.angular.z = raw_w
            self.cmd_vel_pub.publish(twist)
            return

        # -------- 阶段 3b：停稳后双向纵向闭环微调（仅偏深/偏浅 >1.2cm 且激光安全时自适应修回） --------
        if self.reverse_phase == 'long_trim':
            if not self.reverse_long_active:
                self.reverse_long_settle_ticks += 1
                self.cmd_vel_pub.publish(twist)
                if self.reverse_long_settle_ticks < 5:
                    return
                map_now = self.get_current_pose()
                if map_now is None or self.reverse_goal is None:
                    self._complete_reverse_arrival()
                    return
                err_along = ((map_now[0] - self.reverse_goal[0]) * math.cos(ay) +
                             (map_now[1] - self.reverse_goal[1]) * math.sin(ay))
                if (abs(err_along) <= REVERSE_LONG_TRIM_START or
                        abs(err_along) > REVERSE_LONG_TRIM_MAX_ERR):
                    self._complete_reverse_arrival()
                    return
                # err_along < 0 表示倒偏深 -> 需向前 (+1)；err_along > 0 表示倒偏浅 -> 需向后 (-1)
                trim_dir = 1 if err_along < 0.0 else -1
                if scan_fresh:
                    if trim_dir > 0 and self.front_min_clearance < REVERSE_LONG_TRIM_FRONT_STOP:
                        self.get_logger().info(
                            f"纵向微进跳过：车头净空 {self.front_min_clearance:.3f}m "
                            f"(<{REVERSE_LONG_TRIM_FRONT_STOP:.2f}m)，保持安全停位")
                        self._complete_reverse_arrival()
                        return
                    if trim_dir < 0 and self.rear_min_clearance < REVERSE_REAR_STOP_DIST:
                        self.get_logger().info(
                            f"纵向微退跳过：车尾净空 {self.rear_min_clearance:.3f}m "
                            f"(<{REVERSE_REAR_STOP_DIST:.2f}m)，保持安全停位")
                        self._complete_reverse_arrival()
                        return
                    if (self.reverse_goal == POINT_HOME and
                            self.right_min_clearance < REVERSE_RIGHT_STOP_DIST):
                        self.get_logger().info(
                            f"纵向微调跳过：基站右侧净空 {self.right_min_clearance:.3f}m 偏紧")
                        self._complete_reverse_arrival()
                        return
                if trim_dir < 0:
                    map_rear_clr = self._calc_map_rear_clearance(
                        map_now[0], map_now[1], map_now[2])
                    if map_rear_clr < REVERSE_MAP_REAR_STOP_DIST:
                        self.get_logger().info(
                            f"纵向微退跳过：车尾距地图静态障碍仅 {map_rear_clr:.3f}m "
                            f"(<{REVERSE_MAP_REAR_STOP_DIST:.2f}m)，保持安全停位")
                        self._complete_reverse_arrival()
                        return
                self.reverse_long_active = True
                self.reverse_long_elapsed = 0.0
                self.reverse_long_dir = trim_dir
                self.reverse_long_init_err = err_along
                self.reverse_long_odom_start = odom
                self.reverse_long_vel_est = 0.0
                self.reverse_long_hist = [(0.0, 0.0)]
                self.reverse_long_stall_ticks = 0
                self.reverse_long_boost = 0.0
                self.reverse_long_done_ticks = 0
                dir_txt = "微进拉回" if trim_dir > 0 else "微退补齐"
                self.get_logger().info(
                    f"启动双向纵向闭环{dir_txt}：AMCL纵向偏差={err_along*100:+.1f}cm")
                return

            if self.reverse_long_done_ticks > 0:
                self.reverse_long_done_ticks += 1
                self.cmd_vel_pub.publish(twist)
                if self.reverse_long_done_ticks >= 4:
                    # v2.9.10: 纯直进微调完成直接结束，绝不紧接二次旋转（杜绝 STM32 前进积分残留把车往前硬拖 3~7cm）
                    self._complete_reverse_arrival()
                return

            self.reverse_long_elapsed += 0.05
            if scan_fresh:
                if self.reverse_long_dir > 0 and self.front_min_clearance < REVERSE_LONG_TRIM_FRONT_STOP:
                    self.get_logger().warning(
                        f"纵向微进触发车头激光防撞 ({self.front_min_clearance:.3f}m)，立即平稳停车")
                    self._complete_reverse_arrival()
                    return
                if self.reverse_long_dir < 0 and self.rear_min_clearance < REVERSE_REAR_STOP_DIST:
                    self.get_logger().warning(
                        f"纵向微退触发车尾激光防撞 ({self.rear_min_clearance:.3f}m)，立即平稳停车")
                    self._complete_reverse_arrival()
                    return
                if (self.reverse_goal == POINT_HOME and
                        self.right_min_clearance < REVERSE_RIGHT_STOP_DIST):
                    self.get_logger().warning(
                        f"纵向微调触发基站右侧防撞 ({self.right_min_clearance:.3f}m)，立即平稳停车")
                    self._complete_reverse_arrival()
                    return

            if self.reverse_long_odom_start is None:
                self._complete_reverse_arrival()
                return
            ldx = odom[0] - self.reverse_long_odom_start[0]
            ldy = odom[1] - self.reverse_long_odom_start[1]
            l_yaw0 = self.reverse_long_odom_start[2]
            signed_along = ldx * math.cos(l_yaw0) + ldy * math.sin(l_yaw0)
            along_moved = max(0.0, self.reverse_long_dir * signed_along)
            self.reverse_long_hist.append((self.reverse_long_elapsed, along_moved))
            if len(self.reverse_long_hist) > 5:
                self.reverse_long_hist.pop(0)
            if len(self.reverse_long_hist) >= 2:
                dt_w = self.reverse_long_hist[-1][0] - self.reverse_long_hist[0][0]
                if dt_w >= 0.09:
                    inst_v = max(
                        0.0,
                        (self.reverse_long_hist[-1][1] - self.reverse_long_hist[0][1]) / dt_w)
                    self.reverse_long_vel_est = 0.5 * inst_v + 0.5 * self.reverse_long_vel_est

            dist_to_go_odom = abs(self.reverse_long_init_err) - along_moved
            dist_to_go = dist_to_go_odom
            map_now = self.get_current_pose()
            if map_now is not None and self.reverse_long_dir < 0:
                map_rear_clr = self._calc_map_rear_clearance(
                    map_now[0], map_now[1], map_now[2])
                pred_map_clr = map_rear_clr - self.reverse_long_vel_est * REVERSE_BRAKE_LEAD_SEC
                if (map_rear_clr < REVERSE_MAP_REAR_STOP_DIST or
                        pred_map_clr < REVERSE_MAP_REAR_STOP_DIST):
                    self.get_logger().warning(
                        f"纵向微退触发地图虚拟后防撞 ({map_rear_clr:.3f}m)，立即平稳停车")
                    self._complete_reverse_arrival()
                    return
            if map_now is not None and self.reverse_goal is not None:
                map_err = ((map_now[0] - self.reverse_goal[0]) * math.cos(ay) +
                           (map_now[1] - self.reverse_goal[1]) * math.sin(ay))
                dist_to_go_map = -self.reverse_long_dir * map_err
                if abs(dist_to_go_map - dist_to_go_odom) <= 0.06:
                    dist_to_go = dist_to_go_map

            pred_to_go = dist_to_go - self.reverse_long_vel_est * REVERSE_BRAKE_LEAD_SEC
            if (pred_to_go <= REVERSE_LONG_TRIM_TOL or
                    dist_to_go <= REVERSE_LONG_TRIM_TOL or
                    along_moved >= abs(self.reverse_long_init_err) + 0.02 or
                    self.reverse_long_elapsed >= REVERSE_LONG_TRIM_TIMEOUT):
                self.cmd_vel_pub.publish(twist)
                self.get_logger().info(
                    f"双向纵向闭环微调完成，初偏={self.reverse_long_init_err*100:+.1f}cm "
                    f"位移={self.reverse_long_dir*along_moved*100:+.1f}cm "
                    f"残余={dist_to_go*100:.1f}cm v={self.reverse_long_vel_est:.3f}m/s "
                    f"用时={self.reverse_long_elapsed:.1f}s")
                self.reverse_long_done_ticks = 1
                return

            # 自适应静摩擦防卡死抬升：微移指令发出 0.15s 后若实测速度仍 <0.8cm/s，轻抬油门破静摩擦
            if self.reverse_long_elapsed >= 0.15 and self.reverse_long_vel_est < 0.008:
                self.reverse_long_stall_ticks += 1
                if self.reverse_long_stall_ticks >= 3:
                    self.reverse_long_boost = min(0.036, self.reverse_long_boost + 0.005)
                    self.reverse_long_stall_ticks = 0
            else:
                self.reverse_long_stall_ticks = 0

            # v2.9.8: 彻底解耦纵向微移与转向（wz=0.0 纯直线 + 0.054 m/s 四轮同步破静摩擦起步）：
            # 消除 0.036 m/s + ±0.18 rad/s 麦轮逆解算下内侧轮速度归零(0.004 m/s)导致单轮先动把车头拧歪 5°~8° 的问题
            v_trim = min(
                REVERSE_MAX_CREEP_SPEED,
                max(REVERSE_LONG_TRIM_BASE_SPEED, 0.85 * dist_to_go) + self.reverse_long_boost)
            twist.linear.x = self.reverse_long_dir * v_trim
            twist.angular.z = 0.0
            self.cmd_vel_pub.publish(twist)
            return

        # -------- 阶段 2：AMCL + odom 融合闭环平稳倒车（末端 12cm 专心锁航向拉直） --------
        dx = odom[0] - self.reverse_odom_start[0]
        dy = odom[1] - self.reverse_odom_start[1]
        c = math.cos(self.reverse_odom_yaw_start)
        sn = math.sin(self.reverse_odom_yaw_start)
        along = dx * c + dy * sn
        lateral_signed = -dx * sn + dy * c
        lateral = abs(lateral_signed)
        if along > 0.03:
            self.get_logger().error(
                f"里程计检测到前进方向错误 along={along:.3f}m，安全停车")
            self._stop_reverse()
            self.reverse_goal = None
            self._finish_navigation()
            self.set_status(DEV_STATUS_IDLE, ERR_OTHER)
            return
        if lateral > 0.15:
            self.get_logger().error(
                f"里程计检测到倒车横向偏离 {lateral:.3f}m，安全停车")
            self._stop_reverse()
            self.reverse_goal = None
            self._finish_navigation()
            self.set_status(DEV_STATUS_IDLE, ERR_OTHER)
            return

        travelled = max(0.0, -along)
        odom_remaining = max(0.0, self.reverse_target_distance - travelled)
        odom_lat_total = self.reverse_lat0 + lateral_signed
        odom_yaw_err = math.atan2(math.sin(self.reverse_odom_yaw_start - odom[2]),
                                  math.cos(self.reverse_odom_yaw_start - odom[2]))

        # AMCL 实时闭环融合（带跳变保护；TF 异常或跳变时自动平滑回退到 odom）
        remaining = odom_remaining
        lat_total = odom_lat_total
        yaw_err = odom_yaw_err
        map_now = self.get_current_pose()
        if map_now is not None and self.reverse_goal is not None:
            map_rem_raw = ((map_now[0] - self.reverse_goal[0]) * math.cos(ay) +
                           (map_now[1] - self.reverse_goal[1]) * math.sin(ay))
            tx_line = self.reverse_goal[0]
            ty_line = (HOME_CENTERLINE_Y if self.reverse_goal == POINT_HOME
                       else self.reverse_goal[1])
            map_lat = (-(map_now[0] - tx_line) * math.sin(ay) +
                       (map_now[1] - ty_line) * math.cos(ay))
            map_yaw_err = math.atan2(math.sin(ay - map_now[2]),
                                     math.cos(ay - map_now[2]))
            yaw_diff_check = abs(math.atan2(
                math.sin(map_yaw_err - odom_yaw_err),
                math.cos(map_yaw_err - odom_yaw_err)))
            if (abs(map_rem_raw - odom_remaining) <= 0.15 and
                    abs(map_lat - odom_lat_total) <= 0.12 and
                    yaw_diff_check <= 0.35):
                remaining = max(0.0, map_rem_raw)
                lat_total = map_lat
                yaw_err = map_yaw_err

        self.reverse_elapsed += 0.05
        # v2.8.8: 0.20s 滑动窗测实车倒车速度 (刚好覆盖 2 个 10Hz EKF 周期，无混叠抖动)
        self.reverse_travel_hist.append((self.reverse_elapsed, travelled))
        if len(self.reverse_travel_hist) > 5:
            self.reverse_travel_hist.pop(0)
        if len(self.reverse_travel_hist) >= 2:
            dt_w = self.reverse_travel_hist[-1][0] - self.reverse_travel_hist[0][0]
            if dt_w >= 0.09:
                inst_v = max(
                    0.0,
                    (self.reverse_travel_hist[-1][1] - self.reverse_travel_hist[0][1]) / dt_w)
                self.reverse_vel_est = 0.5 * inst_v + 0.5 * self.reverse_vel_est

        target_dist = self.reverse_target_distance
        # v2.8: 全点位倒车实时雷达防撞保护（触发后直接安全停车，不进入收尾旋转/微调）
        if scan_fresh and self.rear_min_clearance < REVERSE_REAR_STOP_DIST:
            self.get_logger().warning(
                f"雷达后防撞触发：车尾距后方障碍仅 {self.rear_min_clearance:.3f}m "
                f"(<{REVERSE_REAR_STOP_DIST:.2f}m)，平稳提前停车 "
                f"(已倒车 {travelled:.3f}m / 目标 {target_dist:.3f}m)")
            self._complete_reverse_arrival()
            return
        if (self.reverse_goal == POINT_HOME and scan_fresh and
                self.right_min_clearance < REVERSE_RIGHT_STOP_DIST):
            self.get_logger().warning(
                f"基站右侧雷达防撞触发：车右侧距传送带/栏杆仅 {self.right_min_clearance:.3f}m "
                f"(<{REVERSE_RIGHT_STOP_DIST:.3f}m)，立即平稳停车防蹭柱子 "
                f"(已倒车 {travelled:.3f}m / 目标 {target_dist:.3f}m)")
            self._complete_reverse_arrival()
            return
        # v2.9.1: 静态地图(/map)虚拟后防撞墙（弥补车尾雷达 60° 硬件盲区，带实测车速预测刹停）
        map_rear_clear = (
            self._calc_map_rear_clearance(map_now[0], map_now[1], map_now[2])
            if map_now is not None else float('inf'))
        pred_map_rear = map_rear_clear - self.reverse_vel_est * REVERSE_BRAKE_LEAD_SEC
        if (map_rear_clear < REVERSE_MAP_REAR_STOP_DIST or
                pred_map_rear < REVERSE_MAP_REAR_STOP_DIST):
            self.get_logger().warning(
                f"地图虚拟后防撞触发：车尾距地图静态障碍仅 {map_rear_clear:.3f}m "
                f"(预测 {pred_map_rear:.3f}m < {REVERSE_MAP_REAR_STOP_DIST:.2f}m)，"
                f"平稳提前停车防撞盲区障碍 (已倒车 {travelled:.3f}m / 目标 {target_dist:.3f}m)")
            self._complete_reverse_arrival()
            return
        # v2.8.8: 基于实测车速的动态预测刹停 s_stop = remaining - v_meas * T_lag
        pred_remaining = remaining - self.reverse_vel_est * REVERSE_BRAKE_LEAD_SEC
        if (pred_remaining <= REVERSE_STOP_MARGIN or
                remaining <= REVERSE_STOP_MARGIN or
                travelled >= target_dist + 0.10 or
                self.reverse_elapsed >= 12.0):
            self.cmd_vel_pub.publish(twist)
            self.get_logger().info(
                f"闭环直线倒车到位，目标距离={target_dist:.3f}m "
                f"实际位移={travelled:.3f}m 实测末速={self.reverse_vel_est:.3f}m/s "
                f"剩余={remaining*100:.1f}cm 中轴横偏={lat_total:+.3f}m "
                f"航向偏差={math.degrees(yaw_err):+.1f}deg 用时={self.reverse_elapsed:.1f}s")
            self.reverse_phase = 'final_trim'
            self.reverse_trim_elapsed = 0.0
            self.reverse_trim_settle_ticks = 0
            self.reverse_trim_active = False
            self.reverse_trim_ok_count = 0
            self.reverse_trim_stall_yaw = None
            self.reverse_trim_stall_ticks = 0
            self.reverse_trim_boost = 0.0
            self.reverse_post_long_trimmed = False
            return

        if abs(yaw_err) > 0.35:
            twist.linear.x = 0.0
            twist.angular.z = max(-0.30, min(0.30, 0.9 * yaw_err))
            self.reverse_stall_hist.clear()
        else:
            # v2.8.8 + v2.9.1: 末端 18cm（含逼近地图虚拟后防撞墙前 18cm）连续比例减速 + 防卡死自适应油门
            speed_rem = remaining
            if math.isfinite(map_rear_clear):
                speed_rem = min(
                    remaining, max(0.0, map_rear_clear - REVERSE_MAP_REAR_STOP_DIST))
            if speed_rem > REVERSE_DECEL_DIST:
                speed = REVERSE_CRUISE_SPEED
                self.reverse_stall_ticks = 0
            else:
                if (self.reverse_elapsed >= 0.30 and speed_rem > 0.015 and
                        self.reverse_vel_est < 0.012):
                    self.reverse_stall_ticks += 1
                    if self.reverse_stall_ticks >= 3:
                        self.reverse_speed_boost = min(0.036, self.reverse_speed_boost + 0.005)
                        self.reverse_stall_ticks = 0
                else:
                    self.reverse_stall_ticks = 0
                ramp_v = 0.55 * speed_rem
                creep_floor = min(
                    REVERSE_MAX_CREEP_SPEED,
                    REVERSE_BASE_CREEP_SPEED + self.reverse_speed_boost)
                speed = min(REVERSE_CRUISE_SPEED, max(creep_floor, ramp_v))
            if speed_rem > REVERSE_STRAIGHT_DIST:
                # 前半段：目标蟹行角上限 ±11°(0.19rad) 平稳拉回中轴（3.0 斜率兼顾 3~6cm 中小横偏收敛）
                lat_ctrl = max(-0.10, min(0.10, lat_total))
                desired_yaw_offset = max(-0.19, min(0.19, 3.0 * lat_ctrl))
                head_err = math.atan2(
                    math.sin(yaw_err + desired_yaw_offset),
                    math.cos(yaw_err + desired_yaw_offset))
                wz_cmd = 2.2 * head_err
            else:
                # 末端 12cm：横向纠偏归零，专心锁死目标航向把车头提前拉直
                head_err = yaw_err
                wz_cmd = 2.4 * yaw_err
            # 麦轮转向死区补偿：偏差 >2.0° 时保证有效转向力矩，避免低速段拉不回直线
            if abs(head_err) > 0.035 and abs(wz_cmd) < 0.18:
                wz_cmd = math.copysign(0.18, head_err)
            twist.linear.x = -speed if abs(yaw_err) < 0.24 else -0.05
            twist.angular.z = max(-0.30, min(0.30, wz_cmd))

            # v2.9.1: 物理堵转/打滑即停保护（防范悬空机械爪或未建图盲区障碍被硬推）
            if abs(twist.linear.x) >= REVERSE_STALL_MIN_SPEED:
                map_along_now = None
                if map_now is not None and self.reverse_start_pose is not None:
                    map_along_now = -(
                        (map_now[0] - self.reverse_start_pose[0]) * math.cos(ay) +
                        (map_now[1] - self.reverse_start_pose[1]) * math.sin(ay))
                self.reverse_stall_hist.append(
                    (self.reverse_elapsed, travelled, map_along_now))
                while (len(self.reverse_stall_hist) > 2 and
                       self.reverse_elapsed - self.reverse_stall_hist[0][0] >
                       REVERSE_STALL_SLIP_WINDOW + 0.15):
                    self.reverse_stall_hist.pop(0)
                hard_ref = None
                slip_ref = None
                for entry in self.reverse_stall_hist:
                    dt_e = self.reverse_elapsed - entry[0]
                    if dt_e >= REVERSE_STALL_HARD_WINDOW:
                        hard_ref = entry
                    if dt_e >= REVERSE_STALL_SLIP_WINDOW:
                        slip_ref = entry
                if (hard_ref is not None and
                        (travelled - hard_ref[1]) < REVERSE_STALL_MIN_PROGRESS):
                    self.get_logger().warning(
                        f"倒车物理硬堵转保护触发：{self.reverse_elapsed - hard_ref[0]:.1f}s "
                        f"强倒车指令({abs(twist.linear.x):.3f}m/s)下里程计位移仅 "
                        f"{(travelled - hard_ref[1])*100:.1f}cm，判定车尾/车斗顶到盲区障碍，立即安全停机")
                    self._complete_reverse_arrival()
                    return
                if (slip_ref is not None and map_along_now is not None and
                        slip_ref[2] is not None and
                        (map_along_now - slip_ref[2]) < REVERSE_STALL_MIN_PROGRESS):
                    self.get_logger().warning(
                        f"倒车打滑堵转保护触发：{self.reverse_elapsed - slip_ref[0]:.1f}s "
                        f"强倒车指令下AMCL位移仅 {(map_along_now - slip_ref[2])*100:.1f}cm "
                        f"(里程计{(travelled - slip_ref[1])*100:.1f}cm)，判定顶到盲区障碍打滑，立即安全停机")
                    self._complete_reverse_arrival()
                    return
            else:
                self.reverse_stall_hist.clear()
        self.cmd_vel_pub.publish(twist)

    def _finish_navigation(self):
        """导航收尾：停止状态监控与位置发布"""
        if self.nav_monitor_timer and not self.nav_monitor_timer.is_canceled():
            self.nav_monitor_timer.cancel()
            self.get_logger().info("停止导航状态监控")
        # 到达位姿记录：用于核对停车偏差（仅成功到达时打）
        if self.nav_completed and self.nav_goal is not None:
            if self.cmd_vel_pub is not None:
                self.cmd_vel_pub.publish(Twist())
            pose = self.get_current_pose()
            if pose is not None:
                gx, gy = self.nav_goal
                self.get_logger().info(
                    f"到达记录 目标=({gx:.2f},{gy:.2f}) 实际=({pose[0]:.3f},{pose[1]:.3f}) "
                    f"偏差=({pose[0]-gx:+.3f},{pose[1]-gy:+.3f}) "
                    f"距离={math.hypot(pose[0]-gx, pose[1]-gy):.3f}m "
                    f"yaw={math.degrees(pose[2]):.1f}deg")
            self._announce_arrival_m07(pose, self.nav_goal)
        self.nav_completed = False
        if self.retry_timer is not None and not self.retry_timer.is_canceled():
            self.retry_timer.cancel()
        if self.escaping:
            self._stop_escape()
        if self.undocking:
            self._stop_undock()
        self.active_goal_pose = None
        self.nav_retry_count = 0
        self.reverse_goal = None
        self.reverse_approach_yaw = None
        self.reverse_pre_goal = None
        self.reverse_odom_start = None
        self.reverse_odom_yaw_start = 0.0
        self.reverse_odom_target_yaw = 0.0
        self.reverse_target_distance = 0.0
        self.reverse_align_elapsed = 0.0
        self.reverse_phase = 'idle'
        self.reverse_align_recheck_count = 0
        self.reverse_align_stall_yaw = None
        self.reverse_align_stall_ticks = 0
        self.reverse_align_boost = 0.0
        self.reverse_align_stalled = False
        self.reverse_align_prev_err = None
        self.reverse_align_pause_ticks = 0
        self.reverse_trim_elapsed = 0.0
        self.reverse_trim_settle_ticks = 0
        self.reverse_trim_active = False
        self.reverse_trim_ok_count = 0
        self.reverse_trim_odom_target_yaw = 0.0
        self.reverse_trim_stall_yaw = None
        self.reverse_trim_stall_ticks = 0
        self.reverse_trim_boost = 0.0
        self.reverse_post_long_trimmed = False
        self._nav_session_id += 1
        self._obstacle_pausing = False
        self._last_plan_pts = None
        self._last_plan_len = 0.0
        self._baseline_plan_pts = None
        self._baseline_plan_len = 0.0
        self._obstacle_plan_shift_hits = 0
        self._obstacle_jump_since = None
        self._nav_min_dist_remaining = None
        self._nav_last_recoveries = 0
        self.stop_tf_publishing()
        self.navigating = False

    def cancel_navigation(self):
        """取消当前导航任务"""
        if self.navigating:
            self.get_logger().info("取消当前导航任务")
            if self.retry_timer is not None and not self.retry_timer.is_canceled():
                self.retry_timer.cancel()
            if self.escaping:
                self._stop_escape()
            if self.undocking:
                self._stop_undock()
            if self.reversing:
                self._stop_reverse()
            self.navigator.cancelTask()
            self._finish_navigation()
            self.set_status(DEV_STATUS_IDLE)
        self.nav_completed = False

    def destroy_node(self):
        if self.escaping:                                    # 0a. 若正在脱困先停车
            self._stop_escape()
        if self.undocking:                                   # 0b. 若正在直出离位先停车
            self._stop_undock()
        if self.reversing:                                   # 0c. 若正在倒车先停车
            self._stop_reverse()
        if self.navigating:                                 # 1. 停止位置发布
            self.stop_tf_publishing()
        if self.gm_link is not None:                        # 2. 停止 GM 协议链路
            self.gm_link.stop()
            self.get_logger().info("已关闭 GM 协议链路")
        if self.voice_serial and self.voice_serial.is_open:  # 3. 关闭语音串口
            self.voice_serial.close()
            self.get_logger().info("已关闭语音串口")
        self.get_logger().info("GM 通信节点已关闭")           # 4. 记录关闭信息
        super().destroy_node()                              # 5. 调用父类的销毁方法（完成标准ROS节点销毁流程）


def main(args=None):
    rclpy.init(args=args)                   # 1. 初始化ROS2客户端库
    node = GmCommNode()                     # 2. 创建节点实例
    try:
        rclpy.spin(node)                    # 3. 启动节点主循环
    except KeyboardInterrupt:
        pass                                # 4. 处理键盘中断（Ctrl+C）
    finally:
        node.destroy_node()                 # 5. 确保资源清理
        if rclpy.ok():                      # 6. 避免 Ctrl+C 重复 shutdown 报错
            rclpy.shutdown()


if __name__ == '__main__':
    main()
