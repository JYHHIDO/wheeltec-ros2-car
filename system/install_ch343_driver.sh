#!/usr/bin/env bash
set -euo pipefail

# 在宿主机编译并安装 CH343 USB 串口内核驱动（生成 /dev/ttyCH343USB* 设备节点）
if [ "$(id -u)" -ne 0 ]; then
  echo "请使用 sudo 运行此脚本：sudo $0"
  exit 1
fi

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
DRV_DIR="$(cd "${SCRIPT_DIR}/../drivers/ch343ser_linux-main/driver" && pwd)"

echo "[INFO] 检查内核头文件..."
if [ ! -d "/lib/modules/$(uname -r)/build" ]; then
  echo "[WARN] 未找到 /lib/modules/$(uname -r)/build，尝试安装内核头文件..."
  apt-get update && apt-get install -y linux-headers-"$(uname -r)" || apt-get install -y raspberrypi-kernel-headers
fi

cd "${DRV_DIR}"
make clean || true
make
make load || true
make install

echo "[OK] CH343 驱动安装完成。当前加载状态："
lsmod | grep ch343 || echo "[WARN] 请重新插拔串口设备或重启系统以加载 ch343 模块。"
