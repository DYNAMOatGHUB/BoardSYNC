#!/bin/bash
# ═══════════════════════════════════════════════════════════════
# BoardSYNC — Single Software Launcher
#
# Starts the three AI pipeline microservices, the React frontend,
# the Android bridge server (edge_server.py) and the Nginx gateway.
#
# Usage:
#   ./start_all.sh           → Start everything
#   ./start_all.sh --stop    → Stop everything this script started (including Nginx)
#   ./start_all.sh --status  → Show status of all services
#
# Works from any checkout location. Interpreters are found automatically
# and can be overridden with environment variables:
#   AUDIO_PYTHON      default: pipeline-audio/venv/bin/python3
#   VISION_PYTHON     default: pipeline-vision/venv/bin/python3
#   REASONING_PYTHON  default: pipeline-reasoning/venv, then ~/anaconda3, then python3
#   EDGE_PYTHON       default: same as AUDIO_PYTHON (needs fastapi + python-multipart)
#   NPM               default: npm on PATH, else the newest nvm install
#   START_EDGE=0      skip the Android bridge server
#
# All service logs stream to: ./logs/<service>.log
# ═══════════════════════════════════════════════════════════════

set -uo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
LOG_DIR="$REPO_ROOT/logs"
PID_DIR="$REPO_ROOT/.pids"
mkdir -p "$LOG_DIR" "$PID_DIR" "$REPO_ROOT/.nginx_tmp"

# ── ANSI Colors ──
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
CYAN='\033[0;36m'
RED='\033[0;31m'
BOLD='\033[1m'
RESET='\033[0m'

NGINX_ARGS=(-p "$REPO_ROOT/" -c nginx.conf)

print_banner() {
    echo ""
    echo -e "${CYAN}${BOLD}╔══════════════════════════════════════════════════════╗${RESET}"
    echo -e "${CYAN}${BOLD}║         BoardSYNC — AI Lecture Evaluation System     ║${RESET}"
    echo -e "${CYAN}${BOLD}╚══════════════════════════════════════════════════════╝${RESET}"
    echo ""
}

check_service() {
    local name=$1 url=$2
    if curl -sf "$url" > /dev/null 2>&1; then
        echo -e "  ${GREEN}✅ $name${RESET} — ONLINE ($url)"
    else
        echo -e "  ${RED}❌ $name${RESET} — OFFLINE ($url)"
    fi
}

all_status() {
    check_service "pipeline-audio     :8100" "http://localhost:8100/"
    check_service "pipeline-vision    :8101" "http://localhost:8101/"
    check_service "pipeline-reasoning :8102" "http://localhost:8102/"
    check_service "edge-server        :8000" "http://localhost:8000/"
    check_service "frontend-dashboard :9101" "http://localhost:9101/"
    check_service "Nginx gateway      :9100" "http://localhost:9100/"
}

