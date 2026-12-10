#!/usr/bin/env bash
set -euo pipefail

# 在宿主机（如树莓派 5 / Linux）一键部署小车 udev 串口与摄像头设备规则
if [ "$(id -u)" -ne 0 ]; then
  echo "请使用 sudo 运行此脚本：sudo $0"
  exit 1
fi

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
UDEV_SRC="${SCRIPT_DIR}/udev"
UDEV_DST="/etc/udev/rules.d"

cp -v "${UDEV_SRC}"/*.rules "${UDEV_DST}/"
udevadm control --reload-rules
udevadm trigger

echo ""
echo "[OK] udev 规则已部署并生效。当前匹配到的设备软链接："
ls -la /dev/wheeltec* 2>/dev/null || echo "  (未检测到已连接的 wheeltec USB 设备)"
echo ""
echo "提示：如更换了新的 STM32 底盘控制板，CH343 序列号会变化，请运行："
echo "  udevadm info -a -n /dev/ttyCH343USB0 | grep -m1 '{serial}'"
echo "然后更新 /etc/udev/rules.d/wheeltec_controller_*.rules 中的 ATTRS{serial} 值。"
