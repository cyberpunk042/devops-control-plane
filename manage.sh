#!/usr/bin/env bash
# ──────────────────────────────────────────────────────────────────
# manage.sh — DevOps Control Plane operator console
#
# The menu and the commands of this checkout, without installing it.
#
# Usage:
#     ./manage.sh               # Interactive menu (controlplane menu)
#     ./manage.sh status        # Direct invocation
#     ./manage.sh run test      # Direct invocation with args
#     ./manage.sh --help        # Pass-through to CLI
# ──────────────────────────────────────────────────────────────────

set -euo pipefail

# ── Config ──────────────────────────────────────────────────────

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# Prefer free-threaded venv when available AND deps are installed
if [[ -f "${SCRIPT_DIR}/.venv-ft/bin/flask" ]]; then
    VENV_DIR="${SCRIPT_DIR}/.venv-ft"
else
    VENV_DIR="${SCRIPT_DIR}/.venv"
fi
PYTHON="${VENV_DIR}/bin/python"
CLI_MODULE="devops_control_plane.main"
# Tells the server that this script re-launches it (exit code 42)
export DCP_SUPERVISED=1

# ── Colors (graceful degradation) ───────────────────────────────

if [[ -t 1 ]] && command -v tput &>/dev/null && [[ $(tput colors 2>/dev/null || echo 0) -ge 8 ]]; then
    BOLD=$(tput bold)
    DIM=$(tput dim)
    RESET=$(tput sgr0)
    CYAN=$(tput setaf 6)
    GREEN=$(tput setaf 2)
    YELLOW=$(tput setaf 3)
    RED=$(tput setaf 1)
    BLUE=$(tput setaf 4)
    MAGENTA=$(tput setaf 5)
else
    BOLD="" DIM="" RESET=""
    CYAN="" GREEN="" YELLOW="" RED="" BLUE="" MAGENTA=""
fi

# ── Helpers ─────────────────────────────────────────────────────

banner() {
    echo ""
    echo "${BLUE}${BOLD}  ⚡ DevOps Control Plane${RESET}"
    echo "${DIM}  ──────────────────────────────────────${RESET}"
    echo ""
}

info()  { echo "${CYAN}  ▸${RESET} $*"; }
ok()    { echo "${GREEN}  ✓${RESET} $*"; }
warn()  { echo "${YELLOW}  ⚠${RESET} $*"; }
err()   { echo "${RED}  ✗${RESET} $*" >&2; }

check_venv() {
    if [[ ! -f "${PYTHON}" ]]; then
        err "Virtual environment not found at ${VENV_DIR}"
        info "Run: python3 -m venv .venv && pip install -e '.[dev]'"
        exit 1
    fi
}

run_cli() {
    "${PYTHON}" -m "${CLI_MODULE}" "$@"
}

# ── Auto-mode (spacebar live-reload) ────────────────────────────

show_compact_status() {
    local dirty
    dirty=$(git status --porcelain 2>/dev/null | wc -l | tr -d ' ')
    local branch
    branch=$(git rev-parse --abbrev-ref HEAD 2>/dev/null || echo "???")
    local last_hash
    last_hash=$(git log -1 --format='%h' 2>/dev/null || echo "???")
    echo "  ${DIM}branch: ${branch}  commit: ${last_hash}  dirty: ${dirty} file(s)${RESET}"
}

