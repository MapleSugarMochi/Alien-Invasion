# AGENTS.md

## 项目背景

Alien Invasion 是个人独立游戏开发项目。
开发应兼顾完整可玩的游戏流程、清晰的代码结构和可展示的评分证据。
具体玩法、编程语言和框架以开发者确定的方案为准。

## 需求与参考资料

- 涉及功能规划、架构设计或验收时，参考 `Game Development Guide.md`。
- 核对评分条款时，以根目录的 `Marking criteria.pdf` 为依据。
- 区分评分要求、开发建议和开发者选择，不将建议写成强制评分条款。
- 不自行补充评分分值、扣分公式或未规定的功能数量。
- 文档与开发者最新要求冲突时，按最新要求实现，并同步相关说明。

## 开发方式

- 首次实现游戏时，先明确基础玩法、操作方式、游戏规则和难度表现。
- 已有明确需求时，直接完成实现与验证；普通实现细节自行判断。
- 先完成可启动、可交互的基础版本，再加入扩展功能。
- 记录基础功能范围，使额外组件能够与基础功能明确区分。
- 修改范围围绕当前任务，保留已有改动，避免无关重构。
- 保留原始评分材料和报告模板；需要调整时优先修改开发文档。

## 代码要求

- 根据实际职责组织输入处理、游戏规则、对象行为和画面显示。
- 采用足够简单、便于理解和解释的设计，避免为评分堆砌类或模块。
- 通过共用函数、类或配置复用相似逻辑。
- 集中管理难度参数，确保不同难度产生实际行为差异。
- 命名表达用途，注释解释关键规则和设计原因。
- 资源路径相对于项目或程序文件解析，避免依赖本机绝对路径。
- 记录所需依赖及版本要求，确保其他人能按说明启动游戏。

## 验证与验收

- 每次完成新内容的添加或现有内容的修改后，都必须验证改动，并运行与修改范围相适应的测试。
- 修改游戏行为后，验证受影响的操作和游戏流程。
- 首个可运行版本应验证启动、对象显示、输入响应和正常退出。
- 完成难度功能后，对比各等级的参数及实际效果。
- 加入扩展功能后，重新检查受影响的基础功能。
- 对复杂规则和修复的缺陷添加有价值的自动化测试。
- 画面、操作体验和完整流程需要实际运行验证。
- 无法运行的检查应明确说明原因，不声称已经通过。

## 文档与交付

- 技术栈确定后，在 README 中记录依赖安装、启动和操作方法。
- 建立测试工具后，在本文件中补充实际可用的测试命令。
- 功能、操作或依赖发生变化时，同步对应说明。
- 验收证据应能对应开发指南中的功能和结构要求。
- 每次改动完成验证和测试后，将本次改动提交到本地 Git，并推送到 GitHub；提交前检查差异，只纳入当前任务相关改动。
- 用中文说明改动内容、验证与测试结果、本地提交标识、GitHub 推送结果和尚未解决的问题。

## 已建立的检查命令

- 窗口与基础输入检查：`.\.venv\Scripts\python.exe tools/check_window.py`
- 语法检查：`.\.venv\Scripts\python.exe -m compileall -q main.py game.py entities.py render.py art.py settings.py localization.py preferences.py tutorial.py waves.py weapons.py geometry.py resources.py vfx.py tests tools`
- 规则测试：`.\.venv\Scripts\python.exe -m unittest discover -s tests -p "test_*.py" -v`
- 自动输入流程检查：`.\.venv\Scripts\python.exe tools/play_check.py`（不能替代人工手感验收）。
- 资源／音效加载检查：`.\.venv\Scripts\python.exe tools/check_resources.py`。
- 美术重构证据：上述窗口、语言、设置、关卡、教程和资源工具均可用 `--output docs/evidence/art/<检查名>` 独立保存；独立精灵的透明边缘、完整外接框和音效格式由 `check_resources.py` 核对。
- 同波次难度检查：`.\.venv\Scripts\python.exe tools/compare_difficulty.py`。
- 实时性能检查：`.\.venv\Scripts\python.exe tools/play_check.py --realtime --output docs/evidence/realtime`。
- 制作候选源码包：`.\.venv\Scripts\python.exe tools/build_release.py`。
- 双语窗口与输入检查：`.\.venv\Scripts\python.exe tools/check_language.py`。
- 设置、改键、音量拖动与保存检查：`.\.venv\Scripts\python.exe tools/check_settings.py`。
- 三关卡入口与双语窗口检查：`.\.venv\Scripts\python.exe tools/check_levels.py`。
- 八步教程、中文改键与错误恢复的真实窗口检查：`.\.venv\Scripts\python.exe tools/check_tutorial.py`（公开注入输入，不能替代人工新手试玩）。
- 指定关卡的完整自动流程：`.\.venv\Scripts\python.exe tools/play_check.py --level 2 --output docs/evidence/levels/flow-level-2`（`--level` 可选 1／2／3）。
