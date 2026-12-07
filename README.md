# skill-translator —— 英文期刊 PDF → 中文版 LaTeX/PDF

一个可移植的技能包：把英文期刊论文 PDF 转成**可编译的中文版 PDF**，同时产出
按原文顺序命名的插图（`fig1~n.png`）、可编辑的公式 LaTeX 代码、以及一份质检报告。

- **依赖极少**：Python 3.8+ 与 PyMuPDF（解析）＋ xelatex/ctex（排版）。
  **不需要 pandoc，也不调用任何商业翻译 API。**
- **网络**：`scripts/` 里的脚本零网络请求——解析、截图、表格重排、公式还原、编译、质检全部在本机完成。
  **但"翻译"这一步是由调用本技能的 AI 助手做的**，所以端到端流程需要模型在线，云端模型就意味着**需要联网**。
  如果你要完全离线：把中文译文自己写进 `source.md`／`paper.md`，后面 `build.py`、`verify.py` 照常本地跑。
- **跨平台**：中文字体自动探测（Windows 宋体/黑体 → macOS Songti/Heiti → Linux Noto/思源 →
  TeX Live 自带 Fandol 兜底），生成的中文 `.tex` 带 UTF-8 BOM，避免 Windows 上 XeTeX 按本地代码页读取导致乱码。
- **公式有硬门禁**：每条行间公式都要经过「原文截图 ↔ 重排渲染」对照 + **符号守恒机器校验**，
  逐条 `confirm` 才能交付；质检还会比对全文数字、引用、图表与漏译情况。

---

## 一、安装

DSH 的技能发现顺序（靠前者优先）：
`<项目>/.dsh/skills` → `<项目>/.agents/skills` → **`~/.dsh/skills`（用户级：任意工作目录都可用）** → `~/.agents/skills`。

### 方式 0：从 GitHub 一键装
```powershell
git clone https://github.com/Actor-Criticor/skill-translator
cd skill-translator
python install.py --force      # 装到 ~/.dsh/skills/skill-translator，全工作域可用
```

### 方式 A：装到用户级（**全工作域可用**，推荐）
```powershell
python <skill>/install.py            # 复制到 C:\Users\<你>\.dsh\skills\skill-translator
python <skill>/install.py --force    # 覆盖更新（改过源之后用它同步）
python <skill>/install.py --dry-run  # 只看会做什么
python <skill>/install.py --target "D:\my\skills"   # 装到自定义 skills 根目录
```
装好后**任何目录**下的新会话都能调用本技能（已实测：在 `D:\...\other_project` 下用 C 盘副本
跑完整流水线，成功产出中文 PDF）。

### 方式 B：只在某个工作区用
把技能目录放到该项目的 `<项目>/.dsh/skills/skill-translator/` 即可，DSH 自动发现。

### 方式 C：单副本 + 目录联接（**本地只留一份文件**，推荐长期使用）
不想维护多份拷贝、也不想每次改完再同步，就让全局入口指向源目录：
```powershell
python install.py --link      # 在 ~/.dsh/skills/skill-translator 建 junction -> 本目录
```
- **物理上只有源目录这一份**，改完立即生效，不用再 `--force` 同步任何东西；
- Windows 用 junction（`mklink /J`，无需管理员权限），其他平台退化为 symlink；
- DSH 照常能发现：技能扫描对「符号链接→目录」会 stat 跟随，按普通技能目录处理；
- 想改回实体副本：先用 `rmdir`（或资源管理器）删掉那个联接，再 `python install.py --force`。

> **维护约定**
> - **单副本模式**（方式 C）：本仓库目录即唯一源，改完只需 `git commit` + `git push`，
>   不存在的"部署副本"也没有漂移风险。
> - **副本模式**（方式 A/B）：改完从源目录执行
>   `python install.py --target "<工作区>\.dsh\skills" --force` 与 `python install.py --force`，
>   两份副本都不含 `.git`、`__pycache__`、`tests/_*`，可整包拷走。
> - 两种模式都不要手改部署副本：`--force` 会覆盖，`--link` 模式下改的其实就是源。
> - 同一工作区若同时存在项目级与用户级两份，**项目级会遮蔽用户级**。

### 依赖
```powershell
python -m pip install -r requirements.txt   # 只有一个库：PyMuPDF
python <skill>/scripts/env_check.py --install-deps
```
完整清单见 [requirements.txt](requirements.txt)（含 TeX/中文字体等非 pip 依赖的安装说明）。

