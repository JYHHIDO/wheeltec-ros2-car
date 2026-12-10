#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# ============================================================================
#  gm_protocol.py — GM 协议 (GuideMap Protocol) v1 的纯 Python 实现
#
#  本拷贝用于 SmartCar/my_app。
#
#  ⚠ 与 SmartCar/my_app、RobArm 的拷贝差异(2026-09-11 起, 协议帧格式/C++ 行为
#    仍逐字节一致, 仅传输层增强): GmLink.Options 新增
#      enable_subnet_broadcast  除全局广播外额外发各网卡子网定向广播(默认开)
#      static_peers             心跳/应答额外单播到指定 IP(广播被隔离时的兜底)
#    其余帧编解码/CRC/流式重同步/在线表逻辑与各拷贝完全一致; 若在其它项目需要
#    同样的组网能力, 可同步移植这两处(自包含, 无额外依赖)。
#
#  与 C++ 参考实现 (guide_comm/include/guide_comm/protocol.hpp、
#  guide_comm/src/link.cpp) 行为逐一对齐:
#    帧格式 / CRC16-MODBUS / 流式重同步 / UDP 收发 / 在线设备表。
#
#  仅依赖 Python 标准库 (socket / struct / threading), 无任何第三方依赖,
#  可在 Python 3.6+ 的任意 Linux 环境 (x86_64 / ARM64) 运行。
#
#  帧结构 (小端序, 帧总长 = 9 + data_len, 最大 264 字节):
#    ┌──────┬──────┬────────┬───────┬───────┬─────────┬──────────┬─────────────┐
#    │ 0    │ 1    │ 2      │ 3     │ 4     │ 5       │ 6        │ 7+N..8+N    │
#    │ 'G'  │ 'M'  │ 版本   │ src   │ dst   │ control │ data_len │ CRC16-MODBUS│
#    │ 0x47 │ 0x4D │ 0x01   │ 设备ID│ 设备ID│ 控制码  │ 0~255    │ 低字节在前  │
#    └──────┴──────┴────────┴───────┴───────┴─────────┴──────────┴─────────────┘
#    CRC 对偏移 0..(6+N) 共 7+N 字节计算, 覆盖除校验字段外的全部字节。
#
#  设备ID 约定: 0x00=控制台, 0x01~0xFD=普通设备(需唯一), 0xFE=未分配, 0xFF=广播。
#
#  行为约定 (与协议文档一致):
#    - 设备上线后周期广播 HEARTBEAT (默认 1Hz), 接收方据此维护在线设备表;
#    - 收到 dst 为自己(或广播)的指令类控制码 (SELFCHECK_REQ / START_DEVICE /
#      STOP_DEVICE / GOTO_COORD / RETURN_BASE) 应执行, 并以 ACK/NACK 回应源设备;
#    - HEARTBEAT / POSITION_REPORT / STATUS_REPORT 为周期上报, 不要求应答;
#    - 坐标统一使用"地图坐标系": 原点在地图左下角, X 向右, Y 向上(屏幕方向),
#      单位米; 设备端负责转换为自身运动坐标系。
# ============================================================================

import socket
import struct
import threading
import time
from enum import IntEnum
from typing import Callable, Dict, List, Optional, Tuple

try:                        # 子网定向广播地址探测(Linux/Unix 专有; 无则自动跳过)
    import fcntl
except ImportError:         # pragma: no cover - 非 Linux 平台
    fcntl = None

# ---- 常量 ----
MAGIC0 = 0x47                       # 'G'
MAGIC1 = 0x4D                       # 'M'
VERSION = 0x01
DEFAULT_PORT = 8899

ID_CONSOLE = 0x00                   # 控制台/上位机
ID_UNASSIGNED = 0xFE                # 未分配
ID_BROADCAST = 0xFF                 # 广播

HEADER_SIZE = 7                     # 魔数2 + 版本1 + src1 + dst1 + ctrl1 + len1
CRC_SIZE = 2
MAX_FRAME_SIZE = HEADER_SIZE + 255 + CRC_SIZE   # 264

