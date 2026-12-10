FROM osrf/ros:humble-desktop

ENV DEBIAN_FRONTEND=noninteractive
ENV ROS_DISTRO=humble
ENV WORKSPACE=/home/wheeltec/wheeltec_ros2

# Install system build tools and ROS 2 Humble dependencies required by the robot stack
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    cmake \
    git \
    curl \
    wget \
    vim \
    net-tools \
    iputils-ping \
    usbutils \
    udev \
    libpcap-dev \
    libboost-all-dev \
    libeigen3-dev \
    libglog-dev \
    libusb-1.0-0-dev \
    python3-pip \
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
    ros-humble-turtlesim \
    && rm -rf /var/lib/apt/lists/*

# Ensure workspace path matches the original Wheeltec container layout
RUN mkdir -p ${WORKSPACE}/src /home/wheeltec/ros2_shared_dir

# Auto-source ROS 2 and workspace setup in interactive shells
RUN echo 'source /opt/ros/humble/setup.bash' >> /root/.bashrc && \
    echo 'if [ -f /home/wheeltec/wheeltec_ros2/install/setup.bash ]; then source /home/wheeltec/wheeltec_ros2/install/setup.bash; fi' >> /root/.bashrc

WORKDIR ${WORKSPACE}
CMD ["/bin/bash"]
