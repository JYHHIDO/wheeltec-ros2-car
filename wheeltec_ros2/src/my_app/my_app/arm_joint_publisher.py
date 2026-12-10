#!/usr/bin/env python3
import rclpy
from rclpy.node import Node
from sensor_msgs.msg import JointState
from example_interfaces.srv import Trigger
import math

class ArmJointPublisher(Node):
    def __init__(self):
        super().__init__('arm_joint_publisher')
        
        # 声明参数
        self.declare_parameter('joint_count', 4)  # 发布的关节数量
        self.declare_parameter('publish_rate', 10.0)  # 发布频率 (Hz)
        self.declare_parameter('joint_prefix', 'joint')  # 关节名前缀
        self.declare_parameter('test_mode', 'home')  # home/grasp/release
        self.declare_parameter('action_duration', 2.0)  # 动作持续时间(秒)
        
        # 获取参数值
        self.joint_count = self.get_parameter('joint_count').value
        self.publish_rate = self.get_parameter('publish_rate').value
        self.joint_prefix = self.get_parameter('joint_prefix').value
        self.test_mode = self.get_parameter('test_mode').value
        self.action_duration = self.get_parameter('action_duration').value
        
        # 创建发布器
        self.publisher = self.create_publisher(
            JointState, 
            'joint_states', 
            10
        )
        
        # 初始化关节名称和位置
        self.joint_names = [f"{self.joint_prefix}{i+1}" for i in range(self.joint_count)]
        self.joint_positions = [0.0] * self.joint_count
        
        # 定时器
        self.timer = self.create_timer(1.0 / self.publish_rate, self.publish_joint_states)
        
        # 动作控制变量
        self.start_time = self.get_clock().now()
        self.action_start_time = self.start_time
        
        # 预设位置 (单位: 弧度) - 使用更明显的动作幅度
        self.home_positions = [0.0] * self.joint_count  # 初始位置
        self.grasp_positions = [0.8, -0.5, 1.5, 1.2]  # 抓取位置 (更明显的动作)
        self.release_positions = [-0.5, 0.5, 0.8, -0.5]  # 放回位置 (更明显的动作)
        
        # 创建抓取和放回服务
        self.grasp_service = self.create_service(
            Trigger, 'grasp', self.grasp_callback)
        self.release_service = self.create_service(
            Trigger, 'release', self.release_callback)
        
        self.get_logger().info(f"机械臂关节发布器已启动!")
        self.get_logger().info(f"关节数: {self.joint_count}, 频率: {self.publish_rate} Hz")
        self.get_logger().info(f"服务接口: /grasp 和 /release")
        self.get_logger().info(f"当前模式: {self.test_mode}")
    
    def grasp_callback(self, request, response):
        """抓取动作服务回调"""
        self.get_logger().info("收到抓取动作请求")
        self.set_action_mode('grasp')
        response.success = True
        response.message = "开始抓取动作"
        return response
    
    def release_callback(self, request, response):
        """放回动作服务回调"""
        self.get_logger().info("收到放回动作请求")
        self.set_action_mode('release')
        response.success = True
        response.message = "开始放回动作"
        return response
    
    def publish_joint_states(self):
        """发布关节状态的回调函数"""
        # 创建消息对象
        msg = JointState()
        msg.header.stamp = self.get_clock().now().to_msg()
        msg.header.frame_id = "arm_base"
        msg.name = self.joint_names
        
        # 更新关节位置
        self.update_joint_positions()
        
        msg.position = self.joint_positions
        
        # 发布消息
        self.publisher.publish(msg)
        self.get_logger().debug(f"关节状态: {[f'{x:.2f}' for x in self.joint_positions]}", 
                                throttle_duration_sec=1.0)
    
    def update_joint_positions(self):
        """更新关节位置"""
        current_time = self.get_clock().now()
        action_elapsed = (current_time - self.action_start_time).nanoseconds / 1e9
        
        if self.test_mode == 'home':
            # 归位位置
            self.joint_positions = self.home_positions.copy()
        
        elif self.test_mode == 'grasp':
            # 抓取动作
            self.execute_action(self.grasp_positions, action_elapsed)
            
            # 检查动作是否完成
            if action_elapsed >= self.action_duration:
                self.get_logger().info("抓取动作完成! 返回初始位置")
                self.test_mode = 'home'
                self.action_start_time = current_time
        
        elif self.test_mode == 'release':
            # 放回动作
            self.execute_action(self.release_positions, action_elapsed)
            
            # 检查动作是否完成
            if action_elapsed >= self.action_duration:
                self.get_logger().info("放回动作完成! 返回初始位置")
                self.test_mode = 'home'
                self.action_start_time = current_time
    
    def execute_action(self, target_positions, elapsed_time):
        """
        执行平滑的动作过渡
        :param target_positions: 目标位置列表
        :param elapsed_time: 当前动作已执行时间
        """
        # 计算过渡比例 (0.0 - 1.0)
        t = min(1.0, elapsed_time / self.action_duration)
        
        # 使用平滑的过渡函数
        t_smooth = t * t * (3 - 2 * t)
        
        # 应用过渡
        for i in range(min(self.joint_count, len(target_positions))):
            start_pos = self.home_positions[i]
            end_pos = target_positions[i]
            self.joint_positions[i] = start_pos + t_smooth * (end_pos - start_pos)
        
        # 记录调试信息
        self.get_logger().debug(
            f"动作进度: {t_smooth*100:.1f}% | 关节位置: {[f'{p:.2f}' for p in self.joint_positions]}",
            throttle_duration_sec=0.5
        )
    
    def set_action_mode(self, action_name):
        """
        设置动作模式并重置计时器
        :param action_name: 动作名称 ('grasp' 或 'release')
        """
        if action_name in ['grasp', 'release']:
            self.test_mode = action_name
            self.action_start_time = self.get_clock().now()
            self.get_logger().info(f"开始执行 {action_name} 动作 (持续时间: {self.action_duration}秒)")
        else:
            self.get_logger().warning(f"未知动作模式: {action_name}")

def main(args=None):
    rclpy.init(args=args)
    
    try:
        # 创建节点
        publisher = ArmJointPublisher()
        
        # 设置日志级别为 INFO 以便查看更多信息
        publisher.get_logger().set_level(rclpy.logging.LoggingSeverity.INFO)
        
        # 旋转节点
        rclpy.spin(publisher)
    
    except KeyboardInterrupt:
        pass
    except Exception as e:
        if 'publisher' in locals():
            publisher.get_logger().error(f"发生错误: {str(e)}")
        else:
            print(f"初始化前发生错误: {str(e)}")
    finally:
        # 清理
        if 'publisher' in locals():
            publisher.destroy_node()
        rclpy.shutdown()

if __name__ == '__main__':
    main()