# ---- 设备类型 (HEARTBEAT 数据字段 [0]) ----
DEVICE_TYPE_CONSOLE = 0x00
DEVICE_TYPE_CAR = 0x01              # 智能车
DEVICE_TYPE_ARM = 0x02              # 机械臂
DEVICE_TYPE_OTHER = 0x03

# ---- 设备运行状态 (HEARTBEAT [1] / STATUS_REPORT [0]) ----
DEV_STATUS_STOPPED = 0x00           # 已停止
DEV_STATUS_IDLE = 0x01              # 在线待机
DEV_STATUS_RUNNING = 0x02           # 运行中
DEV_STATUS_FAULT = 0x03             # 故障

# 电量 (HEARTBEAT [2] / STATUS_REPORT [1]): 0~100, 0xFF=未知/不适用
BATTERY_UNKNOWN = 0xFF


# ---- 控制字段 (control) ----
class Control(IntEnum):
    # 系统类
    HEARTBEAT = 0x01                # 心跳/在线广播
    SELFCHECK_REQ = 0x02            # 自检请求 (通常广播)
    SELFCHECK_RESP = 0x03           # 自检应答
    SELFCHECK_LOG = 0x04            # 自检日志文本 (UTF-8, 一条一行)
    # 控制类 (要求目标设备执行并应答)
    START_DEVICE = 0x10             # 启动设备 (使其进入运行状态)
    STOP_DEVICE = 0x11              # 关闭设备 (停止运行, 保持通信在线)
    GOTO_COORD = 0x12               # 前往指定坐标 (智能车)
    RETURN_BASE = 0x13              # 返回基站 (智能车)
    # 上报类 (周期或事件触发, 不要求应答)
    POSITION_REPORT = 0x20          # 位置上报 (float x, float y, float theta)
    STATUS_REPORT = 0x21            # 状态上报
    # 应答类
    ACK = 0x70                      # 肯定应答 (data[0]=被应答的控制码)
    NACK = 0x71                     # 否定应答 (data[0]=被应答的控制码, data[1]=错误码)
    # 扩展类
    GENERIC_DATA = 0x7F             # 通用透传数据 (任意格式)


# 指令类控制码范围 (收到未支持指令须回 NACK, 不能静默丢弃)
CONTROL_CMD_MIN = 0x10
CONTROL_CMD_MAX = 0x1F

# NACK 错误码 (NACK 数据字段 [1])
ERR_UNSUPPORTED = 0x01             # 不支持该指令
ERR_BUSY = 0x02                    # 设备忙
ERR_BAD_PARAM = 0x03               # 参数错误
ERR_FAULT = 0x04                   # 设备故障
ERR_OTHER = 0xFF                   # 其他

# 自检结果等级
SELFCHECK_OK = 0x00
SELFCHECK_WARN = 0x01
SELFCHECK_FAIL = 0x02
SELFCHECK_UNKNOWN = 0x03


# ---- 名称查询 (用于日志/显示, 与 C++ 版一致) ----
def control_name(c):
    try:
        return Control(c).name
    except ValueError:
        return 'UNKNOWN'


def device_type_name(t):
    return {DEVICE_TYPE_CONSOLE: '控制台', DEVICE_TYPE_CAR: '智能车',
            DEVICE_TYPE_ARM: '机械臂', DEVICE_TYPE_OTHER: '其他'}.get(t, '未知')


def device_status_name(s):
    return {DEV_STATUS_STOPPED: '已停止', DEV_STATUS_IDLE: '待机',
            DEV_STATUS_RUNNING: '运行中', DEV_STATUS_FAULT: '故障'}.get(s, '未知')


def selfcheck_status_name(s):
    return {SELFCHECK_OK: '正常', SELFCHECK_WARN: '警告',
            SELFCHECK_FAIL: '故障', SELFCHECK_UNKNOWN: '未知'}.get(s, '未知')


def err_code_name(e):
    return {ERR_UNSUPPORTED: '不支持该指令', ERR_BUSY: '设备忙',
            ERR_BAD_PARAM: '参数错误', ERR_FAULT: '设备故障'}.get(e, '其他错误')


# ---- CRC16-MODBUS (init 0xFFFF, poly 0xA001, 与 C++ 版一致) ----
def crc16_modbus(data: bytes) -> int:
    crc = 0xFFFF
    for b in data:
        crc ^= b
        for _ in range(8):
            crc = ((crc >> 1) ^ 0xA001) if (crc & 1) else (crc >> 1)
    return crc


