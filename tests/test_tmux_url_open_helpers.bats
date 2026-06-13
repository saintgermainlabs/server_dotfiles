#!/usr/bin/env bats
# Tests for the helper functions in tmux-url-open
# (dot_local/bin/executable_tmux-url-open).
#
# The script defines three shell functions — shquote, menulabel, ellipsize_url —
# before any tmux interaction. We source the function definitions and test them.

SCRIPT="$BATS_TEST_DIRNAME/../dot_local/bin/executable_tmux-url-open"

setup() {
    # Extract the three helper functions from the script so we can source them
    # without triggering the tmux calls. We grab from the function definitions
    # up through the server-building section marker.
    export FUNC_FILE="$(mktemp)"
    # shquote
    sed -n '/^shquote()/,/^}/p' "$SCRIPT" > "$FUNC_FILE"
    # menulabel
    sed -n '/^menulabel()/,/^}/p' "$SCRIPT" >> "$FUNC_FILE"
    # ellipsize_url
    sed -n '/^ellipsize_url()/,/^}/p' "$SCRIPT" >> "$FUNC_FILE"
    . "$FUNC_FILE"
}

teardown() {
    rm -f "$FUNC_FILE"
}

# ── shquote ──────────────────────────────────────────────────────────────────

@test "shquote: no special chars" {
    result=$(shquote "hello")
    [ "$result" = "hello" ]
}

@test "shquote: single quote is escaped" {
    result=$(shquote "it's")
    [ "$result" = "it'\\''s" ]
}

@test "shquote: multiple single quotes" {
    result=$(shquote "a'b'c")
    [ "$result" = "a'\\''b'\\''c" ]
}

@test "shquote: empty string" {
    result=$(shquote "")
    [ "$result" = "" ]
}

# ── menulabel ────────────────────────────────────────────────────────────────

@test "menulabel: no hash" {
    result=$(menulabel "simple label")
    [ "$result" = "simple label" ]
}

@test "menulabel: single hash doubled" {
    result=$(menulabel "page#section")
    [ "$result" = "page##section" ]
}

@test "menulabel: multiple hashes" {
    result=$(menulabel "#one#two#")
    [ "$result" = "##one##two##" ]
}

@test "menulabel: empty string" {
    result=$(menulabel "")
    [ "$result" = "" ]
}

# ── ellipsize_url ────────────────────────────────────────────────────────────

@test "ellipsize_url: short URL unchanged" {
    result=$(ellipsize_url "https://example.com" 40)
    [ "$result" = "https://example.com" ]
}

@test "ellipsize_url: exact fit unchanged" {
    url="https://example.com/path"
    result=$(ellipsize_url "$url" ${#url})
    [ "$result" = "$url" ]
}

@test "ellipsize_url: long URL gets ellipsis" {
    url="https://example.com/very/long/path/that/goes/on/and/on/forever"
    result=$(ellipsize_url "$url" 40)
    # Should contain the prefix and an ellipsis
    echo "$result" | grep -q 'https://example.com/'
    echo "$result" | grep -q '…'
    # Should not exceed the max length (allow for multibyte ellipsis)
    [ ${#result} -le 42 ]  # 40 + 2 for multibyte …
}

@test "ellipsize_url: preserves scheme and host" {
    url="https://dev.azure.com/org/project/_git/repo-name/pullrequest/12345"
    result=$(ellipsize_url "$url" 50)
    echo "$result" | grep -q 'https://dev.azure.com/'
}

@test "ellipsize_url: bare domain (no scheme) hard-truncates" {
    url="this-is-not-a-url-just-a-long-string-without-scheme"
    result=$(ellipsize_url "$url" 20)
    [ ${#result} -le 20 ]
}
