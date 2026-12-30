# 大图切换修改日志

> **⭐ 当前着重标注 · 黄金验收里程碑版本：`v2.4-GOLDEN-bigmap-verified`（2026-12-14 实车闭环通过）**
> - **实测表现**：`P ↔ 石桥村` 连跑 3 段（去程 24.4s → 返航 18.0s 误差仅 **7.9 cm / 0.3°** → 再次去程 ~20s）全部一次成功，**0 次 `Failed to make progress`、0 次掉线、无推障/无擦碰**。
> - **核心组件 MD5**：
>   - `gm_comm_node.py`：`76424e9b41d42c9d028a4e8a52ab70e6`（`bigmap-recommended`）
>   - `param_mini_mec.yaml`：`8bc960418d87bc66a189655c50b346fa`（纯 `DiffDrive` + 8Hz/`0.125s` + `obstacle_min_range: 0.15` + costmap `transform_tolerance: 0.3`）
>   - `wheeltec_param.yaml`：`ad1964428c0b92599a48ffe9d378b769`（车尾 4 窄扇区 42° 精准自遮挡屏蔽）
>   - `WHEELTEC.pgm`：`b4f6317943bea9d81b7b82e139ee1d89`（2026-12-14 11:33 实景验收地图）
> - **三重完整备份**：
>   1. **小车本地黄金快照 + 一键还原脚本**：`/home/wheeltec/GOLDEN_BACKUP_20261214_bigmap_v24_verified/`（另存 `.tar.gz`；执行 `/home/wheeltec/GOLDEN_BACKUP_20261214_bigmap_v24_verified/RESTORE_GOLDEN.sh` 即可一键完整复原）
>   2. **本机电脑归档**：`/home/kekeke/桌面/大图小车/黄金版本备份_v2.4_20261214/`（含完整快照压缩包与黄金地图可视化 PNG）
>   3. **GitHub 远端黄金 Tag**：分支 `bigmap-recommended`、Tag **`v2.4-GOLDEN-bigmap-verified`**

- **记录时间**：2026-12-11 ~ 2026-12-14
- **小车主机**：`wheeltec@192.168.5.200`（Docker 容器 `ros2`，车型 `mini_mec`）
- **Git 仓库**：`/home/kekeke/桌面/Git-ROS`（远端 `https://github.com/JYHHIDO/wheeltec-ros2-car.git`）
- **上位机终端目录**：`/home/kekeke/桌面/大图小车/zhongduan`（2.5m × 2.5m 大图版）

---

## 一、变更前基线与备份

1. **Git 基线核对**
   - 分支：`main`（commit `8f2d482`），与 `origin/main` 完全同步（`0 / 0`）。
   - 已逐文件校验 `Git-ROS` 与小车实机代码，`gm_comm_node.py`、`gm_protocol.py`、`gm_serial_link.py`、`param_mini_mec.yaml`、`WHEELTEC.pgm`、`WHEELTEC.yaml`、`Quaternion_Solution.cpp` 的 MD5 逐字节一致。
2. **小车实机替换前备份**
   - 备份路径（树莓派上）：`/home/wheeltec/backup_my_app_before_bigmap_replace_20261211`
   - 备份内容：替换前小车正在运行的 2.5m × 1.4m 小图版 `/home/wheeltec/wheeltec_ros2/src/my_app` 完整目录（含历史备份文件）。

---

## 二、Git 测试分支变更记录（`/home/kekeke/桌面/Git-ROS`）

均基于 `main`（`8f2d482`）切出，当前仅保留在本地待实车测试：

### 1. `bigmap-replace-myapp`（commit `0680caa`）—— 完全替换方案【当前已烧录至小车】
- **改动**：用 `/home/kekeke/桌面/大图小车/my_app` 整包替换 `wheeltec_ros2/src/my_app`（7 文件变更）。
  - 修改：`my_app/gm_comm_node.py`、`package.xml`、`setup.py`
  - 新增：`README.md`、`test/test_gm_protocol.py`
  - 重命名：`my_app/waypoint_flollower.py` → `my_app/waypoint_follower.py`
  - 删除：`my_app/serial_nav2.py`
- **关键参数**：
  - `map_width = 2.5`、`map_height = 2.5`、`map_offset_x = 0.20`、`map_offset_y = 1.25`
  - `POINT_HOME = (0.0, 0.0)` → 控制台 `(0.20, 1.25)`
  - `POINT_QINGSHAN = (1.63, 1.0)` → 控制台 `(1.83, 0.25)`（出发语音 `0x07` / 到达语音 `0x05`）
  - `POINT_SHIQIAO = (1.63, -1.0)` → 控制台 `(1.83, 2.25)`（出发语音 `0x08` / 到达语音 `0x06`）

### 2. `bigmap-recommended`（commit `0b611cc`）—— 推荐合并方案【待对比测试】
- **改动**：仅修改 `wheeltec_ros2/src/my_app/my_app/gm_comm_node.py`（+77 / -40 行）。
  - 保留 12 月小车版的 1Hz TF 定位健康检查与故障上报、指令前 TF 校验、Nav2 失败自动重试（`nav_max_retries=2`）、8cm 近似到点容错、剩余距离 1Hz 日志节流。
  - 切回 2.5m × 2.5m 大图参数与三点任务配置（返航点 / 青山村 / 石桥村及对应语音、朝向）。
  - 新增 `enable_reverse_parking` 参数（默认 `False` 关闭；需启用倒车入库时传 `-p enable_reverse_parking:=true`，且已兼容青山村）。

---

## 三、本次小车烧录与编译验收

1. **部署操作**
   - 启动树莓派 `ros2` 容器，清理旧 `/home/wheeltec/wheeltec_ros2/{src,build,install}/my_app`。
   - 从 `Git-ROS` 分支 `bigmap-replace-myapp`（`0680caa`）导出 `wheeltec_ros2/src/my_app` 并解压至树莓派 `/home/wheeltec/wheeltec_ros2/src/my_app`。
   - 执行 `/home/wheeltec/build_my_app.sh`（`colcon build --packages-select my_app --symlink-install`），1.39s 编译成功。
2. **验收结果**
   - `gm_comm_node.py` MD5：`551335b0858c2c8a3442ee730867bc4e`（与 `/home/kekeke/桌面/大图小车/my_app` 及 `0680caa` 完全一致）。
   - `ros2 pkg executables my_app` 正常列出：`gm_comm_node`、`get_robot_pose`、`nav_to_pose`、`waypoint_follower`、`arm_joint_publisher`、`test_serial`。
   - 容器内模块导入验证通过：`HOME=(0.0, 0.0)`、`QINGSHAN=(1.63, 1.0)`、`SHIQIAO=(1.63, -1.0)`。

---

## 四、配套启动指令

### 1. 本机上位机终端（`2.5×2.5` 大图控制台 `zhongduan`）

> 状态：**已于 2026-12-11 在本机清理旧产物并重新编译通过**（`guide_comm` + `guide_map_gui`，14.5s，协议单测与离屏启动验收通过），现在可直接运行 `./run_gui.sh`。

```bash
cd /home/kekeke/桌面/大图小车/zhongduan

# 启动大图导航控制台（默认 UDP 8899、2.5m×2.5m、基站 (0.20, 1.25)）
./run_gui.sh

# 若路由器/热点过滤广播，改用静态对端单播连接小车：
./run_gui.sh --static-peers "192.168.5.200"
```

### 2. 小车树莓派端（`wheeltec@192.168.5.200`）

**带自动分版本行驶日志的启动方式（推荐，用于 A/B 对比测试）**：
- 树莓派已配置 `/home/wheeltec/detect_myapp_version.sh`、`/home/wheeltec/run_nav2_logged.sh`、`/home/wheeltec/run_gm_logged.sh`。
- 自动识别当前车上运行的版本，日志互不混淆：
  - 完全替换版：`/home/wheeltec/drive_logs/replace_myapp/`
  - 推荐合并版：`/home/wheeltec/drive_logs/recommended/`

```bash
# 终端 1：启动 Nav2（带时间戳同步写 nav2_*.log）
ssh -t wheeltec@192.168.5.200 "/home/wheeltec/run_nav2_logged.sh"

# 终端 2：启动 GM 节点（带时间戳同步写 gm_*.log）
ssh -t wheeltec@192.168.5.200 "/home/wheeltec/run_gm_logged.sh"
```

（若不记日志，原方式 `ssh wheeltec@192.168.5.200 "/home/wheeltec/run_gm_node.sh"` 仍保留可用。）

> 若广播受限，可在容器内手动带 `static_peers` 启动小车 GM 节点（替换为本机 IP，例如 `192.168.5.4`）：
> ```bash
> docker exec -it ros2 bash -lc "source /opt/ros/humble/setup.bash && source /home/wheeltec/wheeltec_ros2/install/setup.bash && ros2 run my_app gm_comm_node --ros-args -p static_peers:=192.168.5.4"
> ```

---

## 五、实车首测问题与 Nav2 参数调优记录（2026-12-11 16:57）

1. **首测现象与日志根因**（`gm_20261211_164213.log` + `nav2_20261211_164147.log`）
   - 下发石桥村 `(1.66, -0.98)` 后出发约 29 cm 即停住。
   - 根因不在 `my_app`，而是 Nav2 的 `MPPIController` 连续报 `Optimizer reset` → `Optimizer fail to compute path`：前方 60 cm 处有栏杆，而 `local_costmap` 膨胀半径高达 `0.70 m` 且与 MPPI `ObstaclesCritic` 参数不匹配；同时树莓派 `batch_size=1500` 过重导致控制/规划掉频及 TF 5~7 ms 外推报错。
2. **本次修改**（目标：`/home/wheeltec/wheeltec_ros2/src/wheeltec_robot_nav2/param/wheeltec_params/param_mini_mec.yaml`，MD5 更新为 `81f40e9b16e316cfeb9c3f48a4f0361b`）
   - 原文件备份：`/home/wheeltec/backup_param_mini_mec_20261211.yaml`
   - `local_costmap.inflation_layer`：`inflation_radius: 0.70 → 0.25`，`cost_scaling_factor: 15.0 → 8.0`
   - `MPPI ObstaclesCritic`：`inflation_radius: 0.145 → 0.25`，`cost_scaling_factor: 3.0 → 8.0`（与 `local_costmap` 对齐）
   - `MPPI FollowPath`：`batch_size: 1500 → 800`，`time_steps: 32 → 24`，`transform_tolerance: 0.1 → 0.3`
   - 回滚命令：`cp -a /home/wheeltec/backup_param_mini_mec_20261211.yaml /home/wheeltec/wheeltec_ros2/src/wheeltec_robot_nav2/param/wheeltec_params/param_mini_mec.yaml`

3. **二测现场排查与二次调优（2026-12-11 17:24，MD5 更新为 `15570609d5b6523c65dce7afa6475ea3`）**
   - **实测根因**：抓取实时 `/scan`、`/local_costmap/costmap` 并核对现场照片发现：
     1. 激光雷达装在中层两块铝板之间，后方 15.4~22.4 cm 处正好是车体自身的金属立柱与垂出的红黑电源线束，在 `obstacle_min_range: 0.0` 下被持续标为车尾紧贴的致命障碍 `#`；
     2. `angular_dist_threshold: 3.14` 关闭了原地先转向且 `motion_model: DiffDrive` 禁用了麦轮横移，导致小车从 `P` 出发后歪着扎向木桥口白色栏杆，前后被夹死触发 `Optimizer fail to compute path`。
   - **本次追加修改**：
     - `local_costmap` & `global_costmap`：`obstacle_min_range: 0.0 → 0.22`（滤除车体中层立柱与后侧线束 15~22 cm 自身回波）
     - `FollowPath`：`angular_dist_threshold: 3.14 → 0.50`（开启出发/拐弯前原地先转向对准路径）
     - `FollowPath`：`motion_model: "DiffDrive" → "Omni"`，`vy_max: 0.0 → 0.12`，`vy_std: 0.03 → 0.08`，`ay_max: 0.0 → 0.80`（恢复麦轮全向横移过桥/脱困能力）
     - `ObstaclesCritic`：`collision_margin_distance: 0.05 → 0.03`（适配约 45~50 cm 窄桥口）

4. **切换至推荐合并版 `bigmap-recommended` 开始 B 组对比测试（2026-12-11 18:09）**
   - 保持 `WHEELTEC.pgm`（`1de3dfc4...`）与 `param_mini_mec.yaml`（`15570609...`）完全不变（严格控制变量）。
   - 部署 `Git-ROS` 分支 `bigmap-recommended`（`0b611cc`）至 `/home/wheeltec/wheeltec_ros2/src/my_app` 并编译通过（1.37s），`gm_comm_node.py` MD5：`76424e9b41d42c9d028a4e8a52ab70e6`。
   - `/home/wheeltec/detect_myapp_version.sh` 已自动识别为 `recommended`，本轮日志将自动落盘至 `/home/wheeltec/drive_logs/recommended/`。

