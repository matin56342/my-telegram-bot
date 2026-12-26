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


def _call_get_tasks_safely(user_id, **kwargs):
    """
    فراخوانی get_tasks با پارامترهای مجاز SDK.
    اگر SDK پارامتری را قبول نکند، آن را حذف می‌کند تا TypeError ندهد.
    """
    try:
        sig = inspect.signature(mgram_client.get_tasks)
        params = sig.parameters
        has_var_kw = any(
            p.kind == inspect.Parameter.VAR_KEYWORD for p in params.values()
        )
        filtered = {
            k: v for k, v in kwargs.items()
            if has_var_kw or k in params
        }
    except Exception:
        filtered = {}

    try:
        return mgram_client.get_tasks(user_id, **filtered), filtered
    except TypeError:
        # اگر باز هم TypeError داد، بدون پارامتر اضافه صدا بزن
        return mgram_client.get_tasks(user_id), {}


def get_sponsor_tasks(user_id):
    """
    دریافت لیست تسک‌های MGRAM با چند حالت تست (زبان و limit).
    """
    if not mgram_client:
        print("[DEBUG MGRAM] mgram_client is None!")
        return []

    try:
        try:
            print(f"[DEBUG MGRAM] get_tasks signature: {inspect.signature(mgram_client.get_tasks)}")
        except Exception:
            pass

        attempts = [
            {"language_code": "en", "limit": 10},
            {"language_code": "ru", "limit": 10},
            {"limit": 10},
            {"language_code": "en"},
            {},
        ]

        for kwargs in attempts:
            try:
                raw, used_kwargs = _call_get_tasks_safely(user_id, **kwargs)
            except Exception as e:
                print(f"[DEBUG MGRAM] call failed with {kwargs}: {e}")
                continue

            res = _resolve_maybe_async(raw)

            status = getattr(res, "status", None)
            if status is None and isinstance(res, dict):
                status = res.get("status")

            skip = getattr(res, "skip", None)
            if skip is None and isinstance(res, dict):
                skip = res.get("skip")

            print(
                f"[DEBUG MGRAM] used={used_kwargs} => "
                f"skip={skip}, status={status}, raw={res}"
            )

            tasks = []
            if isinstance(res, list):
                tasks = res
            elif isinstance(res, dict):
                if not res.get("skip"):
                    tasks = res.get("tasks") or res.get("pending") or res.get("items") or []
            elif res is not None:
                if not getattr(res, "skip", False):
                    tasks = (
                        getattr(res, "tasks", None)
                        or getattr(res, "pending", None)
                        or getattr(res, "items", None)
                        or []
                    )

            if tasks:
                tasks_list = list(tasks)
                print(f"[DEBUG MGRAM] ✅ {len(tasks_list)} tasks found with used={used_kwargs}")
                return tasks_list

        print("[DEBUG MGRAM] ❌ no tasks returned in any attempt")
        return []

    except Exception as e:
        print(f"❌ MGRAM get_tasks error: {e}")
        return []


def check_sponsor_tasks(user_id, task_ids):
    """
    بررسی انجام شدن تسک‌ها.
    """
    if not mgram_client:
        return False

    try:
        res = mgram_client.check_tasks(user_id, task_ids)
        print(f"[DEBUG MGRAM] check_tasks({user_id}, {task_ids}) raw => {res}")
        res = _resolve_maybe_async(res)
        print(f"[DEBUG MGRAM] check_tasks resolved => {res}")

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
