# IP串口发送器使用流程

## 安装步骤

### 第一步：放置文件
将 ip_serial_sender.c 放到 /home/wheeltec/ 目录
将 ip_serial_sender.service 放到 /etc/systemd/system/ 目录
sudo cp ip_serial_sender.service  /etc/systemd/system/
### 第二步：编译程序
```bash
cd /home/wheeltec/
gcc -o ip_serial_sender ip_serial_sender.c
chmod +x ip_serial_sender
```

### 第三步：重载systemd配置
```bash
sudo systemctl daemon-reload
```

### 第四步：启用开机自启
```bash
sudo systemctl enable ip_serial_sender.service
```

### 第五步：启动服务
```bash
sudo systemctl start ip_serial_sender.service
```

### 第六步：检查服务状态
```bash
sudo systemctl status ip_serial_sender.service
```
应显示 active (running)
如：
wheeltec@wheeltec:~/Orin_NX_AP_STA$ sudo systemctl status ip_serial_sender.service
● ip_serial_sender.service - IP Serial Sender
     Loaded: loaded (/etc/systemd/system/ip_serial_sender.service; enabled; vendor preset: enabled)
     Active: activating (auto-restart) (Result: exit-code) since Wed 2025-12-17 15:57:26 CST; 4s ago
    Process: 22448 ExecStart=/home/wheeltec/ip_serial_sender (code=exited, status=203/EXEC)
   Main PID: 22448 (code=exited, status=203/EXEC)
        CPU: 4ms
