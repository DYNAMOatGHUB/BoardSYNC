#!/bin/bash
# ═══════════════════════════════════════════════════════════════
# BoardSYNC — Single Software Launcher
#
# Starts all three AI pipeline microservices, the React frontend,
# and the Nginx reverse proxy as one cohesive system.
#
# Usage:
#   ./start_all.sh           → Start everything
#   ./start_all.sh --stop    → Stop everything (kill all BoardSYNC processes)
#   ./start_all.sh --status  → Show status of all services
#
# All service logs stream to: ./logs/<service>.log
# ═══════════════════════════════════════════════════════════════

set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
LOG_DIR="$REPO_ROOT/logs"
mkdir -p "$LOG_DIR"

# ── PID file directory ──
PID_DIR="$REPO_ROOT/.pids"
mkdir -p "$PID_DIR"

# ── ANSI Colors ──
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
CYAN='\033[0;36m'
RED='\033[0;31m'
BOLD='\033[1m'
RESET='\033[0m'

print_banner() {
    echo ""
    echo -e "${CYAN}${BOLD}╔══════════════════════════════════════════════════════╗${RESET}"
    echo -e "${CYAN}${BOLD}║         BoardSYNC — AI Lecture Evaluation System     ║${RESET}"
    echo -e "${CYAN}${BOLD}╚══════════════════════════════════════════════════════╝${RESET}"
    echo ""
}

