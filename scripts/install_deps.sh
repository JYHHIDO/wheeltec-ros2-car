#!/usr/bin/env bash
set -euo pipefail

# 在 Ubuntu 22.04 + ROS 2 Humble 宿主机或容器内安装全部运行与编译依赖
if [ "$(id -u)" -ne 0 ]; then
  SUDO="sudo"
else
  SUDO=""
fi

$SUDO apt-get update
$SUDO apt-get install -y --no-install-recommends \
  build-essential \
  cmake \
  libpcap-dev \
  libboost-all-dev \
  libeigen3-dev \
  libglog-dev \
  libusb-1.0-0-dev \
  python3-colcon-common-extensions \
  python3-rosdep \
  python3-serial \
  python3-transforms3d \
  python3-yaml \
  ros-humble-navigation2 \
  ros-humble-nav2-bringup \
  ros-humble-nav2-simple-commander \
  ros-humble-nav2-mppi-controller \
  ros-humble-nav2-rotation-shim-controller \
  ros-humble-slam-toolbox \
  ros-humble-cartographer-ros \
  ros-humble-robot-localization \
  ros-humble-robot-state-publisher \
  ros-humble-joint-state-publisher \
  ros-humble-xacro \
  ros-humble-tf-transformations \
  ros-humble-tf2-tools \
  ros-humble-imu-tools \
  ros-humble-rviz-imu-plugin \
  ros-humble-pointcloud-to-laserscan \
  ros-humble-teleop-twist-keyboard \
  ros-humble-teleop-twist-joy \
  ros-humble-joy \
  ros-humble-usb-cam \
  ros-humble-image-transport-plugins \
  ros-humble-diagnostic-updater \
  ros-humble-ackermann-msgs \
  ros-humble-turtlesim

echo "[OK] ROS 2 Humble 系统与 Python 依赖安装完成。"
