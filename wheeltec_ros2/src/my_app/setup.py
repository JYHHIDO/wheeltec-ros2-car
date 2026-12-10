from setuptools import find_packages, setup

package_name = 'my_app'

setup(
    name=package_name,
    version='0.0.0',
    packages=find_packages(exclude=['test']),
    data_files=[
        ('share/ament_index/resource_index/packages',
            ['resource/' + package_name]),
        ('share/' + package_name, ['package.xml']),
    ],
    install_requires=['setuptools'],
    zip_safe=True,
    maintainer='wheeltec',
    maintainer_email='wheeltec@todo.todo',
    description='TODO: Package description',
    license='Apache-2.0',
    tests_require=['pytest'],
    entry_points={
        'console_scripts': [
            "get_robot_pose      = my_app.get_robot_pose      :main",     #声明可执行文件
            "nav_to_pose         = my_app.nav_to_pose         :main",
            "waypoint_flollower  = my_app.waypoint_flollower  :main",
            "arm_joint_publisher = my_app.arm_joint_publisher :main",
            "serial_nav2         = my_app.serial_nav2         :main",
            "test_serial         = my_app.test_serial         :main",
            "gm_comm_node        = my_app.gm_comm_node        :main",
        ],
    },
)
