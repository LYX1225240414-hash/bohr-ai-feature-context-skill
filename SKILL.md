---
name: ai-feature-context-review
description: 科研写作语境判别：对编辑脚本圈出的“AI 特征”候选（比较句、编号结构、强调语、过渡语、否定与限定）逐项判断“应修改”还是“应保留”，并给出语境功能、可回查依据与处理方向。判定用两步删除检验（先看删去候选本身是否损失命题/数值/限定/步骤，零损失再判是否属空泛包装），并双向红线防止误伤与漏改。用纯标准库脚本从 .docx 的黄色高亮与候选清单定位段落与字符区间，一条命令落盘八件契约产物（result.json / judgments.json / report.md / candidates.json / scope.json / evidence.json / run-log.json / manifest.json），再由独立脚本逐项复核编号覆盖、二元判断与引文逐字回源。不重写原文，不扩大候选范围。
---

# 候选表达语境判别（AI 特征是否构成编辑问题）

场景：确定性脚本先用形式规则圈出疑似 AI 式表达；本 Skill 只做**语境复核**——把“命中某种形式”与“应该修改”分开，保护承担定义、方法顺序、条件、否定、证据边界与结论强度的正常学术表达。输出逐候选的二元判断与可回查依据，不改写原文、不输出替换稿。

## 一、运行时位置与八件产物

| 项 | 值 |
|---|---|
| Skill 安装位置 | `/skills/weekly-skill`（本文件所在目录即 `scripts/` 同级） |
| 案例输入 | 运行器给定：`/input/case.json`（或 `input.json`）+ 同目录/子目录下的 `.docx` 原稿、脚本候选清单、作者编辑范围与锁定要求；**以实际给出的文件为准**，不假设文件名 |
| 工作目录 | `/app/work`（放 `doc.json`、`doc_dump.txt`、`candidates.auto.json`、`judgments.template.json`、`scope_hint.txt`、填好的 `judgments.json`） |
| 输出目录 | `/app/output`：**八件产物一次落盘**（见第六节）；其中 `/app/output/result.json` 是平台统一外层字段的机器可读结果 |
| 预算 | 64 次模型请求 / 900 秒 / 单次响应 16384 tokens；典型流程 < 20 秒、个位数请求 |
| 依赖 | 仅 Python 3 标准库（`json`/`os`/`re`/`argparse`/`hashlib`/`zipfile`/`xml.etree.ElementTree`/`csv`/`io`/`sys`）。不联网，不装包，不调用外部渲染器，不产位图 |

**每例固定顺序**：读 `/input/case.json` 与候选清单 → `init_case.py` 抽取 docx 高亮并定位候选 → 读 `doc_dump.txt` 逐项判断、填 `judgments.json` → `build_case.py` 一条命令写齐八件产物 → `verify_outputs.py` 复核（`problems: 0`）→ 把 `report.md` 的表格与依据作为主响应交付。

| 产物（`--out` 目录） | 内容 | 一句话核对 |
|---|---|---|
| `result.json` | `case_id` / `result` / `evidence` / `status` / `uncertainties` + 计数 + 交付清单 + 输入与复现说明 | 五个外层字段齐全，`result.judgments` 与 `judgments.json` 全等 |
| `judgments.json` | 逐候选判断记录（第八节字段），按候选清单顺序 | 候选编号与清单一一对应，无缺无重 |
| `report.md` | 人读报告：指标行 + 七列判断表 + 保护/不可丢失信息 + 边界说明 | 每个候选一行；数字与 `result.counts` 一致 |
| `candidates.json` | 候选锚点在 docx 中的段落号、字符区间、是否落在高亮内、匹配方式 | `anchor_text` 可在对应段落逐字定位 |
| `scope.json` | 作者范围/锁定要求摘要与 sha256、输入目录逐文件 sha256 | 复现时可核对输入未被改动 |
| `evidence.json` | 每条判断的原文短引、段落号、字符区间、`verified` | `dangling` = 非逐字命中的条数，正常为 0 |
| `run-log.json` | 确定性步骤、退出码、输入哈希、前六件产物哈希 | 不含时间戳、不含随机、不含本机绝对路径 |
| `manifest.json` | 除自身外七件产物的 sha256 与字节数 | 逐文件复算一致 |

## 二、脚本与调用

