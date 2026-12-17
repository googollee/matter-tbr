# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Googol Lee
#
# 运行 make help 查看所有命令。
#

SHELL := /bin/bash

ROOT      := $(CURDIR)
IDF_DIR   := $(ROOT)/.deps/esp-idf
MATTER    := $(ROOT)/.deps/connectedhomeip
RCP_DIR   := $(IDF_DIR)/examples/openthread/ot_rcp
FW_DIR    := $(ROOT)/firmware
PY        := $(ROOT)/.venv/bin/python
OUT       := $(ROOT)/out

# 必须先 source ESP-IDF,再 source Matter 环境,顺序不能反
IDF_ENV    := . $(IDF_DIR)/export.sh >/dev/null
# activate.sh 里用相对路径检查子模块(git submodule status third_party/...),
# 必须在 SDK 目录里 source,否则会打印三行 "pathspec ... did not match";
# 后面的命令都会再 cd 到 $(FW_DIR)
MATTER_ENV := cd $(MATTER) && . scripts/activate.sh >/dev/null

# 这两个文件决定 sdkconfig 的内容;IDF 只在 sdkconfig 不存在时才应用 defaults,
# 所以它们变了就要删掉旧的 sdkconfig 重新生成
CONFIG_INPUTS := $(FW_DIR)/sdkconfig.defaults $(FW_DIR)/sdkconfig.device
STAMP         := $(FW_DIR)/.sdkconfig.stamp

FW_TEST_BUILD := $(OUT)/fw-test
COMPONENT_SRC := $(ROOT)/homeassistant/custom_components/thread_br

ENC_SRC  := $(ROOT)/enclosure/enclosure.scad
ENC_OUT  := $(OUT)/enclosure
OPENSCAD ?= openscad

.DEFAULT_GOAL := build

.PHONY: help build deps venv venv-test config rcp firmware flash flash-factory clean component ha-test fw-test enclosure board board-sim

help: ## 列出所有命令
	@awk 'BEGIN {FS = ":.*## "} /^[a-zA-Z_-]+:.*## / {printf "  make %-14s %s\n", $$1, $$2}' $(MAKEFILE_LIST)
	@echo
	@echo "  变量: PORT=/dev/cu.usbmodemXXXX (flash 系列)  ARGS=\"pytest 参数\" (ha-test)"

build: firmware ## 准备依赖、生成配对数据并编译完整固件(RCP + 主固件)

# 准备依赖:下载官方依赖和建 .venv -> Matter bootstrap(仅缺失时) -> Apple Silicon 修复
# 三步都可重复执行,已就绪时会自动跳过
deps: ## 只准备依赖(SDK、bootstrap、Mac 修复、.venv)
	$(ROOT)/scripts/setup.sh
	@test -d $(MATTER)/.environment/cipd || { \
	  echo "运行 Matter bootstrap ..."; \
	  cd $(MATTER) && source scripts/bootstrap.sh -p all,esp32; }
	$(ROOT)/scripts/fix_on_mac.sh

# 只准备项目 .venv(Python >= 3.14.2,只含项目脚本的依赖),已就绪时跳过
venv: ## 只准备 .venv(Python >= 3.14.2,不含 HA 测试依赖)
	$(ROOT)/scripts/setup_venv.sh

# 在 .venv 里再装 HA 集成的测试依赖(很大)
venv-test: ## 准备 .venv 并安装 HA 测试依赖
	$(ROOT)/scripts/setup_venv.sh --test

# 根据 config/ 生成 out/factory_partition.bin 和 firmware/sdkconfig.device
config: deps ## 根据 config/ 生成 factory 分区镜像和 sdkconfig 片段
	$(PY) $(ROOT)/scripts/gen_commissioning.py

# ESP32-H2 的 802.15.4 RCP 固件
rcp: deps ## 只编译 ESP32-H2 的 RCP 固件
	$(IDF_ENV) && cd $(RCP_DIR) \
	  && { test -f sdkconfig || idf.py set-target esp32h2; } \
	  && idf.py build

# ESP32-S3 主固件,会自动检测并打包上一步的 RCP
firmware: rcp config ## 编译 ESP32-S3 主固件(同 build)
	@new=$$(cat $(CONFIG_INPUTS) | shasum | cut -d' ' -f1); \
	if [ "$$new" != "$$(cat $(STAMP) 2>/dev/null)" ]; then \
	  echo "sdkconfig.defaults 或 config/ 有变化,重新生成 sdkconfig"; \
	  rm -f $(FW_DIR)/sdkconfig; \
	fi; \
	$(IDF_ENV) && $(MATTER_ENV) && cd $(FW_DIR) \
	  && { test -f sdkconfig || idf.py set-target esp32s3; } \
	  && idf.py build \
	  && echo "$$new" > $(STAMP)

# 以下两个目标需要 PORT,macOS 下用 ls /dev/cu.usbmodem* 确认(接 S3 口)
flash: firmware flash-factory-check ## 烧录主固件和 factory 分区(需要 PORT)
	$(IDF_ENV) && $(MATTER_ENV) && cd $(FW_DIR) && idf.py -p $(PORT) flash
	$(MAKE) flash-factory PORT=$(PORT)

flash-factory: flash-factory-check config ## 只烧录 factory 分区(需要 PORT)
	$(IDF_ENV) && python $(IDF_DIR)/components/partition_table/parttool.py -p $(PORT) \
	  write_partition --partition-name fctry --input $(OUT)/factory_partition.bin

