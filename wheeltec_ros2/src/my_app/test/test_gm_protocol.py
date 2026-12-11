#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# ============================================================================
#  test_gm_protocol.py — gm_protocol 模块单元测试
#
#  用例与 C++ 参考实现测试 (guide_comm/test/test_protocol.cpp) 对齐,
#  另补充: 文档 §5.1 帧示例比对、MODBUS CRC 标准检查值、GmLink 回环联测。
#
#  运行方式:
#    python3 test_gm_protocol.py          (unittest, 零依赖)
#    python3 -m pytest test_gm_protocol.py
# ============================================================================
import os
import sys
import threading
import time
import unittest

# 兼容: 未安装 my_app 包时从源码目录导入
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                '..', 'my_app'))

from gm_protocol import (BATTERY_UNKNOWN, CRC_SIZE, DEV_STATUS_IDLE,
                         DEV_STATUS_RUNNING, DEVICE_TYPE_CAR, HEADER_SIZE,
                         ID_BROADCAST, ID_CONSOLE, ID_UNASSIGNED, MAGIC0,
                         MAGIC1, Control, GmLink, Packet, Reader,
                         SELFCHECK_OK, SELFCHECK_WARN, crc16_modbus,
                         parse_goto, parse_heartbeat, parse_position,
                         parse_selfcheck_resp)


class TestCrc(unittest.TestCase):
    def test_modbus_standard_check_value(self):
        # MODBUS 标准检查值: CRC("123456789") = 0x4B37
        self.assertEqual(crc16_modbus(b'123456789'), 0x4B37)

    def test_crc_empty_and_zero(self):
        # 已知向量: 空输入与零字节输入 (与 C++ 实现一致: init 0xFFFF)
        # CRC(0x00) 手工逐步推导 = 0x40BF
        self.assertEqual(crc16_modbus(b''), 0xFFFF)
        self.assertEqual(crc16_modbus(b'\x00'), 0x40BF)


class TestEncodeDecode(unittest.TestCase):
    def test_goto_roundtrip(self):
        p = Packet.goto_coord(0x01, 0x00, 1.25, 0.87)
        buf = p.encode()
        self.assertEqual(len(buf), HEADER_SIZE + 8 + CRC_SIZE)
        d = Packet.decode(buf)
        self.assertIsNotNone(d)
        self.assertEqual((d.src, d.dst), (0x01, 0x00))
        self.assertEqual(d.control, Control.GOTO_COORD)
        t = parse_goto(d)
        self.assertIsNotNone(t)
        self.assertAlmostEqual(t[0], 1.25, places=6)
        self.assertAlmostEqual(t[1], 0.87, places=6)   # float32 精度尾差

    def test_heartbeat_roundtrip_with_chinese_name(self):
        p = Packet.heartbeat(0x02, DEVICE_TYPE_CAR, DEV_STATUS_RUNNING,
                             85, '智能车-01')
        d = Packet.decode(p.encode())
        self.assertIsNotNone(d)
        h = parse_heartbeat(d)
        self.assertIsNotNone(h)
        self.assertEqual(h['type'], DEVICE_TYPE_CAR)
        self.assertEqual(h['status'], DEV_STATUS_RUNNING)
        self.assertEqual(h['battery'], 85)
        self.assertEqual(h['name'], '智能车-01')

    def test_doc_example_goto_frame(self):
        # 文档 §5.1: 控制台(0x00) -> 智能车(0x01) 前往 (1.00, 0.50) 米
        expected = bytes([0x47, 0x4D, 0x01, 0x00, 0x01, 0x12, 0x08,
                          0x00, 0x00, 0x80, 0x3F, 0x00, 0x00, 0x00, 0x3F])
        p = Packet.goto_coord(0x00, 0x01, 1.0, 0.5)
        buf = p.encode()
        self.assertEqual(buf[:15], expected)
        d = Packet.decode(buf)
        self.assertIsNotNone(d)
        self.assertEqual(parse_goto(d), (1.0, 0.5))

    def test_doc_example_position_frame(self):
        # 文档 §5.1: 智能车(0x01) -> 广播 位置 x=1.0 y=0.5 θ=0
        expected = bytes([0x47, 0x4D, 0x01, 0x01, 0xFF, 0x20, 0x0C,
                          0x00, 0x00, 0x80, 0x3F, 0x00, 0x00, 0x00, 0x3F,
                          0x00, 0x00, 0x00, 0x00])
        p = Packet.position_report(0x01, 1.0, 0.5, 0.0)
        buf = p.encode()
        self.assertEqual(buf[:19], expected)
        d = Packet.decode(buf)
        self.assertIsNotNone(d)
        self.assertEqual(parse_position(d), (1.0, 0.5, 0.0))