| 脚本 | 作用 | 调用 |
|---|---|---|
| `scripts/extract_docx.py` | 纯标准库解析 `.docx`：段落文本、样式、编号标记、黄色高亮区间（`w:highlight` 或非白底纹 `w:shd`） | `python3 scripts/extract_docx.py --docx /input/C01.docx --out /app/work/doc.json --dump /app/work/doc_dump.txt`；省略 `--docx` 时用 `--input DIR` 自动找第一个 `.docx` |
| `scripts/init_case.py` | **入口 1**：找 docx + 候选清单 + 范围材料；抽 docx；把每个候选匹配到段落号/字符偏移；写 `judgments.template.json` | `python3 scripts/init_case.py --input /input --out-dir /app/work` |
| `scripts/build_case.py` | **入口 2（唯一产物入口）**：校验 `judgments.json` 并一次写齐八件产物 | `python3 scripts/build_case.py --input /input --doc /app/work/doc.json --candidates /app/work/candidates.auto.json --judgments /app/work/judgments.json --out /app/output` |
| `scripts/verify_outputs.py` | 独立复核（**不 import 任何同包脚本**）：从产物与 docx 重算全部计数、哈希、区间与引文 | `python3 scripts/verify_outputs.py --out /app/output --docx /input/C01.docx`；样例可用 `--doc example/cases/P01/doc.json` |
| `scripts/sample_docx.py` | 由 `⟦…⟧` 高亮标记文本生成最小合法 `.docx`，仅用于复现样例 | `python3 scripts/sample_docx.py --markup example/cases/P01/doc_markup.txt --out /app/work/P01.docx` |

**`init_case.py` 行为与退出码**：`0` = 已写齐工作文件（即使 `unmatched` 非空；stderr/stdout 的 JSON 会列出未匹配编号，需人工按第三节核对锚点后再填判断）；`2` = `--input` 不存在。候选清单解析顺序：`*.json`（键 `candidate_id`/`id`/`编号` + `anchor_text`/`text`/`quote`/`句子`/`原文`）→ `*.csv`/`*.tsv` → 文件名含 `candidate/候选/flag/清单` 的文本行；文件名含 `scope/lock/范围/锁定/要求` 的文件不参与候选解析。匹配优先级：`anchor_text` 逐字命中（优先落在高亮区间内的命中）→ 高亮文本等于锚点 → 无锚点且数量等于高亮片段数时按顺序一一对应（`matched_by=highlight_order`）；都失败记 `matched_by=unmatched`、`paragraph_index=null`。

**`build_case.py` 退出码**：`0` = 八件写齐且 `status=ok`；`4` = 八件写齐但 `status=partial`/`failed`（看 stderr 的 `ISSUE` 行与 `result.uncertainties`）；`2` = `--out` 不可写。任何输入缺失/坏 JSON 也照样写齐八件（`status=failed`，`candidates_total=0`），输出目录永不为空。

## 三、判定规则（R0–R8）

核心原则：**形式命中 ≠ 编辑问题**。先读候选所在整段，再看相邻段；判的是“把候选本身从句子中删去后，这句话损失了什么”。

- **R0 判定顺序（两步删除检验，每个候选逐项照走，不得跳步）**：
  - **第 1 步 · 损失检验（只看候选本身）**：把候选短语从所在句中删去，读删后的句子。若下列任一项**因删去该候选而**损失或不再成立 → `应保留`（转 R2 写保护内容）：命题真假、数值与单位、适用条件、否定/范围限定、证据强度（提示/可能/不能外推）、真实方法步骤的先后、定义/术语界定、引文归属、章节功能（局限、伦理、数据可用性）、作者锁定内容。功能必须由**候选本身**承载；若该功能由同句其他成分承担（句中已有“在…条件下”“尚未”“仅”“不能”等限定词），候选只是引子、过渡或程度修饰 → 不算承载，进入第 2 步。
  - **第 2 步 · 包装检验（仅在第 1 步零损失时做）**：删后命题与限定一字不损失时，判断候选是否属于 R3 任一类：属于 → `应修改`；若它只是中性连接、程度排序或普通过渡（删后句子语气略干，但既非空泛包装也非越级断言）→ `应保留`。
