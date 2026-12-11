#!/bin/bash
GM_FILE="/home/wheeltec/wheeltec_ros2/src/my_app/my_app/gm_comm_node.py"
if [ ! -f "$GM_FILE" ]; then
  echo "other"
elif grep -q "enable_reverse_parking" "$GM_FILE"; then
  echo "recommended"
elif grep -q "POINT_QINGSHAN" "$GM_FILE" && ! grep -q "check_position_health" "$GM_FILE"; then
  echo "replace_myapp"
elif grep -q "map_height.*1\.4" "$GM_FILE"; then
  echo "smallmap_main"
else
  echo "other"
fi
