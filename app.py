import sqlite3
from datetime import datetime
from flask import Blueprint, Flask, jsonify, render_template_string, request

app = Flask(__name__)
DB_PATH = "playtime.db"


def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    with get_db() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS students (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                remaining_seconds INTEGER NOT NULL,
                daily_limit_minutes INTEGER NOT NULL DEFAULT 60,
                is_running INTEGER NOT NULL DEFAULT 0,
                last_tick TEXT
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                student_name TEXT NOT NULL,
                action TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
        """)
        count = conn.execute("SELECT COUNT(*) AS cnt FROM students").fetchone()["cnt"]
        if count == 0:
            samples = [
                ("Nguyễn Minh Anh", 1800, 45),
                ("Trần Gia Bảo", 300, 45),
                ("Lê Thu Hà", 0, 45),
            ]
            now = datetime.now().strftime("%H:%M:%S %d/%m")
            for name, sec, limit_m in samples:
                conn.execute(
                    "INSERT INTO students (name, remaining_seconds, daily_limit_minutes, is_running, last_tick) VALUES (?, ?, ?, 0, ?)",
                    (name, sec, limit_m, now),
                )
            conn.execute(
                "INSERT INTO logs (student_name, action, created_at) VALUES (?, ?, ?)",
                ("Hệ thống", "Khởi tạo danh sách học sinh mẫu", now),
            )
        conn.commit()


def sync_timers(conn):
    """Cập nhật số giây còn lại dựa trên thời gian thực đã trôi qua."""
    now = datetime.now()
    rows = conn.execute("SELECT * FROM students WHERE is_running = 1").fetchall()
    for row in rows:
        if not row["last_tick"]:
            conn.execute(
                "UPDATE students SET last_tick = ? WHERE id = ?",
                (now.isoformat(), row["id"]),
            )
            continue
        try:
            prev = datetime.fromisoformat(row["last_tick"])
        except ValueError:
            prev = now
        elapsed = int((now - prev).total_seconds())
        if elapsed > 0:
            new_sec = max(0, row["remaining_seconds"] - elapsed)
            running = 1 if new_sec > 0 else 0
            conn.execute(
                "UPDATE students SET remaining_seconds = ?, is_running = ?, last_tick = ? WHERE id = ?",
                (new_sec, running, now.isoformat(), row["id"]),
            )


# ==========================================
# BLUEPRINT GIAO DIỆN HỌC SINH (/student)
# ==========================================
student_bp = Blueprint("student_timer", __name__)

STUDENT_HTML = """
<!DOCTYPE html>
<html lang="vi">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>Bấm Giờ Dùng Máy - Học Sinh</title>
  <style>
    * { box-sizing: border-box; font-family: Arial, sans-serif; }
    body { margin: 0; background: #eef2ff; color: #1e293b; padding: 16px; }
    .container { max-width: 680px; margin: 0 auto; }
    .top-bar { display: flex; justify-content: space-between; align-items: center; gap: 10px; margin-bottom: 14px; }
    h1 { margin: 0; font-size: 21px; }
    .back-link { font-size: 13px; color: #334155; text-decoration: none; background: #fff; padding: 7px 11px; border-radius: 8px; border: 1px solid #cbd5e1; }
    .picker { background: #fff; padding: 14px; border-radius: 12px; box-shadow: 0 2px 6px rgba(0,0,0,0.06); margin-bottom: 16px; }
    select { width: 100%; padding: 12px; font-size: 16px; border-radius: 8px; border: 1px solid #cbd5e1; background: #fff; }
    .kiosk-card { background: #fff; border-radius: 16px; padding: 24px 20px; text-align: center; box-shadow: 0 4px 14px rgba(0,0,0,0.08); border-top: 8px solid #64748b; }
    .kiosk-card.running { border-top-color: #16a34a; background: #f0fdf4; }
    .kiosk-card.warning { border-top-color: #eab308; background: #fefce8; }
    .kiosk-card.expired { border-top-color: #dc2626; background: #fef2f2; }
    .student-title { font-size: 22px; font-weight: 700; margin-bottom: 6px; }
    .status-pill { display: inline-block; padding: 5px 12px; border-radius: 999px; font-size: 13px; font-weight: 700; background: #e2e8f0; margin-bottom: 14px; }
    .big-timer { font-size: 56px; font-weight: 800; margin: 8px 0 20px; font-variant-numeric: tabular-nums; letter-spacing: 1px; }
    .big-btn { width: 100%; padding: 18px 20px; font-size: 20px; font-weight: 700; border: none; border-radius: 12px; cursor: pointer; color: #fff; }
    .big-btn.start { background: #16a34a; }
    .big-btn.stop { background: #dc2626; }
    .big-btn:disabled { background: #94a3b8; cursor: not-allowed; }
    .hint { margin-top: 12px; font-size: 13px; color: #475569; }
    .msg { margin-top: 12px; font-size: 14px; font-weight: 600; min-height: 20px; color: #0f766e; }
  </style>
</head>
<body>
  <div class="container">
    <div class="top-bar">
      <h1>Bấm Giờ Sử Dụng Máy</h1>
      <a class="back-link" href="/">Trang quản lý</a>
    </div>

    <div class="picker">
      <label for="student-select" style="display:block; font-size:13px; font-weight:600; margin-bottom:6px;">Chọn tên học sinh:</label>
      <select id="student-select"></select>
    </div>

    <div class="kiosk-card" id="kiosk-card">
      <div class="student-title" id="k-name">Đang tải...</div>
      <div class="status-pill" id="k-status">--</div>
      <div class="big-timer" id="k-timer">00:00</div>
      <button class="big-btn start" id="k-action-btn" onclick="handleAction()">BẮT ĐẦU TÍNH GIỜ</button>
      <div class="msg" id="k-msg"></div>
      <div class="hint">Lấy máy: bấm nút xanh để tính giờ. Dùng xong / cất máy: bấm nút đỏ để tắt đồng hồ.</div>
    </div>
  </div>

  <script>
    const params = new URLSearchParams(window.location.search);
    let selectedId = params.get("student_id") ? parseInt(params.get("student_id"), 10) : null;
    let students = [];
    let busy = false;

    function formatTime(sec) {
      const s = Math.max(0, Math.floor(sec));
      const m = String(Math.floor(s / 60)).padStart(2, "0");
      const r = String(s % 60).padStart(2, "0");
      return `${m}:${r}`;
    }

    function renderSelect() {
      const sel = document.getElementById("student-select");
      if (!students.length) {
        sel.innerHTML = `<option value="">Chưa có học sinh</option>`;
        return;
      }
      if (!selectedId || !students.some(s => s.id === selectedId)) {
        selectedId = students[0].id;
      }
      sel.innerHTML = students.map(s =>
        `<option value="${s.id}" ${s.id === selectedId ? "selected" : ""}>${s.name} (${formatTime(s.remaining_seconds)})</option>`
      ).join("");
    }

    function renderKiosk() {
      const card = document.getElementById("kiosk-card");
      const btn = document.getElementById("k-action-btn");
      const st = students.find(s => s.id === selectedId);

      card.classList.remove("running", "warning", "expired");
      if (!st) {
        document.getElementById("k-name").textContent = "Không có dữ liệu";
        document.getElementById("k-status").textContent = "--";
        document.getElementById("k-timer").textContent = "00:00";
        btn.disabled = true;
        return;
      }

      document.getElementById("k-name").textContent = st.name;
      document.getElementById("k-timer").textContent = formatTime(st.remaining_seconds);

      if (st.remaining_seconds <= 0) {
        card.classList.add("expired");
        document.getElementById("k-status").textContent = "Đã hết giờ";
        btn.textContent = "ĐÃ HẾT GIỜ";
        btn.className = "big-btn start";
        btn.disabled = true;
      } else if (st.is_running) {
        card.classList.add(st.remaining_seconds <= 300 ? "warning" : "running");
        document.getElementById("k-status").textContent = "Đang tính giờ - Đang dùng máy";
        btn.textContent = "TẮT ĐỒNG HỒ (DÙNG XONG)";
        btn.className = "big-btn stop";
        btn.disabled = busy;
      } else {
        card.classList.add(st.remaining_seconds <= 300 ? "warning" : "");
        document.getElementById("k-status").textContent = "Chưa tính giờ";
        btn.textContent = "BẮT ĐẦU TÍNH GIỜ";
        btn.className = "big-btn start";
        btn.disabled = busy;
      }
    }

    async function fetchState() {
      const res = await fetch("/api/state");
      const data = await res.json();
      students = data.students;
      renderSelect();
      renderKiosk();
    }

    async function handleAction() {
      const st = students.find(s => s.id === selectedId);
      if (!st || busy) return;
      const action = st.is_running ? "stop" : "start";
      busy = true;
      renderKiosk();
      try {
        const res = await fetch(`/api/students/${st.id}/session`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ action })
        });
        const data = await res.json();
        document.getElementById("k-msg").textContent = res.ok
          ? (action === "start" ? `Đã bật đồng hồ cho ${st.name}` : `Đã tắt đồng hồ cho ${st.name}`)
          : (data.error || "Có lỗi xảy ra");
        await fetchState();
      } finally {
        busy = false;
        renderKiosk();
      }
    }

    document.getElementById("student-select").addEventListener("change", (e) => {
      selectedId = parseInt(e.target.value, 10);
      document.getElementById("k-msg").textContent = "";
      renderKiosk();
    });

    setInterval(() => {
      let changed = false;
      students.forEach(s => {
        if (s.is_running && s.remaining_seconds > 0) {
          s.remaining_seconds -= 1;
          if (s.remaining_seconds <= 0) s.is_running = 0;
          changed = true;
        }
      });
      if (changed) renderKiosk();
    }, 1000);

    setInterval(fetchState, 4000);
    fetchState();
  </script>
</body>
</html>
"""


@student_bp.route("/student")
def student_view():
    return render_template_string(STUDENT_HTML)


@student_bp.route("/api/students/<int:student_id>/session", methods=["POST"])
def student_session(student_id):
    data = request.get_json(force=True)
    action_type = (data.get("action") or "").strip().lower()
    if action_type not in ("start", "stop"):
        return jsonify({"error": "Hành động không hợp lệ"}), 400

    now_dt = datetime.now()
    now_str = now_dt.strftime("%H:%M:%S %d/%m")
    with get_db() as conn:
        sync_timers(conn)
        st = conn.execute("SELECT * FROM students WHERE id = ?", (student_id,)).fetchone()
        if not st:
            return jsonify({"error": "Không tìm thấy học sinh"}), 404

        if action_type == "start":
            if st["remaining_seconds"] <= 0:
                return jsonify({"error": "Đã hết giờ chơi"}), 400
            conn.execute(
                "UPDATE students SET is_running = 1, last_tick = ? WHERE id = ?",
                (now_dt.isoformat(), student_id),
            )
            log_text = "Học sinh bấm BẮT ĐẦU sử dụng máy"
        else:
            conn.execute(
                "UPDATE students SET is_running = 0, last_tick = ? WHERE id = ?",
                (now_dt.isoformat(), student_id),
            )
            log_text = "Học sinh bấm TẮT đồng hồ (dùng xong)"

        conn.execute(
            "INSERT INTO logs (student_name, action, created_at) VALUES (?, ?, ?)",
            (st["name"], log_text, now_str),
        )
        conn.commit()
    return jsonify({"ok": True})


app.register_blueprint(student_bp)


# ==========================================
# GIAO DIỆN QUẢN LÝ CHÍNH (/)
# ==========================================
HTML_TEMPLATE = """
<!DOCTYPE html>
<html lang="vi">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>Quản Lý Giờ Chơi Học Sinh</title>
  <style>
    * { box-sizing: border-box; font-family: Arial, sans-serif; }
    body { margin: 0; background: #f4f6f9; color: #1f2937; padding: 20px; }
    .container { max-width: 1080px; margin: 0 auto; }
    .header-bar { display: flex; justify-content: space-between; align-items: center; margin-bottom: 16px; gap: 10px; }
    h1 { margin: 0; font-size: 24px; }
    .nav-btn { text-decoration: none; background: #0f766e; color: #fff; padding: 9px 14px; border-radius: 8px; font-size: 14px; font-weight: 600; }
    .nav-btn:hover { opacity: 0.92; }
    .stats { display: grid; grid-template-columns: repeat(4, 1fr); gap: 12px; margin-bottom: 18px; }
    .stat-card { background: #fff; padding: 14px; border-radius: 10px; box-shadow: 0 1px 4px rgba(0,0,0,0.08); }
    .stat-card .num { font-size: 24px; font-weight: bold; margin-top: 4px; }
    .panel { background: #fff; padding: 16px; border-radius: 10px; box-shadow: 0 1px 4px rgba(0,0,0,0.08); margin-bottom: 18px; }
    .toolbar { display: flex; flex-wrap: wrap; gap: 10px; justify-content: space-between; align-items: center; }
    input, button { padding: 8px 12px; border-radius: 6px; border: 1px solid #cbd5e1; font-size: 14px; }
    button { cursor: pointer; background: #2563eb; color: #fff; border: none; font-weight: 600; }
    button:hover { opacity: 0.92; }
    button.secondary { background: #475569; }
    button.warn { background: #d97706; }
    button.danger { background: #dc2626; }
    button.success { background: #16a34a; }
    .grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(310px, 1fr)); gap: 14px; }
    .card { background: #fff; border-left: 6px solid #64748b; border-radius: 10px; padding: 14px; box-shadow: 0 1px 4px rgba(0,0,0,0.08); }
    .card.running { border-left-color: #16a34a; background: #f0fdf4; }
    .card.warning { border-left-color: #eab308; background: #fefce8; }
    .card.expired { border-left-color: #dc2626; background: #fef2f2; }
    .timer { font-size: 28px; font-weight: bold; margin: 8px 0; font-variant-numeric: tabular-nums; }
    .badge { display: inline-block; padding: 3px 8px; border-radius: 999px; font-size: 12px; font-weight: 600; background: #e2e8f0; }
    .actions { display: flex; flex-wrap: wrap; gap: 6px; margin-top: 10px; }
    .log-list { max-height: 220px; overflow-y: auto; font-size: 13px; }
    .log-item { padding: 6px 0; border-bottom: 1px solid #f1f5f9; }
    @media (max-width: 700px) { .stats { grid-template-columns: repeat(2, 1fr); } }
  </style>
</head>
<body>
  <div class="container">
    <div class="header-bar">
      <h1>Quản Lý Giờ Chơi Học Sinh</h1>
      <a class="nav-btn" href="/student">Mở giao diện Học sinh →</a>
    </div>

    <div class="stats">
      <div class="stat-card"><div>Tổng học sinh</div><div class="num" id="st-total">0</div></div>
      <div class="stat-card"><div>Đang chơi</div><div class="num" id="st-running">0</div></div>
      <div class="stat-card"><div>Sắp hết giờ (≤5p)</div><div class="num" id="st-warning">0</div></div>
      <div class="stat-card"><div>Đã hết giờ</div><div class="num" id="st-expired">0</div></div>
    </div>

    <div class="panel toolbar">
      <form id="add-form" style="display:flex; flex-wrap:wrap; gap:8px;">
        <input type="text" id="student-name" placeholder="Tên học sinh..." required />
        <input type="number" id="student-minutes" value="45" min="1" max="300" style="width:95px;" title="Số phút" required />
        <button type="submit">+ Thêm học sinh</button>
      </form>
      <input type="text" id="search-input" placeholder="Tìm theo tên học sinh..." style="min-width:220px;" />
    </div>

    <div class="grid" id="student-grid"></div>

    <div class="panel" style="margin-top:18px;">
      <h3 style="margin:0 0 10px;">Nhật ký cộng / trừ phút & trạng thái</h3>
      <div class="log-list" id="log-list"></div>
    </div>
  </div>

  <script>
    let students = [];

    function formatTime(sec) {
      const s = Math.max(0, Math.floor(sec));
      const m = String(Math.floor(s / 60)).padStart(2, "0");
      const r = String(s % 60).padStart(2, "0");
      return `${m}:${r}`;
    }

    function getStatusInfo(st) {
      if (st.remaining_seconds <= 0) return { text: "Hết giờ", cls: "expired" };
      if (st.remaining_seconds <= 300) return { text: st.is_running ? "Đang chơi - Sắp hết giờ" : "Sắp hết giờ", cls: "warning" };
      if (st.is_running) return { text: "Đang chơi", cls: "running" };
      return { text: "Tạm dừng", cls: "" };
    }

    function render() {
      const q = document.getElementById("search-input").value.trim().toLowerCase();
      const filtered = students.filter(s => s.name.toLowerCase().includes(q));

      let runningCnt = 0, warningCnt = 0, expiredCnt = 0;
      students.forEach(s => {
        if (s.remaining_seconds <= 0) expiredCnt++;
        else if (s.remaining_seconds <= 300) warningCnt++;
        if (s.is_running && s.remaining_seconds > 0) runningCnt++;
      });

      document.getElementById("st-total").textContent = students.length;
      document.getElementById("st-running").textContent = runningCnt;
      document.getElementById("st-warning").textContent = warningCnt;
      document.getElementById("st-expired").textContent = expiredCnt;

      const grid = document.getElementById("student-grid");
      grid.innerHTML = filtered.map(st => {
        const info = getStatusInfo(st);
        return `
          <div class="card ${info.cls}">
            <div style="display:flex; justify-content:space-between; align-items:center;">
              <strong>${st.name}</strong>
              <span class="badge">${info.text}</span>
            </div>
            <div class="timer">${formatTime(st.remaining_seconds)}</div>
            <div class="actions">
              <button class="${st.is_running ? 'warn' : 'success'}" onclick="toggleTimer(${st.id})" ${st.remaining_seconds <= 0 && !st.is_running ? 'disabled' : ''}>
                ${st.is_running ? 'Tạm dừng' : 'Bắt đầu'}
              </button>
              <button onclick="adjustMinutes(${st.id}, 5)">+5p</button>
              <button onclick="adjustMinutes(${st.id}, 10)">+10p</button>
              <button class="danger" onclick="adjustMinutes(${st.id}, -5)">-5p</button>
              <button class="danger" onclick="adjustMinutes(${st.id}, -10)">-10p</button>
              <button class="secondary" onclick="deleteStudent(${st.id})">Xóa</button>
            </div>
          </div>
        `;
      }).join("");
    }

    async function fetchState() {
      const res = await fetch("/api/state");
      const data = await res.json();
      students = data.students;
      render();
      document.getElementById("log-list").innerHTML = data.logs.map(l =>
        `<div class="log-item"><strong>[${l.created_at}]</strong> ${l.student_name}: ${l.action}</div>`
      ).join("");
    }

    async function toggleTimer(id) {
      await fetch(`/api/students/${id}/toggle`, { method: "POST" });
      await fetchState();
    }

    async function adjustMinutes(id, delta) {
      await fetch(`/api/students/${id}/adjust`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ minutes: delta })
      });
      await fetchState();
    }

    async function deleteStudent(id) {
      await fetch(`/api/students/${id}`, { method: "DELETE" });
      await fetchState();
    }

    document.getElementById("add-form").addEventListener("submit", async (e) => {
      e.preventDefault();
      const name = document.getElementById("student-name").value.trim();
      const minutes = parseInt(document.getElementById("student-minutes").value, 10);
      if (!name) return;
      await fetch("/api/students", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ name, minutes })
      });
      document.getElementById("student-name").value = "";
      await fetchState();
    });

    document.getElementById("search-input").addEventListener("input", render);

    setInterval(() => {
      let changed = false;
      students.forEach(s => {
        if (s.is_running && s.remaining_seconds > 0) {
          s.remaining_seconds -= 1;
          if (s.remaining_seconds <= 0) s.is_running = 0;
          changed = true;
        }
      });
      if (changed) render();
    }, 1000);

    setInterval(fetchState, 5000);
    fetchState();
  </script>
</body>
</html>
"""


@app.route("/")
def index():
    return render_template_string(HTML_TEMPLATE)


@app.route("/api/state")
def api_state():
    with get_db() as conn:
        sync_timers(conn)
        conn.commit()
        students = [dict(r) for r in conn.execute("SELECT * FROM students ORDER BY id DESC").fetchall()]
        logs = [dict(r) for r in conn.execute("SELECT * FROM logs ORDER BY id DESC LIMIT 30").fetchall()]
    return jsonify({"students": students, "logs": logs})


@app.route("/api/students", methods=["POST"])
def add_student():
    data = request.get_json(force=True)
    name = (data.get("name") or "").strip()
    minutes = max(1, int(data.get("minutes") or 45))
    if not name:
        return jsonify({"error": "Thiếu tên học sinh"}), 400
    now = datetime.now().strftime("%H:%M:%S %d/%m")
    with get_db() as conn:
        conn.execute(
            "INSERT INTO students (name, remaining_seconds, daily_limit_minutes, is_running, last_tick) VALUES (?, ?, ?, 0, ?)",
            (name, minutes * 60, minutes, datetime.now().isoformat()),
        )
        conn.execute(
            "INSERT INTO logs (student_name, action, created_at) VALUES (?, ?, ?)",
            (name, f"Thêm học sinh với quỹ {minutes} phút", now),
        )
        conn.commit()
    return jsonify({"ok": True}), 201


@app.route("/api/students/<int:student_id>/toggle", methods=["POST"])
def toggle_student(student_id):
    now_dt = datetime.now()
    now_str = now_dt.strftime("%H:%M:%S %d/%m")
    with get_db() as conn:
        sync_timers(conn)
        st = conn.execute("SELECT * FROM students WHERE id = ?", (student_id,)).fetchone()
        if not st:
            return jsonify({"error": "Không tìm thấy"}), 404
        if st["is_running"]:
            conn.execute(
                "UPDATE students SET is_running = 0, last_tick = ? WHERE id = ?",
                (now_dt.isoformat(), student_id),
            )
            action = "Tạm dừng đồng hồ"
        else:
            if st["remaining_seconds"] <= 0:
                return jsonify({"error": "Đã hết giờ"}), 400
            conn.execute(
                "UPDATE students SET is_running = 1, last_tick = ? WHERE id = ?",
                (now_dt.isoformat(), student_id),
            )
            action = "Bắt đầu tính giờ chơi"
        conn.execute(
            "INSERT INTO logs (student_name, action, created_at) VALUES (?, ?, ?)",
            (st["name"], action, now_str),
        )
        conn.commit()
    return jsonify({"ok": True})


@app.route("/api/students/<int:student_id>/adjust", methods=["POST"])
def adjust_student(student_id):
    data = request.get_json(force=True)
    minutes = int(data.get("minutes") or 0)
    now_dt = datetime.now()
    now_str = now_dt.strftime("%H:%M:%S %d/%m")
    with get_db() as conn:
        sync_timers(conn)
        st = conn.execute("SELECT * FROM students WHERE id = ?", (student_id,)).fetchone()
        if not st:
            return jsonify({"error": "Không tìm thấy"}), 404
        new_sec = max(0, st["remaining_seconds"] + minutes * 60)
        running = 1 if (st["is_running"] and new_sec > 0) else 0
        conn.execute(
            "UPDATE students SET remaining_seconds = ?, is_running = ?, last_tick = ? WHERE id = ?",
            (new_sec, running, now_dt.isoformat(), student_id),
        )
        sign = f"+{minutes}" if minutes > 0 else f"{minutes}"
        conn.execute(
            "INSERT INTO logs (student_name, action, created_at) VALUES (?, ?, ?)",
            (st["name"], f"Điều chỉnh {sign} phút", now_str),
        )
        conn.commit()
    return jsonify({"ok": True})


@app.route("/api/students/<int:student_id>", methods=["DELETE"])
def delete_student(student_id):
    now_str = datetime.now().strftime("%H:%M:%S %d/%m")
    with get_db() as conn:
        st = conn.execute("SELECT * FROM students WHERE id = ?", (student_id,)).fetchone()
        if st:
            conn.execute("DELETE FROM students WHERE id = ?", (student_id,))
            conn.execute(
                "INSERT INTO logs (student_name, action, created_at) VALUES (?, ?, ?)",
                (st["name"], "Xóa khỏi danh sách", now_str),
            )
            conn.commit()
    return jsonify({"ok": True})


init_db()

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, debug=True)
