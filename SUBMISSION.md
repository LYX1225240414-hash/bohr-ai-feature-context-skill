# 科研写作｜语境判别：AI 特征是否构成编辑问题 —— 提交说明

## 好任务

本 Skill 面向科研编辑流程中的「疑似 AI 式表达复核」：编辑团队的确定性脚本已用形式规则圈出候选（比较句、编号/顺序结构、强调语、过渡语、否定与限定、定义句等），但「命中形式」不等于「应该修改」。Skill 的适用对象是带黄色高亮锚点的完整 Word 原稿、脚本候选清单、作者编辑范围与锁定要求；典型输入是 `/input` 下的 `.docx` 与候选清单，期望产出是逐候选的二元结论（`应修改`/`应保留`）、观察到的表达特征、语境功能、可回查的原文依据与处理方向，写入 `result.json` 并附人读报告 `report.md`。

明确不处理的情况：不改写原文、不输出替换稿；不新增候选、不评价候选清单之外的句子；不判断候选是否「AI 生成」，只判断它在本段语境中是否构成编辑问题。

值得做的原因：这类候选中大量是承担正式定义、方法顺序、适用条件、否定范围与证据边界的正常学术表达。误删会直接损害论文的科学含义（评测口径中的「严重误伤」），而全部保留又放过真正的空泛包装。把「语境功能 → 二元结论 → 原文依据」做成可机械核验的固定契约，能让编辑复核既敢删又不误伤，也便于第三方逐条复算。

## 好作品

入口 `SKILL.md` 是完整契约：运行时路径、两个入口脚本的调用方式、R0–R8 判定规则（两步删除检验：先看候选本身是否承载命题/数值/条件/否定/证据强度/方法顺序/定义/引文/章节功能，零损失再判是否属空泛包装；保护清单 / 应修改判据 / 语境功能词表 / 证据逐字要求 / 收窄后的证据不足落点 / 双向严重误伤红线 / 不改写）、`judgments.json` 逐字段表、校验问题码与状态规则、八件产物逐字段表、异常处置表、复用方式、资源清单与最小示例。

脚本分工（全部纯 Python 标准库，零第三方依赖、不联网、不读时钟、无随机）：
- `scripts/extract_docx.py`：用 `zipfile` + `xml.etree` 直接解析 `word/document.xml`，抽取段落文本、样式、编号标记与黄色高亮区间（`w:highlight` 及非白 `w:shd` 底纹），不需要 `python-docx`。
- `scripts/init_case.py`：入口 1。自动发现 `/input` 下的 `.docx` 与候选清单（JSON/CSV/TSV/文本行，识别 `candidate_id`/`id`/`编号` 与 `anchor_text`/`text`/`quote`/原文等别名），把每个候选匹配到段落号与字符区间（锚点逐字优先、高亮重叠优先），写出 `doc.json`、`doc_dump.txt`、`candidates.auto.json`、`judgments.template.json`、`scope_hint.txt`。
- `scripts/build_case.py`：入口 2，唯一产物入口。一条命令完成校验（编号一一对应、二元决策、字段非空、锚点与引文逐字回源、段落号一致）、证据区间计算、状态判定，并一次写齐八件产物：`result.json`、`judgments.json`、`report.md`、`candidates.json`、`scope.json`、`evidence.json`、`run-log.json`、`manifest.json`。任何输入缺失或格式错误也照样写齐八件（`status=failed`，输出目录永不为空）。
- `scripts/verify_outputs.py`：独立复核器，不 import 同包任何脚本，从八件产物与 docx 重新计算全部计数、哈希、字符区间与引文回源，输出 `problems: N`。
- `scripts/sample_docx.py`：由 `⟦…⟧` 高亮标记文本生成最小合法 `.docx`，仅用于样例复现（生成的二进制不放入提交包）。

调用与复用：每例 `init_case.py --input /input --out-dir /app/work` → 按契约填 `judgments.json` → `build_case.py ... --out /app/output` → `verify_outputs.py --out /app/output --docx <原稿>`。换案例不改脚本：候选与锚点都来自真实输入文件，字段与校验规则固定；体裁、作者范围、锁定要求只影响 `scope.json` 摘要与判断内容。`example/cases/P01` 是一份自编公开开发样例（计算机科学开题报告，12 段、9 个高亮候选），`example/outputs/P01` 是其真跑产物。

## 好效果

用自编公开样例 P01 实际验证过：
- 输入构造：`sample_docx.py` 由标记文本生成 12 段、9 处黄色高亮的合法 `.docx`；`init_case.py` 自动找到 docx 与候选清单，9/9 候选匹配到段落号与字符区间（全部落在高亮区间内），无未匹配项。
- 正常路径：`build_case.py` 输出 `status=ok`、退出码 0，9 条判断（应修改 3 / 应保留 6），9 条证据全部 `verified=true`、`dangling=0`；八件产物齐全，`verify_outputs.py --out example/outputs/P01 --doc example/cases/P01/doc.json` 输出 `problems: 0`。
- 确定性：同一输入连续两次运行，八件产物逐字节一致（md5 相同）；单次运行约 0.2 秒，远低于 900 秒预算；不依赖 pandas/numpy/matplotlib/python-docx 等沙箱未必存在的库。
- 异常与边界：候选编号缺失 / 重复 / 多余、`decision` 非二分、`evidence.quote` 改为概括句、`paragraph_index` 错位、`judgments.json` 缺失或非法 JSON，均按契约落盘并给出对应问题码与 `partial`/`failed` 状态；独立复核器 `verify_outputs.py` 能确定性检出引文不可回源、编号不一致、计数与哈希不符（实测 `problems: 3` 等），对致命输入（缺 `judgments.json`）产生的全零产物仍报告 `problems: 0`（内部一致）。
- 已知限制：`evidence.quote` 逐字回源能抓住「改写引文/虚构依据」，但不能证明二元判断的语义正确性——判断本身仍依赖对整段与相邻段语境的阅读；Skill 用两步删除检验（R0）把可判的候选落到明确规则，只在读不全且可能承载保护功能时用收窄的保守默认（`应保留` 并记明 `uncertainties`）降低误伤风险；对高亮颜色非标准、docx 结构异常或候选清单格式罕见的输入，需要按 `SKILL.md` 第七节人工核对 `candidates.auto.json` 后再生成产物。
- v1.1.0 修订（单变量）：只改 `SKILL.md` 的判定边界，把 v1.0.0 的「保护优先 + 证据不足一律默认应保留」换成「R0 两步删除检验（候选本身是否承载功能 → 零损失后是否属空泛包装）+ 双向严重误伤红线（误删保护功能与把无信息包装说成必须保留同列）」。脚本、字段、八件产物契约、样例未改；P01 样例在新规则下 9 条判断不变、八件产物逐字节一致、`verify_outputs.py` `problems: 0`。
