#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# ============================================================================
#  gm_serial_link.py — GM 协议串口传输层 (RobArmCar 专用后备通道)
#
#  用途: 网络不可用/不稳定时, 通过串口(USB 转串口)承载 GM 协议帧, 作为
#        后备通信方式。帧格式/CRC/流式重同步与网络模式完全一致, 仅物理层不同。
#        控制台侧用其"外部接口透传转发"(SerialForwarder) 对接同一串口即可。
#
#  依赖: 仅 Python 标准库 (os / termios / select) —— 不依赖 pyserial,
#        在任意 Linux + Python 3.6+ 环境可用。
#
#  串口模式说明:
#    - 串口是点对点链路, 没有广播/单播之分: 所有发送直接写串口, 接收到的帧
#      来源统一标记为 'serial' (在线表仍会按 src_id 正常登记设备)。
#    - 心跳/在线表/超时清理/回调等全部逻辑复用 GmLink, 因此上层
#      gm_comm_node 无需区分传输方式。
#    - 参数: serial_port(默认 /dev/ttyUSB0) serial_baud(默认 115200) 8N1。
# ============================================================================

import os
import select
import termios
import threading
import time
from typing import Optional, Tuple

from my_app.gm_protocol import GmLink, Packet

# 常用波特率 -> termios 常量 (按平台取, 缺失的自动跳过)
_BAUD_TABLE = {}
for _name, _val in (('B9600', 9600), ('B19200', 19200), ('B38400', 38400),
                    ('B57600', 57600), ('B115200', 115200), ('B230400', 230400),
                    ('B460800', 460800), ('B921600', 921600)):
    _const = getattr(termios, _name, None)
    if _const is not None:
        _BAUD_TABLE[_val] = _const


class GmSerialLink(GmLink):
    """GM 协议串口链路: 复用 GmLink 的心跳/在线表/回调, 仅替换收发通道。"""

    class Options(GmLink.Options):
        def __init__(self):
            super().__init__()
            self.serial_port = '/dev/ttyUSB0'   # 串口设备节点
            self.serial_baud = 115200           # 波特率 (8N1)
            self.serial_read_timeout = 0.1      # 读超时(秒), 用于快速响应 stop

    def __init__(self, opt: Options):
        super().__init__(opt)
        self._serial_fd = None                  # type: Optional[int]

    # ---- 启动/停止 ----
    def start(self) -> Tuple[bool, str]:
        port = getattr(self.opt, 'serial_port', '/dev/ttyUSB0')
        baud = int(getattr(self.opt, 'serial_baud', 115200))
        if _BAUD_TABLE and baud not in _BAUD_TABLE:
            return False, ('不支持的波特率 %d (可用: %s)' %
                           (baud, '/'.join(str(b) for b in sorted(_BAUD_TABLE))))
        try:
            fd = os.open(port, os.O_RDWR | os.O_NOCTTY | os.O_NONBLOCK)
        except OSError as e:
            return False, '打开串口 %s 失败: %s' % (port, e)
        try:
            self._configure(fd, baud)
        except OSError as e:
            try:
                os.close(fd)
            except OSError:
                pass
            return False, '配置串口 %s 失败: %s' % (port, e)
        termios.tcflush(fd, termios.TCIOFLUSH)
        self._serial_fd = fd

        self._local_ips = {'127.0.0.1'}
        self._local_ip = '127.0.0.1'
        self._running = True
        self._threads = [
            threading.Thread(target=self._recv_loop,
                             name='gm-serial-recv', daemon=True),
            threading.Thread(target=self._heartbeat_loop,
                             name='gm-serial-heartbeat', daemon=True),
            threading.Thread(target=self._sweep_loop,
                             name='gm-serial-sweep', daemon=True),
        ]
        for t in self._threads:
            t.start()
        return True, ''

    def stop(self):
        if not self._running and self._serial_fd is None:
            return
        self._running = False
        fd, self._serial_fd = self._serial_fd, None
        if fd is not None:
            try:
                os.close(fd)                # 唤醒阻塞中的 select/read
            except OSError:
                pass
        for t in self._threads:
            t.join(timeout=2.0)
        self._threads = []

    @staticmethod
    def _configure(fd: int, baud: int):
        """串口参数: raw 模式 8N1, 无流控 (等价 pyserial 的 8N1)。"""
        attrs = termios.tcgetattr(fd)
        iflag, oflag, cflag, lflag, _ispeed, _ospeed, cc = attrs
        iflag = 0                                   # 关闭输入处理(无 IXON/ICRNL...)
        oflag = 0                                   # 关闭输出处理(无 OPOST)
        lflag = 0                                   # 非规范模式(无 ECHO/ICANON)
        cflag &= ~(termios.CSIZE | termios.PARENB | termios.CSTOPB)
        cflag |= termios.CS8 | termios.CREAD | termios.CLOCAL   # 8N1 + 忽略调制解调器线
        speed = _BAUD_TABLE.get(baud)
        if speed is None:
            speed = getattr(termios, 'B115200', termios.B9600)
        cc = list(cc)
        cc[termios.VMIN] = 0                        # 非阻塞语义
        cc[termios.VTIME] = 0
        termios.tcsetattr(fd, termios.TCSANOW,
                          [iflag, oflag, cflag, lflag, speed, speed, cc])

    # ---- 接收 (覆写基类读取点, 复用其后的在线表/回调处理) ----
    def _read_bytes(self):
        fd = self._serial_fd
        if fd is None:
            time.sleep(0.05)
            return None
        timeout = float(getattr(self.opt, 'serial_read_timeout', 0.1))
        try:
            r, _, _ = select.select([fd], [], [], timeout)
        except (OSError, ValueError):
            return None                             # 串口已关闭 (stop)
        if not r:
            return None
        try:
            data = os.read(fd, 4096)
        except OSError:
            return None                             # EAGAIN 等: 无数据
        if not data:
            return None
        return data, 'serial'

    # ---- 发送 (串口点对点: 全部直接写串口) ----
    def _write(self, data: bytes) -> bool:
        fd = self._serial_fd
        if fd is None or not self._running:
            return False
        view = memoryview(data)
        try:
            while view:
                n = os.write(fd, view)              # 非阻塞下可能部分写入
                if n <= 0:
                    return False
                view = view[n:]
            return True
        except OSError:
            return False

    def _send_broadcast_bytes(self, data: bytes) -> bool:
        return self._write(data)

    def _sendto_ip(self, data: bytes, ip: str) -> bool:
        return self._write(data)

    def send(self, p: Packet) -> bool:
        if p.src == self.opt.device_id:
            return True
        return self._write(p.encode())

    def send_to_id(self, p: Packet, dev_id: int) -> bool:
        return self._write(p.encode())

    def send_broadcast(self, p: Packet) -> bool:
        return self._write(p.encode())

    def send_raw(self, data: bytes) -> bool:
        return self._write(data)
