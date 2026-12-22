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

# 5. Struct field scoping: adding field B on pkg/cfg.Config must hit cmd/uses_b, not cmd/uses_a.
mkdir -p "$REPO/pkg/cfg" "$REPO/cmd/uses_a" "$REPO/cmd/uses_b"
cat > "$REPO/pkg/cfg/cfg.go" <<'EOF'
package cfg

type Config struct {
	A string
}
EOF
cat > "$REPO/cmd/uses_a/main.go" <<'EOF'
package usesa

import "example.com/demo/pkg/cfg"

func ReadA(c *cfg.Config) string { return c.A }
EOF
cat > "$REPO/cmd/uses_a/main_test.go" <<'EOF'
package usesa

import (
	"testing"
	"example.com/demo/pkg/cfg"
)

func TestReadA(t *testing.T) {
	if ReadA(&cfg.Config{A: "x"}) != "x" {
		t.Fatal("bad")
	}
}
EOF
cat > "$REPO/cmd/uses_b/main.go" <<'EOF'
package usesb

import "example.com/demo/pkg/cfg"

func ReadB(c *cfg.Config) string { return c.A }
EOF
cat > "$REPO/cmd/uses_b/main_test.go" <<'EOF'
package usesb

import (
	"testing"
	"example.com/demo/pkg/cfg"
)

func TestReadB(t *testing.T) {
	if ReadB(&cfg.Config{A: "y"}) != "y" {
		t.Fatal("bad")
	}
}
EOF
(
  cd "$REPO" &&
  git checkout -q -b feat/struct-scope main &&
  git -c user.name=test -c user.email=t@t add pkg/cfg cmd/uses_a cmd/uses_b &&
  git -c user.name=test -c user.email=t@t commit -q -m "add cfg packages"
)
BASE_CFG="$(cd "$REPO" && git rev-parse HEAD)"
cat > "$REPO/pkg/cfg/cfg.go" <<'EOF'
package cfg

type Config struct {
	A string
	B string
}
EOF
cat > "$REPO/cmd/uses_b/main.go" <<'EOF'
package usesb

import "example.com/demo/pkg/cfg"

func ReadB(c *cfg.Config) string { return c.B }
EOF
(
  cd "$REPO" &&
  git -c user.name=test -c user.email=t@t add pkg/cfg/cfg.go &&
  git -c user.name=test -c user.email=t@t commit -q -m "add Config.B"
)
(cd "$REPO" && python3 "$VERIFY_BIN" --base "$BASE_CFG" --dry-run > "$TMP/case5.log" 2>&1)
assert_contains "struct field scoping matches cmd/uses_b" "symbol-matched importer test targets (1): ./cmd/uses_b" "$TMP/case5.log"
if grep -qF "symbol-matched importer test targets (2)" "$TMP/case5.log"; then
  echo "FAIL struct field scoping should not pull cmd/uses_a"
  FAIL=1
else
  echo "ok   struct field scoping skips cmd/uses_a"
fi

# 6. Call-chain impact signals: new error sentinel, pointer mutation, new lookup call.
(
  cd "$REPO" &&
  git checkout -q -- cmd/uses_b/main.go &&
  git checkout -q -b feat/impact main
)
cat > "$REPO/pkg/core/impact.go" <<'EOF'
package core

import (
	"encoding/json"
	"errors"
	"strings"
)

var ErrBoom = errors.New("boom")

func Update(p *string, store interface{ GetActiveFoo(string) string }) error {
	*p = store.GetActiveFoo("k")
	var v struct{ Email string }
	_ = json.NewDecoder(strings.NewReader("{}")).Decode(&v)
	if strings.EqualFold(*p, v.Email) {
		return nil
	}
	if *p == "" {
		return ErrBoom
	}
	return nil
}
EOF
(
  cd "$REPO" &&
  git -c user.name=test -c user.email=t@t add pkg/core/impact.go &&
  git -c user.name=test -c user.email=t@t commit -q -m "add impact test file"
)
(cd "$REPO" && python3 "$VERIFY_BIN" --base main --dry-run > "$TMP/case6.log" 2>&1)
assert_contains "impact detects new error sentinel" "[impact] new error sentinels (ErrBoom)" "$TMP/case6.log"
assert_contains "impact detects pointer mutation" "[impact] pointer/receiver mutations (*p)" "$TMP/case6.log"
assert_contains "impact detects lookup call" "[impact] newly added lookup/query calls (GetActiveFoo)" "$TMP/case6.log"
assert_contains "impact detects upstream boundary checks" "[impact] upstream boundary / equality checks (json.NewDecoder, strings.EqualFold)" "$TMP/case6.log"

exit $FAIL