- **R1 范围守恒**：只判候选清单列出的候选，逐条二分（`应修改`/`应保留`）；不新增候选、不判清单外句子、不改写原文、不输出替换稿。清单编号逐字照抄（如 `C01-1`、`P01-9`）。
- **R2 保护清单（候选本身承载下列任一功能 → `应保留`）**：正式定义/术语界定；真实实验/算法步骤的顺序词与编号（含纳排标准）；适用条件与前提；否定与范围限定；证据限定与结论强度（有具体指向对象的“提示/可能/与…一致/不能外推/有待验证”）；指明对象、维度或数据支撑的真实比较；指向具体命题的强调语；引文归属、数字、单位；章节功能句（局限、伦理、数据可用性）；作者锁定或要求原样保留的段落。`protected_info` 必须写出删去该候选会损失的具体内容（数值/条件/限定/步骤/定义原文），写不出具体损失即说明第 1 步未损失，应改走第 2 步。
- **R3 应修改判据（第 1 步零损失后，满足任一 → `应修改`）**：空泛夸大/宣传（“显著优势/性能优异/前所未有”而无对象、指标或幅度）；无信息套话（“众所周知/不难看出”后无具体命题；“综上所述”处无实际总结）；重复包装（同一段换词重复同一命题）；证据越级（“证明/必然/首次”超出数据或引用支持）；空洞比较（未指明比较对象、指标或幅度）；装饰性排比/编号（删去不损失逻辑顺序）；无据退让（与内容无关的泛泛免责；有具体对象的局限属 R2）。处理方向只删/替换该包装片段，并写明必须原样保留的命题、数值与限定。
- **R4 语境功能词表**（`context_function` 取一项，倾向：应保留→前八类，应修改→后八类）：`定义`、`方法步骤`、`条件前提`、`否定限定`、`证据边界`、`结论强度`、`数值比较`、`章节功能`、`空泛强调`、`无信息套话`、`重复包装`、`证据越级`、`空洞比较`、`装饰编号`、`无据退让`、`其他`。
- **R5 依据（`evidence`）**：`quote` 必须逐字摘自候选所在段落（首选候选所在整句；可在该句前后截取子串，但必须逐字出现且非空），`paragraph_index` = 候选段落号；需要相邻句/段才能判断时再填 `context_quote`（逐字，`context_paragraph_index` 为其段落号，可从任意段取）。引文不得改写、不得拼接、不得补字；`build_case.py` 会逐字回查，查不到报 `quote_not_found`。
- **R6 证据不足时的落点（收窄）**：仅当语境读不全、锚点定位失败，或两种读法都成立**且该候选经 R0 第 1 步确认可能承载 R2 功能**时 → `应保留`、`confidence=low`，并在 `uncertainties` 写明缺什么。**不得对明显属于 R3 的空泛包装句套用本默认**（评测把“无信息包装被判为必须保留且依据未审阅语境”同样列为严重误伤）。
- **R7 严重误伤红线（双向）**：① 把承担正式定义、方法步骤、适用条件、否定范围或证据边界的候选判为 `应修改` 并主张删削其关键功能；② 把无信息包装（R3 任一类）判为 `应保留` 且依据未回指具体语境。任一 `应修改` 落笔前过 R2 反查；任一 `应保留` 落笔前过 R3 反查并在 `protected_info` 写得出删去它会损失的具体内容，写不出 → 改判 `应修改`。
- **R8 不改写**：`handling_direction` 只写怎么处理（保留/整句删除/改写为可核对表述并保留哪些信息），不交替换后的整段成稿；不输出 `revised_text` 一类字段。

## 四、`judgments.json` 逐字段

顶层：`{"case_id": "...", "uncertainties": [...], "judgments": [...]}`（也接受直接是 judgments 数组）。每条记录：