脚本会检查并给出分平台指引：
- **Python + PyMuPDF**：`python -m pip install pymupdf`
- **TeX**：Windows/macOS 装 TeX Live（或 MiKTeX）；Debian/Ubuntu `sudo apt install texlive-xetex texlive-lang-chinese texlive-latex-extra`；
  Fedora `sudo dnf install texlive-xetex texlive-collection-langchinese`
- **中文字体**：Windows/macOS 系统自带；Linux `sudo apt install fonts-noto-cjk`；
  实在没有也会用 TeX Live 自带的 Fandol 字体兜底

## 二、最短上手路径

把待翻译 PDF 放进任意工作目录（例如 `D:\Desktop\DSH_work\Translator`），然后：

```powershell
# 0) 建工作目录：<名字>/ 由「你给的名字 → PDF 文件名 → 论文标题」决定，PDF 自动移进去
python <skill>/scripts/scaffold.py init "论文.pdf"
#    → 打印工作目录绝对路径；下面用它替换 <work>
#    想指定名字：--name "我的论文"

# 1) 自检
python <skill>/scripts/env_check.py --work "<work>"

# 2) 提取：图 / 表 / 公式 / 可翻译源文
python <skill>/scripts/extract.py "<work>/论文.pdf" --out "<work>" --keep-source

# 3) 看 extracted/figures/ 里的 fig1~n.png 对不对；看 tables/ 走的是三线表还是截图

# 4) 公式：渲染 + 生成"原文↔渲染"对照图 + 符号守恒校验
python <skill>/scripts/equations.py render --work "<work>"
python <skill>/scripts/equations.py status  --work "<work>"
#    逐条比对 eqNN_cmp.png（或 eqNN_orig.png），改 draft/eqNN.tex 后重渲，再确认：
python <skill>/scripts/equations.py render  --work "<work>" --only eq03
python <skill>/scripts/equations.py confirm eq03 --work "<work>" --note "与原图逐符号一致"

# 5) 写中文译稿 <work>/paper/paper.md（格式见 SKILL.md 第四节 / 下面示例）

# 6) 编译中文版 PDF（首次自动探测可用字体集）
python <skill>/scripts/build.py --work "<work>"

# 7) 质检（13 项门禁，FAIL 必须清零）
python <skill>/scripts/verify.py --work "<work>"

# 8) 归档：译文 PDF 复制到顶层，其余过程文件全部进 <work>/存档/
python <skill>/scripts/scaffold.py finish --work "<work>"
```

收尾后 `<work>/` 里只剩三样：

```
<父目录>/<名字>/
├── 论文.pdf              ← 原 PDF
├── 论文中文版.pdf        ← 译文
└── 存档/                 ← 译稿、LaTeX、图、公式草稿、质检报告、日志…（全部过程文件）
```


## 三、译稿样例（`mywork/paper/paper.md`）

```markdown
---
title_zh: 面向 PDF 到 LaTeX 自动转换的双栏回归样例
title_en: A Two-Column Regression Sample for Automated PDF-to-LaTeX Conversion
authors: A. B. Author, C. D. Coauthor
venue: J. Test Phys.
year: "2024"
doi: 10.0000/jtp.2024.345
source_pdf: sample_en.pdf
keywords: PDF 转 LaTeX；双栏版面；回归测试
---

## 摘要
……（整段）

# 1 引言
……行内公式照抄：$\eta \approx 19.8$ …… [1, 2]

⟦EQ01⟧

## 2.1 数值模型
……定积分给出

⟦EQ05⟧

⟦TABLE01|表1. 五个试样的标称特性与实测特性⟧

⟦FIG01|图1. 探测器响应随时间变化的实测曲线与参考曲线⟧

# 参考文献
[1] A. B. Author, Document layout analysis for scientific PDF files, J. Test Phys. 10 (2022) 101–118.
```

占位符只有三种，**必须原样保留**（编号对应 `extracted/` 下的文件）：
`⟦EQnn⟧`、`⟦FIGnn|中文图题⟧`、`⟦TABLEnn|中文表题⟧`。

## 四、产物

归档（`scaffold.py finish`）之后，`<名字>/` 下只有两个 PDF 和一个存档目录：

