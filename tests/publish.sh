#!/bin/sh
# 今回、署名して配るかどうかを決める（.github/workflows/release.yml の plan から使う）。
# 手で動かしたとき: dry を外したときだけ配る。push のとき: 配る物（RELEASE_PATHS）が変わったときだけ配る
set -eu
say() { echo "$2"; echo "publish=$1" >> "$GITHUB_OUTPUT"; echo "- $2" >> "$GITHUB_STEP_SUMMARY"; exit 0; }
if [ "$EVENT" = workflow_dispatch ]; then
  [ "$DRY" = false ] && say yes "手で動かしました。全部合格したら配ります"
  say no "試すだけです。署名も公開もしません"
fi
[ "$EVENT" = push ] || say no "push ではないので、配りません"
# 前の版が分からないときは、まちがって決めずに止める
git fetch -q --depth 1 origin "$BEFORE" || { echo "::error title=前の版が分かりません::$BEFORE を取れないので、配るか決められません。手で dry を外して動かしてください"; exit 1; }
c=$(git diff --name-only "$BEFORE" HEAD -- $RELEASE_PATHS)
if [ -z "$c" ]; then
  # 前に落ちた、または次の push に追いこされた変更が、配られないまま残っていないか
  r=$(git fetch -q --depth 1 origin release 2> /dev/null && git log -1 --format=%s FETCH_HEAD | sed -n 's/^build [0-9]* \([0-9a-f]\{40\}\)$/\1/p') || r=
  if [ -n "$r" ] && git fetch -q --depth 1 origin "$r" 2> /dev/null && ! git diff --quiet "$r" HEAD -- $RELEASE_PATHS; then
    echo "::warning title=まだ配っていない変更があります::最後に配った版のあとに、配る物が変わっています。配るには、このワークフローを手で、dry を外して動かしてください"; echo "- ⚠️ まだ配っていない変更があります" >> "$GITHUB_STEP_SUMMARY"
  fi
fi
[ -n "$c" ] || say no "配る物（$RELEASE_PATHS）は変わっていないので、試験だけします"
echo "$c"; say yes "配る物が変わったので、全部合格したら配ります"
