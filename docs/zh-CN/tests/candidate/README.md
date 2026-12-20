# 共现候选冒烟

[English](../../../../tests/backend/candidate/README.md)

当前覆盖 general/频次筛选、PMI 与支持次数门槛、预算连续帧、离线导入、词库管理（`test_candidate_libraries.py`）、只读查询（`test_candidate_read_queries.py`）、屏蔽关键词（`test_blocked_keywords_http.py`）、标签类型（`test_tag_types.py`）与高锚点宽松回退（`test_high_anchor_richness.py`）。旧可编辑 JSON 词库与槽位求解测试随实现移除。

在 Pictide 根目录按需运行相关模块，不运行完整回归：

```powershell
python -m unittest tests.backend.candidate.test_cooccurrence -v
python -m unittest tests.backend.candidate.test_cooccurrence_integration -v
```

样例使用临时 SQLite 和中性标签；集成使用模拟生图后端，不提交真实 GPU 任务。离线导入冒烟见[数据处理工具](../../dev/corpus.md#验证与历史记录)。浏览器与完整数据导入的实测记录放在 dev/verification/，不把模拟样例当作真实出图结论。