| 文件 | 说明 |
|---|---|
| `<原文件名>.pdf` | 原 PDF（init 时移入） |
| `<原文件名>中文版.pdf` | **主交付**：中文版 PDF |
| `存档/paper/paper.tex` | 可继续编辑的 LaTeX 源（改版式改 `references/preamble-zh.tex`） |
| `存档/paper/质检报告.md` | 13 项质检结果与处理指引 |
| `存档/extracted/figures/fig1~n.png` | 按原文顺序命名的插图 |
| `存档/extracted/tables/tableNN.tex` \| `.png` | 重排的三线表（或截图兜底） |
| `存档/extracted/equations/draft/eqNN.tex` | 每条行间公式的 LaTeX 代码（复核确认版） |
| `存档/extracted/equations/eqNN_orig.png` \| `eqNN_cmp.png` | 公式原文截图与对照图 |
| `存档/extracted/source/source.md` | 可翻译源文（含占位符） |

> 归档前这些文件都在 `<名字>/` 下（不带 `存档/` 前缀），`finish` 会整体搬进去。

## 五、自测

```powershell
python <skill>/tests/selftest.py
```
用附带的 `tests/sample_en.pdf`（三页双栏英文样张，含 8 条编号公式、2 图、1 表、6 条文献）
跑完整流程并做 47 项断言（提取计数、公式渲染与确认、编译、中文渲染、数字一致性…）。
**改动任何脚本后都应重跑**，应全部通过。

## 六、已知限制（务必如实告知使用者）

1. **公式是"机器草稿 + 人工确认"**：还原器覆盖分式/根式/上下限/上下标/矩阵/分段/多行对齐等常见结构，
   但嵌套复杂、多行对齐、PDF 文本层缺字形的情况必须人工按 `eqNN_orig.png` 修；
   没有视觉能力的模型只能靠 `eqNN_cmp.png` 之外的符号守恒校验与人工核对，务必逐条确认。
2. **图片内部文字不翻译**：图沿用原图，所以中文版里图上的英文仍在（这是设计选择，不重绘、不擦字）。
3. **表格复杂结构**可能退化为截图；需要可编辑表格时人工重写 `tableNN.tex`。
4. **三栏/横排页/极端版式**的阅读顺序可能需要人工抽查。
5. **译文页数**通常多于原文（中文信息密度与行距不同），页数不作为验收标准。
6. **少数数字会被 PDF 文本层切碎**：若原 PDF 把上标排在基数之后，`10^{-3}` 在文本层里是
   `1` + `^{-3}` + `0`，源文侧无法复原成 `10`（截图里有）。质检 F6 会报出这类差异，
   核实后用 `paper/verify-allowlist.txt` 登记并写明理由即可。
7. **路径处理不依赖 `Path.resolve()`**：目标环境（Windows + Anaconda Python 3.9）上
   `Path("x").resolve()` 对不存在的路径会返回相对路径，脚本统一改用 `scripts/p2zpaths.abs_path()`。
8. **平台验证范围**：Windows 上完整实跑通过（47 项自测）；macOS / Linux **未真机验证**——
   字体探测分支（Songti / Noto / Fandol）只做过静态检查与在本机用 Fandol 字体集实跑，
   首次在别的系统上使用请先跑 `scripts/env_check.py`。

## 七、目录结构

```
skill-translator/
├── SKILL.md                     技能主文档：流程、契约、红线、自查清单
├── README.md                    本文件（安装与上手）
├── requirements.txt             运行时依赖（仅 PyMuPDF + 非 pip 依赖说明）
├── LICENSE                      MIT
├── install.py                   安装到用户级 skills 目录
├── scripts/
│   ├── scaffold.py              建工作目录（init）/ 收尾归档（finish）
│   ├── env_check.py             环境自检 + 安装指引
│   ├── extract.py               PDF → 图/表/公式/源文
│   ├── equations.py             公式渲染 / 对照 / 确认 / 状态
│   ├── build.py                 译稿 MD → LaTeX → PDF（字体集探测）
│   ├── verify.py                13 项质检门禁
│   ├── p2zlib.py                版面/文本/公式分析库
│   ├── mathmap.py               Unicode ↔ LaTeX 符号表
│   ├── p2zpaths.py              绝对路径封装
│   └── p2zconsole.py            控制台输出编码统一
├── references/
│   ├── translation-rules.md     学术翻译规范（翻译前必读）
│   ├── extraction-rules.md      提取原理与人工复核清单
│   └── preamble-zh.tex          中文版 LaTeX 模板
└── tests/
    ├── sample_en.tex/.pdf       英文回归样张
    ├── fixture_zh.md            中文译稿样例（自测用）
    └── selftest.py              端到端自测（47 项断言）
```