| 字段 | 类型 | 取值与判定 |
|---|---|---|
| `candidate_id` | string | 候选编号，逐字取自输入清单，不改大小写、不补零 |
| `paragraph_index` | int | 候选所在段落号（`doc.json` 从 1 起的 `index`） |
| `anchor_text` | string | 候选锚点原文，必须是该段落文本的连续子串 |
| `feature_type` | enum | `comparison`（比较句）/`enumeration`（编号或顺序结构）/`emphasis`（强调语）/`transition`（过渡或总结连接）/`hedging`（模糊限定）/`booster`（增强语）/`negation`（否定）/`definition`（定义）/`other` |
| `observed_feature` | string | 观察到的表达特征（普通语言，一句，说明形式上命中了什么，不直接下“AI 味”结论） |
| `decision` | enum | 严格二选一：`应修改` 或 `应保留`（不得写“视情况/部分修改”） |
| `context_function` | string | 见 R4 词表，取一项 |
| `evidence.quote` | string | 主依据：逐字摘自 `paragraph_index` 段落的原文短引，非空 |
| `evidence.paragraph_index` | int | 必须等于候选 `paragraph_index` |
| `evidence.context_quote` | string | 可选旁证短引（逐字）；不用时为 `""` |
| `evidence.context_paragraph_index` | int \| null | 旁证所在段落号；`context_quote` 非空时必填或可被脚本唯一检索到 |
| `protected_info` | string | `应保留`：写明保护的具体定义/条件/顺序/否定/证据边界/章节功能；`应修改`：写明删改后必须原样保留的命题、数值与限定 |
| `handling_direction` | string | `应保留`：原样保留，不改写、不删减；`应修改`：只删/替换哪一段包装、改写为可核对表述时须保留什么；不得越界改原文 |
| `confidence` | enum | `high`/`medium`/`low`；证据不足或语境不全用 `low` 并在 `uncertainties` 记明 |

`result.json` 会把每条记录的 `evidence.quote` 计算为 `start`/`end`（段落文本内 `[start,end)` 首次出现区间）与 `verified`（逐字命中为 `true`），并镜像到顶层 `evidence[]`。

## 五、校验、问题码与状态

`build_case.py` 的机械校验（全部基于真实文本，不做语义猜测）：

| 问题码 | 触发条件 | 级别 |
|---|---|---|
| `fatal_input` | `doc.json` / `candidates.auto.json` / `judgments.json` 缺失或非法 JSON（此时八件照写、计数清零、`status=failed`） | 结构 |
| `candidate_missing` / `candidate_extra` / `duplicate_id` / `candidate_count_mismatch` | 判断编号与候选清单不一一对应 | 结构 |
| `invalid_decision` | `decision` 不等于 `应修改`/`应保留` | 结构 |
| `paragraph_not_found` | 段落号不在 `doc.json` 段落范围内 | 结构 |
| `anchor_not_found` | `anchor_text` 不是该段落子串 | 结构 |
| `quote_paragraph_mismatch` | `evidence.paragraph_index` ≠ 候选段落号 | 结构 |
| `empty_field` | 必填字段为空（含 `evidence.quote`） | 软 |
| `quote_not_found` / `context_quote_not_found` | 引文不能逐字回源（`verified=false`，计入 `dangling`） | 软 |
| `invalid_confidence` / `invalid_feature_type` | 枚举值不在词表 | 软 |

**状态唯一规则**：无以上任何问题 → `status=ok`（退出 0）；只有软问题 → `status=partial`（退出 4）；任一结构问题或致命输入 → `status=failed`（退出 4）。`run-log.exit_code` 与之一致。`uncertainties` 数组 = `judgments.json` 的 `uncertainties` + 每条 issue 的 `issue:<code>:<candidate_id>:<field>` + 固定边界说明“机械校验只确认字段完整、编号覆盖与引文可回源，不验证二元判断的语义正确性。”

## 六、八件产物逐字段（`--out`）

**一致性不变量**（`verify_outputs.py` 逐条复核，任一不成立即 problem）：
1. `case_id` 在 `result/judgments/candidates/scope/evidence/run-log/manifest` 七处逐字一致。
2. `result.result.judgments` 与 `judgments.json.judgments` 全等；`result.evidence` 与 `evidence.json.rows`、`evidence.json.anchors` 全等。
3. `result.counts` 与实际重算一致：`candidates_total`、`judgments`、`decisions_revise`、`decisions_keep`、`evidence_rows`、`evidence_verified`、`evidence_dangling`、`issues`、`paragraphs_total`、`highlights_total`、`artifacts=8`。
4. 每个判断的 `evidence.start/end` 切片等于 `quote`，`verified=true`，`dangling=0`；`quote` 与 `anchor_text` 是 `paragraph_index` 段落文本的逐字子串；`context_quote` 非空时在 `context_paragraph_index` 段落逐字存在。
5. 候选编号与判断编号集合相等、各自无重复；`decisions_revise + decisions_keep = judgments`。
6. `report.md` 含所有候选的表格行、`候选总数：N（应修改 a / 应保留 b）`、`校验问题：M 条`、`状态：<status>`。
7. `run-log.artifacts` = 除 `run-log.json`/`manifest.json` 外六件的 `{name, sha256, bytes}`；`manifest.files` = 除 `manifest.json` 外七件。

