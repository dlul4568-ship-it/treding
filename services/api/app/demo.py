"""Made-up example data, in CoinSwitch's documented format. Only shown when asked for, always labelled DEMO."""

PORTFOLIO = [
    {"currency": "BTC", "name": "Bitcoin", "main_balance": "0.0105", "blocked_balance_order": "0", "buy_average_price": 4100000, "invested_value": 43136.1,
     "invested_value_excluding_fee": 43050, "current_value": 46725, "sell_rate": 4450000, "is_average_price_available": True, "is_delisted_coin": False},
    {"currency": "ETH", "name": "Ethereum", "main_balance": "0.15", "blocked_balance_order": "0.05", "buy_average_price": 182000, "invested_value": 36472.8,
     "invested_value_excluding_fee": 36400, "current_value": 32672.6, "sell_rate": 163363, "is_average_price_available": True, "is_delisted_coin": False},
    {"currency": "SHIB", "name": "Shiba Inu", "main_balance": "1500000", "blocked_balance_order": "0", "buy_average_price": 0, "invested_value": 0,
     "invested_value_excluding_fee": 0, "current_value": 957, "sell_rate": 0.000638, "is_average_price_available": False, "is_delisted_coin": False},
    {"currency": "INR", "name": "Indian Rupee", "main_balance": 5200.5, "blocked_balance_order": 0, "invested_value": 0, "current_value": 5200.5},
]
WALLET = {"base_asset_balances": [{"base_asset": "USDT", "balances": {"total_balance": "310.20", "total_available_balance": "268.05"}}],
          "asset": [{"symbol": "SOLUSDT", "position_margin": "30.10"}, {"symbol": "DOGEUSDT", "position_margin": "12.05"}]}
POSITIONS = [
    {"symbol": "SOLUSDT", "position_side": "LONG", "leverage": "5", "position_size": "1.2", "position_margin": "30.10", "avg_entry_price": "125.40",
     "mark_price": "129.85", "unrealised_pnl": "5.34", "liquidation_price": "101.20", "status": "OPEN"},
    {"symbol": "DOGEUSDT", "position_side": "LONG", "leverage": "10", "position_size": "300", "position_margin": "12.05", "avg_entry_price": "0.38607",
     "mark_price": "0.38231", "unrealised_pnl": "1.42", "liquidation_price": "0.3486", "status": "OPEN"},
]
FILLS = [
    {"trade_id": "demo-1", "symbol": "SOLUSDT", "side": "BUY", "price": "125.40", "quantity": "3", "quote_quantity": "376.20", "realised_pnl": "0", "fee": "0.19", "fee_asset": "USDT"},
    {"trade_id": "demo-2", "symbol": "SOLUSDT", "side": "SELL", "price": "131", "quantity": "1.8", "quote_quantity": "235.80", "realised_pnl": "10.08", "fee": "0.12", "fee_asset": "USDT"},
    {"trade_id": "demo-3", "symbol": "DOGEUSDT", "side": "BUY", "price": "0.38607", "quantity": "300", "quote_quantity": "115.821", "realised_pnl": "0", "fee": "0.06", "fee_asset": "USDT"},
    {"trade_id": "demo-4", "symbol": "BTCUSDT", "side": "BUY", "price": "50000", "quantity": "0.01", "quote_quantity": "500", "realised_pnl": "0", "fee": "0.25", "fee_asset": "USDT"},
    {"trade_id": "demo-5", "symbol": "BTCUSDT", "side": "SELL", "price": "48500", "quantity": "0.01", "quote_quantity": "485", "realised_pnl": "-15", "fee": "0.24", "fee_asset": "USDT"},
]
SPOT_OPEN = [{"order_id": "demo-a", "symbol": "ETH/INR", "price": 190000, "average_price": 0, "orig_qty": 0.05, "executed_qty": 0, "status": "OPEN", "side": "SELL", "created_time": 1798300800000}]
FUTURES_OPEN = [{"order_id": "demo-b", "symbol": "SOLUSDT", "side": "SELL", "status": "RAISED", "order_type": "LIMIT", "quantity": "1.2", "exec_quantity": "0", "price": "140", "reduce_only": True, "created_at": 1798290000000}]
SPOT_CLOSED = [
    {"order_id": "demo-c", "symbol": "XRP/INR", "side": "BUY", "average_price": 180, "executed_qty": 100, "status": "EXECUTED"},
    {"order_id": "demo-d", "symbol": "XRP/INR", "side": "SELL", "average_price": 195, "executed_qty": 100, "status": "EXECUTED"},
]
RATE = "94.20"
