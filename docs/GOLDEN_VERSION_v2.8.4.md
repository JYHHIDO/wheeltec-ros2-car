# ⭐ 黄金验收版本档案：v2.8.4-GOLDEN-bigmap-verified (2026-12-15)

本版本经实车 **15 分钟连续 16 趟全闭环长跑验收**（覆盖 `P ↔ 石桥村 ↔ 青山村` 全点位倒车入库 + 返航动态封桥绕道变道 + 激光微退自救 + 车尾/右侧双激光防撞），**100% 完成且零盲冲、零漏识、零碰撞**，现作为 2.5m × 2.5m 大图系统的**最新最高优先级黄金稳定基线**（旧 `v2.4-GOLDEN-bigmap-verified` 基线同步完整保留不动）。

## 1. 实车验收表现（2026-12-15 16:55 ~ 17:10，`gm_20261215_165506.log`）
- **石桥村（6 趟，开阔掉头 `+90°` 倒车入库）**：平均误差 **`2.02 cm`**（最好 **0.5 cm** / 最差 3.3 cm），朝向 **`+87.5° ~ +91.0°`**，最快 **21.4s**；
- **青山村（3 趟，开阔掉头 `-90°` 倒车入库）**：平均误差 **`4.80 cm`**（最好 **3.9 cm** / 最差 5.6 cm），朝向 **`-86.4° ~ -93.8°`**，平均耗时 **22.7s**；
- **返航回基站 `P`（6 趟，偏左开阔点 `(0.40, +0.08)` 掉头朝前 `0°` 直线倒车回库）**：平均误差 **`3.37 cm`**（最好 **0.6 cm**），正常朝向 **`+0.7° ~ +2.2°`**，最快 **22.9s**；第 10 趟右侧 `2.5 cm` 激光防撞精准刹停护驾防蹭传送带；
- **系统鲁棒性**：全程 `ClearLocalCostmap = 0`，村落点击命中率 **`100%`**（`POINT_RADIUS = 0.20 m`），`v2.8.3` 激光微退脱困 2 次实战触发 **`2/2 = 100%`** 自救成功；同期上午测试还验证了返航封桥 `1.40m → 3.70m` 动态改走横桥一次零重试回库。

## 2. 核心架构特性总览
1. **Nav2 防盲冲安全行为树 (`v2.6`)**：自定义 `navigate_to_pose_safe_no_local_clear.xml` 彻底禁止 `ClearLocalCostmap`（消除推飞轻质白栏杆），保留 1 Hz 全局重规划与 `ClearGlobalCostmap`（支持返航临时障动态变道），配置 `ClearGlobalCostmap → Wait(1s) → BackUp(0.15m @ 0.08m/s)`；
2. **全点位开阔掉头 + 分段阻尼倒车入库 (`v2.8 ~ v2.8.4`)**：
   - 石桥村（车头朝外 `+90°`）、青山村（车头朝外 `-90°`）、基站 `P`（车头朝前 `0°`）全部先顺向开进开阔预瞄点，进 12 cm（基站强制 `y ≥ +0.04 & x ≥ 0.32` 远离传送带）后由 `gm_comm_node` 接管 AMCL 校准原地掉头 + 分段阻尼直线倒车（停机阈值 1.0 cm）+ 实时激光车尾 6 cm / 基站右侧 2.5 cm 双防撞；
3. **贴角死锁重试前激光微退脱困 (`v2.8.3`)**：平时正常行驶 0 干预 / 0 CPU 开销，仅在 Nav2 报 `TaskResult.FAILED` 时按实时 `/scan` 净空平稳微退 6~12 cm 拉开贴墙车角并等 `local_costmap` 刷新后自动重发；
4. **运维防呆 (`v2.7.1`)**：`run_nav2_logged.sh` 启动前自动清理建图残留的底盘/IMU/EKF/雷达/TF 进程，配合 `clean_ros.sh` 杜绝双 IMU 漂移与地图重影。

## 3. 逐字节校验清单 (MD5)
| 文件 | MD5 | 关键配置说明 |
|---|---|---|
| `wheeltec_ros2/src/my_app/my_app/gm_comm_node.py` | `f08f9b586be4a4181159fdbf99e2e733` | `v2.8.4`：全点位顺向预瞄倒车入库、`POINT_RADIUS=0.20`、`y≥+0.04` 返航门槛、分段阻尼倒车、车尾/右侧双激光防撞、重试前激光微退脱困 |
| `wheeltec_ros2/src/wheeltec_robot_nav2/param/wheeltec_params/param_mini_mec.yaml` | `5efb43751e6e55fc42ae02dd1011e6ab` | 纯 `DiffDrive` + 8Hz/`batch_size=800` + `collision_margin_distance=0.06` / `critical_weight=50` + `behavior_server(odom_combined)` + `global_costmap` `0.15/15.0` |
| `wheeltec_ros2/src/wheeltec_robot_nav2/param/wheeltec_params/navigate_to_pose_safe_no_local_clear.xml` | `197117f90ed627f35f9c8a588b90ad6c` | 防盲冲安全行为树（禁清局部代价地图 + 1 Hz 全局动态重规划） |
| `wheeltec_ros2/src/turn_on_wheeltec_robot/config/wheeltec_param.yaml` | `ad1964428c0b92599a48ffe9d378b769` | `x10` 车尾 4 窄扇区自遮挡屏蔽（共 42°，保留 88.4% 视野） |
| `wheeltec_ros2/src/wheeltec_robot_nav2/map/WHEELTEC.pgm` | `bc1d928837ba638c2a2afb3a7828efab` | 2026-12-15 09:35 干净验收地图（斜桥中段净空 28.5cm、P 预瞄 45.3cm） |
| `wheeltec_ros2/src/wheeltec_robot_nav2/map/WHEELTEC.yaml` | `bd782123a8cdd3023da5bd122fe895b6` | 地图元数据（5cm 分辨率） |
| `scripts/run_nav2_logged.sh` | `eac49d6d7785d52541c7990a5cb03237` | 带全量建图残留进程自动清理的 Nav2 日志启动脚本 |
| `scripts/run_gm_logged.sh` | `0cc3ff8bbe33d57de2192c0023f8aa5e` | GM 通信节点日志启动脚本 |
| `scripts/clean_ros.sh` | `9e325fd3afd0cae60bd648d56c7d9803` | 建图前一键清残留脚本 |

## 4. 三重独立归档位置与一键恢复方式
1. **小车本机独立备份（一键恢复含编译与软链）**：
   ```bash
   ssh wheeltec@192.168.5.200 "/home/wheeltec/GOLDEN_BACKUP_20261215_bigmap_v284_verified/RESTORE_GOLDEN.sh"
   ```
2. **本机电脑永久归档**：
   `/home/kekeke/桌面/大图小车/黄金版本备份_v2.8.4_20261215/`（含解压快照、`.tar.gz` 压缩包、`黄金地图_20261215_0935.png` 及 16 趟验收日志）
3. **GitHub 黄金里程碑标签**：
   ```bash
   git checkout v2.8.4-GOLDEN-bigmap-verified
   ```
