#!/usr/bin/env python3
import rclpy
from rclpy.node import Node
import serial
import serial.tools.list_ports
from std_msgs.msg import String  # ROS 2的标准字符串消息类型

class SerialTestNode(Node):
    def __init__(self):
        super().__init__('serial_test_node') 

        # 声明参数
        self.declare_parameter('port', '/dev/ttyAMA0')  #/dev/rpi_ch343
        #'/dev/ttyCH343USB1')
        self.declare_parameter('baudrate', 9600)

        # 获取参数
        port = self.get_parameter('port').value
        baudrate = self.get_parameter('baudrate').value

        # 初始化串口
        try:
            self.serial = serial.Serial(port, baudrate, timeout=1)
            self.get_logger().info(f"串口已连接: {port} @ {baudrate}bps")
        except serial.SerialException as e:
            self.get_logger().error(f"串口连接失败: {e}")
            rclpy.shutdown()
            return

        # 创建定时器定期发送测试数据
        self.timer = self.create_timer(3.0, self.send_test_data)

        # 创建订阅接收数据
        self.create_subscription(
            String, 'serial_in',
            self.receive_data_callback, 10)

    def send_test_data(self):
        """发送测试数据，每次递增中间两个字节，并计算校验和"""
        # 创建静态计数器（范围0-25）
        if not hasattr(self, 'test_counter'):
            self.test_counter = 0x00  # 初始值为16
            
        # 准备基本数据帧（尚未包含校验和）
        length_byte = 0x05  # 长度
        function_byte = 0x41  # 功能码
        counter_high = (self.test_counter >> 8) & 0xFF  # 高字节
        counter_low = self.test_counter & 0xFF          # 低字节
        tail = 0xEF       # 帧尾
        
        # 计算校验和：异或第2-5字节
        checksum = length_byte ^ function_byte ^ counter_high ^ counter_low
        
        # 构建完整的数据包
        data_packet = bytearray([
            0x7E,          # 帧头
            length_byte,    # 长度
            function_byte,  # 功能码
            counter_high,   # 计数器高字节
            counter_low,    # 计数器低字节
            checksum,       # 校验和 (这是第6位)
            tail           # 帧尾
        ])
        
        try:
            # 发送数据
            self.serial.write(data_packet)
            
            # 格式化的数据字符串用于日志
            hex_str = ' '.join([f"{b:02X}" for b in data_packet])
            
            self.get_logger().info(
                f"已发送测试数据: {hex_str}\n"
                f"  校验和计算: {length_byte:02X} ^{function_byte:02X} "
                f"^{counter_high:02X} ^{counter_low:02X} = {checksum:02X}"
            )
            
            # 递增计数器 (0x00-0x19 -> 0-25)
            self.test_counter += 1
            if self.test_counter > 0x19:  # 超过25(0x19)重置
                self.test_counter = 0x00
                
        except serial.SerialException as e:
            self.get_logger().error(f"发送失败: {e}")

    def receive_data_callback(self, msg):
        """接收数据回调"""
        self.get_logger().info(f"收到数据: {msg.data}")

def main(args=None):
    rclpy.init(args=args)
    node = SerialTestNode()
    rclpy.spin(node)
    node.destroy_node()
    rclpy.shutdown()

if __name__ == '__main__':
    main()
