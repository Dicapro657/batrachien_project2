# api.py
from flask import Flask, request, jsonify, send_from_directory
from flask_cors import CORS
import sqlite3
import os
from datetime import datetime, timedelta
import random
import uuid

app = Flask(__name__, static_folder='static', static_url_path='/static')
CORS(app)

DB_FILE = "batrachien.db"

# CONFIG
TOKEN_RATE = 0.5  # 1 Batrachien = 0.5 TON
TON_WALLET = "UQDo1VlU9TsqUNdp7TR82NtnZHGBBSvrlVFcVqX7RGCgl94b"  # değiştir
TON_API_KEY = ""  # opsiyonel: doğrulama için koy

ECON = {
    "boost_cost": 10,
    "boost_duration_min": 15,
    "boost_points_per_hop": 3,
    "daily_reward": 250,
    "spin_cost": 5,
    "spin_cooldown_min": 30,
    "shop": {
        "multi_tap_base": 15, "multi_tap_level_mul": 10, "multi_tap_pts": 2,
        "regen_base": 30, "regen_level_mul": 20, "regen_energy": 2,
        "max_base": 50, "max_level_mul": 25, "max_add": 1000,
        "auto_base": 75, "auto_level_mul": 30, "auto_pts": 2,
        "galaxy_base": 120, "galaxy_level_mul": 40, "galaxy_gain_percent": 20, "galaxy_tokens_min": 0.2
    },
    "star_battle": {"cost": 10, "points_min": 300, "points_max": 800, "tokens_min": 20, "tokens_max": 50, "base_win": 50, "win_inc": 2, "max_win": 80},
    "burn_min": 50, "points_per_token": 10,
    "stake_min": 50, "stake_points_per_hour_percent": 3, "stake_tokens_per_hour_percent": 0.5,
    "missions": {
        "nebula": {"cost": 20, "prob": 0.7, "pmin": 200, "pmax": 400},
        "starforge": {"cost": 40, "prob": 0.5, "pmin": 500, "pmax": 1000},
        "blackhole": {"cost": 80, "prob": 0.3, "pmin": 1500, "pmax": 2500, "tmin": 100, "tmax": 200}
    }
}

# --- DB helpers ---
def get_conn():
    conn = sqlite3.connect(DB_FILE)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    conn = get_conn()
    c = conn.cursor()
    c.execute("""CREATE TABLE IF NOT EXISTS users (
        user_id INTEGER PRIMARY KEY,
        username TEXT,
        ref_code TEXT,
        referred_by INTEGER
    )""")
    c.execute("""CREATE TABLE IF NOT EXISTS points (
        user_id INTEGER PRIMARY KEY,
        batrapoints INTEGER DEFAULT 0,
        token_balance INTEGER DEFAULT 0,
        energy INTEGER DEFAULT 1000,
        max_energy INTEGER DEFAULT 1000,
        last_energy_update TEXT,
        last_daily_claim TEXT,
        last_spin TEXT,
        last_passive_update TEXT,
        tap_count INTEGER DEFAULT 0,
        star_battle_wins INTEGER DEFAULT 0,
        staked_tokens INTEGER DEFAULT 0,
        stake_start TEXT
    )""")
    c.execute("""CREATE TABLE IF NOT EXISTS levels (
        user_id INTEGER PRIMARY KEY,
        level INTEGER DEFAULT 1,
        title TEXT
    )""")
    c.execute("""CREATE TABLE IF NOT EXISTS upgrades (
        user_id INTEGER PRIMARY KEY,
        multi_tap_level INTEGER DEFAULT 0,
        energy_regen_level INTEGER DEFAULT 0,
        max_energy_level INTEGER DEFAULT 0,
        auto_tap_level INTEGER DEFAULT 0,
        galaxy_conquer_level INTEGER DEFAULT 0
    )""")
    c.execute("""CREATE TABLE IF NOT EXISTS boosts (
        user_id INTEGER PRIMARY KEY,
        active_until TEXT
    )""")
    c.execute("""CREATE TABLE IF NOT EXISTS rare_items (
        user_id INTEGER,
        item_name TEXT,
        PRIMARY KEY (user_id, item_name)
    )""")
    c.execute("""CREATE TABLE IF NOT EXISTS sales (
        user_id INTEGER,
        amount INTEGER,
        tx_hash TEXT
    )""")
    c.execute("""CREATE TABLE IF NOT EXISTS pending_payments (
        user_id INTEGER,
        amount INTEGER,
        tx_timestamp TEXT,
        tx_id TEXT
    )""")
    c.execute("""CREATE TABLE IF NOT EXISTS missions (
        user_id INTEGER,
        mission_name TEXT,
        completed_at TEXT,
        PRIMARY KEY (user_id, mission_name)
    )""")
    conn.commit()
    conn.close()