web_auto() {
    local HOST=""
    local PORT=""
    local REBUILD_COUNT=0
    local SERVER_PID=""

    # Parse host/port from remaining args (strip --auto)
    local ARGS=()
    for arg in "$@"; do
        case "$arg" in
            --auto) ;;
            --host)  ;; # handled by next iteration
            --host=*) HOST="${arg#*=}" ;;
            --port|-p) ;; # handled by next iteration
            --port=*|-p=*) PORT="${arg#*=}" ;;
            *) ARGS+=("$arg") ;;
        esac
    done

    # Build CLI args — only pass host/port if user specified them
    local SERVER_ARGS=("${ARGS[@]}")
    [[ -n "$HOST" ]] && SERVER_ARGS+=(--host "$HOST")
    [[ -n "$PORT" ]] && SERVER_ARGS+=(--port "$PORT")

    start_server() {
        "${PYTHON}" -m "${CLI_MODULE}" web "${SERVER_ARGS[@]}" &
        SERVER_PID=$!
        sleep 1
        # Read actual port from PID file (set by port resolution)
        local ACTUAL_PORT=""
        if [[ -f ".state/server.pid" ]]; then
            ACTUAL_PORT=$(cut -d: -f2 < .state/server.pid 2>/dev/null)
        fi
        ACTUAL_PORT="${ACTUAL_PORT:-${PORT:-8000}}"
        local DISPLAY_HOST="${HOST:-127.0.0.1}"
        info "Dashboard: http://${DISPLAY_HOST}:${ACTUAL_PORT}"
    }

    stop_server() {
        if [[ -n "$SERVER_PID" ]] && kill -0 "$SERVER_PID" 2>/dev/null; then
            kill "$SERVER_PID" 2>/dev/null
            wait "$SERVER_PID" 2>/dev/null || true
            SERVER_PID=""
        fi
    }

    cleanup() {
        stty sane 2>/dev/null || true
        stop_server
        echo ""
        ok "Server stopped."
        exit 0
    }
    trap cleanup INT TERM

    banner
    echo "  ${BOLD}${MAGENTA}AUTO MODE${RESET}"
    echo ""
    info "[ SPACE ] Restart server    [ q ] Quit    [ Ctrl+C ] Exit"
    echo ""

    start_server
    show_compact_status
    echo ""

    # Raw terminal mode: no echo, no canonical, 1s timeout
    stty -echo -icanon min 0 time 10 2>/dev/null || true

    while true; do
        # Check if server is still running
        if [[ -n "$SERVER_PID" ]] && ! kill -0 "$SERVER_PID" 2>/dev/null; then
            stty sane 2>/dev/null || true
            echo ""
            warn "Server exited unexpectedly"
            info "Press SPACE to restart or q to quit"
            stty -echo -icanon min 0 time 10 2>/dev/null || true
            SERVER_PID=""
        fi

        char=$(dd bs=1 count=1 2>/dev/null) || true

        if [[ -z "$char" ]]; then
            # Timeout — no keypress
            continue
        fi

        if [[ "$char" == " " ]]; then
            REBUILD_COUNT=$((REBUILD_COUNT + 1))
            stty sane 2>/dev/null || true
            echo ""
            info "🔄 Restart #${REBUILD_COUNT} — $(date +%H:%M:%S)"
            stop_server
            sleep 0.3
            start_server
            ok "Server restarted."
            show_compact_status
            echo ""
            stty -echo -icanon min 0 time 10 2>/dev/null || true
        fi

        if [[ "$char" == "q" ]] || [[ "$char" == "Q" ]]; then
            cleanup
        fi
    done
}

# ── Main ────────────────────────────────────────────────────────

main() {
    check_venv

    # Direct invocation: pass all args to CLI
    if [[ $# -gt 0 ]]; then
        # Special handling for "web" command — restart loop
        if [[ "$1" == "web" ]]; then
            shift
            # Check for --auto flag
            local HAS_AUTO=false
            for arg in "$@"; do
                if [[ "$arg" == "--auto" ]]; then
                    HAS_AUTO=true
                    break
                fi
            done

            if [[ "$HAS_AUTO" == true ]]; then
                web_auto "$@"
                exit $?
            fi

            while true; do
                set +e  # Allow non-zero exit (restart = 42)
                "${PYTHON}" -m "${CLI_MODULE}" web "$@"
                EXIT_CODE=$?
                set -e
                if [[ $EXIT_CODE -eq 42 ]]; then
                    # Check for .restart-signal which may contain new CWD
                    if [[ -f ".restart-signal" ]]; then
                        NEW_CWD=$(cat .restart-signal 2>/dev/null)
                        rm -f .restart-signal
                        if [[ -n "$NEW_CWD" ]] && [[ -d "$NEW_CWD" ]]; then
                            cd "$NEW_CWD" || true
                            info "🔄 Restarting in: $NEW_CWD"
                        fi
                    fi
                    # Re-resolve venv — it may have changed (upgrade/downgrade)
                    if [[ -f "${SCRIPT_DIR}/.venv-ft/bin/flask" ]]; then
                        VENV_DIR="${SCRIPT_DIR}/.venv-ft"
                    else
                        VENV_DIR="${SCRIPT_DIR}/.venv"
                    fi
                    PYTHON="${VENV_DIR}/bin/python"
                    echo ""
                    info "🔄 Server restarting... (${VENV_DIR})"
                    echo ""
                    continue
                fi
                break
            done
            exit $EXIT_CODE
        fi

        run_cli "$@"
        exit $?
    fi

    # No args: interactive menu
    # Check if we have a TTY
    if [[ ! -t 0 ]]; then
        err "No TTY detected. Use direct invocation: ./manage.sh <command>"
        info "Examples:"
        info "  ./manage.sh status"
        info "  ./manage.sh detect"
        info "  ./manage.sh run test --mock"
        info "  ./manage.sh --help"
        exit 1
    fi

    run_cli menu
}

main "$@"
