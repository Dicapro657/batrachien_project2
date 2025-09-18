# betrachien.py
import asyncio
import logging
import sqlite3
import random
from datetime import datetime, timedelta
from aiogram import Bot, Dispatcher, types
from aiogram.filters import Command
from aiogram.utils.keyboard import InlineKeyboardBuilder
import requests
import os
import uuid

BOT_TOKEN = "8290771687:AAGr8B0ntWp40hZ4d_qIN8wENlndyqLN7TI"
API_HOST = "http://127.0.0.1:5000"  # api.py çalıştığı host
DB_FILE = "batrachien.db"

logging.basicConfig(level=logging.INFO)
bot = Bot(token=BOT_TOKEN)
dp = Dispatcher()

# DB helper (very small usage here)
def get_conn():
    conn = sqlite3.connect(DB_FILE, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn

def ensure_user(user_id, username=None):
    conn = get_conn(); c = conn.cursor()
    c.execute("INSERT OR IGNORE INTO users (user_id, username, ref_code) VALUES (?, ?, ?)", (user_id, username or f'User{user_id}', f'bat_{user_id}'))
    c.execute("INSERT OR IGNORE INTO points (user_id, energy, max_energy, last_energy_update, last_passive_update) VALUES (?, ?, ?, ?, ?)",
              (user_id, 1000, 1000, datetime.now().isoformat(), datetime.now().isoformat()))
    c.execute("INSERT OR IGNORE INTO levels (user_id, level, title) VALUES (?, 1, 'Frog Cadet')", (user_id,))
    c.execute("INSERT OR IGNORE INTO upgrades (user_id) VALUES (?)", (user_id,))
    conn.commit(); conn.close()

@dp.message(Command("start"))
async def cmd_start(message: types.Message):
    user_id = message.from_user.id
    username = message.from_user.username or message.from_user.full_name
    ensure_user(user_id, username)
    kb = InlineKeyboardBuilder()
    kb.button(text="🎮 Play Web", url=f"{API_HOST}/")
    kb.button(text="💸 Buy Tokens", callback_data="buy")
    kb.adjust(2)
    await message.answer(f"🐸 Batrachien Presale LIVE!\nWelcome {username}", reply_markup=kb.as_markup())

@dp.callback_query(lambda c: c.data == "buy")
async def cb_buy(query: types.CallbackQuery):
    user_id = query.from_user.id
    # ask amount via simple reply
    await query.message.answer("Send amount of Batrachien tokens to buy. Example: `/buy 100`")
    await query.answer()

@dp.message(Command("buy"))
async def cmd_buy(message: types.Message):
    # /buy 100
    parts = message.text.split()
    if len(parts) < 2:
        await message.answer("Usage: /buy <amount>")
        return
    try:
        amt = int(parts[1])
        if amt <= 0:
            await message.answer("Invalid amount")
            return
    except:
        await message.answer("Invalid amount")
        return
    user_id = message.from_user.id
    ensure_user(user_id, message.from_user.username or message.from_user.full_name)
    # call API buy_token
    payload = {"userId": user_id, "amount": amt}
    try:
        r = requests.post(f"{API_HOST}/buy_token", json=payload, timeout=10)
        data = r.json()
        if data.get('ok'):
            text = (f"🔗 Payment link (TON Keeper / compatible):\n{data['pay_link']}\n\n"
                    f"Memo: `{data['memo']}`\nAmount: {data['amount_tokens']} tokens — {data['total_ton']} TON\n\n"
                    f"After sending, your tokens will be credited when payment confirms.")
            await message.answer(text, parse_mode="Markdown")
        else:
            await message.answer("Buy failed: " + str(data.get('error') or data))
    except Exception as e:
        await message.answer("Error contacting API: " + str(e))

# run
async def main():
    logging.info("Starting bot...")
    await dp.start_polling(bot)

if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        logging.info("Stopped")
