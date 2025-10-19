# main.py - Final Tracker Bot Code (Optimized for Railway/Cloud Hosting)

import os
import logging
import asyncio
from datetime import datetime, date, time, timedelta
import pytz
import psycopg2
from psycopg2.extras import RealDictCursor
from telegram.ext import Application, CommandHandler, ContextTypes
from telegram import Update
from apscheduler.schedulers.background import BackgroundScheduler

# ------------------------
# 1. Environment / Config (PORT is now dynamic)
# ------------------------
BOT_TOKEN = os.getenv("BOT_TOKEN")
DATABASE_URL = os.getenv("DATABASE_URL")
GROUP_CHAT_ID = int(os.getenv("GROUP_ID", 0))
THREAD_ID = int(os.getenv("THREAD_ID", 0)) if os.getenv("THREAD_ID") else None
# Railway/Cloud platforms usually provide PORT dynamically.
PORT = int(os.getenv("PORT", 8080))  # Default to 8080 if not set by platform
# WEBHOOK_HOST is now taken from Railway's environment (e.g., RAILWAY_STATIC_URL) or optional
# We will assume RAILWAY_STATIC_URL or a similar environment variable provides the URL.
# If not, the webhook setup might fail, but let's keep it clean for Railway environment.
WEBHOOK_URL = os.getenv("RAILWAY_STATIC_URL") or os.getenv("WEBHOOK_URL") 
if WEBHOOK_URL and not WEBHOOK_URL.endswith('/'):
    WEBHOOK_URL += '/'
    
telegram_bot_app = None
IST = pytz.timezone("Asia/Kolkata")

# ------------------------
# 2. Logging
# ------------------------
logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO
)

# ------------------------
# 3. Database Setup & Functions 
# (No changes needed, as this part is robust)
# ------------------------
def get_db_connection():
    try:
        conn = psycopg2.connect(DATABASE_URL)
        return conn
    except Exception as e:
        logging.error(f"DB connection error: {e}")
        return None

def setup_database():
    conn = get_db_connection()
    if not conn:
        return
    try:
        cur = conn.cursor()
        cur.execute("""
            CREATE TABLE IF NOT EXISTS members (
                user_id BIGINT PRIMARY KEY,
                username TEXT,
                submission_status TEXT,
                target_count INT DEFAULT 0,
                points INT DEFAULT 0,
                streak INT DEFAULT 0,
                last_completed_date DATE,
                last_updated TIMESTAMP
            );
        """)
        conn.commit()
        logging.info("Database setup completed.")
    except Exception as e:
        logging.error(f"Error in setup_database: {e}")
    finally:
        conn.close()

def add_member(user_id, username):
    conn = get_db_connection()
    if not conn:
        return
    try:
        cur = conn.cursor()
        cur.execute("""
            INSERT INTO members (user_id, username, submission_status, last_updated)
            VALUES (%s, %s, 'Pending', NOW())
            ON CONFLICT (user_id) DO UPDATE SET username = EXCLUDED.username, last_updated = NOW();
        """, (user_id, username))
        conn.commit()
    except Exception as e:
        logging.error(f"Error in add_member: {e}")
    finally:
        conn.close()

def fetch_member(user_id):
    conn = get_db_connection()
    if not conn:
        return None
    try:
        cur = conn.cursor(cursor_factory=RealDictCursor)
        cur.execute("SELECT * FROM members WHERE user_id=%s", (user_id,))
        return cur.fetchone()
    except Exception as e:
        logging.error(f"fetch_member error: {e}")
        return None
    finally:
        conn.close()

def mark_completed(user_id):
    today = datetime.now(IST).date()
    conn = get_db_connection()
    if not conn:
        return
    try:
        cur = conn.cursor(cursor_factory=RealDictCursor)
        cur.execute("SELECT points, streak, last_completed_date FROM members WHERE user_id=%s", (user_id,))
        row = cur.fetchone()
        
        if not row:
            cur.execute("""
                INSERT INTO members (user_id, submission_status, target_count, points, streak, last_completed_date, last_updated)
                VALUES (%s, 'Completed', 1, 10, 1, %s, NOW())
                ON CONFLICT (user_id) DO NOTHING;
            """, (user_id, today))
            conn.commit()
            return True

        pts, streak, last_date = row["points"], row["streak"], row["last_completed_date"]
        
        if last_date == today:
            return True # Already completed today

        yesterday = today - timedelta(days=1)
        if last_date == yesterday:
            streak += 1
            pts += 15
        else:
            streak = 1
            pts += 10

        cur.execute("""
            UPDATE members SET submission_status='Completed', target_count=target_count+1,
                points=%s, streak=%s, last_completed_date=%s, last_updated=NOW()
            WHERE user_id=%s;
        """, (pts, streak, today, user_id))
        conn.commit()
        return True
    except Exception as e:
        logging.error(f"mark_completed error: {e}")
    finally:
        conn.close()

