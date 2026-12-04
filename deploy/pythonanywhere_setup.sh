#!/usr/bin/env bash
# WishWell - PythonAnywhere 免费版一键部署
#
# 在 PythonAnywhere 的 Bash console 里运行：
#   git clone https://github.com/feifeigongzhu123/wishwell.git ~/wishwell
#   bash ~/wishwell/deploy/pythonanywhere_setup.sh
#
# 说明：
# - 免费版有 512MB 磁盘、100 CPU 秒/天、1 个 web worker，适合小规模试用。
# - ASGI/FastAPI 在 PythonAnywhere 属于实验性支持；如果创建失败，请把报错发给我。
# - 数据保存在 ~/wishwell-data，重新部署不会清空。
set -euo pipefail

REPO="${WISHWELL_REPO_DIR:-$HOME/wishwell}"
VENV="${WISHWELL_VENV:-$HOME/wishwell-venv}"
DATA="${WISHWELL_DATA:-$HOME/wishwell-data}"
DOMAIN="${PA_DOMAIN:-${USER}.pythonanywhere.com}"

echo "== WishWell PythonAnywhere 部署 =="
echo "仓库: $REPO"
echo "虚拟环境: $VENV"
echo "数据目录: $DATA"
echo "域名: $DOMAIN"
echo

if [ ! -d "$REPO/.git" ]; then
  echo "[1/5] 克隆仓库..."
  git clone https://github.com/feifeigongzhu123/wishwell.git "$REPO"
else
  echo "[1/5] 更新仓库..."
  git -C "$REPO" pull --ff-only
fi

PY="python3.10"
if ! command -v "$PY" >/dev/null 2>&1; then
  PY="python3"
fi
if [ ! -x "$VENV/bin/python" ]; then
  echo "[2/5] 创建虚拟环境（$PY）..."
  "$PY" -m venv "$VENV"
else
  echo "[2/5] 虚拟环境已存在"
fi

echo "[3/5] 安装依赖..."
"$VENV/bin/pip" install --upgrade pip >/dev/null
"$VENV/bin/pip" install -r "$REPO/requirements.txt"

echo "[4/5] 准备数据目录..."
mkdir -p "$DATA"
chmod 700 "$DATA"

echo "[5/5] 配置 PythonAnywhere ASGI 站点..."
python3 -m pip install --user --upgrade pythonanywhere >/dev/null 2>&1 || true
export PATH="$HOME/.local/bin:$PATH"

if ! command -v pa >/dev/null 2>&1; then
  echo
  echo "未找到 pa 命令。请先在 PythonAnywhere 的 Account 页面生成 API token，"
  echo "然后重新运行本脚本。"
  exit 1
fi

if ! pa website create \
  --domain "$DOMAIN" \
  --command "/bin/bash $REPO/deploy/pa_start.sh"; then
  echo
  echo "创建站点失败，尝试重载已有站点..."
  pa website reload --domain "$DOMAIN"
fi

echo
echo "部署完成。首次打开会生成数据库、加密密钥和管理令牌。"
echo "许愿池: https://$DOMAIN/"
echo "管理后台: https://$DOMAIN/admin"
echo "管理令牌: cat $DATA/admin-token.txt"
