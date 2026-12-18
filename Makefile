PY ?= .venv/bin/python
CONFIG ?= configs/pi_stream640_live.yaml

.PHONY: help test day1 service

help:
	@echo "make test     运行全部 Pi 侧测试（tests/ 下所有用例；少量按环境跳过）"
	@echo "make day1     第一天时间戳基线（无相机时 synthetic）"
	@echo "make service  启动采集/同步/推流服务（默认 configs/pi_stream640_live.yaml；CONFIG=configs/pi.yaml 可跑最短链路）"

test:
	$(PY) -m unittest discover -s tests -t . -v

day1:
	$(PY) -m pi.tools.timestamp_baseline --frames 100 --out runs/day1_raw.json

service:
	$(PY) -m pi.service --config $(CONFIG)