# ---- 数据字段读取辅助 (越界时置 fail, 与 C++ Reader 对齐) ----
class Reader:
    def __init__(self, data: bytes):
        self.d = data
        self.pos = 0
        self.fail = False

    def u8(self) -> int:
        if self.pos + 1 > len(self.d):
            self.fail = True
            return 0
        v = self.d[self.pos]
        self.pos += 1
        return v

    def u16(self) -> int:
        lo, hi = self.u8(), self.u8()
        return lo | (hi << 8)

    def u32(self) -> int:
        lo, hi = self.u16(), self.u16()
        return lo | (hi << 16)

    def f32(self) -> float:
        return struct.unpack('<f', struct.pack('<I', self.u32()))[0]

    def take(self, n: int) -> bytes:
        if self.pos + n > len(self.d):
            self.fail = True
            return b''
        s = self.d[self.pos:self.pos + n]
        self.pos += n
        return s

    def rest(self) -> bytes:
        return self.take(len(self.d) - self.pos)


# ---- 数据包 ----
class Packet:
    def __init__(self, src=ID_UNASSIGNED, dst=ID_BROADCAST, control=0,
                 data=b'', version=VERSION):
        self.version = version
        self.src = src
        self.dst = dst
        self.control = control
        self.data = bytes(data)

    # ---- 编码为完整帧 ----
    def encode(self) -> bytes:
        if len(self.data) > 255:
            raise ValueError('data 长度超过 255 字节')
        hdr = struct.pack('<BBBBBBB', MAGIC0, MAGIC1, self.version,
                          self.src, self.dst, self.control, len(self.data))
        crc = crc16_modbus(hdr + self.data)
        return hdr + self.data + struct.pack('<H', crc)

    # ---- 严格解码: 校验魔数/长度/CRC, 任一不符返回 None ----
    @classmethod
    def decode(cls, raw: bytes) -> Optional['Packet']:
        if raw is None or len(raw) < HEADER_SIZE + CRC_SIZE:
            return None
        if raw[0] != MAGIC0 or raw[1] != MAGIC1:
            return None
        n = raw[6]
        if len(raw) != HEADER_SIZE + n + CRC_SIZE:
            return None
        crc_recv = raw[7 + n] | (raw[8 + n] << 8)
        if crc16_modbus(raw[:7 + n]) != crc_recv:
            return None
        return cls(src=raw[3], dst=raw[4], control=raw[5],
                   data=raw[7:7 + n], version=raw[2])

    # ---- 流式解码器: 处理粘包/半包/错位, 与 C++ StreamDecoder 对齐 ----
    class StreamDecoder:
        def __init__(self):
            self.buf = bytearray()
            self.dropped = 0        # 累计丢弃字节数 (诊断用)

        def push(self, data: bytes):
            self.buf.extend(data)

        def pop(self) -> Optional['Packet']:
            while True:
                # 定位帧头
                i = 0
                while i + 2 <= len(self.buf) and \
                        not (self.buf[i] == MAGIC0 and self.buf[i + 1] == MAGIC1):
                    i += 1
                if i > 0:
                    self.dropped += i
                    del self.buf[:i]
                if len(self.buf) < HEADER_SIZE + CRC_SIZE:
                    return None
                total = HEADER_SIZE + self.buf[6] + CRC_SIZE
                if len(self.buf) < total:
                    return None      # 半包, 等待更多数据
                p = Packet.decode(bytes(self.buf[:total]))
                if p is not None:
                    del self.buf[:total]
                    return p
                # 坏帧: 丢弃帧头首字节后重新同步
                del self.buf[:1]

    # ---- 便捷构造 ----
    @classmethod
    def make(cls, src, dst, control, data=b''):
        return cls(src=src, dst=dst, control=int(control), data=data)

    @classmethod
    def heartbeat(cls, src, dev_type, status, battery, name: str):
        nb = name.encode('utf-8')
        data = struct.pack('<BBBB', dev_type, status, battery, len(nb)) + nb
        return cls.make(src, ID_BROADCAST, Control.HEARTBEAT, data)

    @classmethod
    def selfcheck_req(cls, src, dst=ID_BROADCAST):
        return cls.make(src, dst, Control.SELFCHECK_REQ)

    @classmethod
    def selfcheck_resp(cls, src, dst, overall, items: List[Tuple[int, int]]):
        # items: [(模块ID, 状态), ...]
        data = struct.pack('<BB', overall, len(items))
        for mid, st in items:
            data += struct.pack('<BB', mid, st)
        return cls.make(src, dst, Control.SELFCHECK_RESP, data)

    @classmethod
    def selfcheck_log(cls, src, dst, text: str):
        return cls.make(src, dst, Control.SELFCHECK_LOG, text.encode('utf-8'))

    @classmethod
    def start_device(cls, src, dst):
        return cls.make(src, dst, Control.START_DEVICE)

    @classmethod
    def stop_device(cls, src, dst):
        return cls.make(src, dst, Control.STOP_DEVICE)

    @classmethod
    def goto_coord(cls, src, dst, x, y):
        return cls.make(src, dst, Control.GOTO_COORD, struct.pack('<ff', x, y))

    @classmethod
    def return_base(cls, src, dst):
        return cls.make(src, dst, Control.RETURN_BASE)

    @classmethod
    def position_report(cls, src, x, y, theta):
        return cls.make(src, ID_BROADCAST, Control.POSITION_REPORT,
                        struct.pack('<fff', x, y, theta))

    @classmethod
    def status_report(cls, src, status, battery, error_code):
        return cls.make(src, ID_BROADCAST, Control.STATUS_REPORT,
                        struct.pack('<BBB', status, battery, error_code))

    @classmethod
    def ack(cls, src, dst, for_control):
        return cls.make(src, dst, Control.ACK, struct.pack('<B', for_control))

    @classmethod
    def nack(cls, src, dst, for_control, err_code):
        return cls.make(src, dst, Control.NACK,
                        struct.pack('<BB', for_control, err_code))

    def to_string(self) -> str:
        shown = min(len(self.data), 32)
        data_hex = ' '.join('%02X' % b for b in self.data[:shown])
        if len(self.data) > shown:
            data_hex += ' ...'
        return ('GM v%d 0x%02X->0x%02X %s len=%d data=[ %s ]' %
                (self.version, self.src, self.dst,
                 control_name(self.control), len(self.data), data_hex))


