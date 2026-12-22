#!/bin/zsh
# cmd-guards.sh — PreToolUse(Bash) structural guards for CLAUDE.md red lines
#   Guard 1: ssh must carry ConnectTimeout AND ServerAliveInterval; known-host concurrency <= 6
#   Guard 2: no full-tree `go test ./...` (verify skill tiering red line)
#   Guard 3: git push / gh pr create require pre-submit-review marker
#            (.git/presubmit-ok content == current HEAD sha)
#   Guard 4: tmux kill-server / kill-session must name a server other than the user's main one
#   Guard 5: a prod DB client must not be fed a .sql file (use a quoted heredoc instead)
# NOTE: never pipe via `echo` — zsh builtin echo interprets backslashes and corrupts
# JSON/commands containing \" (fail-open class found 2026-07-21). Use printf '%s\n'.

INPUT=$(cat) || exit 0
COMMAND=$(printf '%s' "$INPUT" | jq -r '.tool_input.command // empty' 2>/dev/null) || exit 0
[ -z "$COMMAND" ] && exit 0

deny() {
  printf '{"hookSpecificOutput":{"hookEventName":"PreToolUse","permissionDecision":"deny","permissionDecisionReason":"%s"}}\n' "$1"
  exit 0
}

# ── Guard 1: SSH hygiene (red line: timeouts mandatory, per-host concurrency <= 6) ──
if printf '%s\n' "$COMMAND" | grep -qE '(^|[;&|[:space:]])ssh[[:space:]]'; then
  if ! printf '%s\n' "$COMMAND" | grep -q 'ConnectTimeout' \
     || ! printf '%s\n' "$COMMAND" | grep -q 'ServerAliveInterval'; then
    deny "❌ SSH 必带超时参数（红线）。请改为: ssh -o ConnectTimeout=10 -o ServerAliveInterval=5 ..."
  fi
  for host in 8.219.202.238 8.222.139.116 47.84.22.38 api.ordo.global tapi.ordo.global ordo-refresh; do
    if printf '%s\n' "$COMMAND" | grep -qF "$host"; then
      N=$(pgrep -f "ssh.*$host" | wc -l | tr -d ' ')
      if [ "$N" -ge 6 ]; then
        deny "❌ host $host 已有 $N 个 ssh 连接（红线 ≤6）。先清残留: ps aux | grep ssh 后 kill"
      fi
    fi
  done
fi

# ── Guard 2: full-tree go test ban (fixed-string match also catches quoted forms) ──
if printf '%s\n' "$COMMAND" | grep -qE '\bgo[[:space:]]+test\b' \
   && printf '%s\n' "$COMMAND" | grep -qF './...' \
   && ! printf '%s\n' "$COMMAND" | grep -qE '^[[:space:]]*FULLTEST=1[[:space:]]'; then
  deny "❌ 禁止全量 go test ./...（验证分级红线）。按 verify skill 档位跑针对性测试；重型场景确需全量且经用户授权: 命令以 FULLTEST=1 前缀开头。"
fi