.PHONY: flash-factory-check
flash-factory-check:
	@test -n "$(PORT)" || { echo "请指定串口,例如 make flash PORT=/dev/cu.usbmodemXXXX"; exit 1; }

clean: ## 清除编译产物和 out/(不动 .deps/ 和 .venv/)
	rm -rf $(FW_DIR)/build $(FW_DIR)/managed_components \
	       $(FW_DIR)/sdkconfig $(FW_DIR)/sdkconfig.old \
	       $(FW_DIR)/sdkconfig.device $(STAMP) $(OUT)
	rm -rf $(RCP_DIR)/build $(RCP_DIR)/managed_components \
	       $(RCP_DIR)/sdkconfig $(RCP_DIR)/sdkconfig.old

# HA 集成是纯 Python,没有编译步骤:检查语法和 JSON,再打包成可直接复制到
# HA 配置目录 custom_components/ 下的目录和 zip(不含 __pycache__)
component: venv ## 检查并打包 HA 集成到 out/thread_br/ 和 .zip
	$(PY) -c "import ast, json, pathlib; src = pathlib.Path('$(COMPONENT_SRC)'); \
	  [ast.parse(f.read_text(), str(f)) for f in src.rglob('*.py')]; \
	  [json.loads(f.read_text()) for f in src.rglob('*.json')]"
	rm -rf $(OUT)/thread_br $(OUT)/thread_br.zip
	mkdir -p $(OUT)
	rsync -a --exclude '__pycache__' --exclude '*.pyc' $(COMPONENT_SRC)/ $(OUT)/thread_br/
	cd $(OUT) && zip -qr thread_br.zip thread_br
	@echo "已生成 $(OUT)/thread_br/ 和 $(OUT)/thread_br.zip;复制到 HA 的 custom_components/ 后重启 HA"

# 外壳:把 config/ 里的配对信息(含 device.local.yaml 的覆盖)用 -D 传给 OpenSCAD,
# 渲染两个零件到 out/enclosure/。不需要 SDK,需要 OpenSCAD。
enclosure: venv ## 用 config/ 的配对码渲染外壳(base.stl、lid.stl)到 out/enclosure/
	@command -v $(OPENSCAD) >/dev/null || { echo "找不到 OpenSCAD(brew install openscad,或 make enclosure OPENSCAD=路径)"; exit 1; }
	@mkdir -p $(ENC_OUT)
	defs=$$($(PY) $(ROOT)/scripts/gen_enclosure_data.py --defines) || exit 1; \
	for p in base lid; do \
	  $(OPENSCAD) -o $(ENC_OUT)/$$p.stl $$defs -D "part=\"$$p\"" $(ENC_SRC) 2>$(ENC_OUT)/$$p.log \
	    || { cat $(ENC_OUT)/$$p.log; exit 1; }; \
	done
	$(PY) $(ROOT)/scripts/gen_enclosure_data.py --verify $(ENC_OUT)/base.log
	@echo "已生成 $(ENC_OUT)/base.stl 和 lid.stl"

# 墨水屏插板:生成 KiCad 工程、跑 DRC、导出嘉立创下单文件到 out/board/。
# 需要 kicad-cli(KiCad 9 以上),不需要 SDK。第一次自动布线要 1-10 分钟,结果缓存在 out/board/route.cache
board: venv ## 生成墨水屏插板的 KiCad 工程和嘉立创下单文件到 out/board/(需要 kicad-cli)
	@command -v kicad-cli >/dev/null || { echo "找不到 kicad-cli(安装 KiCad 9 以上)"; exit 1; }
	PY=$(PY) $(ROOT)/board/build.sh

# 重新生成板子,再用最新的板子跑升压电路仿真并按 board/sim/params.toml 的判据检查,结果在 out/board/sim/。
# 需要 kicad-cli 和 ngspice;先跑 board/sim 的单元测试(不需要这两个工具)
board-sim: board ## 重新生成板子并仿真升压电路,按判据检查(需要 kicad-cli、ngspice)
	@command -v ngspice >/dev/null || { echo "找不到 ngspice(macOS: brew install ngspice)"; exit 1; }
	$(PY) -m unittest discover -s $(ROOT)/board/sim -p 'test_*.py'
	$(PY) $(ROOT)/board/sim/run.py $(OUT)/board/epaper.kicad_pcb $(OUT)/board/sim

ha-test: venv-test ## 跑 HA 集成的全部测试(ARGS 传给 pytest)
	$(PY) -m pytest homeassistant/tests -o asyncio_mode=auto $(ARGS)

fw-test: ## 固件逻辑的主机端单元测试(不需要 ESP-IDF)
	@mkdir -p $(FW_TEST_BUILD)
	$(CXX) -std=c++17 -Wall -Wextra -Werror -o $(FW_TEST_BUILD)/button_logic_test $(FW_DIR)/test/button_logic_test.cpp
	$(FW_TEST_BUILD)/button_logic_test
	$(CC) -c -O1 -o $(FW_TEST_BUILD)/qrcodegen.o $(FW_DIR)/main/qrcodegen/qrcodegen.c
	$(CXX) -std=c++17 -Wall -Wextra -Werror -o $(FW_TEST_BUILD)/display_test $(FW_DIR)/test/display_test.cpp $(FW_TEST_BUILD)/qrcodegen.o
	$(FW_TEST_BUILD)/display_test