5. **A/B 实测对比汇总与选型结论（2026-12-11 18:50）**
   - 完整量化对比见独立报告：[AB测试对比总结报告_20261211.md](file:///home/kekeke/桌面/大图小车/AB测试对比总结报告_20261211.md)。
   - **选型结论**：正式选定 **B 组（`bigmap-recommended`）** 作为 2.5m × 2.5m 大图基线（石桥村去程成功率 2/2 vs 1/3、到达均差 0.106m vs 0.168m、航向偏差 ±1.3° vs ±5°、日志降噪 90%+，且自动重试已在 18:33 实测生效）。

6. **定版前三次调优与日志实时刷盘（2026-12-11 18:55，Tag `v2.1-bigmap-recommended-tuned`）**
   - **A/B 基线备份（小车）**：`/home/wheeltec/backup_param_mini_mec_20261211_ab_baseline.yaml`（MD5 `15570609d5b6523c65dce7afa6475ea3`）；最早原版备份仍保留为 `/home/wheeltec/backup_param_mini_mec_20261211.yaml`（MD5 `dc41faf3...`）。
   - **本次 `param_mini_mec.yaml` 调优（新 MD5：`7073b1a59503b43cb53c84da3655148d`）**：
     - `ObstaclesCritic.near_goal_distance`: `0.4 → 0.15`（防止 40 cm 外就放松避障，根治返航 `P` 框硬怼传送带铝合金支腿与石桥村蹭机械臂）
     - `general_goal_checker.xy_goal_tolerance`: `0.08 → 0.12`（进框后干脆停机，不贴立柱死磕）
     - `general_goal_checker.yaw_goal_tolerance`: `0.12 → 0.20`（约 11.5°，减少死角航向微调）
     - `FollowPath.batch_size`: `800 → 600`（减轻树莓派算力抖动，消除 10 Hz 掉帧与 8ms TF 外推超时）
   - **日志脚本优化（`/home/wheeltec/run_nav2_logged.sh` & `/home/wheeltec/run_gm_logged.sh`）**：
     - `docker exec` 增加 `-e PYTHONUNBUFFERED=1 -e RCUTILS_LOGGING_BUFFERED_STREAM=0`，确保 ROS 2 日志逐行实时落盘，不再依赖 `Ctrl+C` 刷缓冲。
   - **快速回滚至 A/B 调优前参数**：
     `cp -a /home/wheeltec/backup_param_mini_mec_20261211_ab_baseline.yaml /home/wheeltec/wheeltec_ros2/src/wheeltec_robot_nav2/param/wheeltec_params/param_mini_mec.yaml`

7. **修复 `velocity_smoother` 截断 Omni 横移 & 消除掉帧卡顿（2026-12-13 21:01，Tag `v2.2-bigmap-recommended-omni-fix`）**
   - **实测根因（`gm_20261213_203257.log` + `nav2_20261213_203228.log`）**：
     1. `velocity_smoother` 中 `max_velocity/min_velocity` 的 `vy` 仍为 `0.0`，将 MPPI Omni 模式输出的麦轮横移指令全部归零，导致小车原地不动触发 31 次 `Failed to make progress` → 强制清空代价地图 28/13 次 → 障碍瞬间消失导致小车顶推障碍物；
     2. `near_goal_distance: 0.15` 过严，叠加村口障碍在 `0.42~0.25m` 锁死 160 秒；
     3. `controller_frequency: 10.0` + `bt_navigator.transform_tolerance: 0.1` 导致起步阶段 35 次 TF 外推与 147 次控制掉频。
   - **v2.1 参数备份（小车）**：`/home/wheeltec/backup_param_mini_mec_20261213_v21.yaml`（MD5 `7073b1a59503b43cb53c84da3655148d`）。
   - **本次 `param_mini_mec.yaml` 修复（MD5：`8e3fc7e5b5e4ee4cdb2a314297618bd9`，Tag `v2.2.1-bigmap-recommended-omni-fix`）**：
     - `velocity_smoother`: `max_velocity: [0.20, 0.12, 1.80]`、`min_velocity: [-0.10, -0.12, -1.80]`、`max_accel: [1.00, 0.80, 3.50]`、`max_decel: [-1.00, -0.80, -3.50]`
     - `ObstaclesCritic.near_goal_distance`: `0.15 → 0.28`
     - `controller_server.controller_frequency`: `10.0 → 8.0`
     - `FollowPath.model_dt`: `0.1 → 0.125`（Nav2 MPPI 强制要求 `model_dt >= 1 / controller_frequency`）
     - `FollowPath.batch_size`: `600 → 800`
     - `bt_navigator.transform_tolerance`: `0.1 → 0.3`
   - **快速回滚至 v2.1 参数**：
     `cp -a /home/wheeltec/backup_param_mini_mec_20261213_v21.yaml /home/wheeltec/wheeltec_ros2/src/wheeltec_robot_nav2/param/wheeltec_params/param_mini_mec.yaml`

8. **统一回纯差速 `DiffDrive` 运动模型 & 同步 12-14 新地图（2026-12-14 10:48，Tag `v2.3-bigmap-recommended-diffdrive`）**
   - **实测现象（2026-12-14 10:35）**：放通 `velocity_smoother` 麦轮横移 `vy=±0.12` 后，小车在光滑塑料地图垫上横向打滑偏航，EKF 融合失真的编码器 `y_vel` 导致定位飘移冲出地图。
   - **v2.2.1 参数备份（小车）**：`/home/wheeltec/backup_param_mini_mec_20261214_v221.yaml`（MD5 `8e3fc7e5b5e4ee4cdb2a314297618bd9`）。
   - **本次 `param_mini_mec.yaml` 调整（新 MD5：`45c4b451559e4b266e68a6c93c8e54b4`）**：
     - `FollowPath.motion_model`: `"Omni" → "DiffDrive"`（MPPI 与 `velocity_smoother` 统一为纯差速，先转向再直行，彻底禁用横移）
     - `FollowPath`: `vy_max: 0.12 → 0.0`、`vy_std: 0.08 → 0.03`、`ay_max: 0.80 → 0.0`
     - `velocity_smoother`: `max_velocity: [0.20, 0.0, 1.80]`、`min_velocity: [-0.10, 0.0, -1.80]`、`max_accel/decel` 恢复原厂 `[1.00, 0.12, 3.50]` / `[-1.00, -0.12, -3.50]`
     - 保留已验证有效项：`obstacle_min_range: 0.22`、`angular_dist_threshold: 0.50`、`8.0 Hz / model_dt: 0.125 / batch_size: 800`、`bt_navigator.transform_tolerance: 0.3`、`near_goal_distance: 0.28`、`xy/yaw` 容差 `0.12 / 0.20`。
   - **地图同步**：按用户确认以当前实际场地建图为准，同步 2026-12-14 `WHEELTEC.pgm`（MD5 `5a9f9c4bac0a4ac1f792b0caa48b57b8`）与 `WHEELTEC.yaml` 至 `bigmap-recommended` 分支（12-11 历史地图仍完整保留在 `v2.0`~`v2.2.1` 标签中）。
   - **快速回滚至 v2.2.1 参数**：
     `cp -a /home/wheeltec/backup_param_mini_mec_20261214_v221.yaml /home/wheeltec/wheeltec_ros2/src/wheeltec_robot_nav2/param/wheeltec_params/param_mini_mec.yaml`

9. **雷达车尾 4 窄扇区精准屏蔽 + 车头盲区缩回 `0.15m` + Costmap TF 容差补齐（2026-12-14 11:18，Tag `v2.4-bigmap-recommended-lidar-mask`）**
   - **背景（10:53 实测视频）**：`v2.3` 的 `DiffDrive + 8Hz` 已将 `Control loop missed` 从 147~258 次压到 1 次、`Failed to make progress` 从 31 次降为 0 次；但因 `obstacle_min_range: 0.22` 在 360° 全局生效，车头前沿（距雷达 10.8cm）前方存在 ~11cm 盲区，凑近轻质白色纸箱后将其顶入盲区隐身推走。
   - **实机 360° 逐度激光扫描测定**：
     - 车头前半球 180° 内 **0 个自遮挡点**；
     - 全部车体中层立柱/红黑线束自遮挡集中于车尾后方 4 个极窄扇区（驱动 `azimuth`：`132~136°`、`159~168°`、`183~185°`、`215~220°`）。
   - **备份留档（小车）**：
     - `/home/wheeltec/backup_wheeltec_param_20261214_v23.yaml`
     - `/home/wheeltec/backup_param_mini_mec_20261214_v23.yaml`（MD5 `45c4b451...`）
   - **本次改动**：
     - `wheeltec_param.yaml`（新 MD5：`ad1964428c0b92599a48ffe9d378b769`）：
       - `x10.angle_disable_min: [12900, 15600, 18000, 21300]`
       - `x10.angle_disable_max: [13900, 17100, 18800, 22200]`（共仅屏蔽车尾 42°，保留 88.4% 视野）
     - `param_mini_mec.yaml`（新 MD5：`8bc960418d87bc66a189655c50b346fa`）：
       - `local_costmap` & `global_costmap`：`obstacle_min_range: 0.22 → 0.15`（与雷达硬件 `min_range` 对齐，车头前 4.2cm 以外即可可靠识别障碍，消灭 11cm 推箱子盲区）
       - `local_costmap` & `global_costmap`：新增 `transform_tolerance: 0.3`（消除剩余 TF 外推报错）
   - **静态自主实测验收（11:18）**：
     - Nav2 9 秒激活，0 ERROR / 0 FATAL；
     - 实测 15 帧 `/scan`：`SELF_HITS_INSIDE_BODY = 0`（车尾自遮挡彻底归零），每帧有效激光束 `400.6 / 540`，右侧 18.5cm 真实白围栏完整保留；
     - `/local_costmap/costmap` 车体周边无任何虚假自遮挡致命格。
   - **快速回滚至 v2.3**：
     `cp -a /home/wheeltec/backup_wheeltec_param_20261214_v23.yaml /home/wheeltec/wheeltec_ros2/src/turn_on_wheeltec_robot/config/wheeltec_param.yaml && cp -a /home/wheeltec/backup_param_mini_mec_20261214_v23.yaml /home/wheeltec/wheeltec_ros2/src/wheeltec_robot_nav2/param/wheeltec_params/param_mini_mec.yaml`

10. **⭐ 实车闭环验收通过 & 黄金里程碑备份（2026-12-14 11:46，Tag `v2.4-GOLDEN-bigmap-verified`）**
    - **实测日志**（`/home/wheeltec/drive_logs/recommended/`：`nav2_20261214_113354.log`、`gm_20261214_113415.log`、`gm_20261214_113755.log`）：
      - 11:33 保存新实景地图 `WHEELTEC.pgm`（MD5 `b4f6317943bea9d81b7b82e139ee1d89`）；
      - 去程 1（石桥村 `1.67, -0.98`）：24.4s `SUCCEEDED` + 语音播报，零擦碰；
      - 返航（基站 `P 0.0, 0.0`）：**18.0s** `SUCCEEDED`，实际 `(0.078, 0.007)`，距离偏差 **0.079m**、航向偏差 **0.3°**；
      - 去程 2（石桥村 `1.67, -0.98`）：~20s 再次顺畅到位；
      - 三段合计：`Failed to make progress = 0`、`Control loop missed = 5`、`设备离线 = 0`。
    - **三重备份落地**：
      - 小车本地：`/home/wheeltec/GOLDEN_BACKUP_20261214_bigmap_v24_verified/` + `RESTORE_GOLDEN.sh` + `.tar.gz`；
      - 本机电脑：`/home/kekeke/桌面/大图小车/黄金版本备份_v2.4_20261214/`；
      - GitHub 远端：Tag **`v2.4-GOLDEN-bigmap-verified`**（分支 `bigmap-recommended`）。
    - **后续可选精细化优化记录（当前不改动黄金版，留作后续进阶参考）**：
      1. 进石桥村最后 5 秒对齐 `yaw=90°` 时偶有轻微顿挫（`RotationShimController detected collision: 66`），后续若要更丝滑可将 `simulate_ahead_time: 1.0 → 0.5`；
      2. 日志中仍有 19 次十几毫秒的 `Extrapolation Error`，不影响运行，属日志净化项；
      3. 日志脚本可改用 `script -q -f` 分配 PTY 以消除最后几行偶发缓冲截断。

11. **复测排查与系统防呆加固（2026-12-14 18:08，不改导航参数/代码，保持黄金版 `v2.4` 内核）**
    - **复测问题定位**：
      1. `15:52` 与 `17:46` 重复建图产生局部重影/偏移，桥中后段通道从 `59 cm` 收窄至 `41.5 cm`，导致去程耗时从 `24.4s` 退化到 `39.2s`；
      2. `17:48` 测试时建图所启 `wheeltec_keyboard` 未关闭，其 `select(..., 0.1)` 超时循环以 `10 Hz` 无条件向 `/cmd_vel` 发布 `0.0` 急停速度，与 Nav2 抢占控制权导致小车“一卡一卡的”（速度降至 `2~5 cm/s`，24 次 `Failed to make progress`）；进而引发 `component_container_isolated` 内部 TF 队列假死、丢弃 `381` 帧激光扫描，返航上报 `错误码=0x04（TF map->base_footprint 不可用）`；
      3. 树莓派后台 `todeskd.service`（ToDesk）每 3 秒 `SIGSEGV` 崩溃重启一次（2 小时累计 2,375 次），持续消耗 CPU 与日志 I/O。
    - **本次加固与恢复**：
      1. **恢复上午 `11:33` 黄金地图**：先备份 `17:46` 地图至 `/home/wheeltec/backup_map_20261214_1746/`，再从 `GOLDEN_BACKUP_20261214_bigmap_v24_verified` 恢复 `WHEELTEC.pgm`（MD5 `b4f6317943bea9d81b7b82e139ee1d89`）与 `WHEELTEC.yaml`（MD5 `bd782123a8cdd3023da5bd122fe895b6`）；
      2. **升级 `/home/wheeltec/run_nav2_logged.sh`（MD5 `089414da8f95277af45dea3eb1ef52c9`）**：原脚本备份至 `/home/wheeltec/backup_run_nav2_logged_20261214_v24.sh`；新增启动前防呆，自动检测并清理残留的 `wheeltec_keyboard`、`slam_gmapping`、`slam_toolbox`、`cartographer_node` 及上次未退干净的 `wheeltec_nav2`/`component_container_isolated` 进程；同时加固退出 `cleanup` 防止容器进程死锁残留；
      3. **停止并禁用崩溃循环的 `todeskd.service`**：执行 `sudo systemctl disable --now todeskd.service`（状态 `disabled / inactive`，重启后亦不会再崩；后续如需启用可运行 `sudo systemctl enable --now todeskd.service`）。

12. **`v2.5` 小场地 MPPI 循迹防穿墙与规划容差收紧（2026-12-14 19:24，Tag `v2.5-bigmap-mppi-path-follow`）**
    - **实测根因（`gm_20261214_181417.log` + `nav2_20261214_181355.log`）**：
      1. 启动防呆成功自动清理残留 `wheeltec_keyboard`，过桥阶段 8 秒丝滑通过；
      2. 但在石桥村左侧围栏外侧，因原厂大场地 MPPI 参数 `PathFollowCritic.threshold_to_consider: 1.4`、`PathAlign/PathAngle: 0.5` 过早关闭路径跟随，而 `GoalCritic`（`2.0m` / 权重 `20.0`）直线穿墙拉扯，叠加 `ObstaclesCritic.near_goal_distance: 0.28` 放松避障，小车顶在围栏外侧 `(1.428, -0.975)`（距围栏墙仅 `5 cm`）持续 53 秒并顶掉障碍物；
      3. `planner_server.GridBased.tolerance: 0.5` 将路径终点误截断吸附在围栏外侧（距目标 `0.242m < 0.50m`），导致误报 `SUCCEEDED` 且车卡进静态地图墙致命区，后续青山村与返航连续报错 78 次 `GridBased: failed to create plan`。
    - **v2.4 参数备份（小车）**：`/home/wheeltec/backup_param_mini_mec_20261214_v24.yaml`（MD5 `8bc960418d87bc66a189655c50b346fa`，黄金备份目录与 `v2.4-GOLDEN-bigmap-verified` 标签完全不动）。
    - **本次 `param_mini_mec.yaml` 调优（新 MD5：`27a5360d63432c617de1a6968632c142`）**：
      - `FollowPath.PathFollowCritic.threshold_to_consider`: `1.4 → 0.25`
      - `FollowPath.PathAlignCritic.threshold_to_consider`: `0.5 → 0.25`
      - `FollowPath.PathAngleCritic.threshold_to_consider`: `0.5 → 0.25`
      - `FollowPath.GoalCritic.threshold_to_consider`: `2.0 → 0.35`，`cost_weight`: `20.0 → 10.0`
      - `FollowPath.ObstaclesCritic.near_goal_distance`: `0.28 → 0.15`
      - `planner_server.GridBased.tolerance`: `0.5 → 0.15`
    - **快速回滚至 v2.4 黄金参数**：
      `cp -a /home/wheeltec/backup_param_mini_mec_20261214_v24.yaml /home/wheeltec/wheeltec_ros2/src/wheeltec_robot_nav2/param/wheeltec_params/param_mini_mec.yaml`

13. **`v2.6` 无盲冲安全行为树 + 防顶白栏杆裕量 + 静态局部代价地图 + 倒车脱困修复（2026-12-14 20:10，Tag `v2.6-bigmap-safe-bt-margin`）**
    - **v2.5 实测对比与根因（`gm_20261214_192838.log` + `nav2_20261214_192825.log`）**：
      1. `v2.5` 去程 P → 石桥村由 `70.0s` 大幅回落至 **`24.6s`** 并顺利进村内，`Failed to make progress = 0`、`Control loop missed = 0`、`Message Filter dropping = 0`，`RotationShim` 碰撞提示从 `66 → 11`；
      2. **但仍有两处顽疾导致“顶开白栏杆”和“返航起步失败”**：
         - **盲冲顶栏杆**：WHEELTEC 原厂改过的 `navigate_to_pose_w_replanning_and_recovery.xml` 在 `FollowPath` 报 `Optimizer fail` 后 `0.07s` 立即触发 `ClearLocalCostmap`；而 `local_costmap` 原先不含 `static_layer`，清空后出现 `100~167 ms` 完全失明窗口，小车紧接着向前盲冲（`19:28` 中连续 6 次）；同时白色栅栏底部三角底座（距地 `1~3 cm`，探出 `6~8 cm`）低于 `9.5 cm` 雷达平面，原 `collision_margin_distance: 0.03` 易被麦轮勾飞且激光穿缝易擦除体素层；
         - **返航脱困失效**：停车略偏左停在 `(1.544, -0.898)`（距石桥村左栏杆仅 `7.1 cm < 11.6 cm` 内切半径），触发返航 `39× GridBased: failed to create plan`；原厂 BT 删除了 `BackUp`/`Wait` 仅循环清图，且 `param_mini_mec.yaml` 中 `behavior_server` 被注释掉（C++ 默认使用不存在的 `global_frame: odom` 与 `base_link`），导致小车无倒车脱困能力。
    - **v2.5 参数备份（小车）**：`/home/wheeltec/backup_param_mini_mec_20261214_v25.yaml`（MD5 `27a5360d63432c617de1a6968632c142`；`v2.4` 黄金备份目录与 `v2.4-GOLDEN-bigmap-verified` 标签保持不变）。
    - **本次新增与调优**：
      - 新增安全行为树 `navigate_to_pose_safe_no_local_clear.xml`（MD5：`197117f90ed627f35f9c8a588b90ad6c`，同步软链至 `install/`）：
        - **彻底移除所有 `ClearLocalCostmap` 调用**，消灭 `100~167 ms` 盲冲窗口；
        - 保留 `1 Hz` `ComputePathToPose` + `ClearGlobalCostmap`，**完整保留返航途中放临时障碍物时的动态变道重规划能力**；
        - `RecoveryActions` 恢复顺序改为：`ClearGlobalCostmap`（仅清全局动态层）→ `Wait(1s)` → `BackUp(0.15m @ 0.08m/s)`（约 2 秒安全退离死角）。
      - `param_mini_mec.yaml`（新 MD5：`a93a39d0597963f086bb2d574fecf740`）：
        - `bt_navigator.default_nav_to_pose_bt_xml` → 指向上述安全行为树 XML；
        - `FollowPath.simulate_ahead_time`: `1.0 → 0.5`（进村末端原地转向更干脆，减少犹豫偏漂）；
        - `FollowPath.ObstaclesCritic.collision_margin_distance`: `0.03 → 0.06`，`critical_weight`: `30.0 → 50.0`（留足 `6 cm` 避让白栏杆底部支架；`59 cm` 窄桥与 `40 cm` 村口中轴均有余量）；
        - `local_costmap.plugins`: `["static_layer", "voxel_layer", "inflation_layer"]`，新增 `static_layer`（`nav2_costmap_2d::StaticLayer`，`enabled: True`，`map_subscribe_transient_local: True`），锁住静态围栏防激光穿缝擦除；
        - **启用并修正 `behavior_server`**：显式配置 `global_frame: odom_combined`、`robot_base_frame: base_footprint`、`transform_tolerance: 0.3`、`simulate_ahead_time: 1.0`，确保 `BackUp` / `Wait` 恢复动作在 WHEELTEC 坐标系下可靠工作。
    - **实车静态启动自检（20:09，不发目标点、车轮零移动）**：
      - 全部 9 个 Nav2 生命周期节点 `10s` 内激活，**0 `ERROR` / 0 `FATAL`**；
      - 运行期参数核验全部生效（自定义 BT XML、`behavior_server: odom_combined/base_footprint`、`margin=0.06`、`critical_weight=50.0`、`local_costmap` 含 `static_layer`）；
      - `/local_costmap/costmap`（`odom_combined`, `66×66 @ 0.03m`）：`free=1580, inflated=1447, inscribed=1080, lethal=249, unknown=0`，中心车体无自遮挡；自检后已彻底清理静态进程。
    - **快速回滚至 v2.5 参数**：
      `cp -a /home/wheeltec/backup_param_mini_mec_20261214_v25.yaml /home/wheeltec/wheeltec_ros2/src/wheeltec_robot_nav2/param/wheeltec_params/param_mini_mec.yaml`

14. **`v2.6.1` 热修：移除 `local_costmap` `static_layer`，解决 P 点起步零距离假碰撞死锁（2026-12-14 20:34，Tag `v2.6.1-bigmap-safe-bt-fix`）**
    - **现场根因（`nav2_20261214_202941.log` + 实时 `/local_costmap/costmap` vs `/scan` 对照）**：
      - 实测车在 P 点时，实时雷达 `/scan` 显示车尾距后栏杆 `32.5 cm`、右侧距桥口栏杆 `15.7 cm`，车身四周完全无障碍；
      - 但 `WHEELTEC.pgm`（`5 cm` 分辨率）在 `mx = -0.175`（覆盖 `x ∈ [-0.20, -0.15]`）有一排静态像素，与小车带默认 `1 cm` padding 的 `published_footprint` 车尾左角 `(-0.150, -0.126)` 恰好重叠；
      - `v2.6` 在 `local_costmap` 中加入 `static_layer` 后，`static_layer` 既不会在车体足迹内自动清空、又因 `combination_method=MAX` 无法被 `voxel_layer` 覆盖，导致车尾角 `(26, 27)` 被永久涂成 `100 (LETHAL)`，MPPI 800 条轨迹在 `t=0` 全部判撞（`Optimizer fail`），且 `BackUp` 也因初始角碰撞立即中止。
    - **本次热修（`param_mini_mec.yaml` 新 MD5：`e073821cb443cabfce1713b4d4c2b1b2`）**：
      - `local_costmap.plugins` 恢复为 `["voxel_layer", "inflation_layer"]`（删除 `local_costmap.static_layer`，改回纯实时雷达观测 + 自动足迹清空；`global_costmap` 静态层保持不变）；
      - **完整保留 `v2.6` 其余全部核心改进**：无盲冲安全行为树 `navigate_to_pose_safe_no_local_clear.xml`（禁清局部代价地图、`ClearGlobal → Wait(1s) → BackUp(15cm)`）、`6 cm` 防蹭栏杆裕量（`critical_weight: 50.0`）、`simulate_ahead_time: 0.5`、`behavior_server`（`odom_combined/base_footprint`）。

15. **`v2.7` 返航基站两段式开阔掉头 + 防漂移直线倒车入库 + 雷达后防撞保护（2026-12-14 21:01，Tag `v2.7-bigmap-home-reverse-park`）**
    - **`v2.6.1` 实测分析（`gm_20261214_203914.log` + `nav2_20261214_203853.log`）**：
      1. **去程创最快纪录**：P → 石桥村仅耗时 **`20.4s`**（`ClearLocalCostmap = 0`，`Optimizer fail = 1`），稳稳停在石桥村中轴 `(1.762, -0.879)`（距左墙 `24.1 cm`，朝向 `91.6°`，偏差仅 `1.6°`）；
      2. **返航顺利出村与绕障，但最后在 `P` 点原地掉头撞栏杆与传送带立杆**：
         - 一方面 `20:26` 重建的地图（MD5 `e68b45fc`）漏建了 `P` 点侧边传送带与部分桥口栏杆，且 `P` 点背后距栏杆仅 `17.7 cm`（小于小车对角线旋转半径 `19.6 cm`）；
         - 另一方面业务要求返航回 `P` 点后必须车头朝前（`yaw = 0°`），直接在狭小 `P` 角落原地甩 `180°` 会扫飞旁边白栏杆并勾住 `2 cm` 细金属传送带立杆。
    - **`v2.6` 代码备份（小车）**：`/home/wheeltec/backup_gm_comm_node_20261214_v26.py`（MD5 `76424e9b41d42c9d028a4e8a52ab70e6`；`v2.4` 黄金备份与标签不动）。
    - **本次 `gm_comm_node.py` 升级（新 MD5：`dd3d93381522e1938c3d537fe355e2b1`）**：
      - 新增独立参数 `enable_home_reverse_parking`（默认 `True`）与 `home_reverse_pre_offset`（默认 `0.30 m`），**仅对返航基站 `P` 启用两段式入库**；石桥村/青山村仍走 `enable_reverse_parking=False` 直接进村（保留 20.4s 最快表现）；
      - **第一段（开阔处掉头）**：返航时 Nav2 全程开启 1 Hz 全局动态重规划与变道避障，先开至 `P` 点正前方 `30 cm` 的开阔缓冲点 `(0.30, 0.00)`（在 `11:33` 与 `20:26` 两张地图上四周净空分别达 `37.6 cm` / `47.6 cm`），避开后栏杆与传送带立杆轻松转正至车头朝前 `0°`；
      - **第二段（消除航向漂移的直线倒车 + 雷达后防撞）**：
        - 修复旧倒车逻辑直接用 `odom` 绝对角的航向漂移隐患，改为用 AMCL `map` 实时朝向差换算 `odom` 目标角，精摆正至 `±3.4°`（`0.06 rad`，含 12s 超时保护与最小起步角速度 `0.15 rad/s`）；
        - 按 `map` 坐标计算回到 `x = 0.00` 的精确纵向倒车距离，笔直倒回 `P` 点不甩角；
        - 新增 `/scan` 实时订阅（仅倒车阶段运行，零平时 CPU 开销），按 `mini_mec` `base_to_laser` 真实外参（`+0.0316m, yaw=-0.420rad`）监测车尾 `|by| ≤ 0.13m` 区域，若连续 ≥ 3 个有效激光点进入车尾 **`6 cm`** 内立即平稳提前刹停，杜绝倒车顶后栏杆。
    - **实车静态验收（21:00，不发目标点、车轮零移动）**：
      - `Nav2` 11s 激活、`gm_comm_node` v2.7 8s 就绪（确认 `村落倒车=关, 返航倒车回P=开@0.30m`）；
      - `ros2 topic info /scan -v` 确认 `gm_comm_node` 成功挂载雷达订阅；`v2.6.1` `local_costmap` 足迹四角代价均 `< 100` 无死锁；自检后已清理全部进程。
    - **快速回滚至 v2.6.1 `gm_comm_node.py`**：
      `cp -a /home/wheeltec/backup_gm_comm_node_20261214_v26.py /home/wheeltec/wheeltec_ros2/src/my_app/my_app/gm_comm_node.py && /home/wheeltec/build_my_app.sh`

16. **`v2.7.1` 防呆脚本全量清残留 + 返航开阔预瞄点适配 `P` 点右侧 12cm 硬限制（2026-12-14 21:24，Tag `v2.7.1-bigmap-home-park-tuned`）**
    - **`v2.7` 实测（`21:05`）排查根因**：
      1. 用户 `21:03` 重建图未关建图终端，旧 `wheeltec_robot_node` 与旧 `ImuProcessor` 残留，导致新 `wheeltec_robot_node` 串口冲突崩溃（`exit code -6`）且双 `ImuProcessor` 同时发布引发里程计航向漂移 `-19.5°`；
      2. `21:05` 重保存地图（`4a3fb1b3`）严重重影偏移：石桥村左墙右偏 `8 cm`（距目标 `S` 仅 `10.6 cm < 11.6 cm` 半宽，去程卡顿 2 分钟）；`P` 点右侧受场地限制仅能留 `12 cm`、后方留 `15 cm`。
    - **本次加固与调优**：
      - `/home/wheeltec/run_nav2_logged.sh`（MD5 `eac49d6d`）：启动前防呆与退出清理扩展覆盖建图残留的 `wheeltec_robot_node`、`ImuProcessor`、`ekf_node`、`lslidar_driver_node` 及 TF 节点，根除串口崩溃与双 IMU 冲突；
      - `gm_comm_node.py`：返航开阔预瞄点从 `(0.30, 0.00)` 调整为 **`(0.35, +0.04)`**（前移 `5 cm`、向左侧空旷 `+y` 偏 `4 cm`，横向触发收紧至 `≤ 4 cm`），使掉头点距右侧栏杆/传送带净空 `> 31 cm`、笔直倒回 `P` 时右侧实际留出 `~16 cm`（配合车尾 `6 cm` 实时激光急停，完全适配右 `12 cm`/后 `15 cm` 实景限制）。

17. **`v2.8` 全点位（石桥村 / 青山村 / 基站 `P`）开阔掉头倒车入库 + 修复倒车横向纠偏反号 Bug + 车尾/右侧双防撞（2026-12-14 21:56，Tag `v2.8-bigmap-all-reverse-park`）**
    - **新干净地图（`21:40`，MD5 `262bab389aa9c214748ac4aa884c677a`）与 `v2.7.1` 视频复盘（`gm_20261214_214205.log` + `nav2_20261214_214144.log`）**：
      1. 清掉 `21:03` 僵尸进程后重扫的 `21:40` 地图极干净（已单独备份至小车 `/home/wheeltec/backup_map_20261214_2140_clean/`）：`P` 背后 `32.5 cm`、右侧传送带/纸箱实线完整、石桥村目标居中（左 `20.5 cm`/右 `19.5 cm`）、过桥丝滑零擦碰；
      2. 视频可见去程直接车头扎进石桥村窄格后原地硬掉头 180° 耗时 20s 且停歪（`yaw = -27.1°`），并拖慢返航出村 50s；用户明确进村同样需要**车头朝外（倒车入库）**；
      3. 返航仍蹭传送带柱子的代码根因：原 `reverse_control()` 横向纠偏公式 `-0.8 * lateral_signed` 在倒车（`vx < 0`）时**符号写反呈正反馈**，偏右一点反而越拐越右直撞传送带立杆；叠加预瞄点 `(0.35, +0.04)` 在 12cm 容差下从桥侧切入易停在 `y < 0`。
    - **`v2.7.1` 代码备份（小车）**：`/home/wheeltec/backup_gm_comm_node_20261214_v271.py`（MD5 `0d652025d651550ea8b33c5efb7cc3ba`；`v2.4` 黄金备份与标签不动）。
    - **本次 `gm_comm_node.py` 升级（新 MD5：`60c0c007b1bde21597792a9f8e955e4b`）**：
      - 默认开启全点位倒车入库（`enable_reverse_parking: True`，`enable_home_reverse_parking: True`）：
        - **石桥村**：村口开阔广场 `(x, y+0.38)`（净空 `~38 cm`）掉头朝外 `+90°` → 直线倒车入库，返航时车头已朝外可直接 1 秒出村；
        - **青山村**：村口开阔区 `(x, y-0.35)`（净空 `~37 cm`）掉头朝外 `-90°` → 直线倒车入库；
        - **基站 `P`**：预瞄点移至更开阔的 **`(0.40, +0.08)`**（净空 **`48.1 cm`**），摆正朝前 `0°` 后沿偏左 `2 cm` 中轴线 `(0.00, +0.02)` 笔直倒回；
      - **修复倒车横向纠偏反号 Bug**：改为物理稳定闭环 `steering = 0.9 * yaw_err + 0.8 * lat_ctrl`（基于摆正后的 `map` 相对目标中轴偏移 `lat0 + lateral_odom`，经 5 组运动学仿真全部单调收敛）；
      - **开阔预瞄快速接管**：到达开阔预瞄点 `≤ 12 cm`（基站额外要求 `y ≥ -0.01`）立即取消 Nav2 接管流畅原地摆正（`max 0.65 rad/s`），消除 Nav2 末端 6~10s 犹豫；
      - **实时激光双防撞**：所有点位倒车全程开启车尾 **`6 cm`** 防撞急停；基站 `P` 倒车额外开启右侧 **`2.5 cm`** 激光防撞急停，物理兜底防蹭传送带柱子。
    - **同步工具脚本**：新增 `/home/wheeltec/clean_ros.sh`（同步至 `scripts/clean_ros.sh`）供建图前一键清理残留。
    - **实车静态验收（21:55，不发目标、车轮零移动）**：`Nav2` 11s 激活、`gm_comm_node` v2.8 8s 就绪（确认 `村落倒车=开, 返航倒车回P=开@(0.40,+0.08)`），进程已清空。
    - **快速回滚至 v2.7.1**：
      `cp -a /home/wheeltec/backup_gm_comm_node_20261214_v271.py /home/wheeltec/wheeltec_ros2/src/my_app/my_app/gm_comm_node.py && /home/wheeltec/build_my_app.sh`

18. **`v2.8.1` 消除返航桥口提前掉头卡顿（两段式自然来向角分离）+ 全局路径居中膨胀微调 + 倒车日志/退出清理修复（2026-12-14 22:36，Tag `v2.8.1-bigmap-smooth-staging-approach`）**
    - **`v2.8` 实测视频与完整日志复盘（`gm_20261214_215857.log` + `nav2_20261214_215838.log`）**：
      1. **去程 `P → 石桥村` 教科书级表现**：全程仅 **`23.4s`**，零碰栏杆，村口开阔区 3.9s 掉头 + 6.7s 直线倒车，最终停在 `(1.682, -0.963)`（误差仅 **1.7 cm**，X +2 mm / Y +1.7 cm），`yaw = 88.1°`（车头笔直朝外、机身居中于白栏杆与机械臂之间）；
      2. **返航 `石桥村 → P` 出村极快且回库极正**：出村耗时从 `v2.7.1` 的 50s 降至 **2s**；接管开阔预瞄点 `(0.514, +0.071)` 后 3.6s 摆正 + 6.1s 直线倒车回库，最终停在 **`(0.016, +0.025)`（距 `P` 2.9 cm、`yaw = -2.2°` 车头笔直朝前）**，零蹭传送带柱子、零误触发激光急停；
      3. **定位到返航唯一明显耗时点（桥口浪费 ~15–20s 并重试 1 次）**：日志证实接管预瞄点 `(0.514, +0.071)` 时车头居然已先被 Nav2 拧到了 `yaw = -9.2°`！原因是第一段发给 Nav2 的预瞄点朝向误用了最终倒车角 `yaw = 0°`（与返航来向 `-x` 反了 180°），一跨进 `GoalAngleCritic / PreferForwardCritic` 的 `0.50 m` 阈值（恰好在中间白栏杆尖角 `(0.80, -0.10)` 附近），Nav2 提前强行拧 180° 触发 7 次 `Optimizer fail` 与 1 次 `TaskResult.FAILED` 重试；叠加 `global_costmap.inflation_radius = 0.15 m` 过小导致全局路径贴着 16 cm 切栏杆尖角。
    - **`v2.8` 车端备份**：
      - `/home/wheeltec/backup_gm_comm_node_20261214_v28.py`（MD5 `60c0c007b1bde21597792a9f8e955e4b`）
      - `/home/wheeltec/backup_param_mini_mec_20261214_v261.yaml`（MD5 `e073821cb443cabfce1713b4d4c2b1b2`）
      - （`v2.4` 黄金备份与标签仍原封不动）
    - **本次精准修改**：
      - `gm_comm_node.py`（新 MD5：`be5f100c8bff6e178b8f6b9a8fda4f2a`）：
        - **第一段 `nav_yaw` 与第二段 `reverse_approach_yaw` 解耦**：返航去 `(0.40, +0.08)` 第一段发送自然顺向角 **`nav_yaw = π`（180° 朝 `-x`）**，进石桥村/青山村预瞄点发送来向角 **`atan2(Δy, Δx)`**，让 Nav2 顺滑直冲进开阔区，进入 12 cm 后再由 `gm_comm_node` 接管原地精摆正至 `reverse_approach_yaw`（`0° / +90° / -90°`）并直线倒车；
        - 修复倒车完成/防撞停车日志先 `_stop_reverse()` 清零再打印导致显示 `目标距离=0.000m` 的 Bug；
        - 倒车距离限幅 `0.55 → 0.60 m`（已有车尾 6 cm 激光急停兜底）；`main()` 退出增加 `if rclpy.ok(): rclpy.shutdown()` 消除 `Ctrl+C` 重复关闭报错。
      - `param_mini_mec.yaml`（新 MD5：`cbf18d489fb6850eed9c566dd816efe0`）：
        - `global_costmap.inflation_layer`：`inflation_radius: 0.15 → 0.22`，`cost_scaling_factor: 15.0 → 12.0`（不改变 `11.6 cm` 内切致命半径、绝不堵窄口/车位，但用平滑软代价梯度引导全局路径居中过桥并远离栏杆尖角）。
    - **实车静默自检（22:36，零移动）**：`my_app` 1.3s 编译完成、`Nav2` 6s 激活（实时参数确认 `inflation_radius=0.22, cost_scaling_factor=12.0`）、`gm_comm_node` 7s 就绪且 `SIGINT` 优雅退出零 Traceback，车端已清零残留进程。
    - **快速回滚至 v2.8**：
      `cp -a /home/wheeltec/backup_gm_comm_node_20261214_v28.py /home/wheeltec/wheeltec_ros2/src/my_app/my_app/gm_comm_node.py && cp -a /home/wheeltec/backup_param_mini_mec_20261214_v261.yaml /home/wheeltec/wheeltec_ros2/src/wheeltec_robot_nav2/param/wheeltec_params/param_mini_mec.yaml && /home/wheeltec/build_my_app.sh`

19. **`v2.8.2` 融合最优组合：保留 `v2.8.1` 顺向预瞄零卡顿返航 + 回调 `global_costmap` 膨胀至 `0.15 / 15.0` 恢复笔直过桥（2026-12-15 09:14，Tag `v2.8.2-bigmap-best-of-both`）**
    - **`v2.8.1` 实测三段大循环复盘（`P → 石桥村 → 青山村 → 返航回 P`，`gm_20261214_223925.log` + `nav2_20261214_223909.log` + 视频 `media_1797259403758`）**：
      1. **核心代码改动完胜**：返航回 `P`（`1797259284` 起）全程 **`0` 次 `Optimizer fail`、`0` 次重试**，彻底消灭 `v2.8` 桥口 15s 卡顿，最终稳稳停在 **`x = +0.8 cm, y = +4.0 cm, yaw = -0.8°`**；石桥村倒车落点 `(1.684, -0.963)`（误差 `2.6 cm`, `yaw = 87.7°`）；青山村顺向进村口 `(1.70, +0.75)` 完成倒车入库；
      2. **定位视频中斜桥弯折近栏杆根因**：`v2.8.1` 顺手将 `global_costmap.inflation_radius` 从 `0.15` 调大到 `0.22` 后，因 `P` 点右侧纸箱距中心仅 `17.5 cm < 22 cm`，起步被推左绕成 S 弯（起航路径由 `2.03 m` 拉长到 `2.21 m`），斜切入桥接近内侧白栏杆（幸好 `v2.6` 安全树 + `6 cm` 避障裕量及时刹停并倒车 `15 cm` 脱困）；且两座 `45~50 cm` 窄桥两侧 `22 cm` 膨胀区几乎碰头，拖慢去青山村过桥触发 4 次 `Optimizer fail`。
    - **`v2.8.1` 车端参数备份**：`/home/wheeltec/backup_param_mini_mec_20261215_v281.yaml`（MD5 `cbf18d489fb6850eed9c566dd816efe0`；`v2.4` 黄金备份与标签仍原封不动）。
    - **本次精准修改**：
      - `gm_comm_node.py`：保持 `v2.8.1` 不变（MD5 `be5f100c8bff6e178b8f6b9a8fda4f2a`）；
      - `param_mini_mec.yaml`（新 MD5：`5efb43751e6e55fc42ae02dd1011e6ab`）：仅将 `global_costmap.inflation_layer` 回调至 `v2.8` 久经验证的黄金值 `inflation_radius: 0.15`、`cost_scaling_factor: 15.0`。
    - **实车静默自检（2026-12-15 09:14，零移动）**：`Nav2` 8s 激活（实时参数确认 `inflation_radius=0.15, cost_scaling_factor=15.0`）、`gm_comm_node` 8s 就绪，车端残留进程已清零。
    - **快速回滚至 v2.8.1 参数**：
      `cp -a /home/wheeltec/backup_param_mini_mec_20261215_v281.yaml /home/wheeltec/wheeltec_ros2/src/wheeltec_robot_nav2/param/wheeltec_params/param_mini_mec.yaml`

20. **`v2.8.3` 导航失败死锁重试前“实时激光微退脱困”兜底（2026-12-15 15:28，Tag `v2.8.3-bigmap-laser-retry-escape`）**
    - **`v2.8.2` 连续 7 趟实测复盘（`gm_20261215_093502.log` + `nav2_20261215_093448.log`，新图 MD5 `bc1d9288`）**：
      1. **前 6 趟全部一次通过、0 重试**：`P → 石桥村` 恢复 `11.9s / 14.1s` 笔直过桥（落点误差 `2.2~3.1 cm`，`yaw = 87.3°~87.7°`）；返航回 `P` 正常与封桥动态绕道（`1.40m → 3.70m` 改走横桥）均 0 重试稳稳回库（`yaw = +0.9° / -2.2°`）；`青山村 ↔ 石桥村` 互达 10.2s~11.4s 顺滑通过；
      2. **定位第 7 趟返航卡死根因**：实车关机前抓到的 `/amcl_pose` 为 `(0.938, -0.478), yaw = +121.5°`（斜桥中段）。叠合地图 `bc1d9288` 实测右前角距内侧白栏杆仅 **`1.2 cm`**，而左侧桥面空余 `26~29 cm`、车尾空余 `17 cm`；因右前角在 `t=0` 落入 `local_costmap` 致命格，MPPI（43 次 `Optimizer fail`）与 Nav2 `BackUp`（18 次 `0.3 ms` 秒报 `Collision Ahead`）均拒绝先挪动 1 mm，形成“贴角死锁”。
    - **`v2.8.2` 车端备份**：
      - `/home/wheeltec/backup_gm_comm_node_20261215_v282.py`（MD5 `be5f100c8bff6e178b8f6b9a8fda4f2a`）
      - `/home/wheeltec/backup_map_20261215_0935_clean/`（今日干净新图 `bc1d928837ba638c2a2afb3a7828efab`）
      - （`v2.4` 黄金备份与标签仍原封不动）
    - **本次 `gm_comm_node.py` 升级（新 MD5：`dfceb076f73684dc2e13598adec3af10`）**：
      - **平时正常行驶 0 干预 / 0 CPU 开销**（`_on_scan` 在 `not (reversing or escaping)` 时直接返回）；
      - **仅在 Nav2 真正报 `TaskResult.FAILED` 准备重试前介入**（20 Hz 非阻塞状态机 `sense → move → settle → _do_retry`）：
        - 采集 2~3 帧实时 `/scan`（`r ∈ [0.13, 0.70] m`，每扇区需 ≥ 3 点防单点杂波），评估前/后/左/右及四角净空；
        - 车尾净空 `≥ 13 cm` 时平稳直线微退 `6~12 cm`（`-0.08 m/s`，第 1 次纯直线绝不甩尾蹭墙；第 2 次重试仍贴边且对侧空旷 `> 16 cm` 时叠加轻柔 `±0.18 rad/s` 撇头），全程实时监测车尾 `< 7 cm` 或侧边 `< 2.5 cm` 即刻刹停；
        - 车尾受限但车头净空 `≥ 15 cm` 时改为平稳微进 `5~8 cm`（`+0.07 m/s`，实时车头 `< 8 cm` 刹停）；前后均受限时安全跳过不强行挪车；
        - 停稳后等待 `0.6 s` 让 `local_costmap (6 Hz)` 完成 3~4 帧刷新后再重发 Nav2 目标；同时在 `navigate_to_goal / cancel_navigation / _finish_navigation / destroy_node` 全路径挂接 `_stop_escape()` 防残留。
    - **验证结果**：
      - 本地通过 4 项单元测试（第 7 趟实景微退 12cm、实时车尾 7cm 急停、前后受限零移动、`/scan` 扇区提取）；
      - 实车静默自检（15:28，零移动）：`my_app` 1.4s 编译完成、`Nav2` 7s 激活、`gm_comm_node` 8s 就绪、实时 `/scan` 在 `r_min=0.13` 确认零车体杂波（测得 `P` 点右侧纸箱 `9.9 cm`，前方/左侧/左后均无误报），进程已清空。
    - **快速回滚至 v2.8.2**：
      `cp -a /home/wheeltec/backup_gm_comm_node_20261215_v282.py /home/wheeltec/wheeltec_ros2/src/my_app/my_app/gm_comm_node.py && /home/wheeltec/build_my_app.sh`

21. **`v2.8.4` 村落识别容差放宽 + 返航安全区硬门槛防蹭传送带 + 倒车收尾分段阻尼精度精修（2026-12-15 16:49，Tag `v2.8.4-bigmap-precision-polish`）**
    - **`v2.8.3` 15 分钟连续 16 趟实测复盘（`gm_20261215_153345.log` + `nav2_20261215_153329.log`）**：
      1. **16 趟 100% 完成，`ClearLocalCostmap = 0`**；第 15 趟卡死时 `v2.8.3` 激光微退首次实战立功（微退 `12.2 cm` 后 `3.7s` 到达）；命中 `石桥村` 倒车的 4 趟平均误差仅 **`1.5 cm`**（`0.6 / 2.9 / 0.7 / 1.8 cm`，`yaw = 89.3°~91.2°`）；
      2. **定位 3 个精准小瑕疵**：
         - `POINT_RADIUS = 0.08 m` 过严，导致 6 次控制台点偏 `9.5~15 cm` 的点击落为 `任务点=None`，跳过倒车入库退回普通 Nav2（偏 `9~12 cm`）；
         - 第 5 趟返航刚摸到 `home_safe_y >= -0.01` 底线 `(0.335, -0.010)` 即提前接管掉头，起倒点靠右 8~10 cm，导致倒车拖慢至 `9.4s` 并擦到传送带边缘被挤偏到 `y = -0.063 m, yaw = +18.9°`；
         - 返航回 `P` 正常 3 趟纵向固定少倒 `3.3~4.5 cm`（`remaining <= 0.025` 停得保守），横向受柔和增益 `0.8` 限制停在 `+3.1~+6.8 cm`。
    - **`v2.8.3` 车端备份**：`/home/wheeltec/backup_gm_comm_node_20261215_v283.py`（MD5 `dfceb076f73684dc2e13598adec3af10`；`v2.4` 黄金备份与标签仍原封不动）。
    - **本次 `gm_comm_node.py` 精修（新 MD5：`f08f9b586be4a4181159fdbf99e2e733`，Nav2 参数与 `v2.8.3` 脱困逻辑零改动）**：
      - `POINT_RADIUS: 0.08 → 0.20 m`（20 cm，确保村落区域点击 100% 稳定触发两段式倒车入库）；
      - 返航接管门槛 `home_safe_y` 与 `pre_ok` 均收紧为 **`y ≥ +0.04 m` 且 `x ≥ 0.32 m`**（必须完整进偏左安全开阔区才掉头，从几何上杜绝擦传送带边缘）；
      - 倒车收尾精度精修：停机阈值 `remaining <= 0.025 → 0.010 m`（保留车尾 6 cm 激光防撞兜底），`HOME_CENTERLINE_Y: 0.02 → 0.01 m`，横向纠偏改为**分段阻尼**（`remaining > 0.12 m` 时 `k_lat = 2.2, k_yaw = 1.1` 快速拉回中轴；末端 `12 cm` 平滑衰减至 `k_lat = 0.7, k_yaw = 1.5` 摆直车头，`lat_ctrl` 限幅 `±0.12`、`wz` 限幅 `±0.28`，仿真 6 组初值全部零超调且收尾 `< 2°`）。
    - **实车静默自检（16:49，零移动）**：`my_app` 1.4s 编译、`Nav2` 7s 激活、`gm_comm_node` 7s 就绪，车端残留进程已清零。
    - **快速回滚至 v2.8.3**：
      `cp -a /home/wheeltec/backup_gm_comm_node_20261215_v283.py /home/wheeltec/wheeltec_ros2/src/my_app/my_app/gm_comm_node.py && /home/wheeltec/build_my_app.sh`

22. **`⭐ v2.8.4-GOLDEN-bigmap-verified` 黄金基准版本正式封存归档（2026-12-15 17:38，Tag `v2.8.4-GOLDEN-bigmap-verified`）**
    - **实车 15 分钟连续 16 趟全闭环验收通过（`gm_20261215_165506.log` + `nav2_20261215_165445.log`）**：
      - **石桥村（6 趟）**：平均误差 **`2.02 cm`**（最好 **0.5 cm**），朝向 `+87.5° ~ +91.0°`，最快 `21.4s`；
      - **青山村（3 趟）**：平均误差 **`4.80 cm`**，朝向 `-86.4° ~ -93.8°`，平均 `22.7s`；
      - **返航回 `P`（6 趟）**：平均误差 **`3.37 cm`**（最好 **0.6 cm**），朝向 `+0.7° ~ +2.2°`，最快 `22.9s`；第 10 趟右侧 `2.5 cm` 激光防撞精准刹停防蹭传送带；
      - 全程 `ClearLocalCostmap = 0`，村落命中率 `100%`，`v2.8.3` 激光微退自救 `2/2 = 100%` 成功。
    - **三重独立黄金归档（旧 `v2.4` 黄金备份与标签原封未动）**：
      - **小车端**：`/home/wheeltec/GOLDEN_BACKUP_20261215_bigmap_v284_verified/`（含全部核心代码/参数/安全行为树/干净地图 `bc1d9288`/运维脚本、`MD5SUMS.txt` 与一键恢复脚本 `RESTORE_GOLDEN.sh`）；
      - **电脑端**：`/home/kekeke/桌面/大图小车/黄金版本备份_v2.8.4_20261215/`（含快照、`.tar.gz`、黄金地图标注图 `黄金地图_20261215_0935.png` 与 16 趟验收日志）；
      - **GitHub**：同步干净地图 `bc1d9288` 与档案文档 `docs/GOLDEN_VERSION_v2.8.4.md`，推送黄金里程碑标签 **`v2.8.4-GOLDEN-bigmap-verified`**。

23. **`v2.8.5` 多机联调 TF 容差分层加固 + 返航安全区/掉头航向复核精修 + 日志逐行实时落盘（2026-12-16 11:46，Tag `v2.8.5-bigmap-tf-hardening-and-park-polish`）**
    - **2026-12-16 上午两轮实测复盘（`10:32` 多机机械臂联调 + `11:04` 重启后单机往返）**：
      1. **`10:32` 联调日志（`nav2_20261216_103237.log` 3.55 MB / `gm_20261216_103252.log`）**：去程到达石桥村（`3.3 cm`）静置 2 分 48 秒后，因 `amcl`、`global_costmap`、`local_costmap` 的 `transform_tolerance` 全为 `0.3 s`（零余量且 Humble `tf2_ros::MessageFilter` 直接用该值作 `buffer_timeout_`），在多机联调（`.5` 控制台 + `.9/.4` 机械臂）扰动下于 `10:37:11` 触发 12,000+ 条 `0.303 s` 激光丢帧雪球，导致 `map→odom_combined` 停更并连续上报 14 轮 `错误码=0x04`，最终 `10:51` 返航卡死。
      2. **`11:04` 往返日志（`python3_455_1797390265184.log`）**：重启后往返 2/2 全部成功（去程石桥村 `23.0 s / 1.4 cm / +87.5°`、静置 3 分 13 秒零丢帧、返航回 `P` `25.5 s / 3.1 cm / -8.0°`），但暴露出两个可精修点：
         - 返航预瞄 `(0.40, +0.08)` 的 `12 cm` Nav2 到位圈下沿可落至 `(0.287, +0.019)` 直接判 `SUCCEEDED` 提前掉头，且原地 180° 旋转麦轮引入约 `7°` 里程计航向漂移未复核，致终态 `yaw = -8.0°`；
         - 车端 `mawk 1.3.4` 默认 4 KB 输入缓冲，导致 `gm_*.log` / `nav2_*.log` 停止进程时尾部 1~3 KB 日志未及时落盘。
    - **`v2.8.4` 车端前置备份（两份黄金备份原封未动）**：
      - `/home/wheeltec/backup_param_mini_mec_20261216_v284.yaml`（MD5 `5efb43751e6e55fc42ae02dd1011e6ab`）
      - `/home/wheeltec/backup_gm_comm_node_20261216_v284.py`（MD5 `f08f9b586be4a4181159fdbf99e2e733`）
      - `/home/wheeltec/backup_run_gm_logged_20261216_v284.sh`（MD5 `0cc3ff8bbe33d57de2192c0023f8aa5e`）
      - `/home/wheeltec/backup_run_nav2_logged_20261216_v284.sh`（MD5 `eac49d6d7785d52541c7990a5cb03237`）
    - **本次 4 文件精准加固（所有运动/膨胀/MPPI/足迹/安全行为树参数与 `v2.8.4-GOLDEN` 保持 100% 一致）**：
      - **`param_mini_mec.yaml`**（新 MD5：`ba1afd4672116635b26bfc21b1fb42e4`）：分层放宽 `transform_tolerance`——`amcl: 0.3 → 1.0`（Nav2 Humble 默认值，留出 `1.0 s` 有效窗口与等待超时，正常零延迟）、`local_costmap / global_costmap: 0.3 → 0.6`（严格小于 AMCL 留出 `0.4 s` 裕量，彻底打破 `0.3 vs 0.3` 丢帧死锁）、`bt_navigator / FollowPath / behavior_server: 0.3 → 0.5`。
      - **`gm_comm_node.py`**（新 MD5：`4b0471813f2aa0ef53d7383d9e5f76ee`）：
        1. 基站返航预瞄微调为 `(0.43, +0.11)`（`REVERSE_PRE_OFFSET: 0.40 → 0.43`、`HOME_REVERSE_PRE_Y: 0.08 → 0.11`），保证 Nav2 `12 cm` 到位圈全程留在 `x ≥ 0.31 m, y ≥ -0.01 m` 安全开阔区（两版地图旋转净空均 `> 22 cm`）；
        2. 掉头摆正完成后新增**一次 AMCL 航向复核**（`reverse_align_rechecked`）：若原地旋转引入 `4.6° ~ 28.6°`（`0.08 ~ 0.50 rad`）里程计漂移则执行单次精调补偿再直线倒车，正常 `≤ 4.6°` 零耗时直接进入倒车。
      - **`run_gm_logged.sh`**（新 MD5：`1165806b866faf401fe4bd2e883edc56`）与 **`run_nav2_logged.sh`**（新 MD5：`b598d9c6510b565f97f492b1f82ef249`）：将 `awk` 改为 `awk -W interactive`，彻底消除 `mawk` 4 KB 缓冲导致的日志延迟与尾部丢行。
    - **验证结果**：
      - 本地通过 YAML/语法/核心安全不变量检查 + 5 组航向复核状态机单测；
      - 实车静态零轮动验证（11:45）：`my_app` 1.39s 编译、`Nav2` 5s 激活、`ros2 param get` 逐项确认 6 个 `transform_tolerance`（`1.0 / 0.6 / 0.5`）实时生效、`gm_comm_node` 7s 就绪并实时逐行落盘（`@(0.43,+0.11)`、`2162 B < 4096 B` 即刻可见）、`MF drops = 0 / ERROR = 0`，自检进程与临时日志已清空。
    - **快速回滚至 `v2.8.4-GOLDEN`**：
      `/home/wheeltec/GOLDEN_BACKUP_20261215_bigmap_v284_verified/RESTORE_GOLDEN.sh`（或单独恢复 `backup_*_20261216_v284.*` 并执行 `/home/wheeltec/build_my_app.sh`）。

24. **`v2.8.6` 三段式 AMCL 闭环精倒车入库 + 麦轮死区补偿 + 到点收尾精摆直（2026-12-16 21:16，Tag `v2.8.6-bigmap-closedloop-reverse-park`）**
    - **`v2.8.5` 晚间实测复盘（`gm_20261216_203903.log` + `nav2_20261216_203857.log`）**：
      1. **TF 加固与日志修复完全达标**：连接 `0x13 交接机械臂` + `0x00 导航控制台` 连续运行 20+ 分钟，**`错误码=0x04` 为 0 次**，`MF_drops` 由 12,000+ 降至 2 次，日志逐秒实时完整落盘；
      2. **定位倒车偏歪根因**：返航基站 P 位置误差仅 **`1.1 cm`**（`(0.003, +0.011)`）但终态 `yaw = +8.4°`（实测 `/odom_combined` 静置零漂 `0.0000°`，倒车 4.6 s 内 `odom_yaw` 自己从 `-1.4°` 漂至 `+5.67°`）；去程石桥村横向 `0.1 cm` 但纵向偏短 `4.5 cm`、`yaw = 85.8°`。原因在于倒车前摆正死区宽（`3.4° / 4.6°`）且仅等 `0.15 s` 未待 AMCL 稳住、倒车全程纯 `odom` 盲倒、末端慢速段纠偏角速度低于麦轮静摩擦死区（`~0.14 rad/s`）、且到点后无收尾摆直。
    - **`v2.8.5` 车端前置备份（两份黄金归档原封未动）**：
      - `/home/wheeltec/backup_gm_comm_node_20261216_v285.py`（MD5 `4b0471813f2aa0ef53d7383d9e5f76ee`）
    - **本次仅改 `gm_comm_node.py`（新 MD5：`465e329905101a03064b04b0799624ea`，Nav2 参数与避障策略零改动）**：
      - **阶段 1（`align` 开阔区停稳 + 紧摆正）**：摆正容差与 AMCL 复核门槛统一收紧至 **`0.032 rad`（`1.8°`）**，停转后静置 **`0.30 s`**（6 ticks）待 AMCL 彻底稳住再复核（最多 2 次）并锁定干净的 `map` 纵向/横向距离；
      - **阶段 2（`reverse` AMCL + odom 融合闭环倒车）**：20 Hz 实时融合 `map`（AMCL）剩余距离、中轴横偏与航向（带防跳变校验，异常自动退回 `odom` 兜底，纵向设 `+10 cm` 硬上限）；前半段目标蟹行角 `clamp(3.0 * lat, ±11°)` 拉回中轴，**末端 `12 cm` 将横向纠偏置零专心锁死目标航向**，并加入 **`0.16 rad/s`** 麦轮死区补偿；同步放开倒车期左侧雷达净空统计；
      - **阶段 3（`final_trim` 到点收尾原地精摆直）**：纵向停稳后静置 `0.20 s` 复核 `map` 航向——若 `≤ 2.0°` 则 **0 耗时直接结束**；若在 `2.0° ~ 20°` 且非激光防撞触发、雷达后/左/右净空均 `≥ 4 cm`，执行限幅轻调（`≤ 2.5 s`，`|wz| ∈ [0.17, 0.35]`）至 **`≤ 1.5°`**（全程受实时雷达防撞保护）。
    - **验证结果**：
      - 本地调用真实 `GmCommNode.reverse_control()` 完成 7 组端到端闭环仿真测试（基站 P/石桥村/青山村误差 `1.8~2.7 cm`、航向 `≤ 2.0°`、`+8.5°` 收尾 1.2s 修回 `+1.46°`，雷达后急停、侧向狭小跳过、AMCL 跳变兜底全通过）；
      - 车端 `my_app` 1.52 s 编译完成，`detect_myapp_version = recommended`，在不打断运行中 Nav2 的前提下实测容器导入与实车实时 `/scan` 三向净空解析通过（零移动）。
    - **快速回滚至 `v2.8.5`**：
      `cp -a /home/wheeltec/backup_gm_comm_node_20261216_v285.py /home/wheeltec/wheeltec_ros2/src/my_app/my_app/gm_comm_node.py && /home/wheeltec/build_my_app.sh`

25. **`v2.8.7` 原地摆正起转力矩破死区 + 村落中轴对齐早接管 + 12-17 新扫地图完整度核对与双图归档（2026-12-17 14:46，Tag `v2.8.7-bigmap-align-breakaway-and-centerline`）**
    - **`v2.8.6` 连续 6 趟实测复盘（`gm_20261216_212704.log` + `nav2_20261216_212651.log`）**：
      1. **TF 与终态角度达标**：`MF_drops = 0`、`错误码=0x04 = 0`、`ClearLocalCostmap = 0`；全部 6 趟地图坐标系终态航向均压在 `0.9° ~ 2.0°`（基站 P 最好误差 **`0.5 cm`**）；
      2. **定位 3 个真问题**：
         - `v2.8.6` 原地旋转最小角速度 `0.16 / 0.17 / 0.18 rad/s` 低于光滑地图上麦轮静摩擦起转门限，致 6 趟阶段 1 掉头拖至 `9.1~12.0 s`（第 2、5 趟触发 12 s 超时，第 3 趟收尾触发 2.5 s 超时）；
         - 3 趟石桥村均在车刚行至中轴左侧 `8~10 cm`（`x = 1.56~1.59` vs `1.66~1.68`）时命中 `dist <= 0.12 m` 提前取消 Nav2 掉头，初始横偏高达 `+9.8 cm`，倒车段来不及全拉回导致落点偏西 `4.0 cm`；
         - `12-16 10:28` 地图（`eea6cbb3`）漏扫严重（场内围栏仅 `136` 像素、石桥村 `17` 像素、垂直墙倾角 `-4.2°`），触发 `12` 次 `planner_abort`（恶化 8 倍）并引发 AMCL 静置漂移 `6~12 cm` 及肉眼偏斜。
    - **`v2.8.6` 车端前置备份与地图归档（两份黄金备份原封未动）**：
      - `/home/wheeltec/backup_gm_comm_node_20261217_v286.py`（MD5 `465e329905101a03064b04b0799624ea`）
      - `/home/wheeltec/backup_map_20261217_1444/WHEELTEC.pgm`（MD5 `fdda4be1f69ce9f02ff527cb8f59bfac`，用户 14:44 刚重扫的新地图，**当前小车激活中**）
      - `/home/wheeltec/backup_map_20261217_v287_optA/WHEELTEC.pgm`（MD5 `03ca0a174ab0c5ffbd23671e2c445f4b`，由黄金图 `bc1d9288` 精确清除 P 右侧 11 像素纸箱后的方案 A 干净图，随时可一键切换对比）
    - **本次代码精修（仅改 `gm_comm_node.py`，新 MD5：`84e07f21c41e90919dea55ca8d6d291b`，Nav2 参数零改动）**：
      - **原地起转破麦轮静摩擦死区**：阶段 1（`align`）与阶段 3（`final_trim`）原地最小角速度统一提至 **`0.22 rad/s`**（比例增益提至 `1.4 / 2.0`），阶段 2 行进间死区补偿提至 **`0.18 rad/s`**；阶段 1 容差与 AMCL 复核阈值匹配为 **`0.044 rad`（`2.5°`）**、静置 `5` ticks（`0.25 s`），阶段 3 收尾容差匹配为 **`0.030 rad`（`1.7°`）**，消除 12 s / 2.5 s 死区卡滞且零过冲；
      - **村落中轴对齐早接管门槛**：`check_nav_status()` 对石桥村/青山村提前接管新增 **`|x - gx| <= 0.05 m`** 条件，让 Nav2 多往前走 4~5 cm 对齐村口中轴再掉头（Nav2 自然完成仍保留 `pre_distance <= 0.15 m` 兜底，无死锁风险）。
    - **14:44 实扫新图（`fdda4be1`）质量核对（对比昨日 `10:28` 稀疏图 `eea6cbb3` 与黄金图 `bc1d9288`）**：
      - 场内围栏像素由 `136` 回升至 **`190`（+40%，与黄金图 `198` 持平）**，右桥垂直墙倾角由 `-4.2°` 纠直为 **`-0.9°`**（比黄金图 `-2.1°` 更正），且如实捕捉了 `P` 右侧传送带立柱角（距 `P` 中心 `25 cm`）与 `青山村` 旁新增纸板屋轮廓（距 `青山村` `10.2 cm`，倒车 6 cm 激光防撞将自动护停）；
      - 已保留 `14:44` 实扫新图在线生效（未误覆盖），并同步入库 Git。
    - **验证结果**：
      - 本地调用真实 `GmCommNode` 完成 9 组带 `0.19 rad/s` 静摩擦死区 + `10 Hz` EKF 量化仿真测试（基站 P 摆正 `5.55 s / +0.19°`、AMCL 复核 `4.45 s / +0.44°`、石桥村 `2.95 s / -0.02°`、青山村 `2.85 s / +1.74°`、村口 `-8 cm` 拦截/`-4 cm` 放行、收尾破死区 `-0.96°`、侧向防撞跳过、AMCL 跳变兜底、后/右急停全部 100% 通过）；
      - 车端 `my_app` 1.39 s 编译通过，Docker `ros2` 静态导入与常量核对（`0.044 / 5 / 0.044 / 0.03`）通过，软链 `install/.../WHEELTEC.pgm -> src/.../WHEELTEC.pgm` 一致，两份黄金备份 MD5 原封未动（全程零轮动）。
    - **快速回滚 / 切图**：
      - 回滚代码至 `v2.8.6`：`cp -a /home/wheeltec/backup_gm_comm_node_20261217_v286.py /home/wheeltec/wheeltec_ros2/src/my_app/my_app/gm_comm_node.py && /home/wheeltec/build_my_app.sh`
      - 切到方案 A 干净图对比：`cp -a /home/wheeltec/backup_map_20261217_v287_optA/WHEELTEC.pgm /home/wheeltec/wheeltec_ros2/src/wheeltec_robot_nav2/map/WHEELTEC.pgm`（切回 14:44 图则从 `backup_map_20261217_1444/` 拷回，切图后重启 Nav2 生效）

26. **`v2.8.8` 无补丁速度自适应预测刹停 + 停稳双向纵向闭环微调 + 本机防呆启动自动同步日志（2026-12-17 15:35，Tag `v2.8.8-bigmap-adaptive-dock-precision`）**
    - **`v2.8.7` 干净实测复盘（`gm_20261217_151513.log` + `nav2_20261217_151443.log`）**：
      1. 改回 `run_nav2_logged.sh` / `run_gm_logged.sh` 消除建图残留 `wheeltec_keyboard`（`10 Hz` 零速抢 `/cmd_vel`）后，全程 0 丢帧、0 `0x04`、0 摆正超时、0 重试；两趟横向误差均仅 **`-0.4 cm`（4 毫米）**、终态航向 **`88.4° / +1.2°`**；
      2. **定位系统性偏深 `1~3.9 cm` 根因**：倒车末端采用恒速 `0.055 m/s` 冲至 `remaining <= 1.0 cm` 硬刹（惯性滑行 + TF/EKF 管线延迟稳定多滑 `1.2~1.8 cm`），且 `final_trim` 仅闭环角度不闭环停稳收敛后的 `AMCL` 纵向误差，单向倒车无法拉回。
    - **`v2.8.7` 车端前置备份（两份黄金备份原封未动）**：
      - `/home/wheeltec/backup_gm_comm_node_20261217_v287.py`（MD5 `84e07f21c41e90919dea55ca8d6d291b`）
    - **本次代码升级（仅改 `gm_comm_node.py`，新 MD5：`28ef015c681a1077309473b2bb61e3e6`，零固定站点偏移补丁、Nav2 参数零改动）**：
      - **末端连续比例减速 + 实时防卡死自适应油门**：末端 `18 cm` 连续比例减速至基础爬行 `0.036 m/s`；通过 `0.20 s` 滑动窗（精准覆盖 2 个 `10 Hz` EKF 周期、无混叠）实时测量实车倒车速度 $v_{\text{meas}}$，若低电/高摩擦导致 $v_{\text{meas}} < 1.2\text{ cm/s}$ 自动阶梯抬升油门至多 `0.072 m/s`；
      - **基于实测车速的动态预测刹停（Kinematic Braking）**：以 $s_{\text{stop}} = s_{\text{rem}} - v_{\text{meas}} \cdot 0.22 \le 0.4\text{ cm}$ 触发柔和刹停——车快/地滑自动更早刹车，车慢/阻力大自动贴线停稳；
      - **阶段 3b（`long_trim` 停稳后双向纵向闭环微调）**：完成阶段 3a 航向精摆直并静置 `0.25 s` 后，读取彻底收敛的 `AMCL` 有符号纵向误差：在 `±1.2 cm` 内 **0 耗时直接结束**；偏深 `> 1.2 cm` 自动**微进拉回**、偏浅 `> 1.2 cm` 自动**微退补齐**（同样带实测车速预测刹停、防卡死油门与 `AMCL` 航向锁定，单向无震荡、`1.8 s` 硬超时、`> 8 cm` 异常跳变拒绝）；同步在 `_on_scan()` 倒车期间开启实时车头激光净空 `front_min_clearance`（偏深微进 `< 8 cm` 自动护停，偏浅微退 `< 6 cm`、基站右侧 `< 2.5 cm` 保护全保留）。
    - **本机一键启动 + 退出自动拉日志脚本（小车端零性能开销）**：
      - `/home/kekeke/桌面/大图小车/启动导航并同步日志.sh`、`/home/kekeke/桌面/大图小车/启动GM并同步日志.sh`、`/home/kekeke/桌面/大图小车/拉取最新日志.sh`（自动同步到 `/home/kekeke/桌面/大图小车/车端日志同步/recommended/`）。
    - **验证结果**：
      - 本地调用真实 `GmCommNode` 完成 11 组含 1 阶电机惯性滑行 + `0.10 s` 管线延迟 + `10 Hz` EKF 量化仿真（常速 P `+0.26 cm`、快车/滑地 `1.35×` 石桥村 `-0.08 cm`、高摩擦 `4.8 cm/s` 死区青山村 `+0.38 cm`、停后 AMCL `-3.5 cm` 偏深跳变微进拉回 `-0.25 cm`、`+3.0 cm` 偏浅微退补齐 `+0.43 cm`、高摩擦微调 `-0.64 cm`，前/后/异常跳变防撞与 `_on_scan` 车头净空解析全部 100% 通过）；
      - 车端 `my_app` 2.46 s 编译通过，Docker `ros2` 静态导入与常量核对（`0.18 / 0.036 / 0.22 / 0.012 / 0.004`）通过，两份黄金备份原封未动（全程零轮动）。
    - **快速回滚至 `v2.8.7`**：
      `cp -a /home/wheeltec/backup_gm_comm_node_20261217_v287.py /home/wheeltec/wheeltec_ros2/src/my_app/my_app/gm_comm_node.py && /home/wheeltec/build_my_app.sh`

27. **`v2.8.9` 车尾雷达死角连续屏蔽 + 后向防撞连续射线簇过滤 + `v2.8.8` 自适应精倒车同步 `sync` 落盘（2026-12-17 20:16，Tag `v2.8.9-bigmap-adaptive-dock-and-rear-slit-immunity`）**
    - **2026-12-17 晚间实测故障复盘（`gm_20261217_192058.log` + `gm_20261217_192547.log` + 实时 `/scan` 360° 剖面）**：
      1. **发现掉电丢写**：下午 `15:39` 部署 `v2.8.8` 后小车秒断电，ext4 缓存未刷入 SD 卡，导致晚间 5 轮实跑的仍是 `v2.8.7`（`84e07f21`）；今后全部车端部署统一强制执行 `sync` 刷盘；
      2. **抓获倒车 0.2~9 cm 误刹停真正元凶**：安装车斗后上层板/黑胶带微压下方模块 1~2 mm，在车尾物理全遮挡区（102/105 束为 `inf`）中刚好透出驱动未屏蔽缝隙 `cw = 145.3°~146.7°`（`base = -170°`）仅 `1.3°`（2~4 束）的光学边缘劈裂鬼影（假距离 `0.172~0.295 m`、`rear_clear = 0.006~0.018 m`，`16~22 / 25` 帧达到 `≥3` 束门槛），致连续 6 次倒车/脱困秒触发后防撞急停；另一道驱动未屏蔽缝隙 `cw = 171°~180°`（`base = +161°`）亦偶发车体内壁杂波。
    - **车端前置备份（均已 `sync` 落盘，两份黄金归档原封未动）**：
      - `/home/wheeltec/backup_gm_comm_node_20261217_v287.py`（MD5 `84e07f21c41e90919dea55ca8d6d291b`）
      - `/home/wheeltec/backup_wheeltec_param_20261217_v287.yaml`（MD5 `ad1964428c0b92599a48ffe9d378b769`）
    - **本次双层软件+驱动根治（车斗无需拆卸，装货受力形变亦可免疫）**：
      - **驱动层 [wheeltec_param.yaml](file:///home/kekeke/桌面/Git-ROS/wheeltec_ros2/src/turn_on_wheeltec_robot/config/wheeltec_param.yaml)**（新 MD5：`aaf854b700dd4c7590cd94c6504f6e80`，`install/` 软链直指 `src/`）：将原本分散在车尾物理遮挡区内的 `[129~139, 156~171, 180~188]` 合并为连续屏蔽区 **`angle_disable_min: [12900, 21300]` / `angle_disable_max: [18800, 22200]`**，彻底消除 `139~156°` 与 `171~180°` 两道内部漏光缝隙（保留前/左右与 `188~213°` 左后开阔视野 100% 完整，同时避免污染建图与代价地图）；
      - **代码层 [gm_comm_node.py](file:///home/kekeke/桌面/Git-ROS/wheeltec_ros2/src/my_app/my_app/gm_comm_node.py)**（新 MD5：`f8845d109c6515adf486a5355d1f24a2`，完整包含 `v2.8.8` 自适应减速预测刹停 + 双向纵向微调闭环）：`_on_scan()` 新增 `REVERSE_REAR_MIN_CLUSTER_POINTS = 5`，统计含首尾环绕的连续有效射线长度并按角度连续成簇（允许单点跳空），要求车尾障碍必须属于 `≥ 5` 束（`≥ 3.3°`）连续有效射线簇——彻底免疫 1~4 束细缝/细线鬼影，同时完整保留真栏杆/墙壁/立柱（11~50 束）后防撞保护。
    - **验证结果**：
      - 本地 15 组端到端测试全通过（原 `v2.8.8` 11 组全覆盖 + T10 `-170°` 3 束盲区细缝忽略 + T11 开阔区 3 束细线杂波忽略 + T12 真实 8 束后栏杆 `2.11 cm` 精准触发 + T13 跨 `-180°/+180°` 环绕 7 束障碍精准触发）；
      - 车端 `my_app` 1.59 s 编译完成并 `sync` 落盘，在未重启旧驱动（仍持续输出 `-170°` 假点）的情况下直接把 25 帧实时 `/scan` 喂入新版 `GmCommNode._on_scan()` 验证：**误刹停由 `16/25` 降为 `0/25`**，右侧真实障碍检测正常（全程零轮动）。
    - **快速回滚至 `v2.8.7`**：
      `cp -a /home/wheeltec/backup_gm_comm_node_20261217_v287.py /home/wheeltec/wheeltec_ros2/src/my_app/my_app/gm_comm_node.py && cp -a /home/wheeltec/backup_wheeltec_param_20261217_v287.yaml /home/wheeltec/wheeltec_ros2/src/turn_on_wheeltec_robot/config/wheeltec_param.yaml && /home/wheeltec/build_my_app.sh && sync`

28. **`v2.9.0` 基站 P 双边走廊接管 + 微移航向强锁 + 带车斗 MPPI 动力学柔化与防过冲（2026-12-17 21:07，Tag `v2.9.0-bigmap-cargo-mppi-and-home-corridor`）**
    - **2026-12-17 `v2.8.9` 连续 8 趟实测复盘（`gm_20261217_201940.log` + `nav2_20261217_201924.log`，19:20 新图 `71edda4d` 干净无污染）**：
      - **已达标项**：8/8 连续完成、**0 次后雷达误刹停、0 重试、0 TF 丢帧、0 `0x04`**；8 趟中 7 趟纵向误差压至 **`0.1~0.9 cm`**（含青山村 `-4.8 cm`、基站 `-3.3 cm` 停后 AMCL 跳变均自动微进拉回）；
      - **定位到的 2 项残留问题**：
        1. **基站 P 横向偶发不稳定（第 3 趟 `+12.5 cm`、第 5 趟 `+9.9 cm` 且微进带偏到 `5.9°`）**：`HOME_REVERSE_PRE_Y = 0.11 m` 偏左过大，且 `check_nav_status()` 返航早接管只限制下界 `y >= 0.04`、漏设上界，从青山村（`+y` 侧）返航刚抵 `y = +0.23 m` 即取消 Nav2 开始掉头（初始横偏 `+22.4 cm`，在 `44~50 cm` 倒距与 `±11°` 蟹行限幅下几何上最多拉回 `~7 cm`）；同时 `long_trim` 转向死区下限 `0.14 rad/s` 偏低于麦轮低速转向起转力矩；
        2. **装车斗后行驶中途过冲贴障碍导致 9~19 s “思考”停顿（8 趟共 `9× Optimizer fail`、`3× Collision Ahead`、`2× Failed to make progress`）**：加装车斗使整车质量与转动惯量上升，而 MPPI 与 `velocity_smoother` 仍沿用空车 `vx_max = 0.20 / ax = ±0.80 / wz_max = 1.80` 及偏轻的 `ObstaclesCritic.repulsion_weight = 3.5`，入弯制动过冲 3~5 cm 扎入膨胀区后触发全轨迹碰撞重规划。
    - **车端前置备份（均已 `sync` 落盘，两份黄金归档原封未动）**：
      - `/home/wheeltec/backup_gm_comm_node_20261217_v289.py`（MD5 `f8845d109c6515adf486a5355d1f24a2`）
      - `/home/wheeltec/backup_param_mini_mec_20261217_v289.yaml`（MD5 `ba1afd4672116635b26bfc21b1fb42e4`）
    - **本次代码与参数升级（全部核心安全不变量 100% 保留：纯 `DiffDrive`/`vy=0`、禁清局部代价地图、`collision_margin_distance=0.06`、`global_costmap.inflation_radius=0.15/15.0`、分级 `transform_tolerance 1.0/0.6/0.5`、`wheeltec_param.yaml` 车尾连续屏蔽 `aaf854b7`）**：
      - **[gm_comm_node.py](file:///home/kekeke/桌面/Git-ROS/wheeltec_ros2/src/my_app/my_app/gm_comm_node.py)**（新 MD5：`3a04680e1e2abbe1cb78281026611196`）：
        - `HOME_REVERSE_PRE_Y: 0.11 → 0.06 m`（保持偏左 6 cm 远离右侧传送带，与中轴 `y=+0.01` 仅差 5 cm）；
        - 基站 `POINT_HOME` 早接管改为**双边走廊 `0.03 <= y <= 0.11` 且 `x >= 0.34`**（Nav2 失败回退 `pre_ok` 同步收紧为 `0.03 <= y <= 0.13` 且 `x >= 0.32`），杜绝从青山村返航在 `y=+0.20~0.23 m` 过早接管；
        - 阶段 3b `long_trim` 航向锁死加强：`kp: 1.8 → 2.2`、转向死区起转下限 `0.14 → 0.18 rad/s`、触发阈值 `2.0° → 1.4° (0.025 rad)`、上限 `±0.22 rad/s`，防止低速微进拉回时被麦轮偏力带偏车头；
      - **[param_mini_mec.yaml](file:///home/kekeke/桌面/Git-ROS/wheeltec_ros2/src/wheeltec_robot_nav2/param/wheeltec_params/param_mini_mec.yaml)**（新 MD5：`a00d76247a74227272ffd85e439e66ce`，`install/` 软链同步指向 `src/`）：
        - `FollowPath` 动力学柔化适配带车斗惯性：`vx_max: 0.20 → 0.17`（制动距离缩减 28%）、`ax_max/ax_min: ±0.80 → ±0.55`、`wz_max: 1.80 → 1.40`、`rotate_to_heading_angular_vel: 1.8 → 1.3`、`max_angular_accel: 3.5 → 2.2`；
        - `ObstaclesCritic.repulsion_weight: 3.5 → 6.0`（不动 `0.06 m` 碰撞裕量、不缩窄桥口通道，仅增强桥道与栏杆间居中排斥力）；
        - `velocity_smoother` 同步匹配包络：`max_velocity: [0.17, 0.0, 1.40]`、`min_velocity: [-0.10, 0.0, -1.40]`、`max_accel: [0.60, 0.12, 2.20]`、`max_decel: [-0.60, -0.12, -2.20]`。
    - **验证结果**：
      - 本地 YAML 安全不变量校验 + 23 项仿真回归测试全部通过（含基站双边走廊拦截 `y=+0.23/+0.14/+0.02` 与 `x=0.33`、最坏边界 `y=+11 cm` 回中轴收敛、高死区强偏力 `long_trim` 航向抑制与干净地面零震荡、以及 `v2.8.8`/`v2.8.9` 全部自适应倒车与细缝鬼影过滤用例）；
      - 车端 `my_app` 2.66 s 编译完成并 `sync` 刷盘，Docker `ros2` 内静态导入与 `install/` YAML 实载校验全部通过（全程零动轮，双黄金备份完好）。
    - **快速回滚至 `v2.8.9`**：
      `cp -a /home/wheeltec/backup_gm_comm_node_20261217_v289.py /home/wheeltec/wheeltec_ros2/src/my_app/my_app/gm_comm_node.py && cp -a /home/wheeltec/backup_param_mini_mec_20261217_v289.yaml /home/wheeltec/wheeltec_ros2/src/wheeltec_robot_nav2/param/wheeltec_params/param_mini_mec.yaml && /home/wheeltec/build_my_app.sh && sync`

29. **`v2.9.1` 倒车静态地图 `/map` 虚拟后防撞墙 + 物理硬堵转/打滑堵转双保护（2026-12-17 21:55，Tag `v2.9.1-bigmap-map-rear-bumper-and-stall-cutoff`）**
    - **2026-12-17 晚间实测与视频复盘（`gm_20261217_212551.log` + 40s 撞机械臂现场视频 + `21:25` 带机械臂新图 `9ce8740d`）**：
      - **验证 `v2.9.0` 成效**：去程过桥 15 秒一气呵成、0 次 `Optimizer fail`；基站 `P` 连续 3 次返航横向全压进 **`2.1~3.0 cm`**；
      - **锁定 2 次石桥村倒车撞上黑色交接机械臂的 3 大根因**：
        1. **目标深度几何越界**：新图 `9ce8740d` 中机械臂底座就在 `y = -1.10 m`（前沿 `-1.05 m`），前探机械爪伸至 `y ≈ -0.96 m`；控制台下发中心坐标 `(1.67, -0.95)` / `(1.66, -0.93)` 时，车尾底盘（`-14 cm`）达 `-1.09 m`、上方黑色车斗后沿（`-17~18 cm`）达 `-1.13 m`，几何上必撞机械臂；
        2. **激光雷达水平 + 垂直双重物理盲区**：车尾电池仓/树莓派/主控板物理遮挡雷达正后方 `~60°` 锥角（`-153°~±180°~+148°`），且雷达扫描高度 `9.5 cm` 远低于机械爪与车斗上沿（`16~22 cm`），致实时激光后防撞无法触发；
        3. **撞臂后防卡死增力误硬推 7 秒**：顶死机械臂后车速降至 `< 1.2 cm/s`，自适应油门误判静摩擦将速度抬至 `0.072 m/s` 硬推 7 秒并致 AMCL 跳进障碍格（`-1.076`）。
    - **车端前置备份（均已 `sync` 落盘，两份黄金归档原封未动）**：
      - `/home/wheeltec/backup_gm_comm_node_20261217_v290.py`（MD5 `3a04680e1e2abbe1cb78281026611196`）
    - **本次代码升级（仅改 [gm_comm_node.py](file:///home/kekeke/桌面/Git-ROS/wheeltec_ros2/src/my_app/my_app/gm_comm_node.py)，新 MD5：`c622bbc783073e67254f34603aabc0f1`，Nav2 参数与雷达屏蔽零改动，全程自适应任意新图无写死坐标）**：
      - **静态地图 `/map` 虚拟后防撞墙**：以 `TRANSIENT_LOCAL` QoS 订阅 `/map`（`OccupancyGrid`），自动提取场地内成簇占用格（过滤孤立 1 像素建图杂点）；倒车阶段 2 与阶段 3b 向后微退时实时计算车尾矩形（`REVERSE_MAP_REAR_HALF_WIDTH = 0.140 m`）距静态地图障碍前沿的净空，逼近 **`REVERSE_MAP_REAR_STOP_DIST = 0.08 m`** 前 18 cm 即自动连续比例减速并按 `v_meas * 0.22` 预测刹停（给车斗后沿留出 `~4~5 cm` 净空，同时完全不干扰基站 `P` 后墙 `11 cm` 正常回库）；
      - **物理硬堵转 + 轮子打滑堵转双即停保护**：强倒车指令（`≥ 0.065 m/s`）下，若连续 `1.1 s` 里程计位移 `< 1.2 cm`（硬堵转）或连续 `1.5 s` AMCL 实位移 `< 1.2 cm`（光滑地垫打滑堵转），立即判定顶到悬空机械爪等盲区实物并平稳停机，杜绝硬推。
    - **验证结果**：
      - 本地基于 `21:25` 真实带机械臂地图 `9ce8740d` 与全套仿真用例全部通过（复现 `21:33` 撞臂场景在 `(1.644, -0.836)` 提前平稳刹停、距机械臂底座留出 `7.4 cm` 底盘净空；基站 `P`/青山村零误触发；硬堵转 `1.05 s` / 打滑堵转 `1.55 s` 即停；`6.0 cm/s` 高摩擦死区正常破静摩擦零误报；`v2.9.0` 全部测试同步全过）；
      - 车端 `my_app` 2.04 s 编译并 `sync` 落盘，Docker `ros2` 内加载真实 ROS 2 `OccupancyGrid` 静态核验通过（全程零动轮，双黄金备份完好）。
    - **快速回滚至 `v2.9.0`**：
      `cp -a /home/wheeltec/backup_gm_comm_node_20261217_v290.py /home/wheeltec/wheeltec_ros2/src/my_app/my_app/gm_comm_node.py && /home/wheeltec/build_my_app.sh && sync`

30. **`v2.9.2` 全局路径桥面正中化（消除返航 10 次 `Optimizer fail` 与拐角过冲）+ 倒车按指定坐标精确到位（2026-12-17 22:28，Tag `v2.9.2-bigmap-centered-global-path-and-exact-dock`）**
    - **2026-12-17 `v2.9.1` 连续 3 轮实测与视频复盘（`gm_20261217_220545.log` + `nav2_20261217_220358.log` + 视频 `media_1797516823855`）**：
      1. **确认虚拟后防撞偏保守导致石桥村提前停车**：用户已收起机械臂待机爪子，而 `v2.9.1` `8 cm` 静态地图虚拟后防撞将 3 次石桥村目标（`-0.94 / -0.99 / -1.05`）统一截停在 `y = -0.826 ~ -0.842 m`（车尾距臂底座仍留 `8~10 cm`）；按用户选择方案 2 默认关闭 `/map` 提前刹停，严格按指定坐标到位并保留物理硬堵转/打滑即停兜底；
      2. **抓获行驶过冲与返航 24~31 s “思考停顿”的真正元凶**：视频第 10 秒可见去程过桥时车轮距中段白栏杆仅 `~1 cm`（对侧桥面空余 `25+ cm`），返航 3 趟共触发 **`10 次 Optimizer fail` + `5 次 BackUp Collision Ahead`**；路径仿真定位为 `global_costmap` 旧参数 `inflation_radius = 0.15 / cost_scaling_factor = 15.0` 将全局参考线画在距中段 V 形白栏杆拐角仅 **`15.0 cm`** 处——直接扎入 MPPI 矩形足迹+安全边距的 **`17.6 ~ 24.2 cm`** 临界碰撞区，致使 `PathAlignCritic (26.0)` 强行把小车往栏杆角里拽、过弯外甩即死锁重规划。
    - **车端前置备份（均已 `sync` 落盘，两份黄金归档原封未动）**：
      - `/home/wheeltec/backup_gm_comm_node_20261217_v291.py`（MD5 `c622bbc783073e67254f34603aabc0f1`）
      - `/home/wheeltec/backup_param_mini_mec_20261217_v291.yaml`（MD5 `a00d76247a74227272ffd85e439e66ce`）
    - **本次代码与参数升级（全部核心安全不变量保留：纯 `DiffDrive`/`vy=0`、安全行为树禁清局部代价地图、`collision_margin_distance=0.06`、分级 `transform_tolerance 1.0/0.6/0.5`、`wheeltec_param.yaml` 车尾连续屏蔽 `aaf854b7`、基站 `P` 双边走廊）**：
      - **[gm_comm_node.py](file:///home/kekeke/桌面/Git-ROS/wheeltec_ros2/src/my_app/my_app/gm_comm_node.py)**（新 MD5：`b8fcef157529ad168450727cadaa36c4`）：
        - 新增参数 `enable_map_rear_bumper`（默认 **`False`**），默认不订阅 `/map`、不提前截停，严格按控制台下发坐标精确闭环到位（可选显式传参开启，且已修复开启时的末端 `12 cm` 提前拉直）；
        - 完整保留 **物理硬堵转（`1.1 s`）+ 轮子打滑堵转（`1.5 s`）即停保护** 与 `v2.8.9` 实时激光 5 束连续簇防撞。
      - **[param_mini_mec.yaml](file:///home/kekeke/桌面/Git-ROS/wheeltec_ros2/src/wheeltec_robot_nav2/param/wheeltec_params/param_mini_mec.yaml)**（新 MD5：`fef20bb9b235c78df8c104e9891ae755`，`install/` 软链同步）：
        - `global_costmap.inflation_layer`：`inflation_radius: 0.15 → 0.24`、`cost_scaling_factor: 15.0 → 8.0`（与 `local_costmap` 及 `ObstaclesCritic` 对齐）；经 3 张真实地图（`9ce8740d`、`fdda4be1`、`v2.8.4` 黄金图）全部 12 条路线验证，过 `58.3 cm` 桥面全部居中直通，最小栏杆净空由 **`15 cm → 25~32 cm`**（彻底离开 MPPI 临界碰撞区），不绕远且保留封桥动态变道绕行；
        - `FollowPath` 协同防过冲：`angular_dist_threshold: 0.50 → 0.42`（`~24°`，出村与急弯先原地对正再加速）、`PathAlignCritic.cost_weight: 26.0 → 18.0`（降低过弯生硬拉扯）、`ax_max: 0.55 → 0.50`（柔和弯中加速）。
    - **验证结果**：
      - 本地 3 张真图 12 条路线 + 封桥动态绕道规划仿真、YAML 安全不变量校验与全套倒车回归全通过（石桥村默认精确到位 `+0.40 cm / +1.33°`，硬堵转 `1.05 s`/打滑堵转 `1.55 s` 即停，基站 `P` `+0.26 cm / +1.88°`）；
      - 车端 `my_app` 2.52 s 编译并 `sync` 落盘，Docker `ros2` 内静态导入与 `install/` YAML 实载核验通过（全程零动轮，双黄金备份完好）。
    - **快速回滚至 `v2.9.1`**：
      `cp -a /home/wheeltec/backup_gm_comm_node_20261217_v291.py /home/wheeltec/wheeltec_ros2/src/my_app/my_app/gm_comm_node.py && cp -a /home/wheeltec/backup_param_mini_mec_20261217_v291.yaml /home/wheeltec/wheeltec_ros2/src/wheeltec_robot_nav2/param/wheeltec_params/param_mini_mec.yaml && /home/wheeltec/build_my_app.sh && sync`

31. **`v2.9.3` 修复 `v2.9.2` 绕行窄横桥碰栏杆（回调 `global_costmap` 膨胀至 `0.18/14.0` + 恢复 `PathAlignCritic=26.0`）（2026-12-17 22:45，Tag `v2.9.3-bigmap-direct-bridge-and-tight-track`）**
    - **2026-12-17 `v2.9.2` 实测与视频复盘（`gm_20261217_223127.log` + `nav2_20261217_223117.log` + 视频 `media_1797518283244`）**：
      1. **定位绕远走窄横桥碰栏杆根因**：`v2.9.2` 将 `global_costmap.inflation_radius` 调至 `0.24 / 8.0` 后，实车实时激光 `obstacle_layer` 对栏杆加厚 1 格（`+5 cm`）使斜桥代价略高于绕行横木桥，导致规划器放弃 `2.17 m` 近路斜桥改绕 **`2.83 ~ 2.89 m` 窄横木桥**；且 `PathAlignCritic` 降至 `18.0` 后横桥走线变松，视频 `00:14` 蹭上横桥白栏杆；
      2. **确认石桥村倒车精准度与堵转兜底有效**：`22:33` 倒向 `(1.64, -0.98)` 时横向误差 **`0.0 cm`**（绝对笔直），在 `y = -0.917` 接触机械臂底座后由 `v2.9.1` 硬堵转即停保护 `1.1 s` 内安全停机（仅位移 `0.1 cm`）；用户确认采用办法 A，控制台石桥村点位前移至 `y ≈ 2.12 ~ 2.14`（车体 `y ≈ -0.87 ~ -0.89`，完全命中 `POINT_RADIUS=0.20 m` 倒车识别圈）。
    - **车端前置备份（均已 `sync` 落盘，两份黄金归档原封未动）**：
      - `/home/wheeltec/backup_param_mini_mec_20261217_v292.yaml`（MD5 `fef20bb9b235c78df8c104e9891ae755`）
    - **本次参数修复（仅改 [param_mini_mec.yaml](file:///home/kekeke/桌面/Git-ROS/wheeltec_ros2/src/wheeltec_robot_nav2/param/wheeltec_params/param_mini_mec.yaml)，新 MD5：`eb9c85c3e878bb3e219be839b6543f4f`，`install/` 软链同步；`gm_comm_node.py` 保持 `v2.9.2` `b8fcef15` 不变）**：
      - `global_costmap.inflation_layer`：`inflation_radius: 0.24 → 0.18`、`cost_scaling_factor: 8.0 → 14.0`（叠加实时激光 `+5 cm` 仿真验证去返均 100% 走 `2.11 m / 1.87 m` 近路斜桥、绝不绕行窄横桥，同时拐角净空仍保持 `18 cm > 17.6 cm` 临界线）；
      - `FollowPath.PathAlignCritic.cost_weight`：`18.0 → 26.0`（恢复桥面紧贴中线走直能力，杜绝外摆蹭栏杆）；
      - 完整保留 `v2.9.0/v2.9.2` 带车斗柔化动力学（`vx_max=0.17 / ax_max=0.50 / ax_min=-0.55 / wz_max=1.40 / angular_dist_threshold=0.42 / repulsion=6.0`）与全部核心安全不变量。
    - **验证结果**：
      - 本地含 `+5 cm` 实时激光加厚路径仿真 + YAML 安全不变量校验通过；车端 `sync` 刷盘 + Docker `install/` YAML 实载核验通过（全程零动轮，双黄金备份完好）。
    - **快速回滚至 `v2.9.2`**：
      `cp -a /home/wheeltec/backup_param_mini_mec_20261217_v292.yaml /home/wheeltec/wheeltec_ros2/src/wheeltec_robot_nav2/param/wheeltec_params/param_mini_mec.yaml && sync`

32. **`v2.9.4` 修复脱困盲区倒退撞臂 Bug + 末端低速堵转保护 + 村口中轴收紧与黄金过桥手感回归（2026-12-18 09:20，Tag `v2.9.4-bigmap-safe-forward-escape-and-smooth-bridge`）**
    - **2026-12-18 `v2.9.3` 实测复盘（`gm_20261218_084721.log` / `nav2_20261218_084704.log`、`gm_20261218_085048.log` / `nav2_20261218_085035.log` + 今早 `08:46:41` 新图 `c673a284`）**：
      1. **定位“依旧撞臂 + 返航 28 次 `GridBased failed` 雪崩”核心代码 Bug**：今早新图 `c673a284` 本身 `0.00°` 对正（昨晚 `9ce8740d` 曾偏 `-8.75°`），新图石桥村机械臂/左侧障碍位于 `x=1.53~1.68, y=-0.88~-1.07`；小车按指令停在 `(1.616,-0.976)` / `(1.624,-0.927)` 时距障碍仅 `4.1~6.9 cm < 11.6 cm`（`LETHAL` 占用区），返航规划连续 28 次失败触发 `_escape_control()`。此时车头正对完全空旷主路（`前=9.99m, 右前=9.99m`），但车尾机械臂躲在 60° 雷达硬件盲区内被误读成 `后=9.99m`，旧脱困条件 `r_c >= f_c`（`inf >= inf` 为 `True`）与 `左前=0.06m < 0.12m` 竟连续两次往盲区倒退 `10.4 + 11.9 = 22.3 cm` 把车尾硬顶进机械臂（同步复查证实 12-17 `21:27:46` / `21:35:04` 两次 `实际位移=0.0cm` 也是同一 Bug）；
      2. **定位倒车末端轻蹭未停机与倒车偏斜**：末端减速至 `0.037~0.045 m/s` 低于旧硬堵转门槛 `0.065 m/s`；村落早接管 `|x-gx|<=5 cm` 在 `gx-4.7 cm` 即切掉 Nav2，初始横偏达 `+4.6~+5.7 cm`，停稳时左侧净空仅 `0.8 cm` 被迫跳过 `final_trim` 留偏 `-3.6 cm / -4.6°`；
      3. **定位 `08:47` 去程桥中 `6 次 Optimizer fail` 卡顿**：`ObstaclesCritic.repulsion_weight=6.0` + `global_costmap.inflation=0.18/14.0` 在窄桥叠加实时雷达噪点时排斥力过重。
    - **车端前置备份（均已 `sync` 落盘，两份黄金归档 `v2.4-GOLDEN` / `v2.8.4-GOLDEN` 原封未动）**：
      - `/home/wheeltec/backup_gm_comm_node_20261218_v293.py`（MD5 `b8fcef157529ad168450727cadaa36c4`）
      - `/home/wheeltec/backup_param_mini_mec_20261218_v293.yaml`（MD5 `eb9c85c3e878bb3e219be839b6543f4f`）
    - **本次代码与参数升级（全部核心安全不变量保留：纯 `DiffDrive`/`vy=0`、安全行为树禁清局部代价地图、`collision_margin_distance=0.06`、`critical_weight=50.0`、`PathAlignCritic=26.0`、分级 `transform_tolerance 1.0/0.6/0.5`、`wheeltec_param.yaml` `aaf854b7`、基站 `P` 双边走廊与带车斗柔顺速度 `vx_max=0.17`）**：
      - **[gm_comm_node.py](file:///home/kekeke/桌面/Git-ROS/wheeltec_ros2/src/my_app/my_app/gm_comm_node.py)**（新 MD5：`4b13b7095b2ff8fd5b2a4f62bd83cacc`）：
        - **脱困 `_escape_control()` 双重感知与车头 0 盲区优先微进**：始终以 `TRANSIENT_LOCAL` 订阅 `/map`（启动单次解析 `<5ms` 零运行开销），新增 `_calc_map_front_clearance` 及 `_calc_map_rear_clearance(..., force=True)` 供脱困强制规避 60° 后盲区静态障碍；正前方畅通且（后方受限/静态后距 `<22 cm` 或前方 `≥25 cm` 且前角未顶死 `≥4.5 cm`）时优先平稳向前微进 **`18 cm`**（`ESCAPE_FWD_DIST: 0.08→0.18m`，`ESCAPE_FWD_SPEED: 0.07→0.08m/s`，`ESCAPE_MAX_MOVE_SEC: 2.2→2.6s`），一次完整驶出 `11.6 cm` 致命占用区；脱困移动期同步叠加 `/map` 前后防撞与 **`0.9 s / <1.0 cm` 物理硬堵转停机**；
        - **倒车硬堵转/打滑即停覆盖末端爬行段**：`REVERSE_STALL_MIN_SPEED: 0.065 → 0.032 m/s`，末端慢速接触机械臂亦可在 `1.1 s` 内停机；常规倒车 `enable_map_rear_bumper` 保持默认 `False` 不干扰指定坐标精度；
        - **收紧村落早接管中轴门限**：`abs(pose_now[0] - gx): 0.05 → 0.025 m`（`2.5 cm`），进石桥村/青山村先对正中轴再掉头。
      - **[param_mini_mec.yaml](file:///home/kekeke/桌面/Git-ROS/wheeltec_ros2/src/wheeltec_robot_nav2/param/wheeltec_params/param_mini_mec.yaml)**（新 MD5：`6c20c5a04bdf569c4b4d422d33cbcbc7`，`install/` 软链同步）：
        - `FollowPath.ObstaclesCritic.repulsion_weight: 6.0 → 4.2`（兼顾居中且消除窄桥噪点死锁）；
        - `global_costmap.inflation_layer: 0.18 / 14.0 → 0.15 / 15.0`（回归黄金 `v2.8.4` 顺滑过桥手感）。
    - **石桥村新图 `c673a284` 实测居中安全空位参考**：车体 `(1.72~1.75, -0.82~-0.85)`（对应控制台 `x ≈ 1.92~1.95, y ≈ 2.07~2.10`），距最近障碍 `18~20 cm > 11.6 cm`，四面净空全正、返航 0 报错。
    - **验证结果**：
      - 本地基于今早真图 `c673a284` 的 `test_v294_suite.py` **14/14 全通**（复现 `08:53` 与 `08:47` 均自动选择前移 `18 cm` 且一次退出 `11.6 cm` 致命区；`19:21` 顶栏杆仍准确微退；低速 `0.038 m/s` 堵转与打滑堵转均及时停机；正常爬行零误停）；
      - 车端 `my_app` 1.47 s 编译完成并 `sync` 刷盘，Docker `ros2` 内静态导入与 `install/` YAML 实载校验通过（`src`/`build`/`install` MD5 完全一致，全程零动轮，双黄金备份完好）。
    - **快速回滚至 `v2.9.3`**：
      `cp -a /home/wheeltec/backup_gm_comm_node_20261218_v293.py /home/wheeltec/wheeltec_ros2/src/my_app/my_app/gm_comm_node.py && cp -a /home/wheeltec/backup_param_mini_mec_20261218_v293.yaml /home/wheeltec/wheeltec_ros2/src/wheeltec_robot_nav2/param/wheeltec_params/param_mini_mec.yaml && /home/wheeltec/build_my_app.sh && sync`

33. **`v2.9.5` 调优全局膨胀与局部排斥消除第一段斜桥/绕行走廊擦边（`0.22/12.0` + `repulsion=5.0`）+ 脱困起步堵转窗口微调（2026-12-18 10:55，Tag `v2.9.5-bigmap-centered-bridges-and-escape-stall-tune`）**
    - **2026-12-18 `v2.9.4` 多机联调与动态加障实测复盘（`gm_20261218_101911.log` + `nav2_20261218_101159.log` + 新图 `e0066a1a`，`0x13 交接机械臂` 与 `0x00 控制台` 在线）**：
      1. **亮点验证**：`v2.9.4` 村落 `2.5 cm` 早接管直接命中中轴，石桥村 `(1.65, -0.90)` 实际停位 **`(1.638, -0.898)`**，误差仅 **`1.2 cm / 0.8°`**（纵向仅 **`2 mm`**）；返航 `10:34:22` 检测到斜桥动态加障后 1 秒内变道绕行并成功回到基站 `P`（纵向误差 **`0.0 mm`**）；
      2. **定位第一段斜桥与返航绕行通道擦边根因**：`v2.9.4` 回调至 `global_costmap.inflation_radius=0.15 / 15.0` 后，规划器将第一段 `63.6 cm` 斜桥参考线贴在距白栏杆仅 **`15.0 cm`** 处（车半宽 `11.6 cm`，车轮距栏杆仅 `~1~3 cm`），触发 `4 次 Optimizer fail`；返航动态绕行经过 `60 cm` 竖直走廊（`x=1.38..1.98`，正中 `x=1.68`）时参考线贴在 `x=1.38+0.15=1.53 m`，小车在 `(1.53, 0.04)` 处左前贴到 `1 cm`（右侧白空 `35+ cm`）；
      3. **微退脱困起步过早掐断**：`10:34:44` 后方 `9.99 m` 空旷微退时，带车斗破静摩擦偏慢，刚退 `0.9 cm` 即触发 `0.9 s` 堵转停机。
    - **车端前置备份（均已 `sync` 落盘，两份黄金归档 `v2.4-GOLDEN` / `v2.8.4-GOLDEN` 原封未动）**：
      - `/home/wheeltec/backup_gm_comm_node_20261218_v294.py`（MD5 `4b13b7095b2ff8fd5b2a4f62bd83cacc`）
      - `/home/wheeltec/backup_param_mini_mec_20261218_v294.yaml`（MD5 `6c20c5a04bdf569c4b4d422d33cbcbc7`）
    - **本次代码与参数升级（全部核心安全不变量保留：纯 `DiffDrive`/`vy=0`、安全行为树禁清局部代价地图、`collision_margin_distance=0.06`、`critical_weight=50.0`、`PathAlignCritic=26.0`、分级 `transform_tolerance 1.0/0.6/0.5`、`wheeltec_param.yaml` `aaf854b7`、基站 `P` 双边走廊、`/map` 辅助前移脱困与低速 `0.032 m/s` 堵转保护）**：
      - **[param_mini_mec.yaml](file:///home/kekeke/桌面/Git-ROS/wheeltec_ros2/src/wheeltec_robot_nav2/param/wheeltec_params/param_mini_mec.yaml)**（新 MD5：`f472e8d98b13e88e567a42f208f9eb3b`，`install/` 软链同步）：
        - `global_costmap.inflation_layer`：**`inflation_radius: 0.15 → 0.22`**、**`cost_scaling_factor: 15.0 → 12.0`**（实景新图 `e0066a1a` 及历史 3 张图叠加 `+5 cm` 实时激光验证：第一段斜桥净空由 `15.0 cm → 22.4 cm`、返航封桥绕行通道直走 **`x=1.68` 正中线**、基站 `P` 起步无 S 弯、全图无障碍 0 误绕远）；
        - `FollowPath.ObstaclesCritic.repulsion_weight`：**`4.2 → 5.0`**（避开 `6.0` 过激卡顿，同时增强过桥与动态绕障居中裕量）。
      - **[gm_comm_node.py](file:///home/kekeke/桌面/Git-ROS/wheeltec_ros2/src/my_app/my_app/gm_comm_node.py)**（新 MD5：`e0d76844dffc077aaaa85db3ff1f84fd`）：
        - `ESCAPE_STALL_WINDOW: 0.9 → 1.3 s`（给带车斗起步破静摩擦留足裕量，防空旷微退过早掐断，仍保留硬顶机械臂安全停机）。
    - **验证结果**：
      - 本地基于新图 `e0066a1a` 及历史 3 张图的 7 路线 `+5 cm` 激光与封桥仿真 + `test_v294_suite.py` **14/14 全通**；
      - 车端 `my_app` 1.54 s 编译完成并 `sync` 刷盘，Docker `ros2` 内静态导入与 `install/` YAML 实载核验通过（`src`/`build`/`install` MD5 完全一致，全程零动轮，双黄金备份完好）。
    - **快速回滚至 `v2.9.4`**：
      `cp -a /home/wheeltec/backup_gm_comm_node_20261218_v294.py /home/wheeltec/wheeltec_ros2/src/my_app/my_app/gm_comm_node.py && cp -a /home/wheeltec/backup_param_mini_mec_20261218_v294.yaml /home/wheeltec/wheeltec_ros2/src/wheeltec_robot_nav2/param/wheeltec_params/param_mini_mec.yaml && /home/wheeltec/build_my_app.sh && sync`

34. **`v2.9.6` 修复青山村与 `+y` 返航中轴早停偏移、摆正静摩擦卡死超时及 MPPI 17s 无进展冻结（2026-12-18 21:42，Tag `v2.9.6-bigmap-qingshan-centerline-and-stall-fix`）**
    - **2026-12-18 `v2.9.5` 两轮实测复盘（`11:43` 石桥村 4 轮 8 趟 + `13:05` 青山村 2 轮 + 石桥村 1 轮共 14 趟，`e0066a1a` 图）**：
      1. **历史最佳基础能力**：`11:43` 石桥村 8/8 一次直达（后 4 趟全零报错，石桥村均偏 `1.45 cm / 1.2°`、基站 `P` 均偏 `1.6 cm / 1.7°`）；`13:05` 6/6 全部一次成功、0 次任务失败、0 次规划失败；
      2. **定位青山村 `-13.3/-5.0 cm` 与 `+y` 返航基站 `+6.1~6.4 cm` 偏移核心根因**：
         - `general_goal_checker.xy_goal_tolerance=0.12 m` 导致顺向进场时在距中轴还差 `9.4~9.7 cm`（青山村 `1.563 vs 1.66` / `1.646 vs 1.74`）或基站 `y=+0.144 m` 处即抢先判 `SUCCEEDED`，绕过了 `gm_comm_node` 的 `2.5 cm` / 走廊早接管门控；同时基站走廊上限 `y<=+0.11 m` 距中轴 `y=+0.01 m` 仍有 `10 cm` 横偏；
         - `QINGSHAN_REVERSE_PRE_OFFSET=0.35 m` 在三站点中最短且预瞄点净空较窄（`0.21~0.25 m`）；
         - 14 趟中有 13 趟倒车结束残留正向 `yaw_err (+2°~+14.9°)`（带车斗光滑地垫倒车存在持续顺时针偏航拖拽与轻微 `-Y_body` 侧滑），旧阶段 2 转向限幅 `±0.30 rad/s` 与死区下限 `0.18 rad/s` 压制力偏弱，且收尾旋转会额外引起 `3~4 cm` 纵向偏移；
      3. **定位 `13:08:51` 摆正 `12 s` 超时与全趟 `10~12 s` 偏慢根因**：带车斗后 `0.22 rad/s` 仍接近原地旋转静摩擦临界，14 趟中凡触发 `3~4°` AMCL 航向复核均卡在 `0.22 rad/s` 耗时 `4.0~4.4 s`，`13:08:47` `-3.5°` 卡满 4 秒撞上 12 s 超时；
      4. **定位 `13:07:38~55` `remaining=0.66 m` 17 秒无进展冻结根因**：MPPI 温启动控制序列陷入近零速局部极小（0 次 `Optimizer fail` 但低于带车斗起步静摩擦），首次 `Failed to make progress`（等待 `8.0 s`）后 `ClearGlobalCostmap` 仅耗时 `0.75 s < Humble 默认 reset_period=1.0 s`，未触发 `Optimizer reset`，导致又白白卡了第二个 `8.0 s` 直至 `Wait(1s)` 超过 `1.0 s` 触发 `Optimizer reset` 后瞬间恢复 4 秒直达。
    - **车端前置备份（均已 `sync` 落盘，两份黄金归档 `v2.4-GOLDEN` / `v2.8.4-GOLDEN` 原封未动）**：
      - `/home/wheeltec/backup_gm_comm_node_20261218_v295.py`（MD5 `e0d76844dffc077aaaa85db3ff1f84fd`）
      - `/home/wheeltec/backup_param_mini_mec_20261218_v295.yaml`（MD5 `f472e8d98b13e88e567a42f208f9eb3b`）
    - **本次代码与参数升级（无固定偏置补丁，全部核心安全不变量完整保留：`DiffDrive`/`vy=0`、禁清局部代价地图安全行为树、`global_costmap 0.22/12.0`、`repulsion_weight=5.0`、`collision_margin_distance=0.06`、`critical_weight=50.0`、`PathAlignCritic=26.0`、分级 `transform_tolerance 1.0/0.6/0.5`、`wheeltec_param.yaml` `aaf854b7`、5 束连续后防撞簇、`/map` 辅助前移脱困与 `0.032 m/s` 低速堵转停机）**：
      - **[param_mini_mec.yaml](file:///home/kekeke/桌面/Git-ROS/wheeltec_ros2/src/wheeltec_robot_nav2/param/wheeltec_params/param_mini_mec.yaml)**（新 MD5：`1020089ba6b25bcfe48c740e210f53a3`，`install/` 软链同步）：
        - `general_goal_checker.xy_goal_tolerance: 0.12 → 0.06`（保持 `yaw_goal_tolerance=0.20`），杜绝 Nav2 在距中轴 `10 cm` 处抢先判成功；对中进场时仍由 `gm_comm_node` 在 `12 cm` 处无缝早接管，零末端磨蹭；
        - `progress_checker`: `required_movement_radius: 0.25 → 0.15`、`movement_time_allowance: 8.0 → 5.5`（兼容 180° 原地掉头+起步，同时缩短零速卡滞检出时间 `2.5 s`）；
        - `FollowPath.reset_period: 0.45`（实测已确认 Humble `libmppi_controller.so` 原生支持；远大于 8 Hz 周期 `0.125 s` 无误重置，又小于 `ClearGlobalCostmap` 的 `~0.75 s`，首次恢复即触发 `Optimizer reset` 杜绝双倍 17 s 冻结）。
      - **[gm_comm_node.py](file:///home/kekeke/桌面/Git-ROS/wheeltec_ros2/src/my_app/my_app/gm_comm_node.py)**（新 MD5：`d33b5ecfc574e7f96ae137ba6bce3eb3`）：
        - `QINGSHAN_REVERSE_PRE_OFFSET: 0.35 → 0.42 m`（真图 `e0066a1a` 上 `(1.66, 0.57)` / `(1.74, 0.55)` 净空增宽 `+5~6 cm` 至 `0.27~0.30 m`，同时拉长倒车纠偏段对齐基站 `P`）；
        - 基站 `P` 早接管双边走廊收紧为 `0.025 <= y <= 0.085` 且 `x >= 0.35`（围绕 `y=+0.06` 对中，封堵 `+0.108 m` 边沿接管并严格保右侧传送带安全）；
        - 阶段 1 `align` 与阶段 3a `final_trim` 加入**自适应破静摩擦角速度抬升**（`align` 巡航 `0.65→0.80`、基准下限 `0.22→0.26`、`final_trim` `0.22→0.25`，每 `0.25 s` 实测 `odom` 转角 `<0.7°` 步进 `+0.04 rad/s`，最高 `0.46`/`0.40`，**一转开立刻清零防过冲**），消除 `12 s` 摆正超时并将单趟摆正从 `10~12 s` 缩至 `~4~5 s`；
        - 阶段 2 `reverse` 强化横向回中蟹行与抗顺时针偏航能力（`REVERSE_STRAIGHT_DIST: 0.12→0.14 m`、蟹行斜率 `3.0→3.8` / 上限 `±11°→±12.6°`、航向增益 `2.2/2.4→2.5/2.8`、转向死区下限 `0.18→0.22`、限幅 `±0.30→±0.42 rad/s`），让末段以 `<2°` 拉直到点，免触发收尾旋转位移。
    - **验证结果**：
      - 本地 `test_v296_suite.py` **21/21 全通**（含全部 14 项 `v2.9.4`/`v2.9.5` 历史回归 + 青山村 `0.42 m` 真图净空、基站 `13:08:39` `+0.108` 拦截、复现 `13:08:47` `-3.5°` 静摩擦自抬破滞与瞬时清零防过冲、青山村/基站含顺时针拖拽闭环倒车仿真、`param_mini_mec.yaml` 安全不变量核验）；
      - 车端 `my_app` 1.79 s 编译完成并 `sync` 刷盘，Docker `ros2` 内确认 `libmppi_controller.so` 含 `reset_period` 且静态导入/`install/` YAML 校验全通（`src`/`build`/`install` MD5 完全一致，全程零动轮，双黄金备份完好）。
    - **快速回滚至 `v2.9.5`**：
      `cp -a /home/wheeltec/backup_gm_comm_node_20261218_v295.py /home/wheeltec/wheeltec_ros2/src/my_app/my_app/gm_comm_node.py && cp -a /home/wheeltec/backup_param_mini_mec_20261218_v295.yaml /home/wheeltec/wheeltec_ros2/src/wheeltec_robot_nav2/param/wheeltec_params/param_mini_mec.yaml && /home/wheeltec/build_my_app.sh && sync`

35. **`v2.9.7` 根治斜桥行驶中卡停（MPPI 采样与 BT 首轮重置调优）+ 消除倒车末段与纵向微调反打过冲（2026-12-19 09:44，Tag `v2.9.7-bigmap-anti-stall-mppi-and-smooth-dock`）**
    - **2026-12-18 晚 `v2.9.6` 实测复盘（`gm_20261218_215549.log` + `nav2_20261218_215310.log`，`基站 P ↔ 石桥村 × 2 轮`、场地零改动、图 `e0066a1a`）**：
      1. **已验证的收益**：4/4 全部一次中轴早接管成功，石桥村最好达 **`0.4 cm (4 mm) / 90.6°`**（历史最佳）、基站 `P` 达 **`0.7 cm / -2.0°`**；阶段 1 摆正提速 `~2 s`（`7.5~9.5 s`，0 超时、0 复核卡滞）；
      2. **定位行驶中卡停两大根因**：
         - `v2.9.6` 的 `reset_period=0.45 s` 过短，过斜桥弯道由 `RotationShimController` 微转超 `0.45 s` 即在桥中清空 MPPI 温启动（`Optimizer reset` 翻倍至 `6.0 次/趟`）；`progress_checker=0.15/5.5` 过急，趟 4 `21:58:23–27` 缓慢过桥（`0.79 → 0.62 m`）满 `5.5 s` 被强行打断，拖进 `23 s` 连环恢复震荡；
         - 真图 `e0066a1a` 实测斜桥 `x=1.20` 处最窄仅 **`52 cm`**，而 MPPI 旧配置 `wz_std=0.25`（仅 `18% wz_max`）且前瞻 `24 步 = 3.0 s (51 cm)`，弯中转向抽样覆盖不足，容易在窄桥报 `Optimizer fail` 或憋出 `0.02 m/s` 低速死锁；
      3. **定位倒车末段与 `long_trim` 扭头退化**：`v2.9.6` 阶段 2 低速转向死区补偿 `0.22@1.7°` + 限幅 `±0.42` 在末段 `0.036 m/s` 爬行时过激，趟 2/4 回基站末角反向过冲至 **`-4.0° / -6.9°`**；`long_trim` 触发门槛 `1.4°` 猛给 `0.18 rad/s`，把趟 4 刚摆直的 `-1.1°` 车头向前微挪 `2.8 cm` 后又扭歪到 **`-6.5°`**。
    - **车端前置备份（均已 `sync` 落盘，两份黄金归档 `v2.4-GOLDEN` / `v2.8.4-GOLDEN` 原封未动）**：
      - `/home/wheeltec/backup_gm_comm_node_20261219_v296.py`（MD5 `d33b5ecfc574e7f96ae137ba6bce3eb3`）
      - `/home/wheeltec/backup_param_mini_mec_20261219_v296.yaml`（MD5 `1020089ba6b25bcfe48c740e210f53a3`）
      - `/home/wheeltec/backup_bt_safe_no_local_clear_20261219_v296.xml`（MD5 `197117f90ed627f35f9c8a588b90ad6c`）
    - **本次代码、参数与行为树升级（保留 `v2.9.6` 全部精度收益：`xy_goal_tolerance=0.06`、青山村 `0.42 m` 预瞄、基站 `0.025~0.085` 走廊、摆正自适应破静摩擦；保留全部核心安全不变量：纯 `DiffDrive`/`vy=0`、禁清局部代价地图、`1 Hz` 动态绕障、`global_costmap 0.22/12.0`、`PathAlign=26.0`、`collision_margin_distance=0.06`、`critical_weight=50.0`、分级 `transform_tolerance 1.0/0.6/0.5`、`wheeltec_param.yaml` `aaf854b7`、`/map` 辅助前移脱困与 `0.032 m/s` 低速堵转停机）**：
      - **[param_mini_mec.yaml](file:///home/kekeke/桌面/Git-ROS/wheeltec_ros2/src/wheeltec_robot_nav2/param/wheeltec_params/param_mini_mec.yaml)**（新 MD5：`7f0b3ceb87ac469b8f224e2a737a531c`，`install/` 软链同步）：
        - `reset_period: 0.45 → 1.0`（杜绝正常过桥 `RotationShim` 微转清空 MPPI）、`progress_checker: 0.15/5.5 → 0.20/8.0`（避免慢速过桥被中途误打断）；
        - `FollowPath.wz_std: 0.25 → 0.45`、`time_steps: 24 → 20`（`2.5 s / 42.5 cm`，并降树莓派 `17%` MPPI 算力）、`angular_dist_threshold: 0.42 → 0.48`（减少桥中微折急停原地转）、`ax_max: 0.50 → 0.60`（对齐 `velocity_smoother`）、`ObstaclesCritic.repulsion_weight: 5.0 → 4.5`（缓和 `52 cm` 瓶颈双侧排斥拉锯）。
      - **[navigate_to_pose_safe_no_local_clear.xml](file:///home/kekeke/桌面/Git-ROS/wheeltec_ros2/src/wheeltec_robot_nav2/param/wheeltec_params/navigate_to_pose_safe_no_local_clear.xml)**（新 MD5：`f5d4aeab3c3402044be18e7d14f9783b`）：
        - `RecoveryActions` 第 1 步合并为 `<Sequence name="ClearGlobalAndReset">`（`ClearGlobalCostmap` + `Wait 1s`，总耗时 `>1.0 s` 稳触发 `Optimizer reset`），第 2 步直连 `BackUp 0.15 m @ 0.08 m/s`；仍严格禁用 `ClearLocalCostmap`、保留 `1 Hz` 动态重规划。
      - **[gm_comm_node.py](file:///home/kekeke/桌面/Git-ROS/wheeltec_ros2/src/my_app/my_app/gm_comm_node.py)**（新 MD5：`a2865650dd57f8f4218b04688b9c3967`）：
        - 阶段 2 `reverse` 收缓低速转向（蟹行 `3.8→3.4` / `±11.5°`、增益 `2.5/2.8→2.2/2.4`、死区补偿 `0.22@1.7°→0.17@2.5°`、限幅 `±0.42→±0.35 rad/s`），消除 `-4.0°/-6.9°` 反向过冲；
        - 阶段 3b `long_trim` 航向锁死放宽死区 `1.4°→2.5°`、降力矩（`2.2→1.6`、下限 `0.18→0.14`、上限 `0.22→0.18`），杜绝微进拉回把车头扭歪到 `-6.5°`。
    - **验证结果**：
      - 本地 `test_v297_suite.py` **23/23 全通**（含真图 `e0066a1a` 800 轨迹 MPPI 斜桥瓶颈仿真、安全 BT XML 结构校验、阶段 2/3b 低速小偏角防过冲校验及全部历史回归）；
      - 车端 `my_app` 1.29 s 编译完成并 `sync` 刷盘，Docker `ros2` 内 Python/`install/` YAML/BT XML 全量静态校验通过（`src`/`build`/`install` MD5 完全一致，全程零动轮，双黄金备份完好）。
    - **快速回滚至 `v2.9.6`**：
      `cp -a /home/wheeltec/backup_gm_comm_node_20261219_v296.py /home/wheeltec/wheeltec_ros2/src/my_app/my_app/gm_comm_node.py && cp -a /home/wheeltec/backup_param_mini_mec_20261219_v296.yaml /home/wheeltec/wheeltec_ros2/src/wheeltec_robot_nav2/param/wheeltec_params/param_mini_mec.yaml && cp -a /home/wheeltec/backup_bt_safe_no_local_clear_20261219_v296.xml /home/wheeltec/wheeltec_ros2/src/wheeltec_robot_nav2/param/wheeltec_params/navigate_to_pose_safe_no_local_clear.xml && /home/wheeltec/build_my_app.sh && sync`
  - **2026-12-19 09:50 `v2.9.7` 实车路测高频左右摇摆退化 → 全量回档至 `v2.9.5`（Tag `v2.9.7-rollback-to-v2.9.5`）**：
    - **实车日志证据**（[gm_20261219_094737.log](file:///home/kekeke/桌面/大图小车/车端日志同步/recommended/gm_20261219_094737.log) + [nav2_20261219_094720.log](file:///home/kekeke/桌面/大图小车/车端日志同步/recommended/nav2_20261219_094720.log)）：
      - 仅出发前往石桥村 14 秒即被人工叫停，用户明确反馈**“这个不行 回档 这个左右摇摆太快了”**；
      - 日志确认 `09:48:13–15` 剩余距离从 `1.47 m` 反向增大至 `1.64 m`（剧烈左右蛇形摆动），`09:48:20` 触发 `Optimizer fail to compute path`，`09:48:23` `TaskResult.FAILED` 时右前已贴近栅栏至 `右前=0.06 m`。
    - **根因定位**：`v2.9.7` 将 `FollowPath.wz_std` 从 `0.25` 激进拉高到 `0.45`（+80%），而小车运行在 `8 Hz / model_dt=0.125 s / iteration_count=1` 下，单步角速度采样噪声直接达 `±0.45~0.90 rad/s`（每步 `±3.2°~6.5°`），叠加 `time_steps: 24→20` 与 `angular_dist_threshold: 0.42→0.48`，引发 8 Hz 高频左右甩头振荡。
    - **回档执行（完整回退至最近一版实车行驶平滑、无摇摆且无 `reset_period=0.45` 桥中卡停的 `v2.9.5`）**：
      - 回档前已保留 `v2.9.7` 车端备份：`/home/wheeltec/backup_{gm_comm_node,param_mini_mec,bt_safe_no_local_clear}_20261219_v297.*`（两份黄金备份 `v2.4-GOLDEN` / `v2.8.4-GOLDEN` 完好未动）；
      - 车端与 Git 仓库均精准恢复 `v2.9.5` 三文件并逐字节校核 MD5：
        - `gm_comm_node.py`：`e0d76844dffc077aaaa85db3ff1f84fd`（`src`/`build`/`install` 全一致，`my_app` 1.14 s 编译完成）
        - `param_mini_mec.yaml`：`f472e8d98b13e88e567a42f208f9eb3b`（`wz_std=0.25`、`time_steps=24`、`angular_dist_threshold=0.42`、默认 `reset_period=1.0`、`progress_checker=0.25/8.0`）
        - `navigate_to_pose_safe_no_local_clear.xml`：`197117f90ed627f35f9c8a588b90ad6c`
      - 已完成 Docker `ros2` 全量静态校验（`DOCKER_STATIC_VERIFY_ROLLBACK_V295_OK`，`ZERO_ROS_NODES_RUNNING`）及 `sync` 刷盘。
  - **2026-12-19 10:25 `v2.9.8` 纵向微调纯直进四轮同步破静摩擦 + 原地摆正防卡滞提速（Tag `v2.9.8-bigmap-straight-long-trim-and-fast-align`）**：
    - **实车日志根因（`v2.9.5` 12 趟连续实测 [gm_20261219_095329.log](file:///home/kekeke/桌面/大图小车/车端日志同步/recommended/gm_20261219_095329.log) + [nav2_20261219_095319.log](file:///home/kekeke/桌面/大图小车/车端日志同步/recommended/nav2_20261219_095319.log)）**：
      - 12/12 趟全成，距离均误 `1.15 cm`（`0.3~1.8 cm`），0 次丢帧、0 次 `Failed to make progress`；
      - **“单轮先动把车头拧歪”100% 实锤**：未触发阶段 3b `long_trim` 的 4 趟终态航向极正（`-0.5°/-0.7°/-1.0°/-0.1°`），而触发 `long_trim` 的 8 趟（8/8）全部被扭歪 `4.5°~8.2°`（留偏 `3.1°~6.0°`）。根因系 `long_trim` 同时发 `vx=0.036 m/s` 与 `wz=±0.18 rad/s`，经 `mini_mec` 麦轮逆解算（`L≈0.175 m`）后一侧轮速达 `0.068 m/s` 立即起转、另一侧仅 `0.004 m/s` 掉进电机死区锁死，造成单侧/单角轮先动并原地拧偏，且起步前 `0.7~1.0 s` 憋在静摩擦中白耗时间。
    - **本次精准改动（100% 保持 `v2.9.5` 的 Nav2/MPPI 行驶参数 `param_mini_mec.yaml` `f472e8d9` 与安全行为树 `navigate_to_pose_safe_no_local_clear.xml` `197117f9` 零改动，仅改 [gm_comm_node.py](file:///home/kekeke/桌面/Git-ROS/wheeltec_ros2/src/my_app/my_app/gm_comm_node.py)，新 MD5：`54e8a9bb59656e78ea7a1ad6b0c11820`）**：
      1. **阶段 3b `long_trim` 彻底解耦直进与转向**：固定 **`twist.angular.z = 0.0`**（四轮等速纯直线推进，零差速拧偏），新增 `REVERSE_LONG_TRIM_BASE_SPEED = 0.054 m/s` 四轮同步破静摩擦起步（上限仍为 `0.072 m/s`，保留 `0.22 s` 速度自适应预测刹停、全部激光/地图防撞与卡滞油门抬升），单次微进由 `1.4~1.8 s` 提速至约 `0.5~0.9 s`；
      2. **微移后单次非循环航向兜底复核**：纯直进停稳 `0.20 s` 后自动核查 AMCL 偏角——`<=2.0°` 零耗时直接结束；仅在地面不平等偶发因素导致 `2.0° < |err| <= 20°` 且侧/后净空 `>=4 cm` 时触发最多 1 次原地 `final_trim` 精摆直（`reverse_post_long_trimmed=True` 严格防循环）；
      3. **阶段 1 `align` & 阶段 3a `final_trim` 复用实车验证的自适应破静摩擦角速度抬升**：每 `0.25 s` 实测 `odom` 转角 `<0.7°` 步进 `+0.04 rad/s`（`align` `0.26→0.46`，`final_trim` `0.25→0.40`），一旦转开立刻清零防过冲，提速 `~1.5~2 s` 并杜绝 `12 s` 摆正超时。
    - **验证结果**：
      - 本地 `test_v298_suite.py` **10/10 全通**（含 Nav2 文件逐字节不变校验、四轮等速 `wz=0` 同步校验、一阶电机滞后+静摩擦+滑行刹停仿真、非循环二次摆直与激光保护、摆正破静摩擦提速及石桥村/基站端到端闭环）；
      - 车端 `my_app` 1.25 s 编译完成，Docker `ros2` 静态校验通过（`DOCKER_STATIC_VERIFY_V298_OK`，`src`/`build`/`install` MD5 全一致，`param_mini_mec.yaml` 与 BT XML 零改动），已 `sync` 落盘，双黄金备份完好。
    - **快速回滚至 `v2.9.5`**：
      `cp -a /home/wheeltec/backup_gm_comm_node_20261218_v295.py /home/wheeltec/wheeltec_ros2/src/my_app/my_app/gm_comm_node.py && /home/wheeltec/build_my_app.sh && sync`
  - **2026-12-19 11:25 `v2.9.9` 阶段 3a 收尾精摆直切为“AMCL 定目标 + odom_yaw 高频闭环”（Tag `v2.9.9-bigmap-odom-final-trim`）**：
    - **实车日志根因（`v2.9.8` 12 趟实测 [gm_20261219_103332.log](file:///home/kekeke/桌面/大图小车/车端日志同步/recommended/gm_20261219_103332.log) + [nav2_20261219_103316.log](file:///home/kekeke/桌面/大图小车/车端日志同步/recommended/nav2_20261219_103316.log)）**：
      - 12/12 趟全部一次成功（`0` 次 `Goal failed`/`激光脱困`/`Failed to make progress`/`丢帧`），终态偏角均值压至 `1.41°`（较 `v2.9.5` `3.0°` 减半），但 7/8 次 `long_trim` 后触发了二次 `final_trim`，原地搓胎把终态距离从 `0.9 cm` 蹭大到 `3.9~6.2 cm`；
      - **对称方向 100% 实锤**：6 趟 `final_trim #1` 逆时针旋转后 `long_trim` 结束 AMCL 均跳报 `-7.8° ~ -11.1°`，而唯一顺时针旋转的第 4 趟跳报 `+11.2°`——根因并非 `long_trim` 拧偏，而是 **`final_trim` 直接拿有 `update_min_a=3.4°` 门槛和 `0.2~0.3 s` 滞后的 AMCL `map_yaw` 做 20 Hz 旋转闭环**，导致原地早转过头 `8°~11°` 却未刷新，直到 `long_trim` 前移触发雷达匹配才显形并引发二次强转搓胎。
    - **本次精准改动（100% 保持 `v2.9.5` 的 Nav2/MPPI 行驶参数 `f472e8d9` 与安全行为树 `197117f9` 零改动，车端前置备份 `/home/wheeltec/backup_gm_comm_node_20261219_v298.py` `54e8a9bb`，仅改 [gm_comm_node.py](file:///home/kekeke/桌面/Git-ROS/wheeltec_ros2/src/my_app/my_app/gm_comm_node.py)，新 MD5：`99a4bf17ce6159a0d65fefbed714f725`）**：
      - 阶段 3a `final_trim` 对齐阶段 1 `align` 的双频架构：起步静置后仅读取一次收敛的 AMCL 偏差换算为 `reverse_trim_odom_target_yaw = wrap(odom[2] + map_yaw_err)`，20 Hz 旋转闭环全程跟踪连续无滞后的 EKF `odom[2]`（0.6 s 内 IMU 漂移仅 `~0.03°`），彻底免疫 AMCL `update_min_a=3.4°` 冻结滞后；
      - 适度柔化 `final_trim` 角速度（增益 `2.0→1.8`，破静摩擦步进 `0.24→0.36 rad/s`，转开 `>=0.7°` 立刻清零防过冲），同时在完成日志同时打印 `odom` 与 `AMCL` 残余角便于复盘；
      - 完整保留 `v2.9.8` 纯直进四轮同步 `long_trim`（`wz=0.0`、`0.054 m/s`）、非循环二次摆直兜底及阶段 1 破静摩擦提速。
    - **验证结果**：
      - 本地 `test_v299_suite.py` **11/11 全通**（新增 `test_11` 复现 `AMCL` 旋转期完全冻结 + `-32°` 累积 `odom` 漂移 + 电机滞后/静摩擦场景：正反偏差均收敛至 `<=1.8°` 且 `<=1.0 cm`，0 过冲、未触发二次摆直）；
      - 车端 `my_app` 1.12 s 编译完成，Docker `ros2` 静态校验通过（`DOCKER_STATIC_VERIFY_V299_OK`，`src`/`build`/`install` MD5 全一致，`ZERO_ROS_NODES_RUNNING`），已 `sync` 落盘，双黄金备份完好。
    - **快速回滚至 `v2.9.8`**：
      `cp -a /home/wheeltec/backup_gm_comm_node_20261219_v298.py /home/wheeltec/wheeltec_ros2/src/my_app/my_app/gm_comm_node.py && /home/wheeltec/build_my_app.sh && sync`
  - **2026-12-19 14:40 `v2.9.10` 彻底打破 STM32 电机积分残留连环互窜（单次收尾不连切 + 倒车末端 16 cm 拉直）（Tag `v2.9.10-bigmap-no-stm32-pi-pingpong`）**：
    - **36 趟实车日志终极根因实锤（含 `v2.9.9` 12 趟 [gm_20261219_112438.log](file:///home/kekeke/桌面/大图小车/车端日志同步/recommended/gm_20261219_112438.log) + [nav2_20261219_112316.log](file:///home/kekeke/桌面/大图小车/车端日志同步/recommended/nav2_20261219_112316.log)）**：
      - `v2.9.9` 路上 12/12 趟全成（含 2 趟青山村，第 12 趟 `26.0 s / 2.5 cm / -1.5°`），`0` 次 `Goal failed` / `Failed to make progress` / 丢帧；
      - 但 36 趟跨版本对比 100% 锁定了 STM32 下位机 `Incremental_PI` 四轮积分残留效应：
        1. `reverse` 结束后跳过 `T1` 的 **6/6 趟**：**`0/6` 触发 `long_trim`**，全部直接稳停 `0.4~2.5 cm / 0.7°~1.8°`；
        2. 紧接跑 `T1` 的 **30 趟**：**26/30 (87%)** 被残留倒车积分拖深 `-1.7~-4.2 cm`；
        3. `T1` 后紧接纯直进 `long_trim`（`wz=0`）：**10/10 (100%)** `odom` 自身朝 `T1` 同向猛甩 `5°~18°`（肉眼“单轮先动把车拧歪”）；
        4. `long_trim` 后紧接 `T2`：**8/8 (100%)** 在石桥村/基站/青山村全被残留前进积分硬拖前 `+3.0~+7.2 cm`（终态距离均值放大到 `5.09 cm`）。
    - **本次单变量精准改动（严格控制变量：`ekf.yaml` 保持 `10 Hz`、`param_mini_mec.yaml` `f472e8d9` 与安全 BT XML `197117f9` 零改动；车端前置备份 `/home/wheeltec/backup_gm_comm_node_20261219_v299.py` `99a4bf17`；仅改 [gm_comm_node.py](file:///home/kekeke/桌面/Git-ROS/wheeltec_ros2/src/my_app/my_app/gm_comm_node.py)，新 MD5：`10f6189acf32beec75c7fce36450a538`）**：
      1. **延长阶段 2 倒车末端纯拉直段**：`REVERSE_STRAIGHT_DIST: 0.12 → 0.16 m`（+33%），在倒车低速期先把车头顺直再停，大幅减少到点原地旋转需求；
      2. **打破 `T1 → long_trim → T2` 连环互窜，改为“停稳 `0.45 s` 后最多执行一次收尾动作”**：
         - `REVERSE_FINAL_TRIM_START: 2.0° → 3.0°`、`TOL: 1.7° → 2.0°`、`TIMEOUT: 2.5 → 1.5 s`、限幅 `0.36 → 0.32 rad/s`（`0.22..0.32`）：仅 `|yaw| > 3.0°` 时走一次 `odom_yaw` 轻摆直后**直接结束**，绝不紧接 `long_trim`；
         - `REVERSE_LONG_TRIM_START: 1.2 → 2.5 cm`：仅当跳过 `final_trim`（STM32 无旋转积分残留）且纵偏确实 `> 2.5 cm` 时做一次纯直进（`wz=0`）后**直接结束**，绝不紧接 `T2`；
         - `|yaw| <= 3.0°` 且 `|err_along| <= 2.5 cm` 时 0 附加动作直接到位（单趟预计省 `4~5 s`）。
      3. **阶段 1 复核门槛微调**：`REVERSE_RECHECK_MIN: 2.5° → 3.5°`，避免 180° 掉头刚停为 `2.7°~3.5°` 反方向微调撞上 STM32 旋转积分残留导致 `12 s` 摆正超时。
    - **验证结果**：
      - 本地 `test_v2910_suite.py` **6/6 全通**（含 Nav2/BT 逐字节不变校验、分支 A/B/C 严格互斥不连切、AMCL 冻结 + `-30°` `odom` 漂移抗过冲、`2.8°` 跳过复核与石桥村/青山村/基站端到端闭环）；
      - 车端 `my_app` 1.28 s 编译完成，Docker `ros2` 静态校验通过（`DOCKER_STATIC_VERIFY_V2910_OK`，`ekf.yaml=10.0 Hz`、`src`/`build`/`install` MD5 全一致，`ZERO_ROS_NODES_RUNNING`），已 `sync` 落盘，双黄金备份完好。
    - **快速回滚至 `v2.9.9`**：
      `cp -a /home/wheeltec/backup_gm_comm_node_20261219_v299.py /home/wheeltec/wheeltec_ros2/src/my_app/my_app/gm_comm_node.py && /home/wheeltec/build_my_app.sh && sync`
  - **2026-12-19 15:10 `v2.9.11` 单变量将 EKF 定位融合频率从 `10 Hz` 提升至 `20 Hz`（Tag `v2.9.11-bigmap-ekf-20hz`）**：
    - **前置实车基线（`v2.9.10` 6 趟实测 [gm_20261219_143833.log](file:///home/kekeke/桌面/大图小车/车端日志同步/recommended/gm_20261219_143833.log) + [nav2_20261219_143819.log](file:///home/kekeke/桌面/大图小车/车端日志同步/recommended/nav2_20261219_143819.log)）**：
      - 6/6 趟全成（含石桥村 + 青山村 + 基站），`0` 失败、`0` 摆正超时、`0` 复核、`0` 丢帧，`0` `long_trim` 单轮拧偏；
      - 6 趟纵向精度全部 `0.1~0.8 cm`（石桥村 `0.7 cm / +0.1°`、`0.6 cm / -0.5°`，青山村回基站 `1.1 cm / -1.3°`），平均偏角 `1.32°`（最大 `2.3°`），单趟平均耗时降至 `31.4 s`（最快 `27.6 s`，较 `v2.9.9` 提速 `~6.5 s`）；
      - 但 `nav2` 日志仍有 `43` 次轻量 `TF Extrapolation Error`（`10 Hz` EKF 每 `100 ms` 才更新一帧 `odom` TF）。
    - **本次单变量改动（仅改 [ekf.yaml](file:///home/kekeke/桌面/Git-ROS/wheeltec_ros2/src/turn_on_wheeltec_robot/config/ekf.yaml) 第 7 行，新 MD5：`7530e494aedf386e6864a979f8f23003`，车端 `install/` 软链自动生效；`gm_comm_node.py` `10f6189a`、`param_mini_mec.yaml` `f472e8d9`、安全 BT `197117f9`、`wheeltec_param.yaml` `aaf854b7` 全部零改动）**：
      - `ekf_filter_node.ros__parameters.frequency: 10.0 → 20.0`（继续保留已滤波的 `imu0: /imu/data_filtered`，不沿用老车 `/imu/data_raw`），将 `odom_combined → base_footprint` TF 节拍从 `100 ms` 缩至 `50 ms`，精准对齐底层 20 Hz 里程计与 `gm_comm_node` 20 Hz 倒车闭环。
    - **车端备份与校验**：
      - 前置备份 `/home/wheeltec/backup_ekf_20261219_v2910.yaml`（MD5 `e1651170e637388389df0d84d3345f72`）；
      - Docker `ros2` 静态校验通过（`DOCKER_STATIC_VERIFY_V2911_OK`，`src`/`install` MD5 一致，`ZERO_ROS_NODES_RUNNING`），已 `sync` 落盘，双黄金备份完好。
    - **快速回滚至 `v2.9.10`（10 Hz EKF）**：
      `cp -a /home/wheeltec/backup_ekf_20261219_v2910.yaml /home/wheeltec/wheeltec_ros2/src/turn_on_wheeltec_robot/config/ekf.yaml && sync`
  - **2026-12-19 15:42 `v2.9.12` 三项精准收尾打磨：村落开阔广场居中早接管 + 单次 `T1` 破静摩擦裕量 + 预瞄 `xy_goal_tolerance` 收紧（Tag `v2.9.12-bigmap-docking-polish`）**：
    - **前置实车基线（`v2.9.11` EKF 20 Hz 6 趟实测 [gm_20261219_151442.log](file:///home/kekeke/桌面/大图小车/车端日志同步/recommended/gm_20261219_151442.log) + [nav2_20261219_151431.log](file:///home/kekeke/桌面/大图小车/车端日志同步/recommended/nav2_20261219_151431.log)）**：
      - **`TF Extrapolation Error` 从 `43~48` 次彻底清零至 `0` 次**，`Control loop missed = 0`、`Goal failed = 0`，6/6 趟全成（全部停在 `1.4~3.1 cm`，均值 `2.17 cm`，5/6 趟纵向 `0.3~0.8 cm`，正常趟次 `29.0~33.1 s`），0 摆正超时 / 0 复核 / 0 `long_trim` 拧偏；
      - 同时暴露出 3 处与 EKF 无关的可轻松收尾小瑕疵：(a) 趟 1 在 21 s 已正中对准石桥村中轴（横偏仅 `1.7 cm`），但停在预瞄点外 `14 cm`（仅比 `12 cm` 门限多 `2 cm`）干等 `50 s`；(b) 趟 2/4/5 单次 `T1` 在 `0.32 rad/s` 上限 + `1.5 s` 超时下破静摩擦偏慢，残余偏角 `2.7°~3.2°`；(c) 之前 `v2.9.10` 趟 5 青山村因 `xy_goal_tolerance: 0.12` 导致 Nav2 在偏离中轴 `10.4 cm` 处提前交卷，最终横偏 `-7.6 cm`。
    - **本次改动（`ekf.yaml` `7530e494`、安全 BT `197117f9`、MPPI 全部采样/步长/速度/避障权重、底盘雷达屏蔽 `aaf854b7` 全部零改动）**：
      1. **[gm_comm_node.py](file:///home/kekeke/桌面/Git-ROS/wheeltec_ros2/src/my_app/my_app/gm_comm_node.py)（新 MD5：`0d7abac65b9bf90da2ec88a8c4c96bfe`）**：
         - **村落开阔广场居中早接管**：当目标为石桥村/青山村且**已正中对准中轴（`|x - gx| <= 2.5 cm`）**、位于**预瞄点外侧开阔广场（`(y - gy) * sin(ay) >= 0` 且距终点 `<= 56 cm`）**时，早接管半径从 `0.12 m` 放宽至 **`0.16 m`**；若进入更深村内或偏离中轴（`> 2.5 cm`），仍严格保持 `0.12 m` 不放宽，基站 P 走廊接管不变；
         - **单次 `T1`（`final_trim`）破静摩擦裕量**：角速度区间 `0.22..0.32 → 0.24..0.36 rad/s`（自适应步进上限 `0.10 → 0.12`）、超时 `1.5 → 2.0 s`，依然严格遵守 `v2.9.10` 单次收尾不连切 `long_trim` 原则。
      2. **[param_mini_mec.yaml](file:///home/kekeke/桌面/Git-ROS/wheeltec_ros2/src/wheeltec_robot_nav2/param/wheeltec_params/param_mini_mec.yaml)（新 MD5：`75df1806b688f70c8179f168655c5527`）**：
         - 仅将 `controller_server.general_goal_checker.xy_goal_tolerance` 从 `0.12 → 0.06`（所有预瞄点均在开阔区；居中时仍由 `gm_comm_node` 早接管，偏离中轴时迫使 Nav2 继续向中轴收敛至 `<= 6 cm`，杜绝青山村/基站偏离 `7~10 cm` 提前交卷）。
    - **验证与落盘**：
      - 本地 `test_v2912_suite.py` **7/7 全通**（覆盖石桥村趟 1 `14 cm` 复现、青山村开阔广场 `14 cm` 接管、深村内不放宽保护、偏心 `4 cm / 10.4 cm` 拒绝早接管、基站 P `14 cm` 不放宽、高静摩擦 `0.33 rad/s` 下 `T1` 破静摩擦收敛且零连切、纯直进 `long_trim` 与三点端到端闭环）；
      - 车端前置备份 `/home/wheeltec/backup_gm_comm_node_20261219_v2911.py`（`10f6189a`）与 `/home/wheeltec/backup_param_mini_mec_20261219_v2911.yaml`（`f472e8d9`）；`my_app` 1.26 s 编译完成，Docker `ros2` 静态校验通过（`DOCKER_STATIC_VERIFY_V2912_OK`，全程零动轮，`src`/`build`/`install` MD5 全一致），已 `sync` 落盘，双黄金备份完好。
    - **快速回滚至 `v2.9.11`**：
      `cp -a /home/wheeltec/backup_gm_comm_node_20261219_v2911.py /home/wheeltec/wheeltec_ros2/src/my_app/my_app/gm_comm_node.py && cp -a /home/wheeltec/backup_param_mini_mec_20261219_v2911.yaml /home/wheeltec/wheeltec_ros2/src/wheeltec_robot_nav2/param/wheeltec_params/param_mini_mec.yaml && /home/wheeltec/build_my_app.sh && sync`
  - **2026-12-19 16:10 `v2.9.13` 消除行驶“一卡一卡”顿挫感（方案 1 + 方案 2 联合调优 + 桌面一键启停配套脚本）（Tag `v2.9.13-bigmap-smooth-10hz-mppi`）**：
    - **前置实车基线（`v2.9.12` 6 趟实测 [gm_20261219_155138.log](file:///home/kekeke/桌面/大图小车/车端日志同步/recommended/gm_20261219_155138.log) + [nav2_20261219_155126.log](file:///home/kekeke/桌面/大图小车/车端日志同步/recommended/nav2_20261219_155126.log)）**：
      - 6/6 趟全成，`TF Extrapolation Error = 0`、`Control loop missed = 0`，停位精度极佳（石桥村 `1.4 cm / -0.7°`、`1.7 cm / +1.2°`、`0.1 cm / -0.3°`，平均偏角 `1.13°`，`T1` 2.0 s/0.36 放宽成功把趟 4 `-4.7°` 压回 `-1.4°`）；
      - 但行驶中 6 趟共报 `10` 次 `Optimizer fail`（6 次 `Running wait` + 5 次 `Running backup`），叠加 `RotationShimController` `24°` 紧门槛造成明显“走两步刹停再走”顿挫；另趟 4 在基站预瞄外 `7 cm` 处因 `xy_goal_tolerance: 0.06` 干等 `38 s`。
    - **本次仅改 [param_mini_mec.yaml](file:///home/kekeke/桌面/Git-ROS/wheeltec_ros2/src/wheeltec_robot_nav2/param/wheeltec_params/param_mini_mec.yaml)（新 MD5：`6257f88e78fa8dabdcf73b362ff8eb81`，软链直通 `install/`；`gm_comm_node.py` `0d7abac6`、`ekf.yaml` `7530e494`、安全 BT `197117f9`、MPPI `wz_std=0.25` / `vx_max=0.17` / `ax_max=0.50` / `repulsion_weight=5.0` / `critical_weight=50.0` 全部零改动）**：
      1. `controller_frequency: 8.0 → 10.0 Hz` + `model_dt: 0.125 → 0.10`（`time_steps` 维持 `24`，前瞻从 `3.0 s` 缩至更贴合 2.5 m 小图的 `2.4 s`，控制更跟手且 `wz_std=0.25` 下每步角噪声更小）；
      2. `failure_tolerance: 0.3 → 0.8 s` + `retry_attempt_limit: 1 → 3`（经核验 Humble `libmppi_controller.so` 原生支持），过桥激光微抖时当场多重采样，不再 0.3 s 立刻粗暴 Abort 急停；
      3. `ObstaclesCritic.collision_margin_distance: 0.06 → 0.045 m`（给 52 cm 斜桥双侧多让出 3 cm 净空，仍高于早期 3 cm 且保留 `critical_weight=50.0`）；
      4. `RotationShimController.angular_dist_threshold: 0.42 (24°) → 0.65 (37°)`，消除弯道/桥口 1 Hz 重规划频繁触发原地刹停扭头；
      5. `general_goal_checker.xy_goal_tolerance: 0.06 → 0.08`，兼顾青山村居中与基站 `7 cm` 防憋 38 s。
    - **桌面配套脚本**：
      - [一键启动小车导航与上线.sh](file:///home/kekeke/桌面/一键启动小车导航与上线.sh)（测连通 → 清残留 → 双标签启动 Nav2 与 GM 上线 + 退出自动同步日志）；
      - [一键清理小车进程.sh](file:///home/kekeke/桌面/一键清理小车进程.sh)（一键执行车端 `/home/wheeltec/clean_ros.sh` + 顺手拉取最新日志）。
    - **车端备份与校验**：
      - 前置备份 `/home/wheeltec/backup_param_mini_mec_20261219_v2912.yaml`（`75df1806`）；Docker `ros2` 静态校验通过（`DOCKER_STATIC_VERIFY_V2913_OK`，全程零动轮，`src`/`install` MD5 一致），已 `sync` 落盘，双黄金备份完好。
    - **快速回滚至 `v2.9.12`**：
      `cp -a /home/wheeltec/backup_param_mini_mec_20261219_v2912.yaml /home/wheeltec/wheeltec_ros2/src/wheeltec_robot_nav2/param/wheeltec_params/param_mini_mec.yaml && sync`
  - **2026-12-19 16:54 `v2.9.14` 根除返航基站前差速侧向停死锁（保留 `v2.9.13` 全部 10 Hz 抗卡顿顺滑）（Tag `v2.9.14-bigmap-no-home-side-deadlock`）**：
    - **前置实车基线（`v2.9.13` 6 趟实测 [gm_20261219_161602.log](file:///home/kekeke/桌面/大图小车/车端日志同步/recommended/gm_20261219_161602.log) + [nav2_20261219_161525.log](file:///home/kekeke/桌面/大图小车/车端日志同步/recommended/nav2_20261219_161525.log)）**：
      - 抗卡顿收效显著：`Optimizer fail` 由上轮 `10` 次骤降至 8 次导航仅 **`3` 次（-77%）**，`Control loop missed = 0`、`TF Extrapolation Error = 0`，去石桥村趟 3/5 仅 `28 s / 30 s`（停位 `1.6 cm`）；
      - 但全部 `24` 次 `Failed to make progress` 集中发生在返航基站预瞄 `(0.43, +0.06)` 正前（趟 2/4/6 分别卡 `12 s / 27 s / 200 s`）：日志显示车在四周 `30~50 cm` 空地处，因 `GoalAngleCritic`（`50 cm` 即介入）叠加 `angular_dist_threshold=0.65`，出桥未爬上 `y=+0.06` 即被提前拉平到 `yaw=171°~176°`，落入 `y=-0.02~-0.08` 的差速车纯侧向死锁夹缝。
    - **本次精准修复（完整保留 `10 Hz / model_dt=0.10 / retry=3 / failure_tolerance=0.8 / margin=0.045 / EKF 20Hz / 安全BT`）**：
      1. **[param_mini_mec.yaml](file:///home/kekeke/桌面/Git-ROS/wheeltec_ros2/src/wheeltec_robot_nav2/param/wheeltec_params/param_mini_mec.yaml)（新 MD5：`3899d87d7e7562904c2e503dd9530b33`）**：
         - `GoalAngleCritic.threshold_to_consider: 0.5 → 0.20`（禁止在距预瞄 50 cm 远时提前把车头扳平到 180°，先让车顺畅斜插上 `y=+0.06` 中轴）；
         - `angular_dist_threshold: 0.65 (37°) → 0.52 (30°)`（兼顾过弯顺滑与出桥上中轴）；
         - `general_goal_checker.xy_goal_tolerance: 0.08 → 0.10`（给差速车留足防侧停死锁的安全捕抓圈）。
      2. **[gm_comm_node.py](file:///home/kekeke/桌面/Git-ROS/wheeltec_ros2/src/my_app/my_app/gm_comm_node.py)（新 MD5：`23f4f03695159676417ee74be0243607`）**：
         - 基站早接管走廊及失败兜底 `y` 下限由 `0.03 → 0.015`（仍在 `HOME_CENTERLINE_Y=+0.01` 左侧、距右侧传送带 `>21 cm`）。
    - **验证与落盘**：
      - 本地 `test_v2914_suite.py` **3/3 全通**；车端前置备份 `backup_gm_comm_node_20261219_v2913.py`（`0d7abac6`）与 `backup_param_mini_mec_20261219_v2913.yaml`（`6257f88e`）；`my_app` 1.29 s 编译完成，Docker `ros2` 静态校验通过（`DOCKER_STATIC_VERIFY_V2914_OK`，全程零动轮，`src`/`build`/`install` MD5 全一致），已 `sync` 落盘，双黄金备份完好。
    - **快速回滚至 `v2.9.13`**：
      `cp -a /home/wheeltec/backup_gm_comm_node_20261219_v2913.py /home/wheeltec/wheeltec_ros2/src/my_app/my_app/gm_comm_node.py && cp -a /home/wheeltec/backup_param_mini_mec_20261219_v2913.yaml /home/wheeltec/wheeltec_ros2/src/wheeltec_robot_nav2/param/wheeltec_params/param_mini_mec.yaml && /home/wheeltec/build_my_app.sh && sync`
  - **2026-12-19 17:24 `v2.9.15` 零风险丝滑微调：`local_costmap` 提至 `10 Hz` + MPPI `gamma` 微抬至 `0.03`（Tag `v2.9.15-bigmap-10hz-local-costmap-gamma`）**：
    - **前置实车基线（`v2.9.14` 6 趟实测 [gm_20261219_165527.log](file:///home/kekeke/桌面/大图小车/车端日志同步/recommended/gm_20261219_165527.log) + [nav2_20261219_165516.log](file:///home/kekeke/桌面/大图小车/车端日志同步/recommended/nav2_20261219_165516.log)）**：
      - 6/6 趟全部一次早接管秒入库，`Failed to make progress = 0`（从 24 次清零）、`Running backup = 0`、`Collision Ahead = 0`、`Goal failed = 0`、`TF Extrapolation Error = 0`、`Control loop missed = 0`；
      - 全部 6 趟稳在 **`28~31 s`（均值 `29.8 s`）**，石桥村/基站多次停进 `2~7 mm`（`0.2 cm / 0.7 cm / 0.3 cm`）。
    - **本次仅改 [param_mini_mec.yaml](file:///home/kekeke/桌面/Git-ROS/wheeltec_ros2/src/wheeltec_robot_nav2/param/wheeltec_params/param_mini_mec.yaml) 两行（新 MD5：`e0290d3cc3775aba0d05ca6f758745c9`，软链直通 `install/`；`gm_comm_node.py` `23f4f036`、`ekf.yaml` `7530e494`、安全 BT `197117f9`、膨胀半径及所有其余参数零改动）**：
      1. `local_costmap.update_frequency: 6.0 → 10.0 Hz`（与雷神 N10 Plus `10 Hz` 和 MPPI `10 Hz` 三频对齐，局部感知延迟从 `167 ms → 100 ms`，消除贴近栏杆时排斥力阶梯顿挫，同时避障响应更快）；
      2. `FollowPath.gamma: 0.015 → 0.03`（温和提高 MPPI 轨迹平滑度权重，压平直线/缓弯轻微速度呼吸起伏）。
    - **车端备份与校验**：
      - 前置备份 `/home/wheeltec/backup_param_mini_mec_20261219_v2914.yaml`（`3899d87d`）；Docker `ros2` 静态校验通过（`DOCKER_STATIC_VERIFY_V2915_OK`，全程零动轮，`src`/`install` MD5 一致），已 `sync` 落盘，双黄金备份完好。
    - **快速回滚至 `v2.9.14`**：
      `cp -a /home/wheeltec/backup_param_mini_mec_20261219_v2914.yaml /home/wheeltec/wheeltec_ros2/src/wheeltec_robot_nav2/param/wheeltec_params/param_mini_mec.yaml && sync`
  - **2026-12-19 17:43 `v2.9.16` 提升富强镇斜桥通行优先级（消除空桥误绕小康村）+ 回调 `gamma` 解开窄桥 10 秒僵停（Tag `v2.9.16-bigmap-prefer-fuqiang-bridge`）**：
    - **前置实车基线（`v2.9.15` 8 趟实测 [gm_20261219_173024.log](file:///home/kekeke/桌面/大图小车/车端日志同步/recommended/gm_20261219_173024.log) + [nav2_20261219_173013.log](file:///home/kekeke/桌面/大图小车/车端日志同步/recommended/nav2_20261219_173013.log)）**：
      - 8/8 趟全成，`Goal failed = 0`、`Control loop missed = 0`、`TF Extrapolation Error = 0`，平均偏角 `1.5°`；
      - 但空桥状态下趟 5/6 在富强镇斜桥口因 `global_costmap` `0.22 m / 12.0` 叠加 1 像素激光抖动将斜桥中心代价顶过小康村宽桥，导致误绕小康村且趟 6 出现路口横跳（`1.25 m → 2.93 m → 1.47 m → 2.85 m`）；另趟 7 因 `gamma=0.03` 在 52 cm 斜桥中段僵停 10 秒。
    - **本次仅改 [param_mini_mec.yaml](file:///home/kekeke/桌面/Git-ROS/wheeltec_ros2/src/wheeltec_robot_nav2/param/wheeltec_params/param_mini_mec.yaml) 三行（新 MD5：`63fb73a9e4291fd042f40cbc6fb0dd96`，软链直通 `install/`；保留 `local_costmap 10 Hz`、`MPPI 10 Hz`、`EKF 20 Hz`、`gm_comm_node.py` `23f4f036` 与安全 BT `197117f9`）**：
      1. `global_costmap.inflation_layer.inflation_radius: 0.22 → 0.18`，`cost_scaling_factor: 12.0 → 16.0`（空桥时斜桥中心代价大幅下降，100% 优先走富强镇斜桥不再误绕小康村；若斜桥真被动态障碍堵死，依然 100% 自动改道走小康村）；
      2. `FollowPath.gamma: 0.03 → 0.018`（保留微平滑同时释放 52 cm 窄桥小幅纠偏转向，消除桥中僵停）。
    - **车端备份与校验**：
      - 前置备份 `/home/wheeltec/backup_param_mini_mec_20261219_v2915.yaml`（`e0290d3c`）；Docker `ros2` 静态校验通过（`DOCKER_STATIC_VERIFY_V2916_OK`，全程零动轮，`src`/`install` MD5 一致），已 `sync` 落盘，双黄金备份完好。
    - **快速回滚至 `v2.9.15`**：
      `cp -a /home/wheeltec/backup_param_mini_mec_20261219_v2915.yaml /home/wheeltec/wheeltec_ros2/src/wheeltec_robot_nav2/param/wheeltec_params/param_mini_mec.yaml && sync`
  - **2026-12-22 21:35 `v2.9.17` 基站返航防偏右撞传送带硬门禁 + 预瞄左移 `2 cm` + 右侧急停提前至 `3.5 cm`（Tag `v2.9.17-bigmap-home-conveyor-guard`）**：
    - **前置实车复盘（`2026-12-22 21:03` 4 轮实测 [gm_20261222_210303.log](file:///home/kekeke/桌面/大图小车/车端日志同步/recommended/gm_20261222_210303.log)）**：
      - 8/8 趟全成，4 趟去石桥村停位 `1.6~3.0 cm / 88.6°~90.6°`，后 3 趟回基站 `2.2~2.6 cm`；
      - 第 1 趟返航（`21:04:47`）车在 `(0.379, -0.024)` 已偏右落入传送带危险侧，虽未触发安全走廊早接管，但因距预瞄 `0.098 m <= 0.10 m` 触发 Nav2 `SUCCEEDED` 绕过门禁直接倒车，倒至 `y=-0.075 m` 蹭上传送带并触发物理硬堵转停机；
      - 另确认 12 月 21 日演示重扫的新地图 `112a9042` 相对旧黄金图 `bc1d9288` 整体墙体前移 `dx=+0.05 m`（建图起点放偏后 ~5 cm），导致实车视觉整体偏后 ~5 cm。
    - **本次仅改 [gm_comm_node.py](file:///home/kekeke/桌面/Git-ROS/wheeltec_ros2/src/my_app/my_app/gm_comm_node.py)（新 MD5：`5c985a11eda4d48466633ea852108f94`；`param_mini_mec.yaml` `63fb73a9`、`ekf.yaml` `7530e494`、安全 BT `197117f9` 零改动）**：
      1. **基站防偏右硬门禁**：在 `check_nav_status()` 中即使 Nav2 报 `TaskResult.SUCCEEDED`，若目标是基站 P 且车偏右 `pose[1] < +0.005 m`，**坚决拒绝盲目倒车**，触发激光脱困重试重新对正进走廊；
      2. **`HOME_REVERSE_PRE_Y: 0.06 → 0.08 m`**（同步早接管走廊上限 `0.11 → 0.13`，失败兜底上限 `0.13 → 0.14`），给右侧传送带多留 `2 cm` 裕量；
      3. **`REVERSE_RIGHT_STOP_DIST: 0.025 → 0.035 m`**，基站倒车右侧防撞急停再提前 `1 cm`。
    - **验证与落盘**：
      - 本地 `test_v2917_suite.py` **4/4 全通**（复现 `21:04:47` `(0.379, -0.024)` `SUCCEEDED` 场景准确拒绝倒车并转重试）；
      - 车端前置备份 `/home/wheeltec/backup_gm_comm_node_20261222_v2916.py`（`23f4f036`）；`my_app` 1.26 s 编译完成，Docker `ros2` 静态校验通过（`DOCKER_STATIC_VERIFY_V2917_OK`，`ZERO_ROS_NODES_RUNNING`，`src`/`build`/`install` MD5 全一致），已 `sync` 落盘，双黄金备份完好。
    - **快速回滚至 `v2.9.16`**：
      `cp -a /home/wheeltec/backup_gm_comm_node_20261222_v2916.py /home/wheeltec/wheeltec_ros2/src/my_app/my_app/gm_comm_node.py && /home/wheeltec/build_my_app.sh && sync`
  - **2026-12-23 ~ 2026-12-25 运维与网络加固（无导航核心算法改动）**：
    - `2026-12-23`：排查导航启动被同局域网另一台 `LD06 + Cartographer` 机器 `ROS_DOMAIN_ID=0` 串台刷屏，统一在小车 `run_nav2_logged.sh`、`run_gm_logged.sh` 及容器 `/root/.bashrc`、`/etc/profile.d/ros_domain_id.sh` 配置默认 `ROS_DOMAIN_ID=42`（均已备份）；用户同日/次日在 `gm_comm_node.py` 集成 M07 USB 喇叭全流程语音播报与障碍改道播报。
    - `2026-12-25`：同步更新本机 `~/wheeltec_rviz2_ws/setup_env.sh` 适配 `ROS_DOMAIN_ID=42`、RTPS 端口 `17910..17950` 与 `interfaceWhiteList` 避开 `FlClash`/`tailscale0`；车端关闭 `wlan0` Wi-Fi 省电模式并持久化至 `/etc/NetworkManager/conf.d/99-wifi-powersave-off.conf`。
  - **2026-12-26 21:16 `v2.9.18` 消除雷达左后角 168° 自遮挡幽灵点 + 局部温和防擦边 + 倒车自适应提前刹停 + 恢复对齐黄金图（Tag `v2.9.18-bigmap-lidar-mask-brake-tuning`）**：
    - **前置实车与实测诊断（`2026-12-26 20:40 / 21:03` 日志 + 实时 `/scan` 30 帧扫描）**：
      - 实时 `/scan` 抓到雷达角 `168.0°~169.3°`（driver azimuth `190.7°~192.0°`，漏在 `18800` 屏蔽上限外 `4°`）在 ~80% 帧出现 `0.151~0.197 m` 近距点，映射至 `base_footprint=(-0.128,+0.116)` 贴死足迹左后角（净空 `0.000 m`），引发 `11× Optimizer fail`、`5× Backup` 秒报 `Collision Ahead` 并迫使车身往右侧栏杆挤；
      - `local_costmap` / `ObstaclesCritic` 维持 `cost_scaling_factor=8.0` + `collision_margin_distance=0.045 m` 时过弯偶有轻微擦边；
      - 富强镇倒车触发刹停时 `剩余=0.9~1.1 cm`，但在 `REVERSE_BRAKE_LEAD_SEC=0.22 s` 下停稳后仍多溜 `1.5~2.9 cm`；
      - `21:02` 新扫地图 `d1a426eb` 漏扫基站右侧传送带（0 像素）且残留 21 个空地噪点、富强镇后墙偏前约 5 cm。
    - **本次车端四项改动（含用户 M07 语音播报与改道播报同步入库）**：
      1. [wheeltec_param.yaml](file:///home/kekeke/桌面/Git-ROS/wheeltec_ros2/src/turn_on_wheeltec_robot/config/wheeltec_param.yaml)（新 MD5：`1e205f4ca802f63d455ea886d9f8dc3d`）：`x10.angle_disable_max: [18800, 22200] → [19400, 22200]`，彻底屏蔽左后角铜柱 `168.0°~169.3°` 0 cm 自遮挡幽灵点（保留 `194°~213°` 左后开阔视野）；
      2. [param_mini_mec.yaml](file:///home/kekeke/桌面/Git-ROS/wheeltec_ros2/src/wheeltec_robot_nav2/param/wheeltec_params/param_mini_mec.yaml)（新 MD5：`00c783348b1676db465670c21fe30ba1`）：`ObstaclesCritic.collision_margin_distance: 0.045 → 0.055`，`ObstaclesCritic` 与 `local_costmap.inflation_layer` 的 `cost_scaling_factor: 8.0 → 6.5`（不动 `global_costmap` `0.18/16.0`，保持空桥 100% 优先直走富强镇斜桥）；
      3. [gm_comm_node.py](file:///home/kekeke/桌面/Git-ROS/wheeltec_ros2/src/my_app/my_app/gm_comm_node.py)（新 MD5：`4506c98ba09f486e37b2c22ab1161d1c`）：`REVERSE_BRAKE_LEAD_SEC: 0.22 → 0.45 s`（速度自适应提前刹停，抵消末速 `~0.04 m/s` 下约 1.8 cm 惯性滑行，不写死坐标）；
      4. 地图恢复：先备份 `21:02` 地图至 `/home/wheeltec/backup_map_20261226_2102_d1a426eb/`（`d1a426eb`），再复制恢复对齐完整的黄金图 `bc1d9288`（原黄金目录未动）。
    - **车端备份与校验**：
      - 前置备份：`backup_wheeltec_param_20261226_v289.yaml`（`aaf854b7`）、`backup_param_mini_mec_20261226_v2916.yaml`（`63fb73a9`）、`backup_gm_comm_node_20261226_0a947321.py`（`0a947321`）、`backup_map_20261226_2102_d1a426eb/`（`d1a426eb`）；
      - `my_app` `--symlink-install` 编译完成，Docker `ros2` 静态校验通过（`DOCKER_STATIC_VERIFY_V2918_OK`，`ZERO_ROS_NODES_RUNNING`，已 `sync` 落盘，双黄金备份完好）。
    - **快速回滚至 `v2.9.18` 前状态**：
      `cp -a /home/wheeltec/backup_wheeltec_param_20261226_v289.yaml /home/wheeltec/wheeltec_ros2/src/turn_on_wheeltec_robot/config/wheeltec_param.yaml && cp -a /home/wheeltec/backup_param_mini_mec_20261226_v2916.yaml /home/wheeltec/wheeltec_ros2/src/wheeltec_robot_nav2/param/wheeltec_params/param_mini_mec.yaml && cp -a /home/wheeltec/backup_gm_comm_node_20261226_0a947321.py /home/wheeltec/wheeltec_ros2/src/my_app/my_app/gm_comm_node.py && cp /home/wheeltec/backup_map_20261226_2102_d1a426eb/WHEELTEC.* /home/wheeltec/wheeltec_ros2/src/wheeltec_robot_nav2/map/ && sync`
  - **2026-12-26 21:36 `v2.9.19` 回调倒车提前刹停常数至 `0.26 s`（保留雷达 168° 去鬼影与局部防擦边）（Tag `v2.9.19-bigmap-brake-lead-026`）**：
    - **前置实车复盘（`2026-12-26 21:23` 实测 [gm_20261226_212313.log](file:///home/kekeke/桌面/大图小车/车端日志同步/recommended/gm_20261226_212313.log) & [nav2_20261226_212319.log](file:///home/kekeke/桌面/大图小车/车端日志同步/recommended/nav2_20261226_212319.log)）**：
      - 雷达 `168°` 幽灵点屏蔽显著生效：`Optimizer fail` 由 `11 → 2`、`Running backup` 由 `5 → 1`、`Collision Ahead` 由 `5 → 1`；
      - 但 `REVERSE_BRAKE_LEAD_SEC=0.45 s` 偏大，在距目标 `3.6 cm` 末速 `0.077 m/s` 时过早触发刹停，0.5 s 后又诱发 `long_trim` 二次“微退补齐”；同时 12 月 15 日旧黄金图 `bc1d9288` 与现场地墙体位置不符，用户将直接针对现场地重新建图。
    - **本次仅改 [gm_comm_node.py](file:///home/kekeke/桌面/Git-ROS/wheeltec_ros2/src/my_app/my_app/gm_comm_node.py)（新 MD5：`e34e69b1c7a6f4ea00e5680be54f0309`；保留 `wheeltec_param.yaml` `1e205f4c` 与 `param_mini_mec.yaml` `00c78334` 不动）**：
      1. `REVERSE_BRAKE_LEAD_SEC: 0.45 → 0.26 s`（温和速度自适应提前刹停，避免早刹触发二次补退）；
      2. 地图留待用户针对现场地重新扫描生成。
    - **车端备份与校验**：
      - 前置备份 `/home/wheeltec/backup_gm_comm_node_20261226_v2918.py`（`4506c98b`）；`my_app` `--symlink-install` 编译通过，Docker `ros2` 静态校验通过（`DOCKER_STATIC_VERIFY_V2919_OK`，全程零动轮，`NO_ROS_RUNNING`，已 `sync` 落盘，双黄金备份完好）。
    - **快速回滚至 `v2.9.18`**：
      `cp -a /home/wheeltec/backup_gm_comm_node_20261226_v2918.py /home/wheeltec/wheeltec_ros2/src/my_app/my_app/gm_comm_node.py && sync`
  - **2026-12-26 22:11 `v2.9.20` 局部膨胀回调至实测最优甜点 + 障碍改道语音防抖 + 基站早接管走廊收紧防偏左（Tag `v2.9.20-bigmap-sweetspot-voice-debounce`）**：
    - **前置实车复盘（`2026-12-26 21:42` 新图 `5119b408` 6 趟实测 [gm_20261226_214246.log](file:///home/kekeke/桌面/大图小车/车端日志同步/recommended/gm_20261226_214246.log) & [nav2_20261226_214252.log](file:///home/kekeke/桌面/大图小车/车端日志同步/recommended/nav2_20261226_214252.log)）**：
      - `v2.9.19`（`REVERSE_BRAKE_LEAD_SEC=0.26s`）让 3 趟富强镇全部停在 `1.0~1.8 cm`，彻底消除多倒与二次补退；
      - 但 `local 6.5 / collision_margin 0.055` 在 52 cm 窄桥偏厚，引发 `8× Optimizer fail + 2× Failed to make progress + 4× Backup`；
      - `_check_obstacle_feedback()` 无防抖且未滤除 `>6 m` 飞点，导致 3 次经过桥口/边角单帧抖动（`1.10→2.08→1.08`、`0.74→22.10`、`1.12→3.50→0.96`）即误停误播；
      - 基站早接管走廊上限 `y<=+0.13` 偏宽，第 2 趟回基站在 `y=+0.127` 提前接管导致最终偏左 `8.5 cm`。
    - **本次改动（保留新图 `5119b408` 与雷达 168° 去鬼影 `wheeltec_param.yaml` `1e205f4c`）**：
      1. [param_mini_mec.yaml](file:///home/kekeke/桌面/Git-ROS/wheeltec_ros2/src/wheeltec_robot_nav2/param/wheeltec_params/param_mini_mec.yaml)（新 MD5：`39ecdd79c4e85ed35fcbe690ed237c99`）：`ObstaclesCritic.collision_margin_distance: 0.055 → 0.045`，`ObstaclesCritic` 与 `local_costmap.inflation_layer` 的 `cost_scaling_factor: 6.5 → 8.0`（恢复 `v2.9.16` 0 卡顿最优甜点，配合 `168°` 去鬼影）；
      2. [gm_comm_node.py](file:///home/kekeke/桌面/Git-ROS/wheeltec_ros2/src/my_app/my_app/gm_comm_node.py)（新 MD5：`66b25ef714b0f5ae27c7bbd45bb95144`）：
         - `_check_obstacle_feedback()` 滤除 `>6.0 m` 飞点，要求 `distance_remaining` 持续 `>=1.2 s` 维持 `+0.55 m` 以上绕行才播报；`_on_global_plan()` 引入基准路径 `_baseline_plan_pts`，要求连续 `>=2` 次 1 Hz 重规划持续确认改道（`+0.45 m` 且偏离 `>=0.50 m`）才播报；
         - `HOME_REVERSE_PRE_Y: 0.08 → 0.06 m`，基站早接管走廊收紧至 `0.015 <= y <= 0.085`（兜底 `<= 0.095`），保留 `y < +0.005` 拒倒防撞传送带硬门禁与 `0.035 m` 右侧急停。
    - **验证与落盘**：
      - 离线 `test_v2920_suite.py` **6/6 全通**（单帧毛刺与 `22.10 m` 飞点 100% 过滤、真实堵桥 `>=1.2 s` 准确播报、`y=+0.127` 拒早接管、`y=-0.024 SUCCEEDED` 拒盲倒）；
      - 车端前置备份 `backup_param_mini_mec_20261226_v2918.yaml`（`00c78334`）与 `backup_gm_comm_node_20261226_v2919.py`（`e34e69b1`）；`my_app` 编译完成，Docker 静态校验通过（`DOCKER_STATIC_VERIFY_V2920_OK`，`ZERO_ROS_NODES_RUNNING`，已 `sync` 落盘，双黄金备份完好）。
    - **快速回滚至 `v2.9.19`**：
      `cp -a /home/wheeltec/backup_param_mini_mec_20261226_v2918.yaml /home/wheeltec/wheeltec_ros2/src/wheeltec_robot_nav2/param/wheeltec_params/param_mini_mec.yaml && cp -a /home/wheeltec/backup_gm_comm_node_20261226_v2919.py /home/wheeltec/wheeltec_ros2/src/my_app/my_app/gm_comm_node.py && sync`
  - **2026-12-30 08:59 `v2.9.21` 全局规划唯一触发改道语音（Plan A）+ 根治 12s 摆正静摩擦超时 + 车位安全直出 16cm + 两项小缺陷修复（Tag `v2.9.21-bigmap-global-plan-voice-align-undock`）**：
    - **前置实车复盘（`2026-12-28` / `2026-12-29` `12:02` & `18:58` 日志）**：
      - `v2.9.20` 0 误触发单帧语音、富强镇停位 `0.5~1.7 cm`、基站正常停位 `0.7~2.6 cm`，但仍暴露四项可优化点：
        1. `_check_obstacle_feedback()` 仍依赖 `distance_remaining` 触发改道播报，而 `_on_global_plan()` 的 `else:` 分支会在两步渐进绕行时覆盖抬高 `_baseline_plan_len`（“温水煮青蛙”导致全局规划漏报）；
        2. `reverse_control()` `align` 阶段每次微动 `>=0.7°` 即把 `reverse_align_boost` 清零回 `0.26 rad/s`（低于带车斗麦轮静摩擦），导致反复启停打满 `12 s` 超时（`12-28 10:44` 与 `12-29 19:03/19:04` 共出现 3 次）；
        3. 从紧贴车位（基站 P / 富强镇 / 青山村）直接把静止车交由 Nav2 起步时，偶尔在车位高代价区触发起步 `Optimizer fail`；
        4. 返回基站在富强镇起步失败（`y=-0.88 m`）时 `home_right_unsafe` 误报“靠近传送带”；另偶发 M07 USB 声卡瞬时 `No such device` 导致单次播报丢失。
    - **本次仅改 [gm_comm_node.py](file:///home/kekeke/桌面/Git-ROS/wheeltec_ros2/src/my_app/my_app/gm_comm_node.py)（新 MD5：`9987d91a01df78c4dc2dd1d0668dd98f`；`param_mini_mec.yaml` `39ecdd79`、`wheeltec_param.yaml` `1e205f4c`、`ekf.yaml` `7530e494` 与现场地地图均零改动）**：
      1. **Plan A 全局规划唯一触发障碍改道语音**：禁用 `_check_obstacle_feedback()` 触发语音；`_on_global_plan()` 仅在沿原路正常推进（`plen <= base_len + 0.15` 且 `max_dev < 0.35`）时更新基准，路线一旦开始拉长或偏移即锁定原基准，`obstacle_replan_shift_m` 默认 `0.50 → 0.45`，连续 `>=2` 次 1 Hz `/plan` 确认改道（`+0.45 m` 且中段偏离 `>=0.45 m`）才停车播报，并记录首次锁定的基准路线；
      2. **修复 `12 s` 摆正静摩擦超时**：`align` 阶段起步角速 `0.26 → 0.28`、上限 `0.46 → 0.52`、每 `4 tick (0.20 s)` 步进 `+0.05`；刚破静摩擦缓慢蠕动时保持当前 `boost` 不跌回死区，仅在明显提速（`>=2°/步`）时温和回落 `-0.02`，进入 `±2.5°` 容差立即归零停转；
      3. **车位安全直出离位 `16 cm`**：离开已知紧贴车位（基站 P / 石桥村·富强镇 / 青山村，`<=0.22 m` 且车头朝向出口 `±35°`、目标距当前 `>0.35 m`）前，先 20 Hz 实时激光自检（`>=0.32 m`）+ 静态地图校验（`>=0.25 m`），畅通时平稳直出 `16 cm @ 0.12 m/s`（全程带 `0.18 m` 激光/`0.15 m` 地图/`0.8 s` 物理堵转停机保护），静置 `0.25 s` 后再移交 Nav2 并重置 `/plan` 基准；若前方受阻则自动跳过直出直接交 Nav2；
      4. **两项小缺陷修复**：`home_right_unsafe` 限定为 `pre_distance <= 0.30 and pose[1] < 0.005`（保留基站传送带硬防线，消除富强镇误报）；`_play_m07_wav_async()` 失败后 `0.35 s` 动态解析 `aplay -l` 重检 USB Audio 声卡并自动重试一次。
    - **验证与落盘**：
      - 离线单测 `test_v2921_suite.py` **7/7 全通**（含高摩擦 `2.50 s` / 低摩擦 `0.85 s` 零过冲摆正验证、两步渐进绕行防漏报验证、直出离位畅通/起步遇障/途中突障三重保护验证、`home_right_unsafe` 边界验证与 USB 声卡重试验证）；
      - 车端前置备份 `/home/wheeltec/backup_gm_comm_node_20261229_v2920.py`（MD5 `66b25ef714b0f5ae27c7bbd45bb95144`）；`my_app` `--symlink-install` 1.44 s 编译通过，Docker `ros2` 静态校验通过（`DOCKER_STATIC_VERIFY_V2921_OK`，`src`/`build`/导入路径 MD5 全一致为 `9987d91a01df78c4dc2dd1d0668dd98f`，全程零动轮，已 `sync` 落盘，双黄金备份完好）。
    - **快速回滚至 `v2.9.20`**：
      `cp -a /home/wheeltec/backup_gm_comm_node_20261229_v2920.py /home/wheeltec/wheeltec_ros2/src/my_app/my_app/gm_comm_node.py && /home/wheeltec/build_my_app.sh && sync`
  - **2026-12-30 09:34 `v2.9.22` 摆正 `align` 主动平滑减速 + 跨零 0.25s 停稳 + 修通基站/富强镇安全直出离位（Tag `v2.9.22-bigmap-align-smooth-decel-undock-fix`）**：
    - **前置实车复盘（`2026-12-30 09:08` `v2.9.21` 实测 [gm_20261230_090848.log](file:///home/kekeke/桌面/大图小车/车端日志同步/recommended/gm_20261230_090848.log) & [nav2_20261230_090859.log](file:///home/kekeke/桌面/大图小车/车端日志同步/recommended/nav2_20261230_090859.log)）**：
      - Plan A `/plan` 基准锁定正常（`2.21 m` / `2.22 m`）、0 误播报、M07 6/6 成功、返航基站停位 `3.1 cm / 0.4°`、`0× Failed to make progress`；
      - 暴露 3 项具体问题：
        1. `align` 阶段两趟均过冲目标（`-8.8°` 与 `+11.4°`）并来回拉锯打满 `12 s` 超时——根因是无条件用 `min_w (0.28~0.52 rad/s)` 覆盖了末端比例减速，且跨零无停顿清 STM32 PID 积分；
        2. 基站 P 直出离位 `0.12 m/s` 叠加静起步滞后在 `0.80 s` 仅挪 `0.4 cm` 即被偏短的 `UNDOCK_STALL_WINDOW=0.8 s` 误掐断；
        3. 富强镇直出时实时激光 `前=9.99 m` 完全畅通，但 `_calc_map_front_clearance()` 偏宽半宽 `0.140 m` + `lo_bx=CAR_FRONT_X-0.04` 把左前轮外侧墙像素 `body=(+0.133,+0.122)` 误判为 `图前=0.00 m`，导致跳过直出并诱发起步 `3× Optimizer fail + 1× Backup/Collision Ahead`。
    - **本次仅改 [gm_comm_node.py](file:///home/kekeke/桌面/Git-ROS/wheeltec_ros2/src/my_app/my_app/gm_comm_node.py)（新 MD5：`b7f2ff82706d7110bf9e5c2575a813fc`；Nav2 参数、雷达屏蔽、EKF 与地图零改动）**：
      1. **`align` 主动平滑减速（不用惯性预测断电，适应不同地面摩擦）**：最高角速 `0.70`、比例增益 `1.2 * err`，正常转动中绝不强顶 `min_w` 让 STM32 速度环主动慢停；仅连续 `0.25 s` 转角 `<0.7°` 真卡停时才启用温和补推（`0.24` 起步、上限 `0.38`，快转/进窗/跨零即清零）；过冲跨零（避开 `±180°`）先停稳 `0.25 s` 清 STM32 积分残留再微修；
      2. **修通基站 P 起步直出**：`UNDOCK_SPEED: 0.12 → 0.15 m/s`、`UNDOCK_STALL_WINDOW: 0.8 → 1.4 s`、`UNDOCK_MAX_MOVE_SEC: 2.2 → 2.6 s`；
      3. **修通富强镇直出地图窄走廊**：`_calc_map_front_clearance()` 支持窄前向走廊参数，直出阶段传 `half_width=0.105 m`、`min_bx_offset=+0.02 m`（严格车头前沿前方且小于车半宽 `11.6 cm`，忽略车位侧墙像素，同时保留 0° 盲区实时激光 `0.32 m/0.18 m` 主防护与正前实障地图拦截）。
    - **验证与落盘**：
      - 离线单测 `test_v2922_suite.py` **8/8 全通**（`142°` 带 `0.20 s` 惯性滞后转向 `4.75 s` 停至 `+1.94°`、高静摩擦微调 `2.45 s`、`±180°` 跳变防误停、基站直出抗 `0.85 s` 起步滞后走满 `16.2 cm`、复现 `db47b839` 富强镇侧墙像素畅通且正前实障仍拦截）；
      - 车端前置备份 `/home/wheeltec/backup_gm_comm_node_20261230_v2921.py`（MD5 `9987d91a01df78c4dc2dd1d0668dd98f`）；`my_app` 1.66 s 编译完成，Docker `ros2` 静态校验通过（`DOCKER_STATIC_VERIFY_V2922_OK`，`src`/`build`/导入路径 MD5 全一致为 `b7f2ff82706d7110bf9e5c2575a813fc`，全程零动轮，已 `sync` 落盘，双黄金备份完好）。
    - **快速回滚至 `v2.9.21`**：
      `cp -a /home/wheeltec/backup_gm_comm_node_20261230_v2921.py /home/wheeltec/wheeltec_ros2/src/my_app/my_app/gm_comm_node.py && /home/wheeltec/build_my_app.sh && sync`
  - **2026-12-30 09:47 `v2.9.23` 默认彻底关闭车位直出 `undock`（保留 Plan A 全局改道语音与 `align` 主动平滑减速）（Tag `v2.9.23-bigmap-disable-undock-keep-smooth-align`）**：
    - **前置实车复盘（`2026-12-30 09:35` `v2.9.22` 实测 [gm_20261230_093551.log](file:///home/kekeke/桌面/大图小车/车端日志同步/recommended/gm_20261230_093551.log) & [nav2_20261230_093556.log](file:///home/kekeke/桌面/大图小车/车端日志同步/recommended/nav2_20261230_093556.log)）**：
      - 基站 P 上电放车略微偏右（约 `-15°`）时，`undock` 盲目直出 `16 cm` 把车推到 `(0.19, -0.05)` 贴近右侧传送带局部膨胀区，导致刚移交 Nav2 路径即飙升至 `3.48~5.42 m` 并连续触发 `5× Failed to make progress` 卡在 P 站出口；
      - 另确认 `09:38:44~09:41:38` 键盘控制无反应系 `09:38:19` 停止 `run_nav2_logged.sh` 时同步关闭了底盘驱动 `wheeltec_robot_node`，非硬件或代码异常。
    - **本次改动（仅改 [gm_comm_node.py](file:///home/kekeke/桌面/Git-ROS/wheeltec_ros2/src/my_app/my_app/gm_comm_node.py)，新 MD5：`0eb4e4b6934513266a6dd730ed1457b1`；按用户指示未另备份 `v2.9.22`，`v2.9.20`/`v2.9.21` 与双黄金备份均保留完好）**：
      - 新增参数 `enable_dock_undock` 默认 **`False`**，彻底关闭车位自动直出离位，直接交 Nav2 实时避障出站；完整保留 Plan A 全局规划唯一触发改道语音、`align` 主动平滑减速 + 跨零 `0.25 s` 停稳、`home_right_unsafe` 范围修正与 M07 USB 音频重检重试。
    - **验证与落盘**：
      - 离线单测全部通过（3 车位默认均返回 `None` 零直出 + `v2.9.22` 8/8 回归全通）；
      - 车端 `my_app` 1.29 s 编译完成，Docker 静态校验通过（`DOCKER_STATIC_VERIFY_V2923_OK`，三方 MD5 `0eb4e4b6934513266a6dd730ed1457b1`，全程零动轮，已 `sync` 落盘）。
    - **快速回滚至 `v2.9.20`**：
      `cp -a /home/wheeltec/backup_gm_comm_node_20261229_v2920.py /home/wheeltec/wheeltec_ros2/src/my_app/my_app/gm_comm_node.py && /home/wheeltec/build_my_app.sh && sync`
  - **2026-12-30 10:58 `v2.9.24` 富强镇 `/map` 自适应车位居中 + 预瞄横偏门禁/脱困前向窄走廊修复 + MPPI `PlannerException` 治本去行驶卡顿（Tag `v2.9.24-bigmap-fuqiang-auto-center-mppi-smooth`）**：
    - **前置实车复盘（`2026-12-30 10:21~10:38` `v2.9.23` 实测 [gm_20261230_102139.log](file:///home/kekeke/桌面/大图小车/车端日志同步/recommended/gm_20261230_102139.log) & [nav2_20261230_102144.log](file:///home/kekeke/桌面/大图小车/车端日志同步/recommended/nav2_20261230_102144.log)）**：
      1. `v2.9.23` 主动平滑减速 `align` 实测稳定（前 3 轮 6/6 全在 `5.9~9.5 s` 内收敛至 `±2.3°`，0 次 12s 超时），返航基站 P 误差 `1.1~3.5 cm`，`/plan` 语音 0 误报；
      2. **富强镇贴边根因**：新图 `db47b839` 扫入摄像头后左侧（`-X`）障碍内沿缩进至 `x = 1.65 m`、右侧障碍内沿在 `x = 2.00 m`，真实可用车位走廊为 `[1.65, 2.00]`（中心 `x ≈ 1.825 m`），而原手点 `x = 1.67~1.69 m` 直接压在左侧障碍边沿；第 4 趟手动点 `(1.80, -0.89)` 实测一次居中到位（`0.8 cm` 误差、返航 0 失败直接驶出）；
      3. **第 5 趟暴露两项代码缺陷**：① Nav2 距预瞄点 `(1.80, -0.48)` 偏左 `15.9 cm` 时提前报 `SUCCEEDED`，`check_nav_status()` 未拦截 `pre_lateral` 导致斜着倒回 `1.680`；② 返航触发脱困时 `_calc_map_front_clearance()` 使用过宽检测框（`±0.14 m`）将左轮旁侧墙误判为 `前=0.00 m` 锁死前移脱困；
      4. **行驶“一卡一卡”根因（非 AMCL 同步，AMCL 外推/丢帧均为 0 次）**：车端 Nav2 Humble 源码 `nav2_mppi_controller/src/optimizer.cpp:177` 抛出 `std::runtime_error("Optimizer fail to compute path")`，而 `nav2_controller/src/controller_server.cpp:486` 的 `failure_tolerance: 0.8` 仅捕获 `nav2_core::PlannerException`，导致窄桥单帧 100 ms 激光微抖即在 8 ms 内 0 容错 Abort 踢入行为树 `Wait 1s / BackUp` 顿挫。
    - **本次改动（仅改 `gm_comm_node.py` 与 `nav2_mppi_controller/src/optimizer.cpp`；`param_mini_mec.yaml` `39ecdd79`、`wheeltec_param.yaml` `1e205f4c`、`ekf.yaml` `7530e494`、`WHEELTEC.pgm` `db47b839` 全部零改动）**：
      1. **[gm_comm_node.py](file:///home/kekeke/桌面/Git-ROS/wheeltec_ros2/src/my_app/my_app/gm_comm_node.py)（新 MD5：`0105895a73eeaa25699fea3c68d541a5`）**：
         - **富强镇 `/map` 自适应车位居中（默认开 `enable_fuqiang_auto_center=True`，无写死偏移）**：新增 `_scan_fuqiang_bay_gap()` 与 `_resolve_fuqiang_bay_center_x()`，基于当前 `/map` 成簇障碍动态扫描车身两侧带（受后墙遮挡时自动回退至入口侧壁带 `[-0.92, -0.72]`），双侧有墙自动居中 `(lo+hi)/2`（`db47b839` 实算 `1.825 m`，`Dec15` 实算 `1.700 m`，`Dec26` 实算 `1.725 m`），单侧有墙自动保 `18.6 cm` 安全偏置，并在 `_on_map()` 启动加载时直接打印实测中轴；同步放宽富强镇识别框至 `X∈[1.49, 1.96], Y∈[-1.25, -0.80]` 并接入 `point_name()`；
         - **村落预瞄横向强门禁**：新增 `VILLAGE_PRE_MAX_LATERAL = 0.06 m`，即便 Nav2 提前报 `SUCCEEDED`，若横偏 `>6 cm` 拒绝斜倒并经 `_retry_navigation(..., skip_escape=True)` 0.3s 刷新重发预瞄目标对准中轴；
         - **脱困前向静态图窄走廊**：`_escape_control()` 中 `_calc_map_front_clearance()` 改用 `UNDOCK_MAP_FRONT_HALF_WIDTH=0.105 m`、`UNDOCK_MAP_FRONT_BX_OFFSET=+0.02 m`，忽略车侧墙像素同时保留正前实障拦截。
      2. **[optimizer.cpp](file:///home/kekeke/桌面/Git-ROS/wheeltec_ros2/src/navigation2-humble/nav2_mppi_controller/src/optimizer.cpp)（新 MD5：`c879d2af5abe75cb5b0874b27213db00`，重编 `libmppi_controller.so` 新 MD5：`fa79cb21f9335785fb96595c6409d131`）**：
         - 引入 `nav2_core/exceptions.hpp`，将 `Optimizer::fallback()` 第 177 行 `throw std::runtime_error(...)` 改为 `throw nav2_core::PlannerException("Optimizer fail to compute path")`（与高版本 Nav2 一致且向下兼容 `std::runtime_error`），使 `controller_server` 的 `failure_tolerance: 0.8` 真正对 MPPI 生效，吸收窄桥单帧微抖不再误停 1 s，真堵死超 `0.8 s` 仍正常触发恢复绕行。
    - **验证与落盘**：
      - 离线单测 `test_v2924_suite.py` **8/8 全通** + `test_v2922_suite.py` **8/8 回归全通**；
      - 车端前置备份：
        - `/home/wheeltec/backup_gm_comm_node_20261230_v2923.py`（MD5 `0eb4e4b6934513266a6dd730ed1457b1`）
        - `/home/wheeltec/backup_mppi_optimizer_20261230_orig.cpp`（MD5 `58bbf9964781a64acac7370e7c54e923`）
        - `/home/wheeltec/backup_libmppi_controller_20261230_orig.so`（MD5 `2a148c6cbe0ef1727760b82889e3ee04`）
      - 车端 `nav2_mppi_controller`（`-DCMAKE_BUILD_TYPE=Release --symlink-install`, `4m12s`）与 `my_app`（`--symlink-install`, `1.71s`）均零报错编译完成；`nm -C` 确认 `libmppi_controller.so` 导出 `nav2_core::PlannerException` RTTI、`ldd` 零缺失库；Docker `ros2` 静态校验通过（`DOCKER_STATIC_VERIFY_V2924_OK`，实加载车端 `WHEELTEC.pgm` `db47b839` 实算 `X=1.825m (走廊 [1.65,2.00] 宽35.0cm)`，`src`/`build`/导入三方 MD5 全一致为 `0105895a73eeaa25699fea3c68d541a5`，全程零动轮，已 `sync` 落盘，双黄金备份完好）。
    - **快速回滚至 `v2.9.23`**：
      `cp -a /home/wheeltec/backup_gm_comm_node_20261230_v2923.py /home/wheeltec/wheeltec_ros2/src/my_app/my_app/gm_comm_node.py && cp -a /home/wheeltec/backup_mppi_optimizer_20261230_orig.cpp /home/wheeltec/wheeltec_ros2/src/navigation2-humble/nav2_mppi_controller/src/optimizer.cpp && cp -a /home/wheeltec/backup_libmppi_controller_20261230_orig.so /home/wheeltec/wheeltec_ros2/build/nav2_mppi_controller/libmppi_controller.so && /home/wheeltec/build_my_app.sh && sync`
  - **2026-12-30 15:21 `v2.9.25` 富强镇自适应中轴相对机械臂（`+X` 侧）安全退让 `2.0 cm`（Tag `v2.9.25-bigmap-fuqiang-arm-bias`）**：
    - **前置实车复盘（`2026-12-30 11:00` `v2.9.24` 实测 [gm_20261230_110001.log](file:///home/kekeke/桌面/大图小车/车端日志同步/recommended/gm_20261230_110001.log) & [nav2_20261230_110006.log](file:///home/kekeke/桌面/大图小车/车端日志同步/recommended/nav2_20261230_110006.log)）**：
      - MPPI `PlannerException` 修复立竿见影：整轮 4 趟 9 次单帧 `Optimizer fail` 100% 由 `failure_tolerance: 0.8` 吸收，`Running wait=0`、`Running backup=0`、`GridBased failed=0`、`Goal failed=0`，4 趟行车全稳在 `15~17 s`；
      - 富强镇第 2 趟自适应停在 `(1.834, -0.903)`（误差 `1.2 cm`），用户确认需相对右侧（`+X`）机械臂再横向退让 `1~2 cm`（方案 A）。
    - **本次仅改 [gm_comm_node.py](file:///home/kekeke/桌面/Git-ROS/wheeltec_ros2/src/my_app/my_app/gm_comm_node.py)（新 MD5：`babbcfa5179b075e4855c36d59857fb1`；`optimizer.cpp` `c879d2af`、`param_mini_mec.yaml` `39ecdd79` 与地图均零改动）**：
      - 新增可配浮点参数 `fuqiang_bay_x_bias`（默认 `FUQIANG_BAY_ARM_CLEARANCE_BIAS = -0.020 m`）与最小单侧护栏 `FUQIANG_BAY_MIN_SIDE_SAFE = 0.151 m`（半车宽 `11.6 cm + 3.5 cm`）；
      - `_resolve_fuqiang_bay_center_x()` 在双侧有墙走廊 `[lo, hi]` 内按 `clamp(mid + bias, lo + 0.151, hi - 0.151)` 计算中轴（若走廊窄于 `30.2 cm` 则自动退回纯几何中心 `mid`，绝不挤碰左侧摄像头）；当前 `db47b839` 走廊 `[1.65, 2.00]` 下自动算出 **`X = 1.805 m`**（左侧净空 `+3.9 cm`，右侧机械臂净空扩大至 `+7.9 cm`）；仅检测到右侧机械臂墙时同步叠加该额外退让量。
    - **验证与落盘**：
      - 离线单测 `test_v2924_suite.py`（已含 `v2.9.25` 偏置、窄走廊限幅与零偏置用例）**8/8 全通** + `test_v2922_suite.py` **8/8 回归全通**；
      - 车端前置备份 `/home/wheeltec/backup_gm_comm_node_20261230_v2924.py`（MD5 `0105895a73eeaa25699fea3c68d541a5`）；`my_app` 1.58 s 编译完成，Docker 静态校验通过（`DOCKER_STATIC_VERIFY_V2925_OK`，实加载 `WHEELTEC.pgm` `db47b839` 实算 `X=1.805m`，三方 MD5 `babbcfa5179b075e4855c36d59857fb1`，`ZERO_ROS_NODES_RUNNING`，全程零动轮，已 `sync` 落盘，双黄金备份完好）。
    - **快速回滚至 `v2.9.24`**：
      `cp -a /home/wheeltec/backup_gm_comm_node_20261230_v2924.py /home/wheeltec/wheeltec_ros2/src/my_app/my_app/gm_comm_node.py && /home/wheeltec/build_my_app.sh && sync`
  - **2026-12-30 15:54 `v2.9.26` 富强镇自适应中轴相对机械臂（`+X` 侧）进一步退让至 `-4.5 cm`（`1.805 → 1.780 m`）（Tag `v2.9.26-bigmap-fuqiang-arm-bias-45mm`）**：
    - **前置实车复盘（`2026-12-30 15:34~15:46` `v2.9.25` 实测 [gm_20261230_153421.log](file:///home/kekeke/桌面/大图小车/车端日志同步/recommended/gm_20261230_153421.log) & [nav2_20261230_153427.log](file:///home/kekeke/桌面/大图小车/车端日志同步/recommended/nav2_20261230_153427.log)）**：
      - 主路行驶全程流畅（4 趟长距离往返 `Running backup=0`、`GridBased failed=0`、路上 `Wait=0`，去富强镇仅 `13~14 s`）；
      - 实时遥测确认陀螺仪健康（`imu_raw_gz = -0.023°/s`），返航微调不动与摆正偏慢主因系电池低电（`/PowerVoltage = 11.38 V` vs 满电 `12.60 V`）；
      - 富强镇两趟目标 `X = 1.805 m` 实停 `(1.818, -0.914)` / `(1.820, -0.928)`（稳态右偏 `+1.4 cm`），用户反馈需再往摄像头侧（`-X`）靠 `2.5 cm`，基站参数暂不动。
    - **本次仅改 [gm_comm_node.py](file:///home/kekeke/桌面/Git-ROS/wheeltec_ros2/src/my_app/my_app/gm_comm_node.py)（新 MD5：`f1548b6544488b22bd1e19251b0d3329`；其余代码、参数与地图均零改动）**：
      - `FUQIANG_BAY_ARM_CLEARANCE_BIAS: -0.020 → -0.045 m`、`FUQIANG_BAY_MIN_SIDE_SAFE: 0.151 → 0.130 m`（相对 5 cm 静态地图栅格边沿仍留 `1.4 cm`、相对实测摄像头边沿留 `~4~6 cm`，右侧机械臂净空扩大至 `+10.4 cm`）；当前 `db47b839` 走廊 `[1.65, 2.00]` 下自动算出 **`X = 1.780 m`**（预期实停 `1.785~1.795 m`）。
    - **验证与落盘**：
      - 离线单测 `test_v2924_suite.py` **8/8 全通** + `test_v2922_suite.py` **8/8 回归全通**；
      - 车端前置备份 `/home/wheeltec/backup_gm_comm_node_20261230_v2925.py`（MD5 `babbcfa5179b075e4855c36d59857fb1`）；`my_app` 1.85 s 编译完成，Docker 静态校验通过（`DOCKER_STATIC_VERIFY_V2926_OK`，实加载 `WHEELTEC.pgm` `db47b839` 实算 `X=1.780m`，三方 MD5 `f1548b6544488b22bd1e19251b0d3329`，`ZERO_ROS_NODES_RUNNING`，全程零动轮，已 `sync` 落盘，双黄金备份完好）。
    - **快速回滚至 `v2.9.25`**：
      `cp -a /home/wheeltec/backup_gm_comm_node_20261230_v2925.py /home/wheeltec/wheeltec_ros2/src/my_app/my_app/gm_comm_node.py && /home/wheeltec/build_my_app.sh && sync`

---

## 六、快速切换 / 回滚指令

### 切到推荐合并版（`bigmap-recommended`）测试
```bash
ssh wheeltec@192.168.5.200 'docker start ros2 >/dev/null && docker exec ros2 bash -lc "rm -rf /home/wheeltec/wheeltec_ros2/{src,build,install}/my_app"'
git -C /home/kekeke/桌面/Git-ROS archive bigmap-recommended -- wheeltec_ros2/src/my_app | ssh wheeltec@192.168.5.200 'tar -xf - --strip-components=2 -C /home/wheeltec/wheeltec_ros2/src'
ssh wheeltec@192.168.5.200 '/home/wheeltec/build_my_app.sh'
```

### 回滚到替换前的小图原版
```bash
ssh wheeltec@192.168.5.200 'docker start ros2 >/dev/null && docker exec ros2 bash -lc "rm -rf /home/wheeltec/wheeltec_ros2/{src,build,install}/my_app" && cp -a /home/wheeltec/backup_my_app_before_bigmap_replace_20261211 /home/wheeltec/wheeltec_ros2/src/my_app && /home/wheeltec/build_my_app.sh'
```
