"""
Real Trading Functions - Handles actual Bybit API trading operations
"""
import time
from typing import Dict, Any, List, Optional
from pybit.unified_trading import HTTP


def ensure_cross_and_leverage(
    session: HTTP, 
    category: str, 
    symbol: str, 
    leverage: int, 
    trade_mode: int
) -> None:
    """
    Set margin mode (cross/isolated) and leverage for a symbol.
    
    Args:
        session: Bybit HTTP session
        category: "linear" or "inverse"
        symbol: Trading pair (e.g., "BTCUSDT")
        leverage: Leverage value (e.g., 10)
        trade_mode: 0=cross margin, 1=isolated margin
    """
    try:
        # Set margin mode
        session.set_margin_mode(
            category=category,
            symbol=symbol,
            tradeMode=trade_mode,
            buyLeverage=str(leverage),
            sellLeverage=str(leverage)
        )
        print(f"Set {symbol} leverage={leverage}x, mode={'cross' if trade_mode==0 else 'isolated'}")
    except Exception as e:
        print(f"Margin/leverage setup: {e}")


def get_equity_usdt(session: HTTP) -> float:
    """
    Get account equity in USDT.
    
    Returns:
        float: Account equity in USDT
    """
    try:
        wallet = session.get_wallet_balance(accountType="UNIFIED", coin="USDT")
        if wallet and wallet.get("retCode") == 0:
            coins = wallet.get("result", {}).get("list", [])
            if coins:
                coin_data = coins[0].get("coin", [])
                for c in coin_data:
                    if c.get("coin") == "USDT":
                        equity = float(c.get("equity", 0))
                        print(f"Account equity: {equity:.2f} USDT")
                        return equity
        return 10000.0  # Default fallback
    except Exception as e:
        print(f"Error getting equity: {e}")
        return 10000.0


def mid(session: HTTP, category: str, symbol: str) -> float:
    """
    Get mid price (average of bid and ask) for a symbol.
    
    Returns:
        float: Mid price
    """
    try:
        ticker = session.get_tickers(category=category, symbol=symbol)
        if ticker and ticker.get("retCode") == 0:
            data = ticker.get("result", {}).get("list", [])[0]
            bid = float(data.get("bid1Price", 0))
            ask = float(data.get("ask1Price", 0))
            if bid > 0 and ask > 0:
                return (bid + ask) / 2.0
    except Exception as e:
        print(f"Error getting mid price: {e}")
    return 0.0


def calc_qty_by_risk(
    equity: float, 
    entry_price: float, 
    stop_loss: float, 
    risk_pct: float
) -> float:
    """
    Calculate position quantity based on risk percentage.
    
    Args:
        equity: Account equity in USDT
        entry_price: Entry price
        stop_loss: Stop loss price
        risk_pct: Risk percentage (e.g., 1.0 for 1%)
    
    Returns:
        float: Position quantity
    """
    if entry_price <= 0 or stop_loss <= 0:
        return 0.0
    
    risk_amount = equity * (risk_pct / 100.0)
    price_diff = abs(entry_price - stop_loss)
    
    if price_diff <= 0:
        return 0.0
    
    qty = risk_amount / price_diff
    print(f"Calculated qty: {qty:.4f} (risk={risk_pct}%, diff={price_diff:.2f})")
    return qty


def place_entry(
    session: HTTP,
    category: str,
    symbol: str,
    side: str,
    order_type: str,
    price: Optional[float],
    qty: float,
    reduce_only: bool
) -> Dict[str, Any]:
    """
    Place an entry order (limit or market).
    
    Args:
        session: Bybit HTTP session
        category: "linear" or "inverse"
        symbol: Trading pair
        side: "Buy" or "Sell"
        order_type: "Limit" or "Market"
        price: Limit price (None for market orders)
        qty: Order quantity
        reduce_only: True for reduce-only orders
    
    Returns:
        dict: Order response
    """
    try:
        params = {
            "category": category,
            "symbol": symbol,
            "side": side,
            "orderType": order_type,
            "qty": str(qty),
            "reduceOnly": reduce_only
        }
        
        if order_type == "Limit" and price:
            params["price"] = str(price)
        
        result = session.place_order(**params)
        print(f"Entry order placed: {result}")
        return result.get("result", {})
    except Exception as e:
        print(f"Error placing entry order: {e}")
        return {}