# ── Guard 5: a prod DB client must not be fed a .sql file (2026-11-04) ──
# ordo_ai's project hook db-guard.sh cannot read a .sql file's contents, so it answers `ask`
# for any .sql file piped / redirected / sourced into a prod DB client — and `ask` prompts even
# in bypass mode (13 of 27 Bash prompts 10-20..11-04). Deny here first (deny > ask), so the agent
# rewrites to a quoted heredoc, whose SQL db-guard can see: reads pass, writes still ask.
# Detection mirrors ordo_ai/.claude/hooks/db-guard.sh: the command is flattened to one line
# (continuations and newlines -> space); prod = writable RDS instance id, or jump-host IP
# anywhere, or ssh alias ordoai / data-center in target position; plus a DB client token; plus
# db-guard's "visible file execution" patterns. One deliberate difference: a .sql file written
# by a quoted heredoc in the same command passes db-guard but is denied here (rule: no .sql
# files for prod SQL). Not covered, db-guard misses them too: a .sql path held in a variable,
# compressed dumps. Escape hatch, only after the user approved running that file (e.g. a
# migration): command prefix SQLFILE_OK=1 — db-guard then still asks as before.
G5_CMD=${${COMMAND//$'\\\n'/ }//$'\n'/ }
G5_PROD_RE='rm-t4ni20gy35mupqlkx|rm-t4nj2b7krsynud7p0|8\.219\.202\.238|8\.222\.139\.116|ssh([[:space:]]+-[^[:space:]]+([[:space:]]+[^[:space:]-][^[:space:]]*)?)*[[:space:]]+([a-z0-9._-]+@)?(ordoai|data-center)([[:space:]";]|$)'
G5_CLIENT_RE="(^|[;&|[:space:]\"'/(\`])(mysqladmin|mysqlsh|mysqlimport|mariadb-admin|mariadb-import|mariadb|mysql)([[:space:];&|\"']|\$)"
G5_FEED_RE="<[[:space:]]*[^<>;&|]*\\.sql|\\.sql['\"]?[[:space:]]*\\||(source|\\\\\\.)[[:space:]]+[^;&|]*\\.sql"
if printf '%s\n' "$G5_CMD" | grep -qiE "$G5_PROD_RE" \
   && printf '%s\n' "$G5_CMD" | grep -qiE "$G5_CLIENT_RE" \
   && printf '%s\n' "$G5_CMD" | grep -qiE "$G5_FEED_RE" \
   && ! printf '%s\n' "$COMMAND" | grep -qE '^[[:space:]]*SQLFILE_OK=1[[:space:]]'; then
  deny "❌ 查生产库不要把 .sql 文件传给 mysql：ordo_ai 的 db-guard 看不到文件内容，会弹窗打断用户。改成同一条命令里用引号 heredoc 直传 SQL：ssh -o ConnectTimeout=10 -o ServerAliveInterval=5 <生产机> 'mysql …' <<'SQL' … SQL；读本地 .sql 文件和查生产分成两条命令。只有用户在对话里明确同意执行某个 .sql 文件（如迁移）时，才在命令开头加 SQLFILE_OK=1，db-guard 仍会弹窗确认。"
fi

# ── Guard 4: tmux kill-server / kill-session must name a non-main server (incident 2026-10-15) ──
# Placed before Guard 3, whose PRESUBMIT_SKIP path exits early.
# Span = standalone `tmux` .. standalone `kill-ser` / `kill-ses` within one shell segment; also matches
# ["tmux", "kill-server"]. Both must be whole words, so names like 10-15-tmux-kill-server.md pass.
# Naming the user's main server explicitly counts as not naming one:
#   -L default, -S /tmp/tmux-<uid>/default (or /private/tmp/...), -S built from $TMUX.
TMUX_KILL_SPANS=$(printf '%s\n' "${COMMAND//$'\\\n'/ }" \
  | grep -oE "(^|[[:space:]/\"'(\`;&|{])tmux[\"']?,?([[:space:]][^;&|]*)?[[:space:]\"']kill-se[rs]")
for span in ${(f)TMUX_KILL_SPANS}; do
  if ! printf '%s\n' "$span" | grep -qE "(^|[[:space:]\"'])-[[:alnum:]]*[SL]" \
     || printf '%s\n' "$span" | grep -qE "(^|[[:space:]\"'])-[[:alnum:]]*L[[:space:]\"',]*default([[:space:]\"',]|$)" \
     || printf '%s\n' "$span" | grep -qE "(^|[[:space:]\"'=])(/private)?/tmp/tmux-[0-9]+/default([[:space:]\"',]|$)" \
     || printf '%s\n' "$span" | grep -qE '\$\{?TMUX([^_[:alnum:]]|$)'; then
    deny "❌ tmux kill-server / kill-session 必须用 -S <socket> 或 -L <name> 指明一个不是用户主 server 的 server。不指明时 tmux 先连环境变量 TMUX 指向的 server，TMUX_TMPDIR 会被忽略；-L default、-S /tmp/tmux-<uid>/default、用 \$TMUX 拼出的 -S 都是用户的主 server。agent 在 tmux 里运行时会关掉用户的主 server 或会话（2026-10-15 事故）。Bash 每次调用都是新 shell，上一次的 unset TMUX 不会保留。要关用户的主 server 或会话，请让用户自己执行。"
  fi
done

# ── Guard 3a: block manual writes to presubmit-ok (must be written by bin/presubmit-verify) ──
if printf '%s\n' "$COMMAND" | grep -qF 'presubmit-ok' \
   && ! printf '%s\n' "$COMMAND" | grep -qE '^[[:space:]]*PRESUBMIT_SKIP=1[[:space:]]'; then
  G3A_SEGS=$(printf '%s\n' "${COMMAND//$'\\\n'/ }" | sed -E 's/(\|\||&&|[;|])/\n/g')
  for seg in ${(f)G3A_SEGS}; do
    printf '%s\n' "$seg" | grep -qF 'presubmit-ok' || continue
    printf '%s\n' "$seg" | grep -qE '(^|[[:space:]/])presubmit-verify([[:space:]]|$)|^[[:space:]]*git[[:space:]]+(commit|tag)\b|^[[:space:]]*gh[[:space:]]+pr[[:space:]]+(create|edit|comment)\b' && continue
    if printf '%s\n' "$seg" | grep -qE ">>?[[:space:]]*\"[^\"]*presubmit-ok|>>?[[:space:]]*'[^']*presubmit-ok|>>?[[:space:]]*[^[:space:];&|<>'\"]*presubmit-ok" \
       || printf '%s\n' "$seg" | grep -qE "(^|[[:space:](\`])(tee|cp|mv|touch|install|dd|python[0-9.]*|node|ruby)([[:space:]]|$)|(^|[[:space:](\`])(sed|perl)[[:space:]]+-[[:alnum:]]*i"; then
      deny "❌ 禁止手动写入 presubmit-ok（防止跳过验证直接盖章）。请改为运行: ~/.dotfiles/bin/presubmit-verify --redteam \"<最弱假设与边界>\"，测试与依赖检查全过后会自动写入。紧急绕过需用户授权: 命令以 PRESUBMIT_SKIP=1 前缀开头。"
    fi
  done
fi

# ── Guard 3b: pre-submit-review structured marker gate on push / PR create ──
if printf '%s\n' "$COMMAND" | grep -qE '(^|[;&|[:space:]])(git([[:space:]]+-[^[:space:]]+([[:space:]]+[^-[:space:]][^[:space:]]*)?)*[[:space:]]+push\b|gh[[:space:]]+pr[[:space:]]+create\b)'; then
  # escape hatch must be a command PREFIX (env assignment), not a substring anywhere
  printf '%s\n' "$COMMAND" | grep -qE '^[[:space:]]*PRESUBMIT_SKIP=1[[:space:]]' && exit 0

  # Hook cwd is the project dir; the command runs in the session dir (JSON .cwd).
  # In app-made worktree sessions these differ (see block-main-commit.sh, 2026-10-27).
  SESSION_CWD=$(printf '%s' "$INPUT" | jq -r '.cwd // empty' 2>/dev/null)
  [ -d "$SESSION_CWD" ] && cd -q "$SESSION_CWD"

  # candidate repos: every `cd <path>` segment, else session cwd
  CD_TARGETS=$(printf '%s\n' "$COMMAND" \
    | grep -oE "(^|[;&|(\"']|[[:space:]])[[:space:]]*cd[[:space:]]+[^;&|]+" \
    | sed -E 's/.*cd[[:space:]]+//' \
    | sed 's/^[[:space:]]*//;s/[[:space:]]*$//;s/^"//;s/"$//')
  typeset -a DIRS
  DIRS=()
  if [ -n "$CD_TARGETS" ]; then
    for t in ${(f)CD_TARGETS}; do
      EXPANDED="${t/#\~/$HOME}"
      [ -d "$EXPANDED" ] && DIRS+=("$EXPANDED")
    done
  fi
  [ ${#DIRS[@]} -eq 0 ] && DIRS=("$PWD")

  for d in "${DIRS[@]}"; do
    GITDIR=$(cd "$d" 2>/dev/null && git rev-parse --git-dir 2>/dev/null)
    [ -z "$GITDIR" ] && continue   # not a repo — nothing to validate here
    HEAD_SHA=$(cd "$d" 2>/dev/null && git rev-parse HEAD 2>/dev/null)
    [ -z "$HEAD_SHA" ] && continue
    MARKER=$(cd "$d" 2>/dev/null && cd "$GITDIR" 2>/dev/null && pwd)/presubmit-ok
    if [ ! -f "$MARKER" ] \
       || ! grep -qxF "sha=$HEAD_SHA" "$MARKER" 2>/dev/null \
       || ! grep -qxF "tool=presubmit-verify" "$MARKER" 2>/dev/null \
       || ! grep -qE "^redteam=.+" "$MARKER" 2>/dev/null; then
      deny "❌ push/PR 前必跑 ~/.dotfiles/bin/presubmit-verify --redteam \"<最弱假设与边界>\"（需包含匹配当前 HEAD 的 sha=、tool=presubmit-verify 与非空 redteam=）。紧急绕过需用户授权: 命令以 PRESUBMIT_SKIP=1 前缀开头。"
    fi
  done
fi

exit 0
