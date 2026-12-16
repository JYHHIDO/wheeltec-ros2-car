#!/bin/bash
set -eo pipefail
VERSION=$(/home/wheeltec/detect_myapp_version.sh)
LOG_DIR="/home/wheeltec/drive_logs/${VERSION}"
mkdir -p "$LOG_DIR"
TS=$(date +%Y%m%d_%H%M%S)
LOG_FILE="${LOG_DIR}/gm_${TS}.log"

GM_FILE="/home/wheeltec/wheeltec_ros2/src/my_app/my_app/gm_comm_node.py"
PGM_FILE="/home/wheeltec/wheeltec_ros2/src/wheeltec_robot_nav2/map/WHEELTEC.pgm"
PARAM_FILE="/home/wheeltec/wheeltec_ros2/src/wheeltec_robot_nav2/param/wheeltec_params/param_mini_mec.yaml"

{
  echo "================================================================"
  echo "Node        : gm_comm_node"
  echo "Version Tag : ${VERSION}"
  echo "Start Time  : $(date "+%Y-%m-%d %H:%M:%S")"
  echo "gm_comm MD5 : $(md5sum "$GM_FILE" 2>/dev/null | awk "{print \$1}")"
  echo "Map PGM MD5 : $(md5sum "$PGM_FILE" 2>/dev/null | awk "{print \$1}")"
  echo "Params MD5  : $(md5sum "$PARAM_FILE" 2>/dev/null | awk "{print \$1}")"
  echo "Extra Args  : $*"
  echo "================================================================"
} | tee "$LOG_FILE"

docker start ros2 >/dev/null 2>&1 || true
if ! docker exec ros2 python3 -c "import serial" >/dev/null 2>&1; then
  docker cp /usr/lib/python3/dist-packages/serial ros2:/usr/local/lib/python3.10/dist-packages/
fi

cleanup() {
  echo "[run_gm_logged] 正在停止容器内 gm_comm_node 进程..." | tee -a "$LOG_FILE"
  docker exec ros2 bash -lc "pkill -INT -f gm_comm_node || true" >/dev/null 2>&1 || true
  sleep 1
}
trap cleanup INT TERM

EXTRA_ARGS=""
if [ $# -gt 0 ]; then
  printf -v EXTRA_ARGS " %q" "$@"
fi

docker exec -e PYTHONUNBUFFERED=1 -e RCUTILS_LOGGING_BUFFERED_STREAM=0 ros2 bash -lc "source /opt/ros/humble/setup.bash && source /home/wheeltec/wheeltec_ros2/install/setup.bash && stdbuf -oL -eL ros2 run my_app gm_comm_node${EXTRA_ARGS}" 2>&1 \
  | awk -W interactive '{ print strftime("[%Y-%m-%d %H:%M:%S]"), $0; fflush(); }' \
  | tee -a "$LOG_FILE"
