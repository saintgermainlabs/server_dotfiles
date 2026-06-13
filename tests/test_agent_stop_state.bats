#!/usr/bin/env bats
# Tests for agent-stop-state (dot_local/bin/executable_agent-stop-state).
#
# The script reads a JSON payload on stdin and calls agent-state with one of
# {running, needs-input, idle}. We stub agent-state and capture its argument.

SCRIPT="$BATS_TEST_DIRNAME/../dot_local/bin/executable_agent-stop-state"

setup() {
    # Create a stub agent-state that records its argument.
    export STUB_DIR="$(mktemp -d)"
    cat > "$STUB_DIR/agent-state" <<'STUB'
#!/bin/sh
echo "$1" > "$STUB_DIR/called_with"
STUB
    chmod +x "$STUB_DIR/agent-state"
    export STUB_DIR
    # Patch the script: it calls "$dir/agent-state", where dir = dirname($0).
    # We copy the script into STUB_DIR so "$dir" resolves to our stub directory.
    cp "$SCRIPT" "$STUB_DIR/agent-stop-state"
    chmod +x "$STUB_DIR/agent-stop-state"
}

teardown() {
    rm -rf "$STUB_DIR"
}

run_script() {
    printf '%s' "$1" | "$STUB_DIR/agent-stop-state"
}

get_state() {
    cat "$STUB_DIR/called_with"
}

# ── background_tasks → running ──────────────────────────────────────────────

@test "background tasks present → running" {
    run_script '{"background_tasks": [{"id": "1"}]}'
    [ "$(get_state)" = "running" ]
}

@test "empty background tasks → not running" {
    run_script '{"background_tasks": [], "last_assistant_message": "done."}'
    [ "$(get_state)" != "running" ]
}

# ── question detection → needs-input ────────────────────────────────────────

@test "last message ends with ? → needs-input" {
    run_script '{"background_tasks": [], "last_assistant_message": "What do you think?"}'
    [ "$(get_state)" = "needs-input" ]
}

@test "question with trailing whitespace → needs-input" {
    run_script '{"background_tasks": [], "last_assistant_message": "Ready?   "}'
    [ "$(get_state)" = "needs-input" ]
}

@test "multiline, last non-blank line is question → needs-input" {
    payload='{"background_tasks": [], "last_assistant_message": "Line one.\nIs this ok?\n\n"}'
    run_script "$payload"
    [ "$(get_state)" = "needs-input" ]
}

# ── statements → idle ───────────────────────────────────────────────────────

@test "last message is a statement → idle" {
    run_script '{"background_tasks": [], "last_assistant_message": "All done."}'
    [ "$(get_state)" = "idle" ]
}

@test "empty last message → idle" {
    run_script '{"background_tasks": [], "last_assistant_message": ""}'
    [ "$(get_state)" = "idle" ]
}

@test "no last_assistant_message field → idle" {
    run_script '{"background_tasks": []}'
    [ "$(get_state)" = "idle" ]
}

# ── exit code ────────────────────────────────────────────────────────────────

@test "always exits 0" {
    run run_script '{"background_tasks": [], "last_assistant_message": "ok"}'
    [ "$status" -eq 0 ]
}
