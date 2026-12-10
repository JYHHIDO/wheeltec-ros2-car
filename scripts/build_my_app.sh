#!/bin/bash
set -e
docker start ros2 >/dev/null 2>&1 || true
docker exec ros2 bash -lc "source /opt/ros/humble/setup.bash && cd /home/wheeltec/wheeltec_ros2 && colcon build --packages-select my_app --symlink-install"
echo "my_app 编译完成。运行前请执行：source /home/wheeltec/wheeltec_ros2/install/setup.bash"
