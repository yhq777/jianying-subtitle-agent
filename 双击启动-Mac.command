#!/bin/bash
set -eu
cd -- "$(dirname -- "$0")"
fail() {
  printf '\n%s\n' "$1" >&2
  if [ -t 0 ] && [ "$interactive" = 1 ]; then read -r -p '按回车关闭窗口。' _ || true; fi
  exit 1
}
interactive=0
if [ "$#" = 0 ]; then interactive=1; fi
case "$(/usr/bin/uname -m)" in
  arm64) key=mac-arm64; expected=36a3944fac60849b70a557f7b3ae6bbe71ffd8776a903b836e9517067de83f65; min=14 ;;
  x86_64) key=mac-x64; expected=67787e702e1deee0e5b718668371b122ae3df669298890c47a5a1b03874b1607; min=13 ;;
  *) fail '不支持这台 Mac 的处理器。' ;;
esac
version=$(/usr/bin/sw_vers -productVersion)
[ "${version%%.*}" -ge "$min" ] || fail "此版本需要 macOS $min 或更新版本。仍可用浏览器打开 review.html 校对。"
home="${SUBTITLE_STUDIO_HOME:-$HOME/Library/Application Support/SubtitleStudio}"
pack="launcher/python/$key.tar.gz"
base="$home/py-$key-${expected:0:12}"
exe="$base/python/bin/python3.12"
if [ ! -x "$exe" ] || [ ! -f "$base/.extracted" ]; then
  printf '正在校验并解压随包 Python，首次使用约需几秒钟…\n'
  [ -f "$pack" ] || fail '缺少随包 Python。请下载发布页的 subtitle-studio.zip 并完整解压，源码包不含运行环境。'
  hash=$(/usr/bin/shasum -a 256 "$pack") || fail '无法校验运行文件，请重新解压。'
  [ "${hash%% *}" = "$expected" ] || fail '运行文件校验失败，请重新下载完整的传媒版。'
  mkdir -p "$home" || fail '用户目录不可写，请联系技术同事。'
  tmp=$(/usr/bin/mktemp -d "$home/.extract.XXXXXXXX") || fail '无法建立临时目录，请核对空间。'
  /usr/bin/tar -xzf "$pack" -C "$tmp" || fail '解压失败，请检查磁盘空间。'
  [ -x "$tmp/python/bin/python3.12" ] || fail '未找到可运行的 Python。'
  touch "$tmp/.extracted"
  if [ -e "$base" ] && { [ ! -x "$exe" ] || [ ! -f "$base/.extracted" ]; }; then mv "$base" "$tmp.previous"; fi
  if [ ! -e "$base" ]; then mv "$tmp" "$base"; fi
fi
"$exe" -I -X utf8 -u launcher/app.py "$key" "$home" "$@" || fail '启动或操作未完成。请查看上方原因，修复后再次双击。'
