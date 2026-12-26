import os
import asyncio
import inspect
from telebot import types

mgram_client = None
MGRAM_API_KEY = os.environ.get("MGRAM_API_KEY")

try:
    from mgram_sdk import Mgram
    if MGRAM_API_KEY:
        mgram_client = Mgram(MGRAM_API_KEY)
        print("✅ MGRAM SDK initialized.")
    else:
        print("⚠️ MGRAM_API_KEY تنظیم نشده — تسک‌ها غیرفعال.")
except Exception as e:
    mgram_client = None
    print(f"⚠️ خطا در mgram-sdk: {e}")


def _resolve_maybe_async(value):
    if inspect.iscoroutine(value):
        try:
            return asyncio.run(value)
        except RuntimeError:
            loop = asyncio.new_event_loop()
            try:
                return loop.run_until_complete(value)
            finally:
                loop.close()
    return value


def _task_attr(task, *names, default=""):
    for name in names:
        if isinstance(task, dict) and task.get(name) is not None:
            return task[name]
        if hasattr(task, name):
            val = getattr(task, name)
            if val is not None:
                return val
    return default


def get_sponsor_tasks(user_id):
    """دریافت لیست تسک‌های اسپانسری از MGRAM"""
    if not mgram_client:
        print(f"[DEBUG MGRAM] mgram_client is None!")
        return []
    try:
        res = mgram_client.get_tasks(user_id)
        print(f"[DEBUG MGRAM] get_tasks({user_id}) raw => {res}")
        res = _resolve_maybe_async(res)
        print(f"[DEBUG MGRAM] get_tasks resolved => {res}")

        if isinstance(res, list):
            print(f"[DEBUG MGRAM] ✅ {len(res)} tasks as list")
            return res

        if isinstance(res, dict):
            if res.get("skip"):
                print(f"[DEBUG MGRAM] ⚠️ SKIP, reason: {res.get('reason', '?')}")
                return []
            tasks = res.get("tasks") or res.get("pending") or res.get("items")
            if isinstance(tasks, list):
                print(f"[DEBUG MGRAM] ✅ {len(tasks)} tasks in dict")
                return tasks
            return []

        if res is not None:
            if getattr(res, "skip", False):
                print(f"[DEBUG MGRAM] ⚠️ object skip, reason: {getattr(res, 'reason', '?')}")
                return []
            tasks = (
                getattr(res, "tasks", None)
                or getattr(res, "pending", None)
                or getattr(res, "items", None)
            )
            if tasks:
                print(f"[DEBUG MGRAM] ✅ {len(tasks)} tasks as object")
                return list(tasks)

        print(f"[DEBUG MGRAM] ❌ empty result")
        return []
    except Exception as e:
        print(f"❌ MGRAM get_tasks error: {e}")
        return []


def check_sponsor_tasks(user_id, task_ids):
    """بررسی انجام تسک‌ها"""
    if not mgram_client:
        return False
    try:
        res = mgram_client.check_tasks(user_id, task_ids)
        print(f"[DEBUG MGRAM] check_tasks({user_id}, {task_ids}) => {res}")
        res = _resolve_maybe_async(res)

        if isinstance(res, bool):
            return res

        if isinstance(res, dict):
            for key in ("skip", "ok", "success", "completed", "done"):
                if key in res:
                    return bool(res[key])
            if str(res.get("status", "")).lower() in ("ok", "success", "completed", "done"):
                return True
            return False

        if res is not None:
            for attr in ("skip", "ok", "success", "completed", "done"):
                if hasattr(res, attr):
                    return bool(getattr(res, attr))
            if str(getattr(res, "status", "")).lower() in ("ok", "success", "completed", "done"):
                return True

        return False
    except Exception as e:
        print(f"❌ MGRAM check_tasks error: {e}")
        return False


def build_tasks_keyboard(tasks):
    kb = types.InlineKeyboardMarkup(row_width=1)
    task_ids = []
    for task in tasks:
        tid = _task_attr(task, "id", "task_id")
        link = _task_attr(task, "link", "url")
        text = _task_attr(task, "button_text", "title", "text", default="📢 عضویت")
        if link:
            kb.add(types.InlineKeyboardButton(f"🔵 {text}", url=str(link)))
        if tid is not None:
            task_ids.append(str(tid))
    cb = f"mgram_check:{','.join(task_ids)}"
    if len(cb.encode("utf-8")) > 64:
        cb = f"mgram_check:{','.join(task_ids[:5])}"
    kb.add(types.InlineKeyboardButton("🟢 بررسی تسک‌ها", callback_data=cb))
    return kb
