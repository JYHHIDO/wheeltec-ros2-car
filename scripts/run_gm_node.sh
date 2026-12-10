#!/bin/bash
set -e
docker start ros2 >/dev/null 2>&1 || true
if ! docker exec ros2 python3 -c "import serial" >/dev/null 2>&1; then
  docker cp /usr/lib/python3/dist-packages/serial ros2:/usr/local/lib/python3.10/dist-packages/
fi
exec docker exec ros2 bash -lc "source /opt/ros/humble/setup.bash && source /home/wheeltec/wheeltec_ros2/install/setup.bash && ros2 run my_app gm_comm_node"
