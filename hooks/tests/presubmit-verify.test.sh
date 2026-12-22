#!/bin/bash
# Integration tests for bin/presubmit-verify: bash hooks/tests/presubmit-verify.test.sh
set -u

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
VERIFY_BIN="$(cd "$SCRIPT_DIR/../.." && pwd)/bin/presubmit-verify"
TMP="$(mktemp -d "${TMPDIR:-/tmp}/pv-test.XXXXXX")"
trap 'rm -rf "$TMP"' EXIT
FAIL=0

assert_eq() {
  local name="$1" want="$2" got="$3"
  if [ "$want" = "$got" ]; then
    echo "ok   $name"
  else
    echo "FAIL $name (want $want got $got)"
    FAIL=1
  fi
}

assert_contains() {
  local name="$1" needle="$2" file="$3"
  if grep -qF "$needle" "$file"; then
    echo "ok   $name"
  else
    echo "FAIL $name (missing '$needle' in $file)"
    FAIL=1
  fi
}

# Build a temporary multi-package Go repo on branch feat/test.
REPO="$TMP/repo"
mkdir -p "$REPO/pkg/core" "$REPO/cmd/caller" "$REPO/cmd/other"
cat > "$REPO/go.mod" <<'EOF'
module example.com/demo

go 1.22
EOF

cat > "$REPO/pkg/core/core.go" <<'EOF'
package core

func Do() string {
	return "v1"
}
EOF

cat > "$REPO/pkg/core/core_test.go" <<'EOF'
package core

import "testing"

func TestDo(t *testing.T) {
	if Do() == "" {
		t.Fatal("empty")
	}
}
EOF

cat > "$REPO/cmd/caller/main.go" <<'EOF'
package caller

import "example.com/demo/pkg/core"

func Call() string {
	return core.Do()
}
EOF

cat > "$REPO/cmd/caller/main_test.go" <<'EOF'
package caller

import "testing"

func TestCall(t *testing.T) {
	if got := Call(); got != "v1" {
		t.Fatalf("got %q, want v1", got)
	}
}
EOF

cat > "$REPO/cmd/other/main.go" <<'EOF'
package other

func Ping() string {
	return "ok"
}
EOF

cat > "$REPO/cmd/other/main_test.go" <<'EOF'
package other

import "testing"

func TestPing(t *testing.T) {
	if Ping() != "ok" {
		t.Fatal("bad")
	}
}
EOF

(
  cd "$REPO" &&
  git -c init.defaultBranch=main init -q &&
  git -c user.name=test -c user.email=t@t add . &&
  git -c user.name=test -c user.email=t@t commit -q -m init &&
  git checkout -q -b feat/change
)

# 1. Change pkg/core.Do() without updating cmd/caller test -> must FAIL and not write marker.
cat > "$REPO/pkg/core/core.go" <<'EOF'
package core

func Do() string {
	return "v2"
}
EOF
(
  cd "$REPO" &&
  git -c user.name=test -c user.email=t@t add pkg/core/core.go &&
  git -c user.name=test -c user.email=t@t commit -q -m "change core.Do return value"
)
MARKER="$REPO/.git/presubmit-ok"
rm -f "$MARKER"

(cd "$REPO" && python3 "$VERIFY_BIN" --base main --redteam "check caller contract" > "$TMP/case1.log" 2>&1)
rc=$?
assert_eq "broken caller test fails presubmit-verify" "1" "$([ $rc -ne 0 ] && echo 1 || echo 0)"
assert_eq "no marker written on failure" "0" "$([ -f "$MARKER" ] && echo 1 || echo 0)"

# 2. Placeholder / missing --redteam -> must FAIL and not write marker.
rm -f "$MARKER"
(cd "$REPO" && python3 "$VERIFY_BIN" --base main --redteam "没问题" > "$TMP/case2a.log" 2>&1)
rc=$?
assert_eq "placeholder redteam fails" "1" "$([ $rc -ne 0 ] && echo 1 || echo 0)"
assert_eq "no marker written on placeholder redteam" "0" "$([ -f "$MARKER" ] && echo 1 || echo 0)"

(cd "$REPO" && python3 "$VERIFY_BIN" --base main > "$TMP/case2b.log" 2>&1)
rc=$?
assert_eq "missing redteam fails" "1" "$([ $rc -ne 0 ] && echo 1 || echo 0)"

# 3. Fix cmd/caller test -> must PASS and write structured marker.
cat > "$REPO/cmd/caller/main_test.go" <<'EOF'
package caller

import "testing"

func TestCall(t *testing.T) {
	if got := Call(); got != "v2" {
		t.Fatalf("got %q, want v2", got)
	}
}
EOF
(
  cd "$REPO" &&
  git -c user.name=test -c user.email=t@t add cmd/caller/main_test.go &&
  git -c user.name=test -c user.email=t@t commit -q -m "update caller test to v2"
)
(cd "$REPO" && python3 "$VERIFY_BIN" --base main --redteam "check caller contract" > "$TMP/case3.log" 2>&1)
rc=$?
assert_eq "fixed caller test passes presubmit-verify" "0" "$rc"
assert_eq "marker written on pass" "1" "$([ -f "$MARKER" ] && echo 1 || echo 0)"
head_sha="$(cd "$REPO" && git rev-parse HEAD)"
assert_contains "marker has matching sha" "sha=$head_sha" "$MARKER"
assert_contains "marker has tool=presubmit-verify" "tool=presubmit-verify" "$MARKER"
assert_contains "marker has redteam" "redteam=check caller contract" "$MARKER"

# 4. Non-code docs-only branch -> PASS and writes mode=non-code marker.
(
  cd "$REPO" &&
  git checkout -q -b feat/docs main &&
  echo "hello" > README.md &&
  git -c user.name=test -c user.email=t@t add README.md &&
  git -c user.name=test -c user.email=t@t commit -q -m "docs update"
)
rm -f "$MARKER"
(cd "$REPO" && python3 "$VERIFY_BIN" --base main --redteam "docs only no runtime impact" > "$TMP/case4.log" 2>&1)
rc=$?
assert_eq "docs-only commit passes presubmit-verify" "0" "$rc"
assert_contains "docs-only marker records non-code" "mode=non-code" "$MARKER"

exit $FAIL
