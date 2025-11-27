import os, json, asyncio, threading
from typing import Dict, Any, List
from dotenv import load_dotenv
from pybit.unified_trading import HTTP
import asyncio
asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
from telegram import Update
from telegram.ext import ApplicationBuilder, CommandHandler, MessageHandler, filters, ContextTypes
import re
from signal_parser import parse_signal
# Real trading functions
from trading_real import (
    ensure_cross_and_leverage, get_equity_usdt, mid,
    calc_qty_by_risk, place_entry, wait_fill, set_stop,
    place_targets, monitor_breakeven_after_tp1
)
# Demo trading functions
import trading_demo as demo


STATE_FILE = "config.json"
ACCOUNTS_FILE = "accounts.json"

DEFAULT_STATE = {
    "trading_enabled": False,
    "channel_ids": [],
    "risk_pct": 1.0,
    "breakeven_after_tp1": True,
    "category": "linear",
    "fill_timeout_sec": 90,
    "fallback_to_market": True,
    "order_type": "limit_mid",
    "demo_mode": False
}


def load_json(path: str, fallback: Dict[str, Any]):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return fallback.copy()


def save_json(path: str, data: Dict[str, Any]):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def mask(s: str) -> str:
    if not s:
        return ""
    if len(s) <= 6:
        return "*" * len(s)
    return s[:3] + "*" * (len(s) - 6) + s[-3:]


# ─────────────────────────────
#  BASIC COMMANDS
# ─────────────────────────────