# ---- 载荷解析 (解析失败返回 None, 与 C++ parse_* 对齐) ----
def parse_heartbeat(p: Packet) -> Optional[Dict]:
    if p.control != Control.HEARTBEAT:
        return None
    r = Reader(p.data)
    info = {'type': r.u8(), 'status': r.u8(), 'battery': r.u8()}
    name_len = r.u8()
    info['name'] = r.take(name_len).decode('utf-8', errors='replace')
    return None if r.fail else info


def parse_position(p: Packet) -> Optional[Tuple[float, float, float]]:
    if p.control != Control.POSITION_REPORT:
        return None
    r = Reader(p.data)
    x, y, theta = r.f32(), r.f32(), r.f32()
    return None if r.fail else (x, y, theta)


def parse_goto(p: Packet) -> Optional[Tuple[float, float]]:
    if p.control != Control.GOTO_COORD:
        return None
    r = Reader(p.data)
    x, y = r.f32(), r.f32()
    return None if r.fail else (x, y)


def parse_status(p: Packet) -> Optional[Dict]:
    if p.control != Control.STATUS_REPORT:
        return None
    r = Reader(p.data)
    info = {'status': r.u8(), 'battery': r.u8(), 'error_code': r.u8()}
    return None if r.fail else info


def parse_selfcheck_resp(p: Packet) -> Optional[Dict]:
    if p.control != Control.SELFCHECK_RESP:
        return None
    r = Reader(p.data)
    rep = {'overall': r.u8(), 'items': []}
    count = r.u8()
    for _ in range(count):
        rep['items'].append((r.u8(), r.u8()))
    return None if r.fail else rep


def parse_text(p: Packet) -> str:
    """SELFCHECK_LOG 等文本载荷"""
    return p.data.decode('utf-8', errors='replace')


