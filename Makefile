PY ?= .venv/bin/python
CONFIG ?= configs/pi_stream640_live.yaml

.PHONY: help test day1 service service-bg service-stop motor-probe drive-dry

help:
	@echo "make test     运行全部 Pi 侧测试（tests/ 下所有用例；少量按环境跳过）"
	@echo "make day1     第一天时间戳基线（无相机时 synthetic）"
	@echo "make service  启动采集/同步/推流服务（默认 configs/pi_stream640_live.yaml；CONFIG=configs/pi.yaml 可跑最短链路）"
	@echo "make service-bg 后台启动 Pi 服务（scripts/start_service.sh）"
	@echo "make service-stop 停止后台 Pi 服务（scripts/stop_service.sh）"
	@echo "make motor-probe AT8236 安全探针（默认 dry-run；真实输出需 enable_motors:true + --backend lgpio --enable）"
	@echo "make drive-dry   ZMQ→AT8236 dry-run 接收端（默认 tcp://127.0.0.1:5560）"

test:
	$(PY) -m unittest discover -s tests -t . -v

day1:
	$(PY) -m pi.tools.timestamp_baseline --frames 100 --out runs/day1_raw.json

service:
	$(PY) -m pi.service --config $(CONFIG)

service-bg:
	bash scripts/start_service.sh

service-stop:
	bash scripts/stop_service.sh

motor-probe:
	$(PY) -m pi.tools.motor_probe --config configs/drive/motor_at8236.yaml

drive-dry:
	$(PY) -m pi.tools.cmd_vel_drive --config configs/drive/motor_at8236.yaml --backend dry