def wait_fill(
    session: HTTP,
    category: str,
    symbol: str,
    order_id: str,
    qty: float,
    timeout_sec: int,
    fallback_to_market: bool,
    side: str,
    reduce_only: bool
) -> bool:
    """
    Wait for an order to fill, with optional market fallback.
    
    Args:
        session: Bybit HTTP session
        category: "linear" or "inverse"
        symbol: Trading pair
        order_id: Order ID to monitor
        qty: Expected fill quantity
        timeout_sec: Timeout in seconds
        fallback_to_market: If True, place market order if limit doesn't fill
        side: "Buy" or "Sell"
        reduce_only: True for reduce-only orders
    
    Returns:
        bool: True if filled successfully
    """
    start = time.time()
    
    while time.time() - start < timeout_sec:
        try:
            order = session.get_open_orders(category=category, symbol=symbol, orderId=order_id)
            if order and order.get("retCode") == 0:
                orders = order.get("result", {}).get("list", [])
                if not orders:
                    # Order not in open orders = filled or cancelled
                    print(f"Order {order_id} filled or closed")
                    return True
        except Exception as e:
            print(f"Error checking order: {e}")
        
        time.sleep(2)
    
    # Timeout reached
    print(f"Order {order_id} not filled within {timeout_sec}s")
    
    if fallback_to_market:
        print("Placing market order as fallback...")
        try:
            session.cancel_order(category=category, symbol=symbol, orderId=order_id)
        except Exception:
            pass
        
        market_order = place_entry(session, category, symbol, side, "Market", None, qty, reduce_only)
        return bool(market_order.get("orderId"))
    
    return False


def set_stop(
    session: HTTP,
    category: str,
    symbol: str,
    stop_price: float,
    reduce_only: bool
) -> None:
    """
    Set stop loss for a position.
    
    Args:
        session: Bybit HTTP session
        category: "linear" or "inverse"
        symbol: Trading pair
        stop_price: Stop loss price
        reduce_only: True for reduce-only orders
    """
    try:
        session.set_trading_stop(
            category=category,
            symbol=symbol,
            stopLoss=str(stop_price),
            slTriggerBy="LastPrice"
        )
        print(f"Stop loss set at {stop_price}")
    except Exception as e:
        print(f"Error setting stop loss: {e}")


def place_targets(
    session: HTTP,
    category: str,
    symbol: str,
    side: str,
    total_qty: float,
    targets: List[Dict[str, Any]],
    reduce_only: bool
) -> List[Dict[str, Any]]:
    """
    Place take profit orders.
    
    Args:
        session: Bybit HTTP session
        category: "linear" or "inverse"
        symbol: Trading pair
        side: "Buy" or "Sell" (opposite of entry for TPs)
        total_qty: Total position quantity
        targets: List of dicts with 'price' and 'pct' keys
        reduce_only: True for reduce-only orders
    
    Returns:
        list: List of placed orders with order details
    """
    placed = []
    tp_side = "Sell" if side == "Buy" else "Buy"
    
    for target in targets:
        try:
            tp_price = target["price"]
            tp_pct = target["pct"]
            tp_qty = round(total_qty * tp_pct / 100.0, 4)
            
            if tp_qty <= 0:
                continue
            
            result = session.place_order(
                category=category,
                symbol=symbol,
                side=tp_side,
                orderType="Limit",
                qty=str(tp_qty),
                price=str(tp_price),
                reduceOnly=True
            )
            
            order_info = result.get("result", {})
            placed.append({
                "orderId": order_info.get("orderId"),
                "price": tp_price,
                "qty": tp_qty
            })
            print(f"TP placed: {tp_qty} @ {tp_price}")
        except Exception as e:
            print(f"Error placing TP: {e}")
    
    return placed


def monitor_breakeven_after_tp1(
    session: HTTP,
    category: str,
    symbol: str,
    tp1_qty: float,
    timeout_sec: int,
    reduce_only: bool
) -> float:
    """
    Monitor position and move stop loss to breakeven after TP1 fills.
    
    Args:
        session: Bybit HTTP session
        category: "linear" or "inverse"
        symbol: Trading pair
        tp1_qty: Quantity of first take profit
        timeout_sec: Maximum time to monitor
        reduce_only: True for reduce-only orders
    
    Returns:
        float: New breakeven price (0 if not moved)
    """
    start = time.time()
    initial_qty = None
    
    while time.time() - start < timeout_sec:
        try:
            position = session.get_positions(category=category, symbol=symbol)
            if position and position.get("retCode") == 0:
                positions = position.get("result", {}).get("list", [])
                if positions:
                    pos = positions[0]
                    current_qty = float(pos.get("size", 0))
                    avg_price = float(pos.get("avgPrice", 0))
                    
                    if initial_qty is None:
                        initial_qty = current_qty
                    
                    # Check if TP1 filled (qty reduced)
                    if current_qty < initial_qty - (tp1_qty * 0.9):
                        print(f"TP1 detected, moving SL to breakeven at {avg_price}")
                        set_stop(session, category, symbol, avg_price, reduce_only)
                        return avg_price
        except Exception as e:
            print(f"Error monitoring breakeven: {e}")
        
        time.sleep(5)
    
    return 0.0