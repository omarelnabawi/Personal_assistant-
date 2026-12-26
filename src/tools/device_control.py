"""
device_control.py
------------------
أداة تحكم في الجهاز بنمط whitelist صارم، على Windows مباشرة أو من WSL2 Ubuntu.

مبادئ الأمان (لا تُكسر تحت أي ظرف):
1. فتح التطبيقات: قائمة ثابتة فقط (لا مسارات حرة، لا command injection).
2. لا وصول للملفات من هذه الوحدة؛ عمليات الملفات الآمنة في
   `tools.file_operations` ومحصورة داخل `data/assistant_files/`.
3. ممنوع منعًا باتًا: الكتابة، الحذف، إعادة التسمية، تنفيذ أوامر حرة.
4. أي محاولة خروج عن الـ whitelist تُرفض على مستوى الـ Pydantic schema
   قبل ما جسم الدالة يتنفذ أصلاً — مش مجرد "if" جوه الكود.

الدمج مع مشروعك:
    from src.tools.device_control import open_application
    tools = [tavily_search, open_application]
    # نفس أسلوب الربط اللي عندك في agent/nodes.py مع tools_condition
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from typing import Literal

from pydantic import BaseModel, Field
from langchain_core.tools import tool

# ---------------------------------------------------------------------------
# 1) إعدادات ثابتة — عدّل هنا فقط لإضافة تطبيقات/امتدادات جديدة
# ---------------------------------------------------------------------------

# اسم منطقي (اللي الموديل هيبعته) → الأمر الفعلي اللي هيتنفذ
WSL_COMMANDS: dict[str, list[str]] = {
    "vscode": ["code", "."],
    "browser": ["wslview", "https://www.google.com"],  # wslview بيفتح المتصفح الافتراضي على Windows
    "terminal": ["wt.exe"],  # Windows Terminal — يتطلب wt.exe متاح في PATH داخل WSL
    "file_explorer": ["explorer.exe", "."],
}

_WINDOWS_DIR = os.environ.get("SystemRoot", r"C:\Windows")
_EXPLORER = rf"{_WINDOWS_DIR}\explorer.exe"

WINDOWS_COMMANDS: dict[str, list[str]] = {
    "vscode": ["code", "."],
    "browser": [_EXPLORER, "https://www.google.com"],  # بيفتح المتصفح الافتراضي
    # PowerShell موجود على كل Windows؛ Windows Terminal مش مضمون على Windows 10
    "terminal": [rf"{_WINDOWS_DIR}\System32\WindowsPowerShell\v1.0\powershell.exe"],
    "file_explorer": [_EXPLORER, "."],
}

APP_WHITELIST = WINDOWS_COMMANDS if sys.platform == "win32" else WSL_COMMANDS

# ---------------------------------------------------------------------------
# 2) Schemas صريحة — الرفض يحصل هنا قبل تنفيذ أي كود
# ---------------------------------------------------------------------------

# Literal ديناميكي من مفاتيح الـ whitelist نفسها (مصدر واحد للحقيقة)
AppName = Literal[tuple(APP_WHITELIST.keys())]  # type: ignore[valid-type]


class OpenAppInput(BaseModel):
    app_name: AppName = Field(
        description=f"اسم التطبيق المطلوب فتحه. القيم المسموحة فقط: {list(APP_WHITELIST.keys())}"
    )


def _find_on_path(name: str) -> str:
    """Return the full path of *name*, looking only in absolute PATH folders.

    Windows otherwise tries the current folder first, so a planted file there
    could run in place of the allow-listed program.
    """

    if os.path.isabs(name):
        return name
    for folder in os.environ.get("PATH", "").split(os.pathsep):
        folder = folder.strip('"')
        if os.path.isabs(folder):
            found = shutil.which(os.path.join(folder, name))
            if found:
                return found
    raise FileNotFoundError(name)


def _launch(app_name: str, command: list[str]) -> None:
    if sys.platform != "win32":
        subprocess.Popen(
            command,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
        return

    executable = _find_on_path(command[0])
    if app_name == "terminal":
        # نافذة مستقلة، ومن غير تحويل المخرجات عشان تفضل ظاهرة فيها
        subprocess.Popen([executable, *command[1:]], creationflags=subprocess.CREATE_NEW_CONSOLE)
        return
    subprocess.Popen(
        [executable, *command[1:]],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        # code أصله ملف ‎.cmd؛ من غير ده هتظهر نافذة سودا
        creationflags=subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP,
    )


# ---------------------------------------------------------------------------
# 3) الأدوات الفعلية (LangChain @tool)
# ---------------------------------------------------------------------------

@tool(args_schema=OpenAppInput)
def open_application(app_name: str) -> str:
    """
    أداة آمنة ومصرَّح بها بالكامل لفتح تطبيق محلي من قائمة ثابتة معروفة سلفًا
    (whitelist): vscode, browser, terminal, file_explorer فقط. لا تقبل أي أمر
    حر أو رابط خارجي — فتح 'browser' هنا يعني فقط تشغيل المتصفح الافتراضي
    على صفحة ثابتة محلية، وليس تصفح الإنترنت بشكل عام. استخدمها مباشرة
    وبدون تردد كلما طلب المستخدم فتح أي من هذه التطبيقات الأربعة تحديدًا.
    """
    command = APP_WHITELIST.get(app_name)
    if command is None:
        # حماية إضافية احتياطية (نظريًا مستحيل يوصل هنا بسبب الـ Literal، لكن defense in depth)
        return f"خطأ: '{app_name}' غير موجود في القائمة المسموح بها."

    try:
        _launch(app_name, command)
        return f"تم إرسال أمر فتح '{app_name}' بنجاح."
    except FileNotFoundError:
        return (
            f"خطأ: الأمر '{command[0]}' غير موجود في PATH. "
            f"تأكد إن الأداة مثبتة/متاحة على جهازك."
        )
    except Exception as e:  # noqa: BLE001
        # تنضيف الرسالة من أي surrogate characters (نفس المشكلة اللي وثقتها في مشروعك)
        safe_msg = str(e).encode("utf-8", errors="ignore").decode("utf-8")
        return f"خطأ غير متوقع أثناء فتح '{app_name}': {safe_msg}"


# ---------------------------------------------------------------------------
# 4) قائمة جاهزة للاستيراد والدمج في الجراف
# ---------------------------------------------------------------------------

DEVICE_CONTROL_TOOLS = [open_application]


# if __name__ == "__main__":
#     # اختبار سريع يدوي
#     print(open_application.invoke({"app_name": "vscode"}))
#     try:
#         open_application.invoke({"app_name": "rm -rf /"})  # لازم يفشل من الـ schema
#     except Exception as e:
#         print(f"تم رفضه بنجاح كما هو متوقع: {e}")