def get_all_members():
    conn = get_db_connection()
    if not conn:
        return []
    try:
        cur = conn.cursor(cursor_factory=RealDictCursor)
        cur.execute("SELECT * FROM members")
        rows = cur.fetchall()
        return sorted(rows, key=lambda r: (r["points"], r["streak"]), reverse=True)
    except Exception as e:
        logging.error(f"get_all_members error: {e}")
        return []
    finally:
        conn.close()

# ------------------------
# 4. Telegram Commands (Time Constraints & Motivational Replies)
# ------------------------
async def start_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    add_member(user.id, user.username or user.first_name)
    await update.message.reply_text("🚀 **JOSH ON HAI!** Bot running smooth. Subah `/target` se goal set karo, aur raat ko `/done` se jeet ka elaan!")

# --- COMMAND: /target (5:00 AM to 9:00 AM) ---
async def set_target_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    current_time = datetime.now(IST).time()
    
    TARGET_START = time(5, 0, 0) # 5:00 AM
    TARGET_END = time(9, 0, 0)   # 9:00 AM

    if not (TARGET_START <= current_time <= TARGET_END):
        await update.message.reply_text(
            f"⏰ **ARRE O BHAI!** Abhi time nahi hua ya nikal gaya hai! Target set karne ka shubh muhurat sirf **5:00 AM se 9:00 AM (IST)** tak hai. **Waqt ki qadar kar!**"
        )
        return
        
    target_text = update.message.text.replace("/target", "", 1).strip()
    
    if not target_text:
        await update.message.reply_text(
            f"🎯 **AAG KAHAN HAI?** @{user.username or user.first_name}, Sirf \`/target\` nahi! **Goal kya hai, likh!** Fatafat likh, **5 AM se 9 AM** ka time hai, isko waste mat kar! Jaldi!"
            , parse_mode="Markdown"
        )
        return
        
    await update.message.reply_text(
        f"🔥 **SHER KI DAHAAD SUNO!** 🔥\n\n@{user.username or user.first_name}! Subah-subah ka josh alag hi hai! Target set hai: **{target_text}**.\n\nAb yaad rakhna, **shaam ki jeet, subah ki mehnat** se tay hoti hai. Raat **9 PM se 11 PM** ke beech aana, aur /done bolke record todna! **GO GET IT!**"
        , parse_mode="Markdown"
    )

# --- COMMAND: /done (9:00 PM to 11:00 PM) ---
async def done_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    current_time = datetime.now(IST).time()
    
    SUBMISSION_START = time(21, 0, 0) # 9:00 PM
    SUBMISSION_END = time(23, 0, 0)   # 11:00 PM
    
    if not (SUBMISSION_START <= current_time <= SUBMISSION_END):
        await update.message.reply_text(
            f"❌ **ABHI KAHEIN KI JALDI HAI?** Target submission ka time **9:00 PM se 11:00 PM (IST)** hai. Thoda sabar kar ya phir tu **late ho chuka hai!** Wait for the time window!"
        )
        return
        
    add_member(user.id, user.username or user.first_name)
    member = fetch_member(user.id)
    today = datetime.now(IST).date()
    
    if member and member.get('last_completed_date') == today:
        await update.message.reply_text(f"💯 **EK DIN MEIN DO BAAR? NAHI!** @{user.username or user.first_name}, Tu aaj ka kaam already khatam kar chuka hai. Shaanti se so ja! Kal naya challenge tera intezaar karega!\n\nTotal Points: **{member['points']}** | Current Streak: **{member['streak']}**"
        , parse_mode="Markdown")
        return
        
    mark_completed(user.id)
    member = fetch_member(user.id)
    
    await update.message.reply_text(
        f"👑 **BOSS! TU NE KAR DIKHAAYA!** 👑\n\n@{user.username or user.first_name} ne aaj ki jung jeet li! Ye hai asli consistency! 🔥 **JOSH HIGH HAI!**\n\n📈 Points: **{member['points']}** | 🔥 Streak: **{member['streak']}** days! Break mat hone dena, Varna KAL SE FIR ZERO!"
        , parse_mode="Markdown"
    )

async def status_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    members = get_all_members()
    if not members:
        await update.message.reply_text("No members yet.")
        return
    msg = "🚀 **JUNG KA MAIDAAN: LEADERBOARD!** 🚀\n\n"
    msg += "Dekh lo, kaun hai is race ka asli Khiladi! Haar mat maan na, agla number tera ho sakta hai!\n\n"
    for i, m in enumerate(members, 1):
        msg += f"{i}. @{m['username']} — {m['points']} pts | 🔥 {m['streak']} days | {m['submission_status']}\n"
    await update.message.reply_text(msg, parse_mode="Markdown")

