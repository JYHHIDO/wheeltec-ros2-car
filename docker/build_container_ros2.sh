# Default parameter
IMAGE_NAME="ros2"
CONTAINER_NAME="ros2"
TAG_PREFIX="wheeltec_V1.1"

USER_ID="$(id -u)"

if [ USER_ID != 0 ]; then
USER_ID=1000;
else
USER_ID=${USER_ID};
fi

# Mount path Settings 
XSOCK=/tmp/.X11-unix
XAUTH=$HOME/.Xauthority
SHARED_ROBOT_HOST_DIR=$HOME/wheeltec_ros2
SHARED_HOST_DIR=$HOME/ros2_shared_dir
SHARED_ROBOT_DIR=/home/wheeltec/wheeltec_ros2

VOLUMES="--volume=$XSOCK:$XSOCK:rw
         --volume=$XAUTH:$XAUTH:rw
         --volume=$SHARED_HOST_DIR:$SHARED_HOST_DIR:rw
         --volume=/dev:/dev:rw
	 --volume=$SHARED_ROBOT_HOST_DIR:$SHARED_ROBOT_DIR:rw"
#	 --volume=$SHARED_MOVEIT_HOST_DIR:$SHARED_MOVEIT_DIR:rw

# Create the shared directory in advance to ensure it is owned by the host user
mkdir -p $SHARED_HOST_DIR 

# Create container to run the rospackages
docker run -d \
  -it \
  --name=$CONTAINER_NAME \
  --hostname=wheeltec \
  --privileged \
  --net=host \
  -e DISPLAY=localhost:10.0 \
  -e XAUTHORITY=$XAUTH \
  -e USER_ID=$USER_ID \
  $VOLUMES \
  $IMAGE_NAME:$TAG_PREFIX 