class TestStrictDecode(unittest.TestCase):
    def _encode(self):
        return Packet.position_report(0x01, 1.0, 2.0, 0.5).encode()

    def test_crc_tamper_rejected(self):
        # 篡改任意字节应被拒绝 (CRC 字段本身除外)
        buf = self._encode()
        for i in range(len(buf)):
            bad = bytearray(buf)
            bad[i] ^= 0xFF
            if i >= HEADER_SIZE + 12:
                continue
            self.assertIsNone(Packet.decode(bytes(bad)),
                              '偏移 %d 篡改未被拒绝' % i)

    def test_bad_magic_rejected(self):
        buf = bytearray(self._encode())
        buf[0] = 0x00
        self.assertIsNone(Packet.decode(bytes(buf)))
        buf = bytearray(self._encode())
        buf[1] = 0x00
        self.assertIsNone(Packet.decode(bytes(buf)))

    def test_bad_length_rejected(self):
        buf = bytearray(self._encode())
        buf[6] = 250
        self.assertIsNone(Packet.decode(bytes(buf)))

    def test_truncated_rejected(self):
        buf = self._encode()
        self.assertIsNone(Packet.decode(buf[:-1]))
        self.assertIsNone(Packet.decode(buf[:8]))

    def test_empty_and_oversize(self):
        self.assertIsNone(Packet.decode(b''))
        p = Packet.make(0x01, 0xFF, Control.HEARTBEAT, b'\x01\x02\x03')
        buf = p.encode()
        self.assertIsNone(Packet.decode(buf + b'\x00'))   # 尾部多余字节


class TestStreamDecoder(unittest.TestCase):
    def test_sticky_and_split_packets(self):
        a = Packet.ack(0x01, 0x00, Control.START_DEVICE)
        b = Packet.position_report(0x02, 0.1, 0.2, 0.3)
        ba, bb = a.encode(), b.encode()

        dec = Packet.StreamDecoder()
        # 半包: 先喂 5 字节
        dec.push(ba[:5])
        self.assertIsNone(dec.pop())
        # 补完 + 粘上第二帧
        dec.push(ba[5:] + bb)
        p1 = dec.pop()
        self.assertIsNotNone(p1)
        self.assertEqual(p1.control, Control.ACK)
        p2 = dec.pop()
        self.assertIsNotNone(p2)
        self.assertEqual(p2.control, Control.POSITION_REPORT)
        self.assertIsNone(dec.pop())

    def test_junk_prefix_resync(self):
        a = Packet.ack(0x01, 0x00, Control.START_DEVICE)
        ba = a.encode()
        dec = Packet.StreamDecoder()
        junk = b'\x12\x34\x56'
        dec.push(junk)
        dec.push(ba)
        p = dec.pop()
        self.assertIsNotNone(p)
        self.assertEqual(p.control, Control.ACK)
        self.assertEqual(dec.dropped, len(junk))

    def test_bad_frame_resync(self):
        # 坏帧 (CRC 错) 后紧跟好帧, 应跳过坏帧取出好帧
        good = Packet.position_report(0x02, 0.1, 0.2, 0.3).encode()
        bad = bytearray(good)
        bad[8] ^= 0xFF
        dec = Packet.StreamDecoder()
        dec.push(bytes(bad) + good)
        p = dec.pop()
        self.assertIsNotNone(p)
        self.assertEqual(p.control, Control.POSITION_REPORT)

    def test_incomplete_frame_waits(self):
        a = Packet.ack(0x01, 0x00, Control.START_DEVICE)
        ba = a.encode()
        dec = Packet.StreamDecoder()
        dec.push(ba[:9])            # 少于完整帧
        self.assertIsNone(dec.pop())
        dec.push(ba[9:])
        self.assertIsNotNone(dec.pop())