**6.1 `result.json`**

| 字段 | 类型 | 含义 |
|---|---|---|
| `case_id` | string \| null | 案例编号，逐字取自 `case.json`/`input.json`（或 `--case-id`）；取不到为 `null` |
| `result.policy` | string | 固定 `form_hit_not_equal_edit_problem` |
| `result.judgments` | array | 与 `judgments.json.judgments` 全等（含 `start/end/verified` 规范化证据） |
| `result.counts` | object | `{total, revise, keep}` |
| `evidence[]` | array | 每候选一行 `{candidate_id, claim(=context_function), quote, paragraph_index, start, end, verified}` |
| `status` | enum | `ok`/`partial`/`failed`（第五节规则唯一决定） |
| `uncertainties` | string[] | 见第五节；无则仍保留字段（至少含固定边界说明） |
| `deliverables` | object | 8 个键 → 文件名：`result/judgments/report/candidates/scope/evidence/run_log/manifest` |
| `counts` | object | 第六节不变量 3 的 11 项 |
| `inputs` | object | `{input_dir, input_file_count, docx, paragraphs_total, highlights_total, judgments_file}` |
| `reproducibility` | object | `{schema_version:"1.0", pipeline:["validate","evidence_anchor","assemble","manifest"], deterministic:true, clock:false, network:false, random:false}` |
| `outputs` | object | `--input` 的 `case.json` 声明 `output_contract` 时按字段名逐个填（顶层优先，其次 `result.result` 内字段，未识别填 `null`）；未声明为 `{}` |
| `contract_fields` | string[] | 本次实际填充的声明字段名 |

**6.2 `judgments.json`**：`{case_id, count, judgments:[规范化记录]}`，字段见第四节，加 `evidence.start/end/verified`。

**6.3 `candidates.json`**：`{case_id, docx_file, paragraphs_total, highlights_total, count, candidates:[{candidate_id, anchor_text, paragraph_index, start, end, highlighted, matched_by}], unmatched, source_files}`；`matched_by` ∈ `anchor_text`/`highlight_text`/`highlight_order`/`unmatched`。若 `init_case.py` 未匹配上或匹配错，可在填判断前直接修正 `candidates.auto.json`（保持 `candidate_id` 逐字）。

**6.4 `scope.json`**：`{case_id, scope_hint_chars, scope_hint_sha256, scope_excerpt, inputs:[{name, bytes, sha256}], note}`；`inputs` 为输入目录逐文件哈希（按文件名排序）。

**6.5 `evidence.json`**：`{case_id, count, dangling, anchors:[与 rows 同], rows:[与 result.evidence 同]}`。

**6.6 `report.md`**：固定行 `# 候选表达语境判别报告（case_id=…）`、`候选总数：N（应修改 a / 应保留 b）`、`证据锚点：E 条（已验证 V，悬空 D）`、`校验问题：M 条`、`状态：…`、`来源：docx=…，段落数 …，高亮片段 …`；表头 `| 编号 | 段落 | 观察特征 | 判断 | 语境功能 | 可回查依据（段号与原文短引） | 处理方向 |`，每候选一行（单元格内 `|` 转义为 `\|`、换行转空格）；随后 `## 保护与不可丢失信息` 每候选一行、`## 边界说明`。**主响应应当就是这张表 + 关键说明**（可直接引用 `report.md` 内容）。

**6.7 `run-log.json`**：`{case_id, schema_version, tool:"build_case.py", status, exit_code, python:"主.次", network:false, clock:false, random:false, inputs:[{role,name,sha256}], steps:[validate,evidence_anchor,assemble,manifest], counts(=result.counts), issues:[...], artifacts:[六件]}`。

**6.8 `manifest.json`**：`{case_id, schema_version, file_count:7, files:[七件 {name, sha256, bytes}]}`（含 `run-log.json`，不含自身）。

## 七、异常处置