stop_all() {
    echo -e "${YELLOW}[BoardSYNC] Stopping all services...${RESET}"
    for pidfile in "$PID_DIR"/*.pid; do
        [ -f "$pidfile" ] || continue
        svc=$(basename "$pidfile" .pid)
        [ "$svc" = "nginx" ] && continue          # handled below
        pid=$(cat "$pidfile")
        if [ -n "$pid" ] && kill -0 "$pid" 2>/dev/null; then
            # Each service runs in its own process group (setsid), so this also
            # stops children such as uvicorn workers or vite under npm.
            kill -TERM -- "-$pid" 2>/dev/null || kill "$pid" 2>/dev/null
            echo -e "  ${GREEN}✓ Stopped $svc (PID $pid)${RESET}"
        else
            echo -e "  ${YELLOW}⚠ $svc (PID $pid) was not running${RESET}"
        fi
        rm -f "$pidfile"
    done
    # Stop the Nginx instance started with this project's config (not the system one)
    if [ -s "$PID_DIR/nginx.pid" ] && kill -0 "$(cat "$PID_DIR/nginx.pid")" 2>/dev/null; then
        nginx "${NGINX_ARGS[@]}" -s stop 2>/dev/null && echo -e "  ${GREEN}✓ Nginx stopped${RESET}"
    fi
    rm -f "$PID_DIR/nginx.pid"
}

# ─────────────────────────────────────────────────────────────
case "${1:-}" in
    --stop)   stop_all; echo -e "${GREEN}[BoardSYNC] All services stopped.${RESET}"; exit 0 ;;
    --status) echo -e "${CYAN}[BoardSYNC] Service Status${RESET}"; all_status; exit 0 ;;
esac

# ─────────────────────────────────────────────────────────────
# Locate interpreters
# ─────────────────────────────────────────────────────────────
first_existing() {
    for p in "$@"; do
        [ -n "$p" ] && [ -x "$p" ] && { echo "$p"; return 0; }
    done
    return 1
}

AUDIO_PYTHON="${AUDIO_PYTHON:-$(first_existing "$REPO_ROOT/pipeline-audio/venv/bin/python3" "$(command -v python3)")}"
VISION_PYTHON="${VISION_PYTHON:-$(first_existing "$REPO_ROOT/pipeline-vision/venv/bin/python3" "$(command -v python3)")}"
REASONING_PYTHON="${REASONING_PYTHON:-$(first_existing \
    "$REPO_ROOT/pipeline-reasoning/venv/bin/python3" \
    "$HOME/anaconda3/bin/python3" "$HOME/miniconda3/bin/python3" \
    "$(command -v python3)")}"
EDGE_PYTHON="${EDGE_PYTHON:-$AUDIO_PYTHON}"

if [ -z "${NPM:-}" ]; then
    if command -v npm >/dev/null 2>&1; then
        NPM="$(command -v npm)"
    else
        NPM="$(ls -d "$HOME"/.nvm/versions/node/*/bin/npm 2>/dev/null | sort -V | tail -n1)"
    fi
fi

