#!/bin/bash
set -e
DIR="$(cd "$(dirname "$0")" && pwd)"
echo ">>> Restoring GOLDEN v2.4 big-map verified backup from $DIR ..."
docker start ros2 >/dev/null 2>&1 || true
docker exec ros2 bash -lc "pkill -INT -f \"gm_comm_node|wheeltec_nav2|lslidar_driver_node\" || true" >/dev/null 2>&1 || true
sleep 1

cp -a "$DIR/config/param_mini_mec.yaml" /home/wheeltec/wheeltec_ros2/src/wheeltec_robot_nav2/param/wheeltec_params/param_mini_mec.yaml
cp -a "$DIR/config/wheeltec_param.yaml" /home/wheeltec/wheeltec_ros2/src/turn_on_wheeltec_robot/config/wheeltec_param.yaml
cp -a "$DIR/map/WHEELTEC.pgm" /home/wheeltec/wheeltec_ros2/src/wheeltec_robot_nav2/map/WHEELTEC.pgm
cp -a "$DIR/map/WHEELTEC.yaml" /home/wheeltec/wheeltec_ros2/src/wheeltec_robot_nav2/map/WHEELTEC.yaml
cp -a "$DIR/scripts/"*.sh /home/wheeltec/
chmod +x /home/wheeltec/detect_myapp_version.sh /home/wheeltec/run_nav2_logged.sh /home/wheeltec/run_gm_logged.sh

docker exec ros2 bash -lc "rm -rf /home/wheeltec/wheeltec_ros2/{src,build,install}/my_app"
cp -a "$DIR/my_app" /home/wheeltec/wheeltec_ros2/src/my_app
/home/wheeltec/build_my_app.sh

echo ">>> Restore complete! Verifying MD5s:"
md5sum /home/wheeltec/wheeltec_ros2/src/my_app/my_app/gm_comm_node.py \
       /home/wheeltec/wheeltec_ros2/src/wheeltec_robot_nav2/param/wheeltec_params/param_mini_mec.yaml \
       /home/wheeltec/wheeltec_ros2/src/turn_on_wheeltec_robot/config/wheeltec_param.yaml \
       /home/wheeltec/wheeltec_ros2/src/wheeltec_robot_nav2/map/WHEELTEC.pgm
echo "Version detected: $(/home/wheeltec/detect_myapp_version.sh)"