# ------------------------
# 5. Scheduler Jobs (Automatic Reminders)
# ------------------------
def _get_send_args(text):
    """Helper function to create arguments for bot.send_message"""
    send_args = {"chat_id": GROUP_CHAT_ID, "text": text, "parse_mode": "Markdown"}
    if THREAD_ID:
        send_args["message_thread_id"] = THREAD_ID
    return send_args

async def send_morning_target_reminder():
    """Scheduled at 5:00 AM IST to remind members to set target."""
    global telegram_bot_app
    if GROUP_CHAT_ID == 0: return

    morning_msg = (
        "**BHOAKLII!** ☀️ Utho, Utho! Naya din, naya junoon! "
        "@all, jaldi se apna **Aaj Ka Target** `/target` command ke saath set karo! "
        "Target set nahi toh jeet nahi! **GO!**"
    )
    
    await telegram_bot_app.bot.send_message(**_get_send_args(morning_msg))

async def send_evening_completion_reminder():
    """Scheduled at 9:00 PM IST to remind members to mark completion."""
    global telegram_bot_app
    if GROUP_CHAT_ID == 0: return

    evening_msg = (
        "🔔 **DANGER ZONE!** 🔔 @all, Raat ke 9 baj chuke hain! Submission time shuru! "
        "Jaldi se apna **Completed Target** `/done` use karke bhejo. "
        "Abhi nahi toh kabhi nahi! Waqt hai sirf **11 PM** tak! **DEKHEIN KAUN JEETA!**"
    )
    
    await telegram_bot_app.bot.send_message(**_get_send_args(evening_msg))

async def send_leaderboard_job():
    """Scheduled at 11:01 PM IST to send the daily leaderboard."""
    global telegram_bot_app
    if GROUP_CHAT_ID == 0: return
    
    members = get_all_members()
    if not members:
        return
    
    msg = "🔥 **DAILY REPORT: KAUN JITA?** 🔥\n\n"
    msg += "Din khatam! Yahan hai performance report:\n\n"
    for i, m in enumerate(members, 1):
        msg += f"{i}. @{m['username']} — {m['points']} pts | 🔥 {m['streak']} | {m['submission_status']}\n"
        
    await telegram_bot_app.bot.send_message(**_get_send_args(msg))

# ------------------------
# 6. Main Bot Runner (Optimized for Railway/Cloud)
# ------------------------
def main():
    global telegram_bot_app
    
    # Check for mandatory environment variables
    if not BOT_TOKEN or not DATABASE_URL:
        logging.error("Essential environment variables (BOT_TOKEN, DATABASE_URL) are not set.")
        return
    
    # WARN if WEBHOOK_URL is not set, as webhook setup might fail without it
    if not WEBHOOK_URL:
        logging.warning("WEBHOOK_URL (RAILWAY_STATIC_URL) not set. Webhook setup might not work correctly.")
        
    setup_database()

    application = Application.builder().token(BOT_TOKEN).build()
    telegram_bot_app = application

    # Handlers
    application.add_handler(CommandHandler("start", start_command))
    application.add_handler(CommandHandler("done", done_command))
    application.add_handler(CommandHandler("status", status_command))
    application.add_handler(CommandHandler("target", set_target_command)) 

    # Scheduler
    scheduler = BackgroundScheduler(timezone="Asia/Kolkata")
    
    # Jobs: 5 AM, 9 PM, 11:01 PM IST
    scheduler.add_job(lambda: asyncio.create_task(send_morning_target_reminder()), "cron", hour=5, minute=0)
    scheduler.add_job(lambda: asyncio.create_task(send_evening_completion_reminder()), "cron", hour=21, minute=0)
    scheduler.add_job(lambda: asyncio.create_task(send_leaderboard_job()), "cron", hour=23, minute=1)
    
    scheduler.start()

    # Webhook setup (uses dynamic PORT and RAILWAY_STATIC_URL)
    logging.info(f"Starting Webhook on URL: {WEBHOOK_URL} and Port: {PORT}")
    
    if WEBHOOK_URL:
        application.run_webhook(
            listen="0.0.0.0",
            port=PORT,
            url_path=BOT_TOKEN,  
            webhook_url=f"{WEBHOOK_URL}{BOT_TOKEN}"
        )
    else:
        # Fallback to Polling if Webhook URL is missing (not recommended for 24/7 free tier)
        logging.warning("Webhook URL is missing. Falling back to Polling. This might drain Railway credits faster.")
        application.run_polling(poll_interval=5)

if __name__ == "__main__":
    main()