# CUDA libraries that the vision venv ships as pip wheels (any Python version / CUDA set)
VISION_LD_PATH=""
for d in "$REPO_ROOT"/pipeline-vision/venv/lib/python3*/site-packages/nvidia/*/lib; do
    [ -d "$d" ] && VISION_LD_PATH="$d:$VISION_LD_PATH"
done

# ─────────────────────────────────────────────────────────────
# Start all services
# ─────────────────────────────────────────────────────────────
print_banner

start_service() {
    local name=$1 dir=$2
    shift 2
    local log_file="$LOG_DIR/${name}.log"
    local pid_file="$PID_DIR/${name}.pid"

    # Stop an existing instance (whole process group)
    if [ -f "$pid_file" ]; then
        local old_pid
        old_pid=$(cat "$pid_file")
        if [ -n "$old_pid" ] && kill -0 "$old_pid" 2>/dev/null; then
            echo -e "${YELLOW}[BoardSYNC] Restarting $name (killing PID $old_pid)...${RESET}"
            kill -TERM -- "-$old_pid" 2>/dev/null || kill "$old_pid" 2>/dev/null || true
            sleep 1
        fi
    fi

    echo -e "${CYAN}[BoardSYNC] Starting ${BOLD}$name${RESET}${CYAN}...${RESET}"
    (cd "$dir" && exec setsid "$@" >> "$log_file" 2>&1) &
    local pid=$!
    echo "$pid" > "$pid_file"
    echo -e "  ${GREEN}✓ $name started${RESET} (PID $pid | log: logs/${name}.log)"
    sleep 1
}

# ── 1. pipeline-audio (port 8100) ────────────────────────────
start_service "pipeline-audio" "$REPO_ROOT/pipeline-audio" \
    "$AUDIO_PYTHON" -m uvicorn main:app --host 0.0.0.0 --port 8100

# ── 2. pipeline-vision (port 8101) ───────────────────────────
start_service "pipeline-vision" "$REPO_ROOT/pipeline-vision" \
    env "LD_LIBRARY_PATH=${VISION_LD_PATH}${LD_LIBRARY_PATH:-}" PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True \
    "$VISION_PYTHON" -m uvicorn api:app --host 0.0.0.0 --port 8101

# ── 3. pipeline-reasoning (port 8102) ────────────────────────
if [ -f "$REPO_ROOT/pipeline-reasoning/.env" ]; then
    set -a; . "$REPO_ROOT/pipeline-reasoning/.env"; set +a     # handles quotes and spaces
fi
start_service "pipeline-reasoning" "$REPO_ROOT/pipeline-reasoning" \
    "$REASONING_PYTHON" -m uvicorn app.main:app --host 0.0.0.0 --port 8102

# ── 4. edge-server: Android bridge (port 8000) ───────────────
EDGE_SERVER="$REPO_ROOT/../client/edge-apk/edge_server.py"
if [ "${START_EDGE:-1}" != "0" ] && [ -f "$EDGE_SERVER" ]; then
    start_service "edge-server" "$(dirname "$EDGE_SERVER")" "$EDGE_PYTHON" "$EDGE_SERVER"
fi

# ── 5. frontend-dashboard (port 9101) ────────────────────────
if [ -n "$NPM" ]; then
    start_service "frontend-dashboard" "$REPO_ROOT/frontend-dashboard" \
        env "PATH=$(dirname "$NPM"):$PATH" "$NPM" run dev -- --host 0.0.0.0 --port 9101
else
    echo -e "  ${RED}✗ npm not found — frontend not started (set NPM=/path/to/npm)${RESET}"
fi

# ── 6. Nginx reverse proxy (port 9100) ───────────────────────
echo -e "${CYAN}[BoardSYNC] Starting ${BOLD}Nginx${RESET}${CYAN} reverse proxy...${RESET}"
if [ -s "$PID_DIR/nginx.pid" ] && kill -0 "$(cat "$PID_DIR/nginx.pid")" 2>/dev/null; then
    nginx "${NGINX_ARGS[@]}" -s reload >> "$LOG_DIR/nginx.log" 2>&1 \
        && echo -e "  ${GREEN}✓ Nginx reloaded${RESET} (port 9100)"
elif nginx "${NGINX_ARGS[@]}" -t > "$LOG_DIR/nginx.log" 2>&1; then
    nginx "${NGINX_ARGS[@]}" >> "$LOG_DIR/nginx.log" 2>&1 \
        && echo -e "  ${GREEN}✓ Nginx started${RESET} (port 9100 | log: logs/nginx.log)" \
        || echo -e "  ${YELLOW}⚠ Nginx failed to start — check logs/nginx.log${RESET}"
else
    echo -e "  ${YELLOW}⚠ Nginx config test failed — check logs/nginx.log${RESET}"
    echo -e "  ${YELLOW}  Services are still running on their direct ports.${RESET}"
fi

# ── Wait for services to be healthy ──────────────────────────
echo ""
echo -e "${YELLOW}[BoardSYNC] Waiting for services to come online...${RESET}"
sleep 6

echo ""
echo -e "${CYAN}${BOLD}╔══════════════════════════════════════════════════════╗${RESET}"
echo -e "${CYAN}${BOLD}║                  BoardSYNC — STATUS                  ║${RESET}"
echo -e "${CYAN}${BOLD}╚══════════════════════════════════════════════════════╝${RESET}"
echo ""
all_status
echo ""
echo -e "${BOLD}  Single Access Point  →  http://localhost:9100/${RESET}"
echo -e "  API Vision          →  http://localhost:9100/api/vision/"
echo -e "  API Audio           →  http://localhost:9100/api/audio/"
echo -e "  API Reasoning       →  http://localhost:9100/api/reasoning/"
echo -e "  Android bridge      →  http://<this-machine-ip>:8000/"
echo -e "  Frontend (direct)   →  http://localhost:9101/"
echo ""
echo -e "${YELLOW}  A service still starting? Check logs/<service>.log (models take a minute to load).${RESET}"
echo -e "${YELLOW}  To stop:   ./start_all.sh --stop${RESET}"
echo -e "${YELLOW}  To status: ./start_all.sh --status${RESET}"
echo ""
