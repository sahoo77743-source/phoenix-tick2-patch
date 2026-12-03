#!/usr/bin/env python3
"""Always keep a profit-lock limit one tick away from its trigger, then retry once."""
import os
import shutil
import py_compile

TARGET = "main.py"
BACKUP = "main.py.bak_tick2"
MARK = "tick gap"

TAIL = """    qty = await adjust_quantity(symbol, qty)
    if qty <= 0 or trigger <= 0 or limit_px <= 0:
        return None
    try:
        order = await client.futures_create_order(
            symbol=symbol,
            side="SELL" if side == "BUY" else "BUY",
            type="STOP",
            stopPrice=trigger,
            price=limit_px,
            quantity=qty,
            reduceOnly=True,
            timeInForce="GTC",
            workingType="CONTRACT_PRICE",
        )
    except Exception as e:
        logger.warning(f"⚠️ profit stop not placed {symbol} | old stop left live | {e}")
        return None
"""

NEW = """    qty = await adjust_quantity(symbol, qty)
    if qty <= 0 or trigger <= 0 or limit_px <= 0:
        return None
    order = None
    for attempt in (1, 2):
        try:
            order = await client.futures_create_order(
                symbol=symbol,
                side="SELL" if side == "BUY" else "BUY",
                type="STOP",
                stopPrice=trigger,
                price=limit_px,
                quantity=qty,
                reduceOnly=True,
                timeInForce="GTC",
                workingType="CONTRACT_PRICE",
            )
            break
        except Exception as e:
            if attempt == 1 and tick > 0 and "-4014" in str(e):
                limit_px = await adjust_price(limit_px - tick if side == "BUY" else limit_px + tick, symbol)
                logger.info(f"📏 tick retry {symbol} | trigger={trigger:.8g} limit={limit_px:.8g}")
                continue
            logger.warning(f"⚠️ profit stop not placed {symbol} | old stop left live | {e}")
            return None
"""

HEADS = [
"""    trigger = await adjust_price(px, symbol)
    cushion = max(trigger * 0.0012, 0.0)
    limit_px = trigger - cushion if side == "BUY" else trigger + cushion
    limit_px = await adjust_price(limit_px, symbol)
    if ensure_tick:
        try:
            tick = float((await get_symbol_precision(symbol)).get("tick_size") or 0)
        except Exception:
            tick = 0.0
        if tick > 0 and abs(float(limit_px) - float(trigger)) < tick:
            nudged = float(trigger) - tick if side == "BUY" else float(trigger) + tick
            limit_px = await adjust_price(nudged, symbol)
""",
"""    trigger = await adjust_price(px, symbol)
    cushion = max(trigger * 0.0012, 0.0)
    limit_px = trigger - cushion if side == "BUY" else trigger + cushion
    limit_px = await adjust_price(limit_px, symbol)
""",
]

HEAD_NEW = """    trigger = await adjust_price(px, symbol)
    tick = 0.0
    try:
        tick = float((await get_symbol_precision(symbol)).get("tick_size") or 0)
    except Exception:
        tick = 0.0
    # tick gap: the limit stays at least one exchange step from the trigger
    gap = max(trigger * 0.0012, tick)
    if side == "BUY":
        limit_px = await adjust_price(trigger - gap, symbol)
        if tick > 0 and limit_px >= trigger:
            limit_px = await adjust_price(trigger - tick, symbol)
    else:
        limit_px = await adjust_price(trigger + gap, symbol)
        if tick > 0 and limit_px <= trigger:
            limit_px = await adjust_price(trigger + tick, symbol)
"""


def fail(msg, text=None):
    shutil.copy2(BACKUP, TARGET)
    print(msg)
    if text is not None:
        i = text.find("profit stop not placed")
        if i >= 0:
            start = text.rfind("\n", 0, max(0, i - 1800))
            print("--- nearby ---")
            print(text[start:i + 80])
            print("--- end ---")
    print(f"restored from {BACKUP} — bot file was not changed")


def main():
    if not os.path.exists(TARGET):
        print(f"STOPPED missing {TARGET}")
        return
    shutil.copy2(TARGET, BACKUP)
    text = open(TARGET, encoding="utf-8").read().replace("\r\n", "\n").replace("\r", "\n")
    if MARK in text:
        fail("STOPPED tick gap is already in this file")
        return
    found = None
    for head in HEADS:
        old = head + TAIL
        if text.count(old) == 1:
            found = old
            break
    if found is None:
        fail("STOPPED neither stop block matched", text)
        return
    text = text.replace(found, HEAD_NEW + NEW, 1)
    open(TARGET, "w", encoding="utf-8").write(text)
    try:
        py_compile.compile(TARGET, doraise=True)
    except Exception as e:
        fail(f"STOPPED compile: {e}")
        return
    print("DONE pieces=1")
    print(f"backup={BACKUP}")


if __name__ == "__main__":
    main()