# ---- 在线设备信息 ----
class DeviceInfo:
    def __init__(self):
        self.id = ID_UNASSIGNED
        self.type = DEVICE_TYPE_OTHER
        self.status = DEV_STATUS_STOPPED
        self.battery = BATTERY_UNKNOWN
        self.name = ''
        self.ip = ''
        self.last_seen = 0.0        # time.monotonic()

    def describe(self) -> str:
        bat = '未知' if self.battery == BATTERY_UNKNOWN else '%d%%' % self.battery
        return ('%s (0x%02X, %s, %s, 电量 %s, %s)' %
                (self.name, self.id, device_type_name(self.type),
                 device_status_name(self.status), bat, self.ip))


# ============================================================================
#  Link — GM 协议 UDP 传输层 (与 C++ guide_comm::Link 行为对齐)
#
#  职责:
#    - 绑定 UDP 端口收发 GM 协议帧
#    - 周期广播心跳 (设备发现的基础)
#    - 维护在线设备表 (心跳超时剔除), 支持按设备ID单播
#    - 通过回调向使用者上报帧与设备事件
#
#  线程模型:
#    - 内部三个线程: 接收 / 心跳发送 / 在线表清理
#    - 回调在 Link 内部接收线程中触发, 使用者需自行保证线程安全
#      (ROS2 侧应把回调内容投递到执行器线程再处理, 如经 queue.Queue +
#      create_timer, 参见 serial_nav2.py 的用法)
# ============================================================================
class GmLink:
    class Options:
        def __init__(self):
            self.port = DEFAULT_PORT              # UDP 端口
            self.bind_addr = '0.0.0.0'            # 绑定地址, 0.0.0.0=全部接口
            self.device_id = ID_UNASSIGNED        # 本设备ID
            self.device_type = DEVICE_TYPE_OTHER  # 本设备类型
            self.device_status = DEV_STATUS_IDLE  # 本设备初始运行状态
            self.device_name = 'unnamed'          # 本设备名称 (心跳携带)
            self.heartbeat_interval = 1.0         # 心跳周期 (秒)
            self.offline_timeout = 3.0            # 离线判定超时 (秒)
            self.enable_heartbeat = True          # 是否发送心跳
            # WSL2/NAT 等特殊环境下广播可能无法回环到本机, 可开启额外向
            # 127.0.0.1 发送 (本机多进程联调时同样需要)
            self.also_send_loopback = False
            # 子网定向广播: 除 255.255.255.255 外, 额外向本机各网卡的子网广播
            # 地址(如 192.168.1.255)发送。部分网络(AP 隔离/WiFi)会丢弃全局广播,
            # 定向广播更可靠。默认开启, 无额外配置。
            self.enable_subnet_broadcast = True
            # 静态对端: 心跳/广播额外单播到这些 IP(与控制台 --static-peers 对称)。
            # 广播被完全隔离的组网下, 指定控制台 IP 即可保持在线。
            self.static_peers = []                # type: List[str]
            # 指令帧去重时间窗(秒): 同一指令帧经多路径(多个广播地址/回环/静态
            # 对端)投递时会重复到达, 窗口内只处理一次, 避免非幂等业务被重复触发
            # (如语音播报)。0=关闭去重。
            self.dedup_window = 0.5

    def __init__(self, opt: Options):
        self.opt = opt
        self._sock = None                    # type: Optional[socket.socket]
        self._running = False
        self._status = opt.device_status
        self._devices = {}                   # type: Dict[int, DeviceInfo]
        self._dev_mu = threading.Lock()
        self._cb_mu = threading.Lock()
        self._packet_cb = None               # (Packet, from_ip) -> None
        self._online_cb = None               # (DeviceInfo) -> None
        self._offline_cb = None              # (DeviceInfo) -> None
        self._local_ip = '127.0.0.1'
        self._local_ips = {'127.0.0.1'}
        self._subnet_bcasts = set()          # type: set
        self._recent_cmds = {}               # 指令帧去重表: key -> 最近到达时间
        self._threads = []

    # ---- 启动/停止 ----
    def start(self) -> Tuple[bool, str]:
        try:
            self._sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            self._sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            self._sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
            self._sock.bind((self.opt.bind_addr, self.opt.port))
            self._sock.settimeout(0.1)
        except OSError as e:
            self._sock = None
            return False, '绑定 %s:%d 失败: %s' % (self.opt.bind_addr,
                                                  self.opt.port, e)
        self._local_ips = self._detect_local_ips()
        self._local_ip = next((ip for ip in self._local_ips
                               if ip != '127.0.0.1'), '127.0.0.1')
        if self.opt.enable_subnet_broadcast:
            self._subnet_bcasts = self._detect_subnet_broadcasts()
        self._running = True
        self._threads = [
            threading.Thread(target=self._recv_loop, name='gm-recv', daemon=True),
            threading.Thread(target=self._heartbeat_loop, name='gm-heartbeat', daemon=True),
            threading.Thread(target=self._sweep_loop, name='gm-sweep', daemon=True),
        ]
        for t in self._threads:
            t.start()
        return True, ''

    def stop(self):
        if not self._running:
            return
        self._running = False
        try:
            if self._sock is not None:
                self._sock.close()          # 唤醒阻塞中的 recvfrom
        except OSError:
            pass
        for t in self._threads:
            t.join(timeout=2.0)
        self._threads = []
        self._sock = None

    # ---- 发送 ----
    def send(self, p: Packet) -> bool:
        """按帧内 dst 路由: 广播 -> 广播地址; 单播 -> 查在线表; 失败返回 False"""
        if p.src == self.opt.device_id:
            return True                     # 发给自己, 忽略
        if p.dst == ID_BROADCAST:
            return self.send_broadcast(p)
        if p.dst == self.opt.device_id:
            return True
        d = self.device(p.dst)
        if d is None:
            return self._send_static_peers(p.encode())   # 不在线表: 静态对端兜底
        return self._sendto_ip(p.encode(), d.ip)

    def send_to_id(self, p: Packet, dev_id: int) -> bool:
        """向指定设备ID单播 (查在线表; 查不到时回退静态对端)"""
        if dev_id == ID_BROADCAST:
            return self.send_broadcast(p)
        d = self.device(dev_id)
        if d is None:
            return self._send_static_peers(p.encode())
        return self._sendto_ip(p.encode(), d.ip)

    def _send_static_peers(self, data: bytes) -> bool:
        """向所有静态对端单播 (无对端配置时返回 False)"""
        any_ok = False
        for ip in (self.opt.static_peers or []):
            if ip and self._sendto_ip(data, ip):
                any_ok = True
        return any_ok

    def send_broadcast(self, p: Packet) -> bool:
        return self._send_broadcast_bytes(p.encode())

    def send_raw(self, data: bytes) -> bool:
        """按原始字节透传发送 (不做完整校验), 依据帧头 dst 字段路由"""
        if len(data) < HEADER_SIZE or data[0] != MAGIC0 or data[1] != MAGIC1:
            return False
        dst = data[4]
        if dst == ID_BROADCAST:
            return self._send_broadcast_bytes(data)
        if dst == self.opt.device_id:
            return True
        d = self.device(dst)
        if d is None:
            return False
        return self._sendto_ip(data, d.ip)

    # ---- 查询 ----
    def devices(self) -> List[DeviceInfo]:
        """在线设备快照 (不含自己)"""
        with self._dev_mu:
            return list(self._devices.values())

    def device(self, dev_id: int) -> Optional[DeviceInfo]:
        with self._dev_mu:
            d = self._devices.get(dev_id)
            return d

    def local_ip(self) -> str:
        return self._local_ip

    def running(self) -> bool:
        return self._running

    # ---- 运行时更新本设备运行状态 (心跳随之下一次发送即生效) ----
    def set_device_status(self, s: int):
        self._status = s

    def device_status(self) -> int:
        return self._status

    # ---- 回调 (在启动前注册) ----
    def set_packet_callback(self, cb: Callable[[Packet, str], None]):
        with self._cb_mu:
            self._packet_cb = cb

    def set_device_online_callback(self, cb: Callable[[DeviceInfo], None]):
        with self._cb_mu:
            self._online_cb = cb

    def set_device_offline_callback(self, cb: Callable[[DeviceInfo], None]):
        with self._cb_mu:
            self._offline_cb = cb

    # ---- 工作线程 ----
    def _read_bytes(self):
        """读取一批待处理字节 -> (data, from_ip) 或 None(无数据/已停止)。

        UDP 实现; 串口子类覆写本方法即可复用整条接收->在线表->回调链路。
        """
        try:
            data, addr = self._sock.recvfrom(4096)
        except socket.timeout:
            return None
        except OSError:
            return None                     # socket 已关闭 (stop)
        if not data:
            return None
        return data, addr[0]

    def _recv_loop(self):
        dec = Packet.StreamDecoder()
        while self._running:
            got = self._read_bytes()
            if got is None:
                if not self._running:
                    break                   # 链路已停止
                continue
            data, from_ip = got
            dec.push(data)
            while True:
                p = dec.pop()
                if p is None:
                    break
                if p.src == self.opt.device_id:
                    continue                # 自己发出的广播回环, 忽略
                if self._is_duplicate_cmd(p):
                    continue                # 多路径重复投递的指令帧, 只处理一次
                # 更新在线表: 任何帧都刷新存活时间; 心跳更新元信息
                online_event = False
                with self._dev_mu:
                    d = self._devices.get(p.src)
                    is_new = d is None
                    if d is None:
                        d = DeviceInfo()
                        self._devices[p.src] = d
                    d.id = p.src
                    d.ip = from_ip
                    d.last_seen = time.monotonic()
                    if p.control == Control.HEARTBEAT:
                        h = parse_heartbeat(p)
                        if h is not None:
                            d.type = h['type']
                            d.status = h['status']
                            d.battery = h['battery']
                            if h['name']:
                                d.name = h['name']
                    online_event = is_new
                if online_event:
                    with self._cb_mu:
                        cb = self._online_cb
                    if cb is not None:
                        cb(self.device(p.src) or DeviceInfo())
                with self._cb_mu:
                    cb = self._packet_cb
                if cb is not None:
                    cb(p, from_ip)

    def _is_duplicate_cmd(self, p: Packet) -> bool:
        """指令帧去重: 同一指令帧经多条路径投递时会重复到达, 窗口内只放行一次。

        只对"要求执行并应答"的指令类帧去重(SELFCHECK_REQ 与 0x10~0x1F 控制类);
        心跳/位置/状态等周期性上报不去重 —— 重复投递无害, 去重反而会误伤
        正常心跳(内容不变的相邻心跳会被误判为重复)。
        """
        if self.opt.dedup_window <= 0:
            return False
        c = p.control
        if not (c == 0x02 or CONTROL_CMD_MIN <= c <= CONTROL_CMD_MAX):
            return False
        key = (p.src, p.dst, c, bytes(p.data))
        now = time.monotonic()
        cutoff = now - self.opt.dedup_window
        if len(self._recent_cmds) > 64:            # 防表增长(正常远小于此)
            self._recent_cmds = {k: t for k, t in self._recent_cmds.items()
                                 if t > cutoff}
        t = self._recent_cmds.get(key)
        if t is not None and t > cutoff:
            return True
        self._recent_cmds[key] = now
        return False

    def _heartbeat_loop(self):
        while self._running:
            if self.opt.enable_heartbeat:
                # 电量 0xFF 表示"未知/不适用" (如控制台设备)
                hb = Packet.heartbeat(self.opt.device_id, self.opt.device_type,
                                      self._status, BATTERY_UNKNOWN,
                                      self.opt.device_name)
                self.send_broadcast(hb)
            interval = max(self.opt.heartbeat_interval, 0.1)
            for _ in range(10):             # 分片休眠, 快速响应 stop
                if not self._running:
                    break
                time.sleep(interval / 10.0)

    def _sweep_loop(self):
        while self._running:
            time.sleep(0.5)
            gone = []
            now = time.monotonic()
            with self._dev_mu:
                for dev_id, d in list(self._devices.items()):
                    if now - d.last_seen > self.opt.offline_timeout:
                        del self._devices[dev_id]
                        gone.append(d)
            for d in gone:
                with self._cb_mu:
                    cb = self._offline_cb
                if cb is not None:
                    cb(d)

    # ---- 网络辅助 ----
    def _send_broadcast_bytes(self, data: bytes) -> bool:
        any_ok = False
        for ip in self._broadcast_targets():
            try:
                self._sock.sendto(data, (ip, self.opt.port))
                any_ok = True
            except OSError:
                pass
        return any_ok

    def _broadcast_targets(self):
        """广播目标集合: 全局广播 + 各网卡子网定向广播 + (可选)回环 + 静态对端。

        多目标会让接收端经多条路径收到同一帧的多份副本 —— 这是有意为之:
        任一广播形式都可能被某些网络(AP 隔离/交换机策略)丢弃, 全发可最大化
        可达性; 重复副本由接收侧 _is_duplicate_cmd 去重(指令类帧), 业务
        不会重复执行。周期性上报(心跳/位置)重复投递无害, 不去重。
        """
        targets = {'255.255.255.255'}
        targets |= self._subnet_bcasts
        if self.opt.also_send_loopback:
            targets.add('127.0.0.1')
        for ip in (self.opt.static_peers or []):
            if ip:
                targets.add(ip)
        return targets

    @staticmethod
    def _detect_subnet_broadcasts():
        """探测本机各网卡的子网定向广播地址(如 192.168.1.255)。

        优先取接口广播地址(SIOCGIFBRDADDR); 取不到时用 IP|~掩码 计算。
        任何异常都静默跳过(探测失败不影响广播主路径)。
        """
        addrs = set()
        if fcntl is None:
            return addrs
        try:
            names = [n for _, n in socket.if_nameindex() if n != 'lo']
        except (OSError, AttributeError):
            return addrs
        for name in names:
            try:
                s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            except OSError:
                continue
            try:
                ifreq = struct.pack('256s', name[:15].encode('utf-8'))
                try:
                    res = fcntl.ioctl(s.fileno(), 0x8919, ifreq)   # SIOCGIFBRDADDR
                    brd = socket.inet_ntoa(res[20:24])
                    if brd not in ('0.0.0.0', '255.255.255.255'):
                        addrs.add(brd)
                        continue
                except OSError:
                    pass
                try:                                              # 后备: IP | ~mask
                    ip = socket.inet_ntoa(
                        fcntl.ioctl(s.fileno(), 0x8913, ifreq)[20:24])   # SIOCGIFADDR
                    mask = socket.inet_ntoa(
                        fcntl.ioctl(s.fileno(), 0x891b, ifreq)[20:24])   # SIOCGIFNETMASK
                    ip_i = struct.unpack('!I', socket.inet_aton(ip))[0]
                    mask_i = struct.unpack('!I', socket.inet_aton(mask))[0]
                    brd = socket.inet_ntoa(
                        struct.pack('!I', ip_i | (~mask_i & 0xFFFFFFFF)))
                    if brd not in ('0.0.0.0', '255.255.255.255'):
                        addrs.add(brd)
                except OSError:
                    pass
            except OSError:
                pass
            finally:
                s.close()
        return addrs

    def subnet_broadcasts(self):
        """当前探测到的子网定向广播地址(诊断用)"""
        return sorted(self._subnet_bcasts)

    def _sendto_ip(self, data: bytes, ip: str) -> bool:
        # 若目标为本机地址, 自动改用广播投递
        # (同机多进程共享端口时, 单播只会命中一个 socket, 广播才能让目标进程收到)
        if ip in self._local_ips:
            return self._send_broadcast_bytes(data)
        if self._sock is None or not self._running:
            return False
        try:
            self._sock.sendto(data, (ip, self.opt.port))
            return True
        except OSError:
            return False

    @staticmethod
    def _detect_local_ips():
        ips = {'127.0.0.1'}
        # 技巧: UDP connect 不实际发包, 仅让内核按路由表选择本机出口地址
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            try:
                s.connect(('8.8.8.8', 80))
                ips.add(s.getsockname()[0])
            finally:
                s.close()
        except OSError:
            pass
        # 后备: 通过主机名解析 (无外网路由环境)
        try:
            for info in socket.getaddrinfo(socket.gethostname(), None,
                                           socket.AF_INET):
                ips.add(info[4][0])
        except OSError:
            pass
        return ips
