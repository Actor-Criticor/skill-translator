# -*- coding: utf-8 -*-
"""scaffold.py —— 建立工作目录 / 收尾归档（skill-translator 的目录契约实现）

用法：
    python scaffold.py init <英文论文.pdf> [--name 名字] [--base 父目录] [--json]
    python scaffold.py finish --work <工作目录> [--json]

init —— 开工前：
    1. 在 --base（默认 PDF 所在目录）下创建 <名字>/；
       名字优先取 --name；否则取 PDF 文件名（去扩展名）；
       若文件名无意义（1.pdf / paper.pdf / 论文.pdf / 未命名 …），读 PDF 标题兜底（元数据 title → 首页最大字号）。
    2. 把该 PDF 移进新目录（跨盘自动退化为复制+删除）。
    3. 写 <名字>/.translator-meta.json，记录源 PDF 名与时间。
    4. 打印工作目录绝对路径（后续 extract/build 的 --out / --work 都用它）。

finish —— 收尾：
    1. 取 <work>/paper/paper.pdf 复制为 <work>/<源文件名去扩展名>中文版.pdf；
    2. 建 <work>/存档/；
    3. 把 <work> 下除「源 PDF」「译文 PDF」「存档/」以外的所有文件/目录移进 存档/。
    最终 <work> 下只留两个 PDF 和一个 存档/。

设计约束：
    * 只用标准库 + PyMuPDF（标题探测时才 import fitz，没有也能跑）。
    * 路径一律 os.path.abspath，不用 Path.resolve()（Windows 上对不存在路径会返回相对路径）。
    * 幂等：finish 重复执行会报"paper/paper.pdf 不存在"，不会二次归档。
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import sys
import time
from pathlib import Path
from typing import Optional, Sequence, Tuple

META_NAME = ".translator-meta.json"
ARCHIVE_DIR = "存档"
DEFAULT_NAME = "未命名论文"
ARXIV_STEM = re.compile(r"^\d{4}\.\d{4,5}(v\d+)?$", re.I)
GENERIC_STEM = re.compile(
    r"^(?:\d{1,4}|paper|main|document|doc|download|file|untitled|new|test|misc|"
    r"scan\d*|image\d*|img\d*|论文|文档|文件|未命名.*|新建.*|扫描件?.*|附件\d*)$",
    re.I,
)
WINDOWS_RESERVED = {"CON", "PRN", "AUX", "NUL"} | {f"COM{i}" for i in range(1, 10)} | {
    f"LPT{i}" for i in range(1, 10)
}
_BAD_CHARS = re.compile(r'[\\/:*?"<>|\r\n\t]')


def abs_path(p: str) -> Path:
    return Path(os.path.abspath(os.path.expanduser(p)))


def say(msg: str = "") -> None:
    try:
        print(msg)
    except UnicodeEncodeError:                              # pragma: no cover - 老旧控制台兜底
        print(msg.encode("utf-8", "replace").decode("ascii", "replace"))


def safe_name(raw: str, fallback: str = DEFAULT_NAME) -> str:
    """把任意字符串变成 Windows/跨平台都合法的单层目录名或文件名主干。"""
    s = _BAD_CHARS.sub(" ", raw or "")
    s = re.sub(r"\s+", " ", s).strip(" .")
    s = s[:80].strip(" .")
    if not s:
        s = fallback
    if s.split(".")[0].upper() in WINDOWS_RESERVED:
        s = "_" + s
    return s


def is_generic_stem(stem: str) -> bool:
    s = (stem or "").strip()
    if len(s) <= 2:
        return True
    return bool(GENERIC_STEM.match(s))


def guess_title(pdf: Path) -> Optional[str]:
    """读取 PDF 标题：先元数据，再首页最大字号的一行文字。失败返回 None。"""
    try:
        import fitz  # PyMuPDF
    except Exception:
        return None
    try:
        doc = fitz.open(str(pdf))
    except Exception:
        return None
    try:
        meta_title = (doc.metadata or {}).get("title") or ""
        meta_title = meta_title.strip()
        if meta_title and not is_generic_stem(meta_title) and len(meta_title) >= 4:
            return meta_title
        if doc.page_count == 0:
            return None
        page = doc[0]
        best_size, best_text = 0.0, ""
        data = page.get_text("dict")
        limit_y = page.rect.height * 0.6          # 只看页面上 60%，避开正文
        for block in data.get("blocks", []):
            for line in block.get("lines", []):
                spans = line.get("spans", [])
                if not spans:
                    continue
                text = "".join(sp.get("text", "") for sp in spans).strip()
                if len(text) < 6:
                    continue
                size = max(float(sp.get("size", 0)) for sp in spans) 
                y0 = float(line.get("bbox", [0, 0, 0, 0])[1])
                if y0 > limit_y:
                    continue
                if size > best_size + 0.5:
                    best_size, best_text = size, text
        best_text = best_text.strip()
        if len(best_text) >= 6 and not is_generic_stem(best_text):
            return best_text
        return None
    finally:
        doc.close()


def choose_name(pdf: Path, explicit: str) -> Tuple[str, str]:
    """决定 <名字>，返回 (名字, 依据)。"""
    if explicit and explicit.strip():
        return safe_name(explicit.strip()), "--name 用户指定"
    stem = pdf.stem
    if stem and not is_generic_stem(stem) and not ARXIV_STEM.match(stem):
        return safe_name(stem), "取自待翻译文件名"
    title = guess_title(pdf)
    if title:
        return safe_name(title), "取自论文标题（文件名无意义）"
    return safe_name(stem or DEFAULT_NAME), "兜底（未能识别标题）"


def unique_path(path: Path) -> Path:
    """避免覆盖：已存在则加 (2)/(3)…"""
    if not path.exists():
        return path
    stem, suf = path.stem, path.suffix
    i = 2
    while True:
        cand = path.with_name(f"{stem} ({i}){suf}")
        if not cand.exists():
            return cand
        i += 1


def read_meta(work: Path) -> dict:
    p = work / META_NAME
    if not p.exists():
        return {}
    try:
        return json.loads(p.read_text(encoding="utf-8-sig"))
    except Exception:
        return {}


def write_meta(work: Path, data: dict) -> None:
    (work / META_NAME).write_text(
        json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8-sig")


def cmd_init(args: argparse.Namespace) -> int:
    pdf = abs_path(args.pdf)
    if not pdf.is_file():
        say(f"[x] 找不到 PDF：{pdf}")
        return 2
    if pdf.suffix.lower() != ".pdf":
        say(f"[!] 不是 .pdf 文件：{pdf.name}（仍继续，但脚本按 PDF 解析）")
    base = abs_path(args.base) if args.base else pdf.parent
    name, why = choose_name(pdf, args.name)
    work = base / name
    if work.exists() and any(work.iterdir()):
        say(f"[x] 目标目录已存在且非空：{work}")
        say("    换一个名字：--name <新名字>；或先把旧目录改名/移走。")
        return 2
    work.mkdir(parents=True, exist_ok=True)
    target_pdf = unique_path(work / pdf.name)
    moved = "rename"
    try:
        os.replace(str(pdf), str(target_pdf))
    except OSError:
        shutil.move(str(pdf), str(target_pdf))
        moved = "copy+delete"
    write_meta(work, {
        "source_pdf": target_pdf.name,
        "created_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "name_basis": why,
    })
    say(f"[v] 工作目录：{work}")
    say(f"    目录名依据：{why}")
    say(f"    源 PDF    ：{target_pdf.name}（{moved}）")
    say(f"    下一步    ：在该目录内干活，后续命令统一用 --out \"{work}\" / --work \"{work}\"")
    if args.json:
        print(json.dumps({"work": str(work), "pdf": str(target_pdf), "basis": why},
                         ensure_ascii=False))
    return 0


def _is_source_pdf(p: Path, meta: dict, work: Path) -> bool:
    src = meta.get("source_pdf") or ""
    if src and p.name == src:
        return True
    # meta 丢失时：顶层只有一个 PDF，就当作源
    pdfs = [q for q in work.iterdir() if q.is_file() and q.suffix.lower() == ".pdf"]
    return len(pdfs) == 1 and p.suffix.lower() == ".pdf"


def cmd_finish(args: argparse.Namespace) -> int:
    work = abs_path(args.work)
    if not work.is_dir():
        say(f"[x] 不是目录：{work}")
        return 2
    meta = read_meta(work)
    src_pdf = work / (meta.get("source_pdf") or "")
    built = work / "paper" / "paper.pdf"
    if not built.is_file():
        say(f"[x] 未找到译文 PDF：{built}")
        say("    先跑 build.py 生成 paper/paper.pdf，或该目录已经归档过（paper/ 已在 存档/ 里）。")
        return 2
    if src_pdf.name and not src_pdf.is_file():
        say(f"[!] 元信息里的源 PDF 不在原位：{src_pdf.name}（继续，但请确认它没被误归档）")
    stem = (src_pdf.stem if src_pdf.name else (meta.get("source_pdf") or "paper"))
    out_pdf = work / f"{safe_name(stem)}{'中文版'}.pdf"
    out_pdf = unique_path(out_pdf) if out_pdf.exists() else out_pdf
    shutil.copy2(str(built), str(out_pdf))

    archive = work / ARCHIVE_DIR
    archive.mkdir(exist_ok=True)
    moved = []
    keep = {ARCHIVE_DIR}
    for entry in list(work.iterdir()):
        if entry.name in keep:
            continue
        if entry.is_file() and entry.name == out_pdf.name:
            continue
        if entry.is_file() and src_pdf.name and entry.name == src_pdf.name:
            continue
        if entry.is_dir() and entry.name == ARCHIVE_DIR:
            continue
        if entry.is_file() and entry.suffix.lower() == ".pdf" and not src_pdf.name:
            continue
        dest = archive / entry.name
        if dest.exists():
            dest = unique_path(dest)
        shutil.move(str(entry), str(dest))
        moved.append(entry.name)

    say(f"[v] 归档完成：{archive}")
    say(f"    移入存档 {len(moved)} 项：{', '.join(moved[:8])}{' …' if len(moved) > 8 else ''}")
    say("    最终目录（只留两个 PDF 与 存档/）：")
    for entry in sorted(p.name for p in work.iterdir()):
        say(f"      {entry}")
    if args.json:
        print(json.dumps({"work": str(work), "pdf": str(out_pdf), "archive": str(archive),
                          "moved": moved}, ensure_ascii=False))
    return 0


def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="skill-translator 工作目录脚手架：init 建目录移入 PDF / finish 归档")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p1 = sub.add_parser("init", help="建 <名字>/ 并把待翻译 PDF 移进去")
    p1.add_argument("pdf", help="待翻译的英文论文 PDF")
    p1.add_argument("--name", default="", help="目录名（用户给的命名；不填则用文件名，无意义时用论文标题）")
    p1.add_argument("--base", default="", help="父目录（默认 PDF 所在目录）")
    p1.add_argument("--json", action="store_true", help="额外输出一行 JSON")
    p1.set_defaults(func=cmd_init)

    p2 = sub.add_parser("finish", help="复制译文 PDF 到顶层，其余全部移入 存档/")
    p2.add_argument("--work", required=True, help="init 建出来的工作目录")
    p2.add_argument("--json", action="store_true", help="额外输出一行 JSON")
    p2.set_defaults(func=cmd_finish)

    args = ap.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
