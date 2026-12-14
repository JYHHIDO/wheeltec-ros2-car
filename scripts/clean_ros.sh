#!/bin/bash
docker start ros2 >/dev/null 2>&1 || true
docker exec ros2 bash -lc '
  patterns=(
    "[w]heeltec_keyboard"
    "[s]lam_gmapping"
    "[s]lam_toolbox"
    "[c]artographer_node"
    "[w]heeltec_nav2\.launch\.py"
    "[c]omponent_container_isolated"
    "[g]m_comm_node"
    "[w]heeltec_robot_node"
    "[I]muProcessor"
    "[e]kf_node"
    "[l]slidar_driver_node"
    "[r]obot_state_publisher"
    "[j]oint_state_publisher"
    "[s]tatic_transform_publisher"
  )
  for pat in "${patterns[@]}"; do pkill -INT -f "$pat" 2>/dev/null || true; done
  sleep 1
  for pat in "${patterns[@]}"; do pkill -9 -f "$pat" 2>/dev/null || true; done
'
echo "[clean_ros] 容器内所有旧建图/导航/底盘/IMU/雷达残留进程已清理干净。"
