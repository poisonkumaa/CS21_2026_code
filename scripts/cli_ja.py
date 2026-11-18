"""Japanese command-line diagnostics without changing machine-readable codes."""

from __future__ import annotations

import argparse
import errno
import json
import re
import subprocess
import sys


def format_error(error: BaseException) -> str:
    """Explain common library failures in Japanese, retaining paths and locations."""
    if isinstance(error, json.JSONDecodeError):
        return f"JSONの書式が不正です（{error.lineno}行{error.colno}列）。括弧・引用符・カンマを確認してください。"
    if isinstance(error, UnicodeError):
        return "文字コードを読み取れません。ファイルをUTF-8で保存してください。"
    if isinstance(error, OSError):
        messages = {
            errno.ENOENT: "ファイルまたはディレクトリが見つかりません",
            errno.EEXIST: "同名のファイルまたはディレクトリが既に存在します。別の出力先を指定してください",
            errno.EACCES: "アクセスが拒否されました。権限やファイルの使用状況を確認してください",
            errno.EPERM: "この操作を実行する権限がありません",
            errno.ENOTDIR: "ディレクトリではないパスが指定されています",
            errno.EISDIR: "ファイルが必要な場所にディレクトリが指定されています",
            errno.ENOSPC: "保存先の空き容量が不足しています",
            errno.ENOEXEC: "実行ファイルの形式がこの環境に対応していません",
            errno.ENAMETOOLONG: "ファイル名またはパスが長すぎます",
            errno.EROFS: "保存先は読み取り専用です",
            errno.EBUSY: "ファイルまたはデバイスが使用中です",
        }
        message = messages.get(error.errno, "ファイル・ディレクトリまたは外部プログラムの操作に失敗しました")
        filenames = [str(path) for path in (error.filename, error.filename2) if path is not None]
        suffix = "：" + " → ".join(filenames) if filenames else ""
        code = getattr(error, "winerror", None) or error.errno
        return message + suffix + (f"（OSエラーコード: {code}）" if code is not None else "")
    if isinstance(error, subprocess.TimeoutExpired):
        return f"外部プログラムが制限時間の{error.timeout}秒以内に終了しませんでした。"
    if isinstance(error, subprocess.CalledProcessError):
        return f"外部プログラムの実行に失敗しました（終了コード: {error.returncode}）。実行時の診断情報を確認してください。"
    if isinstance(error, ImportError):
        package = f"「{error.name}」" if error.name else ""
        return f"必要なPythonライブラリ{package}を読み込めません。使用中のPython環境と依存ライブラリを確認してください。"
    if isinstance(error, KeyError):
        key = str(error.args[0]) if error.args else "不明"
        return f"必要な項目「{key}」がありません。入力ファイルの形式を確認してください。"
    if isinstance(error, MemoryError):
        return "処理に必要なメモリを確保できません。対象の問題数や規模を小さくしてください。"
    message = str(error)
    if re.search(r"[ぁ-んァ-ヶ一-龯]", message):
        return message
    return f"処理に失敗しました（{type(error).__name__}）。入力内容と実行環境を確認してください。"


def argument_message(message: str) -> str:
    """Translate argparse's generated messages; option names/values stay intact."""
    prefixes = {
        "the following arguments are required: ": "次の必須引数を指定してください：",
        "unrecognized arguments: ": "認識できない引数があります：",
    }
    for prefix, replacement in prefixes.items():
        if message.startswith(prefix):
            return replacement + message[len(prefix):]
    match = re.fullmatch(r"argument (.+?): (.+)", message)
    if match:
        option, reason = match.groups()
        exact = {
            "expected one argument": "値を1つ指定してください",
            "expected at least one argument": "値を1つ以上指定してください",
            "expected at most one argument": "値は1つまで指定できます",
        }
        if reason in exact:
            return f"引数 {option}：{exact[reason]}。"
        value = re.fullmatch(r"invalid (int|float|[^ ]+) value: (.+)", reason)
        if value:
            label = {"int": "整数", "float": "数値"}.get(value[1], value[1])
            return f"引数 {option} には{label}を指定してください。指定値：{value[2]}"
        choice = re.fullmatch(r"invalid choice: (.+) \(choose from (.+)\)", reason)
        if choice:
            return f"引数 {option} の指定値 {choice[1]} は無効です。選択肢：{choice[2]}"
        count = re.fullmatch(r"expected (\d+) arguments?", reason)
        if count:
            return f"引数 {option} には値を{count[1]}個指定してください。"
        if reason.startswith("not allowed with argument "):
            return f"引数 {option} と {reason[len('not allowed with argument '):]} は同時に指定できません。"
        if re.search(r"[ぁ-んァ-ヶ一-龯]", reason):
            return f"引数 {option}：{reason}"
    ambiguous = re.fullmatch(r"ambiguous option: (.+?) could match (.+)", message)
    if ambiguous:
        return f"引数 {ambiguous[1]} の省略形を特定できません。完全な名前で指定してください。候補：{ambiguous[2]}"
    return "引数の指定が正しくありません。--help で使用方法を確認してください。"


class JapaneseHelpFormatter(argparse.HelpFormatter):
    def add_usage(self, usage, actions, groups, prefix=None):
        super().add_usage(usage, actions, groups, prefix or "使い方: ")


class JapaneseArgumentParser(argparse.ArgumentParser):
    def __init__(self, *args, **kwargs):
        kwargs.setdefault("formatter_class", JapaneseHelpFormatter)
        super().__init__(*args, **kwargs)
        self._positionals.title = "位置引数"
        self._optionals.title = "オプション"
        for action in self._actions:
            if isinstance(action, argparse._HelpAction):
                action.help = "このヘルプを表示して終了します"

    def error(self, message):
        self.print_usage(sys.stderr)
        self.exit(2, f"{self.prog}: エラー: {argument_message(message)}\n")