async def cmd_start(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    st = load_json(STATE_FILE, DEFAULT_STATE)
    msg = (
        "Bybit Telegram TradeBot v2 (Demo Enabled)\n\n"
        f"Trading: {'ON' if st['trading_enabled'] else 'OFF'}\n"
        f"Demo Mode: {'ON' if st['demo_mode'] else 'OFF'}\n"
        f"Channels: {st['channel_ids']}\n"
        f"Risk %: {st['risk_pct']}\n"
        f"Breakeven after TP1: {st['breakeven_after_tp1']}\n\n"
        "Commands:\n"
        "/start_trading, /stop_trading\n"
        "/add_channel <id or @username>\n"
        "/remove_channel <id>\n"
        "/list_channels\n"
        "/add_account <label> <testnet:true|false> <api_key> <api_secret>\n"
        "/remove_account <label>\n"
        "/list_accounts\n"
        "/demo_on, /demo_off, /demo_status, /demo_tp <symbol> <n>, /demo_sl <symbol>\n"
        "/status"
    )
    await update.effective_chat.send_message(msg)


async def cmd_status(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    st = load_json(STATE_FILE, DEFAULT_STATE)
    accs = load_json(ACCOUNTS_FILE, {"accounts": []})["accounts"]
    demo_pos = demo.list_positions()
    await update.effective_chat.send_message(
        f"Trading: {'ON' if st['trading_enabled'] else 'OFF'}\n"
        f"Demo: {'ON' if st['demo_mode'] else 'OFF'}\n"
        f"Channels: {st['channel_ids']}\n"
        f"Risk %: {st['risk_pct']}\n"
        f"Accounts: {[a['label'] for a in accs]}\n"
        f"Demo positions: {len(demo_pos)} open"
    )


async def cmd_start_trading(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    st = load_json(STATE_FILE, DEFAULT_STATE)
    st["trading_enabled"] = True
    save_json(STATE_FILE, st)
    await update.effective_chat.send_message("Trading ENABLED.")


async def cmd_stop_trading(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    st = load_json(STATE_FILE, DEFAULT_STATE)
    st["trading_enabled"] = False
    save_json(STATE_FILE, st)
    await update.effective_chat.send_message("Trading DISABLED.")


# ─────────────────────────────
#  DEMO MODE COMMANDS
# ─────────────────────────────

async def cmd_demo_on(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    st = load_json(STATE_FILE, DEFAULT_STATE)
    st["demo_mode"] = True
    save_json(STATE_FILE, st)
    await update.effective_chat.send_message("Demo Mode: ON (simulated trading).")


async def cmd_demo_off(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    st = load_json(STATE_FILE, DEFAULT_STATE)
    st["demo_mode"] = False
    save_json(STATE_FILE, st)
    await update.effective_chat.send_message("Demo Mode: OFF (real API/testnet).")


async def cmd_demo_status(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    pos = demo.list_positions()
    if not pos:
        await update.effective_chat.send_message("Demo: no open positions.")
        return
    lines = []
    for p in pos:
        tps = ",".join(
            [f"{i+1}:{'X' if t['filled'] else t['qty']}@{t['price']}" for i, t in enumerate(p['targets'])]
        )
        lines.append(
            f"{p['account']} {p['symbol']} {p['side']} qty={p['qty']} avg={p['avg']} SL={p['stop']} | {tps}"
        )
    await update.effective_chat.send_message("Demo positions:\n" + "\n".join(lines))


async def cmd_demo_tp(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    msg = update.message or update.channel_post
    text = msg.text
    args = []
    match = re.search(r'^\s*@\w+\s*/demo_tp\s+(.+)', text)
    if match:
        args = match.group(1).strip().split()
    else:
        args = ctx.args                                                                             
    if len(args) < 2:
        await update.effective_chat.send_message("Usage: /demo_tp <symbol> <n>")
        return
    sym = args[0].upper()
    n = int(args[1])
    hits = demo.hit_tp(sym, n)
    if not hits:
        await update.effective_chat.send_message("No matching demo positions/targets.")
        return
    await update.effective_chat.send_message(
        "TP filled:\n" + "\n".join([f"{h['account']} {h['symbol']} TP{h['tp']} rem={h['rem_qty']}" for h in hits])
    )
    if n == 1:
        moves = demo.move_sl_to_breakeven(sym)
        if moves:
            await update.effective_chat.send_message(
                "SL moved to BE:\n" + "\n".join([f"{m['account']} {m['symbol']} -> {m['be']}" for m in moves])
            )


async def cmd_demo_sl(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    msg = update.message or update.channel_post
    text = msg.text
    args = []
    match = re.search(r'^\s*@\w+\s*/demo_sl\s+(.+)', text)
    if match:
        args = match.group(1).strip().split()
    else:
        args = ctx.args

    if not args:
        await update.effective_chat.send_message("Usage: /demo_sl <symbol>")
        return

    sym = args[0].upper()
    
    closed = demo.hit_sl(sym)
    if not closed:
        await update.effective_chat.send_message("No demo positions to stop.")
        return
    await update.effective_chat.send_message(
        "Stopped at SL:\n"
        + "\n".join([f"{c['account']} {c['symbol']} SL={c['stop']} qty={c['qty_closed']}" for c in closed])
    )
# ─────────────────────────────
#  CHANNEL MANAGEMENT COMMANDS
# ─────────────────────────────

async def cmd_add_channel(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    msg = update.message or update.channel_post
    text = msg.text
    args = []
    match = re.search(r'^\s*@\w+\s*/demo_tp\s+(.+)', text)
    if match:
        args = match.group(1).strip().split()
    else:
        args = ctx.args 
    if not args:
        await update.effective_chat.send_message("Usage: /add_channel <id or @username>")
        return
    ch = args[0]
    st = load_json(STATE_FILE, DEFAULT_STATE)
    if ch not in st["channel_ids"]:
        st["channel_ids"].append(ch)
        save_json(STATE_FILE, st)
        await update.effective_chat.send_message(f"Channel added: {ch}")
    else:
        await update.effective_chat.send_message("Channel already monitored.")


async def cmd_remove_channel(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    msg = update.message or update.channel_post
    text = msg.text
    args = []
    match = re.search(r'^\s*@\w+\s*/demo_tp\s+(.+)', text)
    if match:
        args = match.group(1).strip().split()
    else:
        args = ctx.args 
    if not args:
        await update.effective_chat.send_message("Usage: /remove_channel <id>")
        return
    ch = args[0]
    st = load_json(STATE_FILE, DEFAULT_STATE)
    if ch in st["channel_ids"]:
        st["channel_ids"].remove(ch)
        save_json(STATE_FILE, st)
        await update.effective_chat.send_message(f"Channel removed: {ch}")
    else:
        await update.effective_chat.send_message("Channel not found.")


async def cmd_list_channels(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    st = load_json(STATE_FILE, DEFAULT_STATE)
    if not st["channel_ids"]:
        await update.effective_chat.send_message("No channels monitored yet.")
    else:
        await update.effective_chat.send_message(f"Monitored channels: {st['channel_ids']}")


# ─────────────────────────────
#  ACCOUNT MANAGEMENT COMMANDS
# ─────────────────────────────

async def cmd_add_account(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    msg = update.message or update.channel_post
    text = msg.text
    args = []
    match = re.search(r'^\s*@\w+\s*/demo_tp\s+(.+)', text)
    if match:
        args = match.group(1).strip().split()
    else:
        args = args 
    if len(args) < 4:
        await update.effective_chat.send_message(
            "Usage: /add_account <label> <testnet:true|false> <api_key> <api_secret>"
        )
        return
    label, testnet_str, api_key, api_secret = args[0], args[1].lower(), args[2], args[3]
    testnet = testnet_str in ("true", "1", "yes", "y")
    accs = load_json(ACCOUNTS_FILE, {"accounts": []})
    found = False
    for a in accs["accounts"]:
        if a["label"] == label:
            a.update({"api_key": api_key, "api_secret": api_secret, "testnet": testnet})
            found = True
    if not found:
        accs["accounts"].append({"label": label, "api_key": api_key, "api_secret": api_secret, "testnet": testnet})
    save_json(ACCOUNTS_FILE, accs)
    await update.effective_chat.send_message(
        f"Account {'updated' if found else 'added'}: {label} (testnet={testnet})"
    )


async def cmd_remove_account(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    msg = update.message or update.channel_post
    text = msg.text
    args = []
    match = re.search(r'^\s*@\w+\s*/demo_tp\s+(.+)', text)
    if match:
        args = match.group(1).strip().split()
    else:
        args = args 
    if not args:
        await update.effective_chat.send_message("Usage: /remove_account <label>")
        return
    label = args[0]
    accs = load_json(ACCOUNTS_FILE, {"accounts": []})
    before = len(accs["accounts"])
    accs["accounts"] = [a for a in accs["accounts"] if a["label"] != label]
    save_json(ACCOUNTS_FILE, accs)
    await update.effective_chat.send_message(
        f"Account removed: {label}" if len(accs["accounts"]) < before else "Account not found."
    )


async def cmd_list_accounts(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    accs = load_json(ACCOUNTS_FILE, {"accounts": []})["accounts"]
    if not accs:
        await update.effective_chat.send_message("No accounts configured.")
        return
    lines = [f"- {a['label']} (testnet={a['testnet']}) key={mask(a['api_key'])}" for a in accs]
    await update.effective_chat.send_message("Accounts:\n" + "\n".join(lines))


# ─────────────────────────────
#  MESSAGE FILTERING & HANDLING
# ─────────────────────────────

def from_monitored_channel(update: Update, st: Dict[str, Any]) -> bool:
    """Check if message came from or was forwarded from a monitored channel."""

    chs = set(st["channel_ids"])

    if not chs:
        print('Please add channels to fetch info from')
        return False

    msg = update.effective_message

    # FORWARDED MESSAGE CHECK (python-telegram-bot v20+)
    if msg.sender_chat:
        sender_id = str(msg.sender_chat.id)
        sender_username = msg.sender_chat.username

    if sender_id in chs or (sender_username and sender_username in chs):
        return True


    return False



async def handle_message(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """Handle incoming Telegram messages (signals)."""
    st = load_json(STATE_FILE, DEFAULT_STATE)
    if not st["trading_enabled"]:
        return
    
    if not from_monitored_channel(update, st):
        return

    text = update.effective_message.text or ""
    sig = parse_signal(text)
    if sig["Error"]:
        await update.effective_chat.send_message(sig["Error"])
        return
    # if not sig["symbol"] or not sig["stop_loss"] or not sig["targets"]:
    #     await update.effective_chat.send_message(f"⚠️ Invalid signal format. Missing symbol, stop loss, or targets.")
    #     return

    await execute_signal(update, ctx, sig, st)
# ─────────────────────────────
#  EXECUTION (DEMO + REAL)
# ─────────────────────────────

async def execute_signal(update: Update, ctx: ContextTypes.DEFAULT_TYPE, sig, st):
    accs = load_json(ACCOUNTS_FILE, {"accounts": []})["accounts"]

    # If not demo and no accounts, stop.
    if not st["demo_mode"] and not accs:
        await update.effective_chat.send_message(
            "No accounts configured. Use /add_account first or enable /demo_on."
        )
        return

    symbol = sig["symbol"]
    side = sig["side"]
    leverage = sig["leverage"]
    trade_mode = sig["trade_mode"]
    entry_low = sig["entry_low"]
    entry_high = sig["entry_high"]
    stop_loss = sig["stop_loss"] or sig["Stop Loss"]
    target_prices = sig["targets"]

    n_targets = max(1, len(target_prices))
    pct_each = round(100.0 / n_targets, 4)
    targets_cfg = [{"price": p, "pct": pct_each} for p in target_prices]

    # Midpoint entry if range given
    entry_price = (entry_low + entry_high) / 2.0 if (entry_low and entry_high) else entry_low

    await update.effective_chat.send_message(
        f"⚙️ Executing {symbol} {side} {leverage}x | SL {stop_loss} | TPs {target_prices} | "
        f"Mode={'DEMO' if st['demo_mode'] else 'REAL'}"
    )

    # DEMO MODE: no API calls, simulate a single pseudo-account "DEMO"
    if st["demo_mode"]:
        eq = demo.get_equity_usdt_demo("DEMO")
        qty = calc_qty_by_risk(eq, entry_price, stop_loss, st.get("risk_pct", 1.0))
        if qty <= 0:
            await update.effective_chat.send_message("DEMO qty <= 0 — adjust risk or check SL/entry.")
            return

        demo.open_position("DEMO", symbol, side, entry_price, qty, stop_loss, targets_cfg)
        await update.effective_chat.send_message(
            f"🟢[DEMO] Entry filled @ {entry_price} qty={qty}\n"
            f"🛡️ SL={stop_loss}\n"
            f"🎯 TPs={target_prices}\n"
            f"Use /demo_tp {symbol} 1 (etc.) to simulate fills or /demo_sl {symbol}."
        )
        return

    # REAL / TESTNET: iterate all configured accounts
    for a in accs:
        label = a["label"]
        testnet = a["testnet"]
        api_key = a["api_key"]
        api_secret = a["api_secret"]

        # Build session for this account
        sess = HTTP(testnet=testnet, api_key=api_key, api_secret=api_secret, timeout=10)

        # Setup leverage & margin
        ensure_cross_and_leverage(sess, st.get("category", "linear"), symbol, leverage, trade_mode)

        # Compute size by risk
        eq = get_equity_usdt(sess)
        qty = calc_qty_by_risk(eq, entry_price, stop_loss, st.get("risk_pct", 1.0))
        if qty <= 0:
            await update.effective_chat.send_message(f"❗[{label}] qty<=0 (eq={eq:.2f}) — skipped.")
            continue

        # Entry order (limit-mid or market)
        order_type = "Limit" if st.get("order_type") == "limit_mid" else "Market"
        price_arg = entry_price if order_type == "Limit" else None
        await update.effective_chat.send_message(
            f"🟢[{label}] Entry {order_type} {side} {qty} {symbol} @ {price_arg or 'MARKET'}"
        )
        entry = place_entry(
            sess, st.get("category", "linear"), symbol, side, order_type, price_arg, qty, False
        )

        ok = wait_fill(
            sess,
            st.get("category", "linear"),
            symbol,
            entry.get("orderId", ""),
            qty,
            st.get("fill_timeout_sec", 90),
            st.get("fallback_to_market", True),
            side,
            False,
        )
        if not ok:
            await update.effective_chat.send_message(f"❌[{label}] Entry not filled and fallback failed.")
            continue

        await update.effective_chat.send_message(f"✅[{label}] Entry filled.")

        # Stop-loss
        set_stop(sess, st.get("category", "linear"), symbol, stop_loss, False)
        await update.effective_chat.send_message(f"🛡️[{label}] Stop set: {stop_loss}")

        # Take-profits (reduce-only)
        placed = place_targets(
            sess, st.get("category", "linear"), symbol, side, qty, targets_cfg, False
        )
        tps_info = ", ".join([f"{p['qty']}@{p['price']}" for p in placed])
        await update.effective_chat.send_message(f"🎯[{label}] TPs placed: {tps_info}")

        # Breakeven after TP1 (background watcher)
        if st.get("breakeven_after_tp1", True) and placed:
            tp1_qty = placed[0].get("qty", max(1, int(qty * pct_each / 100.0)))

            def be_task():
                be = monitor_breakeven_after_tp1(
                    sess, st.get("category", "linear"), symbol, tp1_qty, 3600, False
                )
                if be > 0:
                    asyncio.run_coroutine_threadsafe(
                        update.effective_chat.send_message(
                            f"🔁[{label}] Breakeven moved to {be} after TP1."
                        ),
                        ctx.application.loop,
                    )

            threading.Thread(target=be_task, daemon=True).start()


# ─────────────────────────────
#  BOOTSTRAP
# ─────────────────────────────

async def main():
    load_dotenv()

    token = os.getenv("TELEGRAM_BOT_TOKEN")
    if not token:
        print("Set TELEGRAM_BOT_TOKEN in .env")
        return

    # Ensure state files exist
    if not os.path.exists(STATE_FILE):
        from dotenv import dotenv_values
        st = DEFAULT_STATE.copy()
        env = dotenv_values()
        if env.get("DEFAULT_RISK_PCT"):
            try:
                st["risk_pct"] = float(env["DEFAULT_RISK_PCT"])
            except Exception:
                pass
        with open(STATE_FILE, "w", encoding="utf-8") as f:
            json.dump(st, f, ensure_ascii=False, indent=2)

    if not os.path.exists(ACCOUNTS_FILE):
        with open(ACCOUNTS_FILE, "w", encoding="utf-8") as f:
            json.dump({"accounts": []}, f, ensure_ascii=False, indent=2)

    # Build Telegram app
    app = ApplicationBuilder().token(token).build()

    # Core commands
    app.add_handler(CommandHandler("start", cmd_start))
    app.add_handler(CommandHandler("status", cmd_status))
    app.add_handler(CommandHandler("start_trading", cmd_start_trading))
    app.add_handler(CommandHandler("stop_trading", cmd_stop_trading))

    # Channels
    app.add_handler(CommandHandler("add_channel", cmd_add_channel))
    app.add_handler(CommandHandler("remove_channel", cmd_remove_channel))
    app.add_handler(CommandHandler("list_channels", cmd_list_channels, filters=filters.Regex(r'^/list_channels(@\w+)?')))

    # Accounts
    app.add_handler(CommandHandler("add_account", cmd_add_account))
    app.add_handler(CommandHandler("remove_account", cmd_remove_account))
    app.add_handler(CommandHandler("list_accounts", cmd_list_accounts))

    # Demo commands
    app.add_handler(CommandHandler("demo_on", cmd_demo_on))
    app.add_handler(CommandHandler("demo_off", cmd_demo_off))
    app.add_handler(CommandHandler("demo_status", cmd_demo_status))
    app.add_handler(CommandHandler("demo_tp", cmd_demo_tp))
    app.add_handler(CommandHandler("demo_sl", cmd_demo_sl))

    # Message handler for signals
    # app.add_handler(MessageHandler(filters.TEXT & (~filters.COMMAND), handle_message))
    app.add_handler(MessageHandler(
    filters.TEXT & 
    ~filters.COMMAND & 
    ~filters.Regex(r'^\s*@\w+\s*/'),  # Exclude @botname /command patterns
    handle_message
    ))

    BOT = "pytrade23_bot"
    def cmd_regex(cmd):
        return rf'^\s*@{BOT}\s*/{cmd}\b'
    
    #Group Command handling
    app.add_handler(MessageHandler(filters.Regex(cmd_regex('demo_sl')),cmd_demo_sl))
    app.add_handler(MessageHandler(filters.Regex(cmd_regex("demo_tp")),cmd_demo_tp))
    app.add_handler(MessageHandler(filters.Regex(cmd_regex("demo_on")), cmd_demo_on))
    app.add_handler(MessageHandler(filters.Regex(cmd_regex("demo_off")), cmd_demo_off))
    app.add_handler(MessageHandler(filters.Regex(cmd_regex("demo_status")), cmd_demo_status))

    app.add_handler(MessageHandler(filters.Regex(cmd_regex("list_accounts")), cmd_list_accounts))
    app.add_handler(MessageHandler(filters.Regex(cmd_regex("remove_account")), cmd_remove_account))
    app.add_handler(MessageHandler(filters.Regex(cmd_regex("add_account")), cmd_add_account))

    app.add_handler(MessageHandler(filters.Regex(cmd_regex("list_channels")), cmd_list_channels))
    app.add_handler(MessageHandler(filters.Regex(cmd_regex("remove_channel")), cmd_remove_channel))
    app.add_handler(MessageHandler(filters.Regex(cmd_regex("add_channel")), cmd_add_channel))

    app.add_handler(MessageHandler(filters.Regex(cmd_regex("stop_trading")), cmd_stop_trading))
    app.add_handler(MessageHandler(filters.Regex(cmd_regex("start_trading")), cmd_start_trading))
    app.add_handler(MessageHandler(filters.Regex(cmd_regex("status")), cmd_status))
    app.add_handler(MessageHandler(filters.Regex(cmd_regex("start")), cmd_start))


    print("Bot started. Press Ctrl+C to stop.")
    await app.run_polling()


if __name__ == "__main__":
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
    import nest_asyncio
    nest_asyncio.apply()  # allows nested loops

    import asyncio
    asyncio.get_event_loop().run_until_complete(main())


