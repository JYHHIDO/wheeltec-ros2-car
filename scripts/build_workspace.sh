#!/usr/bin/env bash
set -euo pipefail

# 在 ROS 2 Humble 环境内执行（容器内或宿主机）
# 用法:
#   ./scripts/build_workspace.sh core     # (默认) 编译核心导航/建图/底盘/雷达/GM通信闭环（推荐，速度快）
#   ./scripts/build_workspace.sh my_app   # 仅增量编译 my_app
#   ./scripts/build_workspace.sh full     # 尝试编译 src 下全部包（排除可选大型第三方源码 navigation2）

MODE="${1:-core}"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
WS_DIR="${WS_DIR:-$(cd "${SCRIPT_DIR}/../wheeltec_ros2" && pwd)}"

if [ ! -f /opt/ros/humble/setup.bash ]; then
  echo "[ERROR] 未检测到 /opt/ros/humble/setup.bash，请在 ROS 2 Humble 环境或 Docker 容器内运行此脚本。"
  exit 1
fi

set +u
source /opt/ros/humble/setup.bash
set -u

cd "${WS_DIR}"

CORE_PACKAGES=(
  serial
  ackermann_msgs
  tf2_tools
  wheeltec_robot_msg
  wheeltec_robot_urdf
  lslidar_msgs
  lslidar_driver
  turn_on_wheeltec_robot
  auto_relocalization
  nav2_waypoint_cycle
  nav2_custom_behaviors
  wheeltec_nav2
  openslam_gmapping
  slam_gmapping
  wheeltec_slam_toolbox
  wheeltec_cartographer
  wheeltec_robot_keyboard
  wheeltec_rviz2
  wheeltec_ultrasonic
  my_app
)

case "${MODE}" in
  core)
    echo "[INFO] 开始编译核心功能闭环（共 ${#CORE_PACKAGES[@]} 个包）..."
    colcon build \
      --symlink-install \
      --packages-select "${CORE_PACKAGES[@]}" \
      --cmake-args -DCMAKE_BUILD_TYPE=Release
    ;;
  my_app)
    echo "[INFO] 开始增量编译 my_app..."
    colcon build --symlink-install --packages-select my_app
    ;;
  full)
    echo "[INFO] 开始全量编译（默认跳过已有 apt 版本的 navigation2-humble 以避免树莓派内存溢出）..."
    colcon build \
      --symlink-install \
      --packages-skip-regex '^nav2_.*|^dwb_.*|^costmap_queue$|^nav_2d_.*|^navigation2$' \
      --continue-on-error \
      --cmake-args -DCMAKE_BUILD_TYPE=Release
    ;;
  *)
    echo "用法: $0 [core|my_app|full]"
    exit 1
    ;;
esac

echo "[OK] 编译完成！请执行: source ${WS_DIR}/install/setup.bash"
