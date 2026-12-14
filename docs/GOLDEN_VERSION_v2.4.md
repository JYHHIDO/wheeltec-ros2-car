# ⭐ 黄金验收版本档案：v2.4-GOLDEN-bigmap-verified (2026-12-14)

本版本经实车连续 3 段闭环验收通过（`P → 石桥村 → P → 石桥村`），可作为后续拓展青山村、新点位或二次调优的**最高优先级稳定回滚基线**。

## 1. 实车验收表现（2026-12-14 11:33 ~ 11:40）
- **去程 1（石桥村 `1.67, -0.98`）**：24.4s `SUCCEEDED` + 语音播报，零擦碰、不推障碍物
- **返航（基站 `P 0.00, 0.00`）**：**18.0s** `SUCCEEDED`，实际 `(0.078, 0.007)`，距离误差 **7.9 cm**、航向误差 **0.3°**
- **去程 2（石桥村 `1.67, -0.98`）**：~20s 再次精准入位并语音播报
- **系统稳定性**：3 段连跑 `Failed to make progress = 0`、`Control loop missed = 5`、`设备离线 = 0`

## 2. 逐字节校验清单 (MD5)
| 文件 | MD5 | 关键配置说明 |
|---|---|---|
| `wheeltec_ros2/src/my_app/my_app/gm_comm_node.py` | `76424e9b41d42c9d028a4e8a52ab70e6` | `bigmap-recommended`（2.5×2.5 大图、1Hz 日志节流、2Hz 心跳、自动重试、TF 故障监控） |
| `wheeltec_ros2/src/wheeltec_robot_nav2/param/wheeltec_params/param_mini_mec.yaml` | `8bc960418d87bc66a189655c50b346fa` | 纯 `DiffDrive` + 8Hz/`0.125s`/`batch_size=800` + `obstacle_min_range: 0.15` + `near_goal_distance: 0.28` + `xy/yaw=0.12/0.20` + costmap `transform_tolerance: 0.3` |
| `wheeltec_ros2/src/turn_on_wheeltec_robot/config/wheeltec_param.yaml` | `ad1964428c0b92599a48ffe9d378b769` | `x10` 车尾 4 窄扇区自遮挡屏蔽 `[12900..13900, 15600..17100, 18000..18800, 21300..22200]`（共 42°，保留 88.4% 视野） |
| `wheeltec_ros2/src/wheeltec_robot_nav2/map/WHEELTEC.pgm` | `b4f6317943bea9d81b7b82e139ee1d89` | 2026-12-14 11:33 验收地图 |

## 3. 快速恢复方式
- **小车本机一键恢复**：
  ```bash
  ssh wheeltec@192.168.5.200 "/home/wheeltec/GOLDEN_BACKUP_20261214_bigmap_v24_verified/RESTORE_GOLDEN.sh"
  ```
- **从 Git 标签检出**：
  ```bash
  git checkout v2.4-GOLDEN-bigmap-verified
  ```