# ─────────────────────────────────────────────────────────────
# --stop: Kill all running BoardSYNC services
# ─────────────────────────────────────────────────────────────
if [[ "${1:-}" == "--stop" ]]; then
    echo -e "${YELLOW}[BoardSYNC] Stopping all services...${RESET}"
    for pidfile in "$PID_DIR"/*.pid; do
        [ -f "$pidfile" ] || continue
        svc=$(basename "$pidfile" .pid)
        pid=$(cat "$pidfile")
        if kill -0 "$pid" 2>/dev/null; then
            kill "$pid" && echo -e "  ${GREEN}✓ Stopped $svc (PID $pid)${RESET}"
        else
            echo -e "  ${YELLOW}⚠ $svc (PID $pid) was not running${RESET}"
        fi
        rm -f "$pidfile"
    done
    # Also stop Nginx if we started it
    if systemctl is-active --quiet nginx 2>/dev/null; then
        sudo nginx -s stop 2>/dev/null && echo -e "  ${GREEN}✓ Nginx stopped${RESET}" || true
    fi
    echo -e "${GREEN}[BoardSYNC] All services stopped.${RESET}"
    exit 0
fi

# ─────────────────────────────────────────────────────────────
# --status: Show service health
# ─────────────────────────────────────────────────────────────
if [[ "${1:-}" == "--status" ]]; then
    echo -e "${CYAN}[BoardSYNC] Service Status${RESET}"
    check_service() {
        local name=$1 url=$2
        if curl -sf "$url" > /dev/null 2>&1; then
            echo -e "  ${GREEN}✅ $name${RESET} — ONLINE ($url)"
        else
            echo -e "  ${RED}❌ $name${RESET} — OFFLINE ($url)"
        fi
    }
    check_service "pipeline-audio"     "http://localhost:8100/"
    check_service "pipeline-vision"    "http://localhost:8101/"
    check_service "pipeline-reasoning" "http://localhost:8102/"
    check_service "frontend-dashboard" "http://localhost:9101/"
    check_service "Nginx (gateway)"    "http://localhost:9100/"
    exit 0
fi

# ─────────────────────────────────────────────────────────────
# Start all services
# ─────────────────────────────────────────────────────────────
print_banner

start_service() {
    local name=$1
    local log_file="$LOG_DIR/${name}.log"
    local pid_file="$PID_DIR/${name}.pid"
    shift
    local cmd=("$@")

    # Kill existing instance if running
    if [ -f "$pid_file" ]; then
        old_pid=$(cat "$pid_file")
        if kill -0 "$old_pid" 2>/dev/null; then
            echo -e "${YELLOW}[BoardSYNC] Restarting $name (killing PID $old_pid)...${RESET}"
            kill "$old_pid" 2>/dev/null || true
            sleep 1
        fi
    fi

    echo -e "${CYAN}[BoardSYNC] Starting ${BOLD}$name${RESET}${CYAN}...${RESET}"
    "${cmd[@]}" >> "$log_file" 2>&1 &
    local pid=$!
    echo "$pid" > "$pid_file"
    echo -e "  ${GREEN}✓ $name started${RESET} (PID $pid | log: logs/${name}.log)"
    sleep 1
}

# ── 1. pipeline-audio (port 8100) ────────────────────────────
cd "$REPO_ROOT/pipeline-audio"
start_service "pipeline-audio" \
    ./venv/bin/python3 -m uvicorn main:app --host 0.0.0.0 --port 8100 --reload

# ── 2. pipeline-vision (port 8101) ───────────────────────────
cd "$REPO_ROOT/pipeline-vision"
start_service "pipeline-vision" \
    bash -c "source venv/bin/activate && export LD_LIBRARY_PATH=\"\$VIRTUAL_ENV/lib/python3.13/site-packages/nvidia/cu13/lib:\${LD_LIBRARY_PATH:-}\" && export PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True && python3 -m uvicorn api:app --host 0.0.0.0 --port 8101"

# ── 3. pipeline-reasoning (port 8102) ────────────────────────
cd "$REPO_ROOT/pipeline-reasoning"
# Load .env if present
[ -f .env ] && export $(grep -v '^#' .env | xargs)
start_service "pipeline-reasoning" \
    /home/techpark-11/anaconda3/bin/python3 -m uvicorn app.main:app --host 0.0.0.0 --port 8102

# ── 4. frontend-dashboard (port 9101) ────────────────────────
cd "$REPO_ROOT/frontend-dashboard"
start_service "frontend-dashboard" \
    bash -c "export PATH=/home/techpark-11/.nvm/versions/node/v22.22.3/bin:\$PATH && npm run dev -- --host 0.0.0.0 --port 9101"

# ── 5. Nginx reverse proxy (port 80) ─────────────────────────
echo -e "${CYAN}[BoardSYNC] Starting ${BOLD}Nginx${RESET}${CYAN} reverse proxy...${RESET}"
if nginx -t -c "$REPO_ROOT/nginx.conf" > "$LOG_DIR/nginx.log" 2>&1; then
    nginx -c "$REPO_ROOT/nginx.conf" >> "$LOG_DIR/nginx.log" 2>&1
    echo -e "  ${GREEN}✓ Nginx started${RESET} (port 9100 | log: logs/nginx.log)"
else
    echo -e "  ${YELLOW}⚠ Nginx config test failed — check logs/nginx.log${RESET}"
    echo -e "  ${YELLOW}  Services are still running on their direct ports.${RESET}"
fi

# ── Wait for services to be healthy ──────────────────────────
echo ""
echo -e "${YELLOW}[BoardSYNC] Waiting for services to come online...${RESET}"
sleep 4

# ── Final status report ───────────────────────────────────────
echo ""
echo -e "${CYAN}${BOLD}╔══════════════════════════════════════════════════════╗${RESET}"
echo -e "${CYAN}${BOLD}║                  BoardSYNC — ONLINE                 ║${RESET}"
echo -e "${CYAN}${BOLD}╚══════════════════════════════════════════════════════╝${RESET}"
echo ""

check_service() {
    local name=$1 url=$2
    if curl -sf "$url" > /dev/null 2>&1; then
        echo -e "  ${GREEN}✅ $name${RESET}"
    else
        echo -e "  ${YELLOW}⚠  $name — still starting (check logs/${name}.log)${RESET}"
    fi
}

check_service "pipeline-audio     :8100"  "http://localhost:8100/"
check_service "pipeline-vision    :8101"  "http://localhost:8101/"
check_service "pipeline-reasoning :8102"  "http://localhost:8102/"
check_service "frontend-dashboard :9101"  "http://localhost:9101/"
check_service "Nginx gateway      :9100"  "http://localhost:9100/"

echo ""
echo -e "${BOLD}  Single Access Point  →  http://localhost:9100/${RESET}"
echo -e "  API Vision          →  http://localhost:9100/api/vision/"
echo -e "  API Audio           →  http://localhost:9100/api/audio/"
echo -e "  API Reasoning       →  http://localhost:9100/api/reasoning/"
echo -e "  Frontend (direct)   →  http://localhost:9101/"
echo ""
echo -e "${YELLOW}  To stop:   ./start_all.sh --stop${RESET}"
echo -e "${YELLOW}  To status: ./start_all.sh --status${RESET}"
echo ""
wait