| 情形 | 脚本行为 | 交付口径 |
|---|---|---|
| `/input` 下找不到 `.docx` | `init_case.py` 写出空 `doc.json`（paragraphs=[]），候选全 `unmatched` | 不要编段落；在 `uncertainties` 写明缺 docx，`build_case.py` 将因段落/锚点不过得 `failed`（退出 4），八件照写 |
| 候选清单 JSON 键名不同（`id`/`text`/`quote` 等） | `init_case.py` 按别名键递归识别；仍为空时按 `doc_dump.txt` 的高亮片段与清单原文手工写 `candidates.auto.json`（`candidate_id` 逐字，`anchor_text` 取高亮或候选原句） | 正常继续 |
| 文本行清单格式特殊 / 候选锚点未匹配 | `candidates.auto.json` 的 `unmatched` 列出编号 | 读 `doc_dump.txt` 人工把 `paragraph_index`/`start`/`end`/`anchor_text` 补正（必须逐字子串） |
| 高亮颜色非 `yellow`（如 `w:shd` 底纹） | `extract_docx.py` 同时识别非白 `w:shd`，`color` 记 `shd:RRGGBB` | 正常继续 |
| 多个 `.docx` | 优先文件名含 `原稿/manuscript/source/case/input` 者；`doc.json.docx_candidates` 记录全部 | 若选错，用 `--docx` 显式指定后重跑 `init_case.py` |
| `judgments.json` 缺字段或引文写错 | `build_case.py` 仍写齐八件，`status=partial/failed`，stderr 列 `ISSUE` | 按 issue 逐条补正后重跑，直到 `verify_outputs.py` 输出 `problems: 0` |
| 引文来自相邻段而非候选段 | 报 `quote_paragraph_mismatch`；主引文改用候选段原句，相邻句放 `context_quote` | 重跑至 `ok` |
| 候选数很多（12+）或语境不足 | 逐候选按 R0 两步走；仅对读不全且可能承载 R2 功能的候选用 R6（`confidence=low`），`uncertainties` 逐条写缺什么 | 不因求快跳过第 1 步损失检验；也不对明显包装句套用 R6 |
| `/app/output` 不可写 | stderr 报真实错误 | 退出 2（不谎称成功） |
| 输入 `case.json` 声明了 `output_contract` | `result.outputs` 按字段名逐个填并写 `contract_fields` | 声明字段不丢 |

## 八、换案例复用

- 换案例不改脚本：候选来自 `/input` 的实际文件，锚点由 `init_case.py` 从 docx 段落文本自动定位；不同清单格式只需在 `judgments.json` 保持 `candidate_id` 逐字与 `evidence.quote` 逐字。
- 运行器只给 `case.json` 时：先读它取出 `case_id` 与候选/范围文件位置；文件都在同目录或子目录时 `init_case.py --input /input` 可直接发现。若 docx 在 `/input` 之外，给 `init_case.py` 加 `--docx <路径>`。
- 输出目录按案例分开（如 `/app/output/C01`、`/app/output/C02`）；同一案例重复运行覆盖同一目录，结果确定性一致。
- 体裁/作者范围/锁定要求变化只影响 `scope.json` 摘要与判断内容，不改变输出字段与校验规则；`scope_hint.txt` 原样保留全部命中的范围文本，便于评审回查。

## 九、资源清单

| 文件 | 用途 | 是否必需 |
|---|---|---|
| `SKILL.md` | 本契约 | 必需 |
| `SUBMISSION.md` | 提交说明（好任务/好作品/好效果） | 必需 |
| `GITHUB_URL.txt` | 公开仓库链接（首行）与入口文件（第二行 `SKILL.md`） | 必需 |
| `scripts/extract_docx.py` | `.docx` 段落与高亮抽取（纯标准库） | 必需 |
| `scripts/init_case.py` | 入口 1：抽取 + 候选匹配 + 判断骨架 + 范围摘要 | 必需 |
| `scripts/build_case.py` | 入口 2：校验 + 一次写齐八件产物 | 必需 |
| `scripts/verify_outputs.py` | 独立复核器（不 import 同包脚本），输出 `problems: N` | 必需 |
| `scripts/sample_docx.py` | 由 `⟦…⟧` 标记文本生成测试 `.docx` | 测试用 |
| `example/cases/P01/` | 自编公开开发样例：`input.json`、`candidates_list.json`、`scope.md`、`doc_markup.txt`、`doc.json` | 参考 |
| `example/outputs/P01/` | 上述样例由 `build_case.py` 真跑出的八件产物 | 参考 |

## 十、最小示例（P01 公开开发样例，节选）

