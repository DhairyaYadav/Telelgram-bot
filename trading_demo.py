"""
Demo Trading Functions - Simulates trading without real API calls
"""
from typing import Dict, Any, List, Optional
import json
import os

DEMO_POSITIONS_FILE = "demo_positions.json"
DEMO_EQUITY = 10000.0  # Starting demo equity in USDT


def load_demo_positions() -> List[Dict[str, Any]]:
    """Load demo positions from file"""
    if not os.path.exists(DEMO_POSITIONS_FILE):
        print("No demo file!")
        return []
    try:
        with open(DEMO_POSITIONS_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return []


def save_demo_positions(positions: List[Dict[str, Any]]) -> None:
    """Save demo positions to file"""
    with open(DEMO_POSITIONS_FILE, "w", encoding="utf-8") as f:
        json.dump(positions, f, ensure_ascii=False, indent=2)


def get_equity_usdt_demo(account_label: str) -> float:
    """
    Get demo account equity.
    
    Args:
        account_label: Account identifier
    
    Returns:
        float: Demo equity in USDT
    """
    # In a real implementation, you'd track P&L
    # For now, return fixed demo equity
    return DEMO_EQUITY


def open_position(
    account_label: str,
    symbol: str,
    side: str,
    entry_price: float,
    qty: float,
    stop_loss: float,
    targets: List[Dict[str, Any]]
) -> Dict[str, Any]:
    """
    Open a demo position.
    
    Args:
        account_label: Account identifier
        symbol: Trading pair
        side: "Buy" or "Sell"
        entry_price: Entry price
        qty: Position quantity
        stop_loss: Stop loss price
        targets: List of target configs with 'price' and 'pct'
    
    Returns:
        dict: Created position
    """
    positions = load_demo_positions()
    
    # Format targets
    formatted_targets = []
    for t in targets:
        formatted_targets.append({
            "price": t["price"],
            "qty": round(qty * t["pct"] / 100.0, 4),
            "filled": False
        })
    
    position = {
        "account": account_label,
        "symbol": symbol,
        "side": side,
        "qty": qty,
        "avg": entry_price,
        "stop": stop_loss,
        "targets": formatted_targets,
        "be_moved": False
    }
    
    positions.append(position)
    save_demo_positions(positions)
    
    print(f"[DEMO] Opened {side} {qty} {symbol} @ {entry_price}")
    return position


def list_positions() -> List[Dict[str, Any]]:
    """
    Get all open demo positions.
    
    Returns:
        list: All open demo positions
    """
    return load_demo_positions()


def find_positions_by_symbol(symbol: str) -> List[Dict[str, Any]]:
    """
    Find all demo positions for a specific symbol.
    
    Args:
        symbol: Trading pair
    
    Returns:
        list: Matching positions
    """
    positions = load_demo_positions()
    return [p for p in positions if p["symbol"].upper() == symbol.upper()]


def hit_tp(symbol: str, tp_number: int) -> List[Dict[str, Any]]:
    """
    Simulate take profit hit for a symbol.
    
    Args:
        symbol: Trading pair
        tp_number: Target number (1-indexed)
    
    Returns:
        list: List of hits with account, symbol, tp, and remaining qty
    """
    positions = load_demo_positions()
    hits = []
    
    for pos in positions:
        if pos["symbol"].upper() != symbol.upper():
            continue
        
        if tp_number <= 0 or tp_number > len(pos["targets"]):
            continue
        
        target = pos["targets"][tp_number - 1]
        
        if target["filled"]:
            continue  # Already filled
        
        # Mark as filled
        target["filled"] = True
        pos["qty"] -= target["qty"]
        
        hits.append({
            "account": pos["account"],
            "symbol": pos["symbol"],
            "tp": tp_number,
            "rem_qty": pos["qty"]
        })
    
    save_demo_positions(positions)
    return hits


def move_sl_to_breakeven(symbol: str) -> List[Dict[str, Any]]:
    """
    Move stop loss to breakeven for all positions of a symbol.
    
    Args:
        symbol: Trading pair
    
    Returns:
        list: List of moves with account, symbol, and new BE price
    """
    positions = load_demo_positions()
    moves = []
    
    for pos in positions:
        if pos["symbol"].upper() != symbol.upper():
            continue
        
        if pos["be_moved"]:
            continue  # Already at breakeven
        
        # Move SL to entry (breakeven)
        pos["stop"] = pos["avg"]
        pos["be_moved"] = True
        
        moves.append({
            "account": pos["account"],
            "symbol": pos["symbol"],
            "be": pos["avg"]
        })
    
    save_demo_positions(positions)
    return moves


def hit_sl(symbol: str) -> List[Dict[str, Any]]:
    """
    Simulate stop loss hit for a symbol (closes all positions).
    
    Args:
        symbol: Trading pair
    
    Returns:
        list: List of closed positions with details
    """
    positions = load_demo_positions()
    closed = []
    remaining = []
    
    for pos in positions:
        if pos["symbol"].upper() == symbol.upper():
            closed.append({
                "account": pos["account"],
                "symbol": pos["symbol"],
                "stop": pos["stop"],
                "qty_closed": pos["qty"]
            })
        else:
            remaining.append(pos)
    
    save_demo_positions(remaining)
    return closed


def close_position(account_label: str, symbol: str) -> bool:
    """
    Close a specific demo position.
    
    Args:
        account_label: Account identifier
        symbol: Trading pair
    
    Returns:
        bool: True if position was found and closed
    """
    positions = load_demo_positions()
    initial_count = len(positions)
    
    positions = [
        p for p in positions 
        if not (p["account"] == account_label and p["symbol"].upper() == symbol.upper())
    ]
    
    save_demo_positions(positions)
    return len(positions) < initial_count


def clear_all_positions() -> int:
    """
    Clear all demo positions.
    
    Returns:
        int: Number of positions cleared
    """
    positions = load_demo_positions()
    count = len(positions)
    save_demo_positions([])
    return count


# Test functions
if __name__ == "__main__":
    # Clear existing positions
    clear_all_positions()
    
    # Test opening a position
    print("Opening demo position...")
    pos = open_position(
        account_label="DEMO",
        symbol="BTCUSDT",
        side="Buy",
        entry_price=45000.0,
        qty=0.1,
        stop_loss=44000.0,
        targets=[
            {"price": 46000.0, "pct": 33.33},
            {"price": 47000.0, "pct": 33.33},
            {"price": 48000.0, "pct": 33.34}
        ]
    )
    
    print("\nAll positions:")
    for p in list_positions():
        print(f"  {p['account']} {p['symbol']} {p['side']} qty={p['qty']}")
    
    print("\nHitting TP1...")
    hits = hit_tp("BTCUSDT", 1)
    for h in hits:
        print(f"  {h['account']} {h['symbol']} TP{h['tp']} remaining={h['rem_qty']}")
    
    print("\nMoving to breakeven...")
    moves = move_sl_to_breakeven("BTCUSDT")
    for m in moves:
        print(f"  {m['account']} {m['symbol']} BE={m['be']}")
    
    print("\nPositions after TP1:")
    for p in list_positions():
        print(f"  {p['account']} {p['symbol']} qty={p['qty']} SL={p['stop']}")