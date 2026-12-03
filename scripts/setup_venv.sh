#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Googol Lee
#
# 创建/更新项目的 .venv(已满足时直接跳过)。由 setup.sh 调用,也可单独运行
# (make ha-test 只需要它,不必下载 ESP-IDF 和 Matter SDK)。
#
# 用法:setup_venv.sh [--test]
#   不带参数:只安装项目脚本的依赖(scripts/requirements.txt),编译固件用这个。
#   --test:  再安装 HA 集成的测试依赖(很大),make ha-test 用这个。
set -euo pipefail

WITH_TEST=0
case "${1:-}" in
  "") ;;
  --test) WITH_TEST=1 ;;
  *) echo "用法:$0 [--test]"; exit 2 ;;
esac

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

# 项目自己的 Python 环境(脚本、HA 集成测试共用一个),不与 ESP-IDF / Pigweed 的 venv 混用。
# HA 2026.9 要求 Python >= 3.14.2,所以整个 .venv 都用 3.14
find_python() {
  local c
  for c in python3.14 /opt/homebrew/bin/python3.14 /usr/local/bin/python3.14 python3; do
    if command -v "$c" >/dev/null 2>&1 \
       && "$c" -c 'import sys; sys.exit(sys.version_info < (3, 14, 2))' 2>/dev/null; then
      command -v "$c"; return 0
    fi
  done
  return 1
}

VENV_OK=0
if [ -x "$ROOT/.venv/bin/python" ] \
   && "$ROOT/.venv/bin/python" -c 'import sys; sys.exit(sys.version_info < (3, 14, 2))' 2>/dev/null; then
  VENV_OK=1
fi
if [ "$VENV_OK" = 0 ]; then
  PYBIN="$(find_python)" || { echo "错误:需要 Python >= 3.14.2(brew install python@3.14)"; exit 1; }
  echo "创建 .venv(用 $PYBIN)"
  rm -rf "$ROOT/.venv"
  "$PYBIN" -m venv "$ROOT/.venv"
fi

# 依赖文件没变就跳过 pip。两组依赖各记一个戳,装过测试依赖后,不带 --test 再运行也不会卸载它们
install_reqs() {
  local name="$1" file="$2"
  local stamp="$ROOT/.venv/.requirements-$name.stamp"
  local h
  h="$(shasum < "$file" | cut -d' ' -f1)"
  if [ "$h" != "$(cat "$stamp" 2>/dev/null)" ]; then
    echo "安装 Python 依赖($name) ..."
    "$ROOT/.venv/bin/pip" install -q -r "$file"
    echo "$h" > "$stamp"
  fi
}

install_reqs scripts "$ROOT/scripts/requirements.txt"
if [ "$WITH_TEST" = 1 ]; then
  install_reqs ha-test "$ROOT/homeassistant/requirements-ha-test.txt"
fi
