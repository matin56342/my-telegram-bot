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
        print("⚠️ MGRAM_API_KEY تنظیم نشده — درآمدزایی MGRAM غیرفعال است.")
except Exception as e:
    mgram_client = None
    print(f"⚠️ خطا در بارگذاری mgram-sdk: {e}")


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
    if not mgram_client:
        return []
    try:
        res = mgram_client.get_tasks(user_id)
        res = _resolve_maybe_async(res)

        if isinstance(res, list):
            return res

        if isinstance(res, dict):
            if res.get("skip"):
                return []
            tasks = res.get("tasks") or res.get("pending") or res.get("items")
            if isinstance(tasks, list):
                return tasks
            return []

        if res is not None:
            if getattr(res, "skip", False):
                return []
            tasks = (
                getattr(res, "tasks", None)
                or getattr(res, "pending", None)
                or getattr(res, "items", None)
            )
            if tasks:
                return list(tasks)

        return []
    except Exception as e:
        print(f"❌ خطای MGRAM get_tasks: {e}")
        return []


def check_sponsor_tasks(user_id, task_ids):
    if not mgram_client:
        return False
    try:
        res = mgram_client.check_tasks(user_id, task_ids)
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
        print(f"❌ خطای MGRAM check_tasks: {e}")
        return False


def build_tasks_keyboard(tasks, action_code=""):
    kb = types.InlineKeyboardMarkup(row_width=1)
    task_ids = []

    for task in tasks:
        tid = _task_attr(task, "id", "task_id")
        link = _task_attr(task, "link", "url")
        text = _task_attr(task, "button_text", "title", "text", default="📢 عضویت")

        if link:
            kb.add(types.InlineKeyboardButton(text=str(text), url=str(link)))
        if tid is not None:
            task_ids.append(str(tid))

    cb = f"mgram_check:{','.join(task_ids)}:{action_code}"
    if len(cb.encode("utf-8")) > 64:
        cb = f"mgram_check:{','.join(task_ids[:5])}:{action_code}"

    kb.add(types.InlineKeyboardButton("✅ بررسی تسک‌ها", callback_data=cb))
    return kb