init_db()

# helpers
def ensure_user(user_id, username=None):
    conn = get_conn(); c = conn.cursor()
    c.execute("INSERT OR IGNORE INTO users (user_id, username, ref_code) VALUES (?, ?, ?)",
              (user_id, username or f"User{user_id}", f"bat_{user_id}"))
    c.execute("INSERT OR IGNORE INTO points (user_id, energy, max_energy, last_energy_update, last_passive_update) VALUES (?, ?, ?, ?, ?)",
              (user_id, 1000, 1000, datetime.now().isoformat(), datetime.now().isoformat()))
    c.execute("INSERT OR IGNORE INTO levels (user_id, level, title) VALUES (?, 1, 'Frog Cadet')", (user_id,))
    c.execute("INSERT OR IGNORE INTO upgrades (user_id) VALUES (?)", (user_id,))
    conn.commit(); conn.close()

def get_sold_amount():
    conn = get_conn(); c = conn.cursor()
    c.execute("SELECT SUM(amount) FROM sales")
    sold = c.fetchone()[0] or 0
    conn.close(); return sold

def get_token_price():
    sold = get_sold_amount()
    price_multi = 1 + (sold / 100_000_000) * 0.5
    return round(TOKEN_RATE * price_multi, 8)

# --- Endpoints (existing ones omitted for brevity) ---
# We'll keep /stats, /hop, /boost, /spin, /mission, /star_battle, /shop/buy, /burn, /stake, /inventory
# ... (Assume the rest of endpoints from prior version remain unchanged)
# For brevity in this snippet, only new/modified endpoints are shown below:

@app.route('/buy_token', methods=['POST'])
def buy_token():
    """
    POST { userId: int, amount: int }  -> returns pay_link and tx_id
    amount = number of Batrachien tokens user wants to buy
    pay_link uses TON transfer schema (amount in nanoTON, approximate)
    """
    data = request.get_json() or {}
    user_id = data.get('userId'); amount = data.get('amount')
    if not user_id or not amount:
        return jsonify({'error':'Missing params'}), 400
    try:
        amount = int(amount)
        if amount <= 0:
            return jsonify({'error':'Invalid amount'}), 400
    except:
        return jsonify({'error':'Invalid amount'}), 400

    ensure_user(user_id)
    price_per_token = get_token_price()  # TON per token
    total_ton = amount * price_per_token
    # TON URI wants amount in nanotons (1 TON = 1e9 nanotons)
    nano_amount = int(total_ton * 1e9)
    tx_id = uuid.uuid4().hex
    memo = f"Batrachien_{amount}_{user_id}_{tx_id}"
    pay_link = f"ton://transfer/{TON_WALLET}?amount={nano_amount}&text={memo}"

    # save pending payment
    conn = get_conn(); c = conn.cursor()
    c.execute("INSERT INTO pending_payments (user_id, amount, tx_timestamp, tx_id) VALUES (?, ?, ?, ?)",
              (user_id, amount, datetime.now().isoformat(), tx_id))
    conn.commit(); conn.close()

    return jsonify({
        'ok': True,
        'amount_tokens': amount,
        'price_per_token': price_per_token,
        'total_ton': total_ton,
        'pay_link': pay_link,
        'tx_id': tx_id,
        'memo': memo
    })

@app.route('/pending_payments', methods=['GET'])
def pending_payments():
    conn = get_conn(); c = conn.cursor()
    c.execute("SELECT user_id, amount, tx_timestamp, tx_id FROM pending_payments ORDER BY tx_timestamp DESC")
    rows = [dict(r) for r in c.fetchall()]
    conn.close()
    return jsonify({'pending': rows})

# serve static index if present
@app.route('/', methods=['GET'])
def web_index():
    index_path = os.path.join(os.getcwd(), 'index.html')
    if os.path.exists(index_path):
        return send_from_directory(os.getcwd(), 'index.html')
    static_idx = os.path.join(os.getcwd(), 'static', 'index.html')
    if os.path.exists(static_idx):
        return send_from_directory(os.path.join('static'), 'index.html')
    return jsonify({'ok':True, 'msg':'Batrachien API running'})

if __name__ == '__main__':
    print("API running on http://0.0.0.0:5000")
    app.run(host='0.0.0.0', port=5000, debug=True)
