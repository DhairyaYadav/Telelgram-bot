"""
Signal Parser - Extracts trading signal information from text messages
"""
import re
from typing import Dict, Any, Optional, List


def parse_signal(text: str) -> Dict[str, Any]:
    """
    Parse a trading signal from text message.
    
    Expected format:
    🔴 SHORT / 🟢 LONG
    Symbol: BTCUSDT
    Leverage: 10x
    Entry: 45000 - 45500 (or single price)
    Stop Loss: 46000
    Target 1: 44000
    Target 2: 43000
    Target 3: 42000
    
    Returns dict with: symbol, side, leverage, trade_mode, entry_low, entry_high, 
                       stop_loss, targets
    """
    result = {
        "symbol": None,
        "side": None,
        "leverage": 1,
        "trade_mode": 0,  # 0=cross, 1=isolated
        "entry_low": None,
        "entry_high": None,
        "stop_loss": None,
        "targets": [],
        "Error": None
    }
    
    text = text.strip()
    lines = text.split('\n')
    
    # Detect side (LONG/SHORT)
    side_match = re.search(r'(LONG|SHORT|BUY|SELL)', text, re.IGNORECASE)
    if side_match:
        side_str = side_match.group(1).upper()
        if side_str in ("LONG", "BUY"):
            result["side"] = "Buy"
        elif side_str in ("SHORT", "SELL"):
            result["side"] = "Sell"
    
    # Parse each line
    for line in lines:
        line = line.strip()
        
        # Symbol
        symbol_match = re.search(r'Symbol[:\s]+([A-Z0-9]+)', line, re.IGNORECASE)
        if symbol_match:
            result["symbol"] = symbol_match.group(1).upper()
            continue
        
        # Leverage
        leverage_match = re.search(r'Leverage[:\s]+(\d+)', line, re.IGNORECASE)
        if leverage_match:
            result["leverage"] = int(leverage_match.group(1))
            continue
        
        # Entry (can be range or single value)
        entry_match = re.search(r'Entry[:\s]+([\d.]+)(?:\s*[-–]\s*([\d.]+))?', line, re.IGNORECASE)
        if entry_match:
            result["entry_low"] = float(entry_match.group(1))
            if entry_match.group(2):
                result["entry_high"] = float(entry_match.group(2))
            else:
                result["entry_high"] = result["entry_low"]
            continue
        
        # Stop Loss
        sl_match = re.search(r'\b(?:SL|Stop\s*Loss)\b[:\s]*([\d.]+)', line, re.IGNORECASE)
        if sl_match:
            result["stop_loss"] = float(sl_match.group(1))
            continue
        
        # Targets (Target 1, Target 2, TP1, TP2, etc.)
        target_match = re.search(r'\b(?:TP|Targets?|Take\s*Profit)\b[:\s]+([\d.,\s]+)', line, re.IGNORECASE)
        if target_match:
            targets_raw = target_match.group(1)  # NOT group(2)
            targets = [float(t.strip()) for t in targets_raw.split(",") if t.strip()]
            result["targets"].extend(targets)
            continue

    
    # Validate minimum required fields
    if not result["symbol"]:
        print("No symbol")
        result["Error"] = f"⚠️ Invalid signal format. Missing symbol."
        return result  # Invalid signal
    
    if not result["side"]:
        print("No side")
        result["Error"] = f"⚠️ Invalid signal format. Missing side."
        return result  # Invalid signal
    
    if result["entry_low"] is None:
        print("NO entry_low")
        return result  # Invalid signal
    
    if result["stop_loss"] is None:
        print("No stop_loss")
        result["Error"] = f"⚠️ Invalid signal format. Missing stop_loss."
        return result  # Invalid signal
    
    if not result["targets"]:
        print("No targets")
        result["Error"] = f"⚠️ Invalid signal format. targets."
        return result  # Invalid signal
    
    return result


def format_signal_summary(sig: Dict[str, Any]) -> str:
    """Format parsed signal into readable summary"""
    if not sig["symbol"]:
        return "Invalid signal"
    
    entry_str = f"{sig['entry_low']}"
    if sig['entry_high'] and sig['entry_high'] != sig['entry_low']:
        entry_str = f"{sig['entry_low']} - {sig['entry_high']}"
    
    targets_str = ", ".join([str(t) for t in sig['targets']])
    
    return (
        f"Signal: {sig['symbol']} {sig['side']} {sig['leverage']}x\n"
        f"Entry: {entry_str}\n"
        f"Stop Loss: {sig['stop_loss']}\n"
        f"Targets: {targets_str}"
    )


# Test examples
if __name__ == "__main__":
    # Test signal 1
    test_signal_1 = """
🔴 SHORT
Symbol: BTCUSDT
Leverage: 10x
Entry: 45000 - 45500
Stop Loss: 46000
Target 1: 44000
Target 2: 43000
Target 3: 42000
    """
    
    result = parse_signal(test_signal_1)
    print("Test Signal 1:")
    print(format_signal_summary(result))
    print("\nParsed data:", result)
    print("\n" + "="*50 + "\n")
    
    # Test signal 2 (single entry)
    test_signal_2 = """
🟢 LONG
Symbol: ETHUSDT
Leverage: 5x
Entry: 2500
Stop Loss: 2450
Target 1: 2550
Target 2: 2600
    """
    
    result2 = parse_signal(test_signal_2)
    print("Test Signal 2:")
    print(format_signal_summary(result2))
    print("\nParsed data:", result2)