#!/bin/bash
set -eo pipefail
VERSION=$(/home/wheeltec/detect_myapp_version.sh)
LOG_DIR="/home/wheeltec/drive_logs/${VERSION}"
mkdir -p "$LOG_DIR"
TS=$(date +%Y%m%d_%H%M%S)
LOG_FILE="${LOG_DIR}/nav2_${TS}.log"

GM_FILE="/home/wheeltec/wheeltec_ros2/src/my_app/my_app/gm_comm_node.py"
PGM_FILE="/home/wheeltec/wheeltec_ros2/src/wheeltec_robot_nav2/map/WHEELTEC.pgm"
PARAM_FILE="/home/wheeltec/wheeltec_ros2/src/wheeltec_robot_nav2/param/wheeltec_params/param_mini_mec.yaml"

{
  echo "================================================================"
  echo "Node        : wheeltec_nav2"
  echo "Version Tag : ${VERSION}"
  echo "Start Time  : $(date "+%Y-%m-%d %H:%M:%S")"
  echo "gm_comm MD5 : $(md5sum "$GM_FILE" 2>/dev/null | awk "{print \$1}")"
  echo "Map PGM MD5 : $(md5sum "$PGM_FILE" 2>/dev/null | awk "{print \$1}")"
  echo "Params MD5  : $(md5sum "$PARAM_FILE" 2>/dev/null | awk "{print \$1}")"
  echo "Extra Args  : $*"
  echo "================================================================"
} | tee "$LOG_FILE"

docker start ros2 >/dev/null 2>&1 || true

# 启动前防呆(v2.7.1)：不仅清理键盘/建图/Nav2，同时清理建图 launch 连带残留的底盘/IMU/EKF/雷达/TF 进程，
# 彻底杜绝串口冲突导致 wheeltec_robot_node 崩溃和双 ImuProcessor 互相打架漂移！
CONFLICT_REPORT=$(docker exec ros2 bash -lc '
  patterns=(
    "[w]heeltec_keyboard"
    "[s]lam_gmapping"
    "[s]lam_toolbox"
    "[c]artographer_node"
    "[w]heeltec_nav2\.launch\.py"
    "[c]omponent_container_isolated"
    "[w]heeltec_robot_node"
    "[I]muProcessor"
    "[e]kf_node"
    "[l]slidar_driver_node"
    "[r]obot_state_publisher"
    "[j]oint_state_publisher"
    "[s]tatic_transform_publisher"
  )
  found=0
  for pat in "${patterns[@]}"; do
    if pgrep -fa "$pat" >/dev/null 2>&1; then
      found=1
      echo "[run_nav2_logged] 检测到冲突/残留进程，正在自动清理 ($pat):"
      pgrep -fa "$pat" || true
      pkill -INT -f "$pat" 2>/dev/null || true
    fi
  done
  if [ "$found" -eq 1 ]; then
    sleep 2
    for pat in "${patterns[@]}"; do
      if pgrep -fa "$pat" >/dev/null 2>&1; then
        echo "[run_nav2_logged] 进程未响应 SIGINT，强制清理 ($pat)..."
        pkill -9 -f "$pat" 2>/dev/null || true
      fi
    done
    sleep 1
  fi
' 2>&1 || true)

if [ -n "$CONFLICT_REPORT" ]; then
  echo "$CONFLICT_REPORT" | tee -a "$LOG_FILE"
else
  echo "[run_nav2_logged] 启动前自检通过：无残留键盘/建图/底盘/IMU/Nav2 冲突进程。" | tee -a "$LOG_FILE"
fi

cleanup() {
  echo "[run_nav2_logged] 正在停止容器内 Nav2 及相关驱动进程..." | tee -a "$LOG_FILE"
  docker exec ros2 bash -lc '
    for pat in "[w]heeltec_nav2\.launch\.py" "[c]omponent_container_isolated" "[w]heeltec_robot_node" "[I]muProcessor" "[e]kf_node" "[l]slidar_driver_node"; do
      pkill -INT -f "$pat" 2>/dev/null || true
    done
    sleep 2
    for pat in "[c]omponent_container_isolated" "[w]heeltec_robot_node" "[I]muProcessor" "[e]kf_node" "[l]slidar_driver_node"; do
      pkill -9 -f "$pat" 2>/dev/null || true
    done
  ' >/dev/null 2>&1 || true
}
trap cleanup INT TERM

EXTRA_ARGS=""
if [ $# -gt 0 ]; then
  printf -v EXTRA_ARGS " %q" "$@"
fi

docker exec -e PYTHONUNBUFFERED=1 -e RCUTILS_LOGGING_BUFFERED_STREAM=0 ros2 bash -lc "source /opt/ros/humble/setup.bash && source /home/wheeltec/wheeltec_ros2/install/setup.bash && stdbuf -oL -eL ros2 launch wheeltec_nav2 wheeltec_nav2.launch.py${EXTRA_ARGS}" 2>&1 \
  | awk -W interactive '{ print strftime("[%Y-%m-%d %H:%M:%S]"), $0; fflush(); }' \
  | tee -a "$LOG_FILE"
