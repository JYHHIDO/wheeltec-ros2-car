#!/usr/bin/env python3
import rclpy
from rclpy.node import Node
from geometry_msgs.msg import PoseStamped
from nav_msgs.msg import Odometry
try:
    from nav2_simple_commander.robot_navigator import BasicNavigator, TaskResult
except ImportError:                      # 兼容旧版：拿不到 TaskResult 时按“到达即成功”处理
    TaskResult = None
from tf2_ros import TransformListener, Buffer                       # 坐标监听器
import math                                                         # 角度转弧度函数
import serial
import struct
import threading
import time
import queue

# 定义帧头和帧尾常量
FRAME_HEADER = 0xAA
FRAME_TAIL = 0x3C
VOICE_FRAME_HEADER = 0x7E
VOICE_FRAME_TAIL = 0xEF

# ========== 任务点配置（地图坐标系，米）==========
POINT_HOME     = (0.0, 0.0)   # 返航点（起点）
POINT_QINGSHAN = (1.63, 1.0)   # 青山村
POINT_SHIQIAO  = (1.63, -1.0)  # 石桥村

POINT_RADIUS = 0.08   # 任务点判定半径（米，8cm）


class SerialCommNode(Node):
    def __init__(self):
        super().__init__('serial_comm_node')

        # 声明参数 - 导航串口
        self.declare_parameter('nav_port', '/dev/ttyACM0')  # 导航通信串口
        self.declare_parameter('nav_baudrate', 115200)       # 导航通信波特率

        # 声明参数 - 语音串口
        self.declare_parameter('voice_port', '/dev/ttyAMA0')  # 语音模块串口
        self.declare_parameter('voice_baudrate', 9600)        # 语音模块波特率

        # 获取参数值
        self.nav_port = self.get_parameter('nav_port').value
        self.nav_baudrate = self.get_parameter('nav_baudrate').value
        self.voice_port = self.get_parameter('voice_port').value
        self.voice_baudrate = self.get_parameter('voice_baudrate').value

        # 初始化当前位置
        self.current_x = 0.0
        self.current_y = 0.0
        self.navigating = False         # 导航状态标志

        # 创建导航器
        self.navigator = BasicNavigator()
        self.current_task_name = None     # 当前任务点名称(青山村/石桥村/None)
        self.nav_goal = None              # 本次语义导航目标(x,y)，用于到达记录
        self.nav_completed = False        # 导航成功完成标志（到达才记录位姿）
        self.get_logger().info("等待导航系统激活...")
        self.navigator.waitUntilNav2Active()
        self.get_logger().info("导航系统已激活")

        # TF监听器初始化
        self.buffer_ = Buffer()
        self.listener_ = TransformListener(self.buffer_, self)

        # 位置发布定时器 - 初始时不启动
        self.tf_timer = None
        # 导航状态监控定时器
        self.nav_monitor_timer = None

        # 打开导航串口
        self.nav_serial = None
        self.open_nav_serial()

        # 打开语音串口
        self.voice_serial = None
        self.open_voice_serial()
        # 添加串口状态检查
        if self.voice_serial is None:
            self.get_logger().error("语音串口初始化失败！")
        else:
            self.get_logger().info(f"语音串口状态: {self.voice_serial.is_open}")

        # 创建接收线程
        self.running = True
        self.receive_thread = threading.Thread(target=self.receive_data)
        self.receive_thread.daemon = True
        self.receive_thread.start()

        # 数据接收队列
        self.data_queue = queue.Queue()

        # 数据处理定时器
        self.process_timer = self.create_timer(0.01, self.process_received_data)  # 10ms

        self.send_voice_command(0x00, 0x01)  # 发送语音指令1
        self.get_logger().info(f"串口通信节点已启动")

    def open_nav_serial(self):
        """打开导航通信串口"""
        try:
            self.nav_serial = serial.Serial(port=self.nav_port,
                                            baudrate=self.nav_baudrate,
                                            timeout=0.2)  # 200ms超时
            self.get_logger().info(f"导航串口开启成功: {self.nav_port} @ {self.nav_baudrate}bps")
        except serial.SerialException as e:
            self.get_logger().error(f"开启导航串口失败: {str(e)}")
            self.nav_serial = None

    def open_voice_serial(self):
        """打开语音模块串口"""
        try:
            self.voice_serial = serial.Serial(port=self.voice_port, baudrate=self.voice_baudrate, timeout=1, rtscts=False, dsrdtr=False)  # 200ms超时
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

    def start_tf_publishing(self):
        """启动位置发布定时器"""
        if self.tf_timer is None or self.tf_timer.is_canceled():
            self.tf_timer = self.create_timer(0.1, self.publish_tf_odom)
            self.get_logger().info("启动位置发布")

    def stop_tf_publishing(self):
        """停止位置发布定时器"""
        if self.tf_timer is not None and not self.tf_timer.is_canceled():
            self.tf_timer.cancel()
            self.get_logger().info("停止位置发布")

    def publish_tf_odom(self):
        """从TF获取位置并发布为里程计消息"""
        try:
            # 获取map到base_footprint的变换
            result = self.buffer_.lookup_transform('map', 'base_footprint',
                                                      rclpy.time.Time(seconds=0),
                                                      timeout=rclpy.time.Duration(seconds=0.1))

            transform = result.transform

            self.get_logger().info(f'map到base_footprint:{transform.translation}')

            # 填充位置信息
            flag = 0XBB		#发送的是小车当前位置
            self.current_x = transform.translation.x
            self.current_y = transform.translation.y

            self.send_current_position(flag, self.current_x, self.current_y)

        except Exception as e:
            self.get_logger().warn(f'TF获取失败: {str(e)}', throttle_duration_sec=5)

    def send_current_position(self, falg, x, y):
        # 确保导航串口已打开
        if self.nav_serial is None or not self.nav_serial.is_open:
            self.get_logger().warning("导航串口未打开，尝试重新连接...")
            self.open_nav_serial()
            return

        # 准备发送数据帧
        tx_data = bytearray()
        tx_data.append(0xAA)    # 帧头
        tx_data.append(falg)    # flag

        # 机器人y轴的位置
        transition = int(y * 100)
        transition = -transition
        transition = transition + 15
        if transition < 0:     # 如果位置为负值则跳过，不发送位置信息
            return
        tx_data.extend(transition.to_bytes(2, byteorder='big', signed=True))

        # 机器人x轴的位置
        transition = int(x * 100)
        transition = transition + 20
        if transition < 0:     # 如果位置为负值则跳过，不发送位置信息
            return
        tx_data.extend(transition.to_bytes(2, byteorder='big', signed=True))

        # 帧尾 (1字节)
        tx_data.append(0x3C)

        try:
            # 发送数据
            self.nav_serial.write(tx_data)
        except serial.SerialException as e:
            self.get_logger().error(f"串口发送失败: {str(e)}")
            self.nav_serial.close()
            self.nav_serial = None

    def receive_data(self):
        """接收导航串口数据的线程"""
        self.get_logger().info("导航串口接收线程启动")
        while self.running and rclpy.ok():
            # 检查串口是否打开
            if self.nav_serial is None or not self.nav_serial.is_open:
                time.sleep(0.1)
                continue

            try:
                # 读取可用数据
                bytes_available = self.nav_serial.in_waiting
                if bytes_available > 0:
                    new_data = self.nav_serial.read(bytes_available)
                    self.data_queue.put(new_data)
                else:
                    time.sleep(0.01)  # 无数据时短暂休眠
            except serial.SerialException as e:
                self.get_logger().error(f"导航串口接收异常: {str(e)}")
                time.sleep(0.1)
                # 尝试重新打开串口
                self.open_nav_serial()

        self.get_logger().info("导航串口接收线程结束")

    def process_received_data(self):
        if self.data_queue.empty():     # 检查数据队列是否为空，避免无效操作
            return

        # 获取队列中的所有数据
        buffer = bytearray()                        # 创建临时缓冲区，用于存储从队列中取出的所有数据

        # 将所有队列中的数据取出合并到缓冲区
        while not self.data_queue.empty():
            buffer.extend(self.data_queue.get())    # 从队列中取出一个数据块并添加到缓冲区末尾

        # 处理缓冲区数据
        while len(buffer) >= 7:  # 最小帧长度
            # 查找帧头
            try:
                header_index = buffer.index(FRAME_HEADER)   # 使用字节数组的index方法查找帧头的位置
            except ValueError:
                buffer.clear()                              # 没有找到帧头，清空缓冲区
                return

            # 移除帧头前的数据（无效数据或前帧残留）
            if header_index > 0:
                buffer = buffer[header_index:]              # 只保留从帧头开始到末尾的数据

            # 检查是否有完整帧
            if len(buffer) < 7:
                return                                      # 等待更多数据

            # 提取一个完整帧数据（7字节）
            frame = buffer[:7]

            # 提取标志位
            flag1 = frame[1]

            # 提取目标点X坐标
            target_x_bytes = frame[4:6]                                 # 1. struct.unpack('<h', ...) 解析小端序有符号短整数
            target_x = struct.unpack('>h', target_x_bytes)[0] / 100.0   # 2. 除以100.0 将毫米单位转换为li米
            target_x = target_x - 0.15

            # 提取目标点Y坐标
            target_y_bytes = frame[2:4]
            target_y = struct.unpack('>h', target_y_bytes)[0] / 100.0
            target_y = -target_y
            target_y = target_y + 0.2

            # 验证帧尾
            frame_tail = frame[6]

            # 验证校验和和帧尾  received_checksum == calculated_checksum and
            if frame_tail == FRAME_TAIL:
                # 有效帧 - 处理数据
                self.handle_received_data(flag1, target_x, target_y)
                # 移除已处理帧
                buffer = buffer[7:]
            else:
                # 无效帧 - 移除帧头并继续
                self.get_logger().warning("无效帧: 校验和或帧尾错误")
                buffer = buffer[1:]

    def handle_received_data(self, flag1, target_x, target_y):
        # self.get_logger().info(f"收到目标点: x={target_x:.2f}, y={target_y:.2f}, 标志位: {flag1}")

        # 标志位1: 小车导航到目标点
        if flag1 == 0xB1:
            # 检查是否正在导航
            if self.navigating:
                self.get_logger().warning("当前已有导航任务进行中，取消前一个任务")
                self.cancel_navigation()
            name = self.point_name(target_x, target_y)
            if name == '青山村':
                self.send_voice_command(0x00, 0x07)  # 语音：出发去青山村
            elif name == '石桥村':
                self.send_voice_command(0x00, 0x08)  # 语音：出发去石桥村
            self.get_logger().info(f"小车执行导航到目标点 ({target_x:.2f}, {target_y:.2f}) 任务点={name}")
            self.navigate_to_goal(target_x, target_y)

        # 标志位2: 结束任务，开始返航。
        elif flag1 == 0xCF:
            # 检查是否正在导航
            if self.navigating:
                self.get_logger().warning("当前已有导航任务进行中，取消前一个任务")
                self.cancel_navigation()
            pose = self.get_current_pose()
            near_home = pose is not None and abs(pose[0]) <= 0.4 and abs(pose[1]) <= 0.4
            if not near_home:
                self.send_voice_command(0x00, 0x09)  # 语音：开始返航
            self.get_logger().info("结束任务，开始返航")
            self.navigate_to_goal(POINT_HOME[0], POINT_HOME[1])

        # 标志位3: 播报语音：分拣物资
        elif flag1 == 0xD0:
            self.send_voice_command(0x00, 0x0A)
            self.get_logger().info(f"停止分拣")
        elif flag1 == 0xD1:
            self.send_voice_command(0x00, 0x02)  # 结束任务，开始返航。
            self.get_logger().info(f"分拣急救包")
        elif flag1 == 0xD2:
            self.send_voice_command(0x00, 0x03)  # 结束任务，开始返航。
            self.get_logger().info(f"分拣食物")
        elif flag1 == 0xD3:
            self.send_voice_command(0x00, 0x04)  # 结束任务，开始返航。
            self.get_logger().info(f"分拣饮用水")


        #else:
            #self.get_logger().warning(f"未知标志位: {flag1}")

    def point_name(self, x, y):
        """返回任务点名称(青山村/石桥村)，不在任务点范围内返回 None"""
        for name, (cx, cy) in (('青山村', POINT_QINGSHAN), ('石桥村', POINT_SHIQIAO)):
            if abs(x - cx) <= POINT_RADIUS and abs(y - cy) <= POINT_RADIUS:
                return name
        return None

    def get_current_pose(self):
        """返回 map 系下当前位姿 (x, y, yaw)，失败返回 None"""
        try:
            t = self.buffer_.lookup_transform('map', 'base_footprint',
                                              rclpy.time.Time(seconds=0),
                                              timeout=rclpy.time.Duration(seconds=0.05))
            q = t.transform.rotation
            yaw = math.atan2(2.0 * (q.w * q.z + q.x * q.y),
                             1.0 - 2.0 * (q.y * q.y + q.z * q.z))
            return (t.transform.translation.x, t.transform.translation.y, yaw)
        except Exception:
            return None

    def navigate_to_goal(self, x, y):
        """非阻塞方式启动导航"""
        # 启动位置发布定时器
        self.start_tf_publishing()
        self.navigating = True
        self.current_task_name = self.point_name(x, y)
        self.nav_goal = (x, y)            # 语义目标（石桥记录中心点）
        self.nav_completed = False

        # 创建目标位姿
        goal_pose = PoseStamped()
        goal_pose.header.frame_id = 'map'
        goal_pose.header.stamp = self.get_clock().now().to_msg()
        goal_pose.pose.position.x = x
        goal_pose.pose.position.y = y

        if abs(x - POINT_HOME[0]) < 1e-6 and abs(y - POINT_HOME[1]) < 1e-6:
            yaw = 0.0   # 返航点，默认朝 +x
        elif self.current_task_name == '石桥村':
            # 石桥村固定朝向：车头朝 +y（即朝青山村方向）
            yaw = math.pi / 2.0
        elif self.current_task_name == '青山村':
            # 青山村固定朝向：车头朝 -y（即朝石桥村方向）
            yaw = -math.pi / 2.0
        else:
            # 自定义点：车头朝向目标点的方向
            pose = self.get_current_pose()
            if pose is not None:
                yaw = math.atan2(y - pose[1], x - pose[0])
            else:
                yaw = math.atan2(y, x)

        # 转换为四元数
        goal_pose.pose.orientation.z = math.sin(yaw / 2)
        goal_pose.pose.orientation.w = math.cos(yaw / 2)

        # 发送导航目标
        self.navigator.goToPose(goal_pose)
        self.get_logger().info(
            f"已发送导航目标: ({goal_pose.pose.position.x:.2f}, {goal_pose.pose.position.y:.2f}) yaw={yaw:.2f}")

        # 启动导航状态监控定时器（非阻塞）
        self.start_nav_monitoring()

    def start_nav_monitoring(self):
        """启动导航状态监控定时器"""
        # 如果已有定时器，先取消
        if self.nav_monitor_timer and not self.nav_monitor_timer.is_canceled():
            self.nav_monitor_timer.cancel()

        # 创建新定时器（100ms检查一次）
        self.nav_monitor_timer = self.create_timer(0.1, self.check_nav_status)
        self.get_logger().info("启动导航状态监控")

    def check_nav_status(self):
        """检查导航状态（非阻塞）"""
        if not self.navigator.isTaskComplete():
            # 获取并处理导航反馈
            feedback = self.navigator.getFeedback()
            if feedback and hasattr(feedback, 'distance_remaining'):
                self.get_logger().info(f"剩余距离: {feedback.distance_remaining:.2f}米")
            return

        # 导航完成
        result = self.navigator.getResult()
        self.get_logger().info(f"导航结果: {result}")

        if TaskResult is None or result == TaskResult.SUCCEEDED:
            self.nav_completed = True
            if self.current_task_name == '青山村':
                self.send_voice_command(0x00, 0x05)  # 语音播报：青山村
                self.get_logger().info("语音播报：青山村")
            elif self.current_task_name == '石桥村':
                self.send_voice_command(0x00, 0x06)  # 语音播报：石桥村
                self.get_logger().info("语音播报：石桥村")
            else:
                self.get_logger().info("到达，无语音播报")
        else:
            self.get_logger().warning("导航未成功，不播报到达")
        self._finish_navigation()

    def _finish_navigation(self):
        """导航收尾：停止状态监控与位置发布"""
        if self.nav_monitor_timer and not self.nav_monitor_timer.is_canceled():
            self.nav_monitor_timer.cancel()
        # 到达位姿记录：用于核对停车偏差（仅成功到达时打）
        if self.nav_completed and self.nav_goal is not None:
            pose = self.get_current_pose()
            if pose is not None:
                gx, gy = self.nav_goal
                self.get_logger().info(
                    f"到达记录 目标=({gx:.2f},{gy:.2f}) 实际=({pose[0]:.3f},{pose[1]:.3f}) "
                    f"偏差=({pose[0]-gx:+.3f},{pose[1]-gy:+.3f}) 距离={math.hypot(pose[0]-gx, pose[1]-gy):.3f}m "
                    f"yaw={math.degrees(pose[2]):.1f}deg")
        self.nav_completed = False
        self.stop_tf_publishing()
        self.navigating = False

    def cancel_navigation(self):
        """取消当前导航任务"""
        if self.navigating:
            self.get_logger().info("取消当前导航任务")
            self.navigator.cancelTask()
            self._finish_navigation()
        self.nav_completed = False

    def destroy_node(self):
        self.running = False                                # 1. 设置停止标志（通知线程退出）
        if self.navigating:                                 #  . 停止位置发布
            self.stop_tf_publishing()
        if self.receive_thread.is_alive():                  # 2. 检查接收线程是否仍在运行
            self.receive_thread.join()                      # 3. 等待接收线程结束
        if self.nav_serial and self.nav_serial.is_open:     # 关闭导航串口
            self.nav_serial.close()
            self.get_logger().info("已关闭导航串口")
        if self.voice_serial and self.voice_serial.is_open: # 关闭语音串口
            self.voice_serial.close()
            self.get_logger().info("已关闭语音串口")
        self.get_logger().info("串口通信节点已关闭")           # 6. 记录关闭信息
        super().destroy_node()                              # 7. 调用父类的销毁方法（完成标准ROS节点销毁流程）

def main(args=None):
    rclpy.init(args=args)                   # 1. 初始化ROS2客户端库
    node = SerialCommNode()                 # 2. 创建节点实例
    try:
        rclpy.spin(node)                    # 3. 启动节点主循环
    except KeyboardInterrupt:
        pass                                # 4. 处理键盘中断（Ctrl+C）
    finally:
        node.destroy_node()                 # 5. 确保资源清理
        rclpy.shutdown()                    # 6. 关闭ROS2系统

if __name__ == '__main__':
    main()