class TestParsers(unittest.TestCase):
    def test_selfcheck_resp(self):
        p = Packet.selfcheck_resp(0x01, 0x00, SELFCHECK_OK,
                                  [(0x11, SELFCHECK_OK), (0x12, SELFCHECK_WARN)])
        rep = parse_selfcheck_resp(Packet.decode(p.encode()))
        self.assertIsNotNone(rep)
        self.assertEqual(rep['overall'], SELFCHECK_OK)
        self.assertEqual(len(rep['items']), 2)
        self.assertEqual(rep['items'][1], (0x12, SELFCHECK_WARN))

    def test_parser_out_of_bounds(self):
        # 数据过短应解析失败 (越界防护)
        p = Packet.make(0x01, 0x00, Control.POSITION_REPORT, b'\x01')
        self.assertIsNone(parse_position(p))
        p = Packet.make(0x01, 0x00, Control.GOTO_COORD, b'\x00\x00\x80')
        self.assertIsNone(parse_goto(p))
        p = Packet.make(0x01, 0x00, Control.HEARTBEAT, b'\x01\x02')
        self.assertIsNone(parse_heartbeat(p))

    def test_reader_bounds(self):
        r = Reader(b'\x01\x02')
        self.assertEqual(r.u8(), 1)
        self.assertEqual(r.u8(), 2)
        r.u8()                      # 越界
        self.assertTrue(r.fail)

    def test_wrong_control_rejected(self):
        # 解析函数校验控制码字段
        p = Packet.make(0x01, 0x00, Control.HEARTBEAT, b'\x00' * 12)
        self.assertIsNone(parse_position(p))


class TestPacketHelpers(unittest.TestCase):
    def test_ack_nack_format(self):
        a = Packet.ack(0x01, ID_CONSOLE, Control.GOTO_COORD)
        self.assertEqual(a.control, Control.ACK)
        self.assertEqual(a.data, bytes([Control.GOTO_COORD]))
        n = Packet.nack(0x01, ID_CONSOLE, Control.GOTO_COORD, 0x03)
        self.assertEqual(n.data, bytes([Control.GOTO_COORD, 0x03]))

    def test_data_too_long_raises(self):
        with self.assertRaises(ValueError):
            Packet.make(0x01, 0xFF, Control.GENERIC_DATA, b'\x00' * 256).encode()

    def test_magic_constants(self):
        self.assertEqual(MAGIC0, ord('G'))
        self.assertEqual(MAGIC1, ord('M'))
        self.assertEqual(ID_BROADCAST, 0xFF)
        self.assertEqual(ID_UNASSIGNED, 0xFE)


class TestGmLinkLoopback(unittest.TestCase):
    """GmLink 回环联测: 同机两个 Link 实例 (同端口, 开回环), 验证
       心跳发现 / 在线表 / 单播路由 / ACK 链路。"""

    def test_two_links_discover_and_unicast(self):
        def options(dev_id, name):
            o = GmLink.Options()
            o.device_id = dev_id
            o.device_type = DEVICE_TYPE_CAR
            o.device_name = name
            o.also_send_loopback = True
            o.heartbeat_interval = 0.2
            o.offline_timeout = 2.0
            return o

        car = GmLink(options(0x01, '测试车A'))
        console = GmLink(options(0x00, '测试控制台'))

        ok, err = car.start()
        self.assertTrue(ok, err)
        ok, err = console.start()
        self.assertTrue(ok, err)

        try:
            # 控制台收到车辆 ACK 的通道
            got_ack = threading.Event()
            ack_for = []

            def on_packet(p, ip):
                if p.control == Control.ACK:
                    ack_for.append((p.src, p.data[0], ip))
                    got_ack.set()

            console.set_packet_callback(on_packet)

            # 等待心跳互相发现
            deadline = time.time() + 3.0
            while time.time() < deadline and (car.device(ID_CONSOLE) is None
                                              or console.device(0x01) is None):
                time.sleep(0.05)

            d_car = console.device(0x01)
            self.assertIsNotNone(d_car, '控制台未发现车辆心跳')
            if d_car is not None:
                self.assertEqual(d_car.name, '测试车A')
                self.assertEqual(d_car.type, DEVICE_TYPE_CAR)
                self.assertIsNotNone(car.device(ID_CONSOLE), '车辆未发现控制台心跳')

            # 控制台单播指令, 车辆应收到并回 ACK
            car.set_packet_callback(
                lambda p, ip: car.send_to_id(
                    Packet.ack(car.opt.device_id, p.src, p.control), p.src))
            console.send_to_id(Packet.start_device(ID_CONSOLE, 0x01), 0x01)

            self.assertTrue(got_ack.wait(3.0), '未收到 ACK')
            self.assertEqual(ack_for[0][0], 0x01)
            self.assertEqual(ack_for[0][1], Control.START_DEVICE)
        finally:
            car.stop()
            console.stop()


if __name__ == '__main__':
    unittest.main(verbosity=2)