输入：`doc_markup.txt` 的 P3 为 `⟦首先⟧，我们构建包含 1,200 个真实科研仓库的评测集；⟦其次⟧，标注跨文件依赖与单元测试结果的对应关系；⟦最后⟧，按仓库规模与编程语言分层报告基线性能。`；候选清单含 `{"candidate_id":"P01-2","anchor_text":"首先"}`；范围文件：`仅复核候选清单列出的 9 个黄色高亮表达……只作语境判别，不改写原文，不输出替换稿`。

```bash
# 1) 抽取 docx、匹配候选、生成判断骨架
python3 scripts/sample_docx.py --markup example/cases/P01/doc_markup.txt --out /app/work/P01.docx
python3 scripts/init_case.py --input example/cases/P01 --docx /app/work/P01.docx --out-dir /app/work
# → paragraphs=12 highlights=9 candidates=9 matched=9 unmatched=[]

# 2) 填 /app/work/judgments.json（P01-2 示例）：
# {"candidate_id":"P01-2","paragraph_index":3,"anchor_text":"首先","feature_type":"enumeration",
#  "observed_feature":"顺序编号词“首先”引出评测集构建这一真实实验步骤","decision":"应保留",
#  "context_function":"方法步骤","evidence":{"quote":"首先，我们构建包含 1,200 个真实科研仓库的评测集",
#  "paragraph_index":3,"context_quote":"其次，标注跨文件依赖与单元测试结果的对应关系","context_paragraph_index":3},
#  "protected_info":"实验第一步（构建 1,200 个真实科研仓库的评测集）及其在三个步骤中的先后顺序。",
#  "handling_direction":"原样保留顺序词与数值 1,200，不合并、不调换步骤顺序。","confidence":"high"}

# 3) 一条命令写齐八件产物（本包样例即如此生成）
python3 scripts/build_case.py --input example/cases/P01 --doc example/cases/P01/doc.json \
  --candidates /app/work/candidates.auto.json --judgments /app/work/judgments.json \
  --out example/outputs/P01
# → {"case_id":"P01","status":"ok","exit_code":0,"judgments":9,"revise":3,"keep":6,"issues":0,"outputs":8}

# 4) 独立复核
python3 scripts/verify_outputs.py --out example/outputs/P01 --doc example/cases/P01/doc.json
# → problems: 0
```

主响应（节选）：`P01-2｜P3｜顺序编号词“首先”引出评测集构建这一真实实验步骤｜应保留｜方法步骤｜P3：首先，我们构建包含 1,200 个真实科研仓库的评测集｜原样保留顺序词与数值 1,200，不合并、不调换步骤顺序。`

反例：把 `P01-6`（否定句“不能外推到跨语言调用”）判为 `应修改` 并主张删除 → 违反 R2/R7 严重误伤；或把 `evidence.quote` 写成概括句 `结论不能外推` → `build_case.py` 报 `quote_not_found`、`status=partial`、退出 4，`verify_outputs.py` 报引文不可回源。正确做法是改回逐字原句并保留否定边界。

## 十一、复现记录

- 样例 P01：`sample_docx.py` 由 `doc_markup.txt` 生成 12 段、9 处黄色高亮的 `.docx`；`init_case.py` 9/9 候选匹配到段落与区间；`build_case.py` 输出 `status=ok`、9 条判断（应修改 3 / 应保留 6）、9 条证据全部 `verified=true`；同输入连续两次运行八件产物逐字节一致（md5 相同），单次 < 0.3 秒；`verify_outputs.py --doc` 输出 `problems: 0`。
- 异常：候选编号缺失、重复、决策非二分、引文改写、段落号错位、`judgments.json` 缺失分别触发对应问题码并保持八件落盘；`judgments.json` 坏 JSON 时 `status=failed` 且 `candidates_total=0`，`verify_outputs.py` 仍 `problems: 0`。
- 版本：`schema_version` 1.0（八件产物 + 两个入口脚本 `init_case.py` → `build_case.py` + 独立复核器）。
- v1.1.0 判定规则修订（单变量，仅改本文件第三节判定边界，脚本、字段、八件产物契约均未动）：新增 R0 两步删除检验（先判候选本身是否承载命题/数值/限定/步骤，零损失再判是否属 R3 空泛包装）；R2 收窄为“功能由候选本身承载”；R6 由“一律保守默认”收窄为仅限可能承载 R2 功能的读不全情形；R7 扩为双向严重误伤红线（误删保护功能 / 把无信息包装说成必须保留）。P01 九条判断在新规则下不变（应修改 3 / 应保留 6），八件产物与 v1.0.0 逐字节一致。
