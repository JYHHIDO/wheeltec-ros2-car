import os
from launch import LaunchDescription
import launch_ros.actions

def generate_launch_description():
    auto_relocalization = launch_ros.actions.Node(
            package='auto_relocalization', 
            executable='simple_relocalization', 
            name='auto_relocalization',
            #output='screen',
    )
    return LaunchDescription([
        auto_relocalization
    ])

