# 评测数据

| 文件 | 内容 | 用途 |
|---|---|---|
| `cfever-calib.json`、`cfever-test.json` | 60 / 180 句，三类等量，每句配 5 个维基百科页面 | calib 用来选方案，test 只在方案固定后运行 |
| `bulletin-calib.json`、`bulletin-test.json` | 36 / 90 句，由两年统计公报的真实数值变换而来 | 同上，两份使用的指标不重叠 |
| `lookup-calib.json`、`lookup-test.json` | 36 / 30 句，对象与参数写在两处，靠编号相连 | calib 由模板生成。test 由另一个模型在没看过判定代码的情况下出题 |
| `development.json`、`scenarios.json`、`holdout.json` | 自编短文 15 / 18 / 18 句 | 开发集，错例都已分析过 |
| `clock.json`、`followup/` | 时刻题 28 句，以及补上时刻核对前后的结果 | 前 11 句用来改规则，后 17 句定稿后才跑 |
| `results/` | 每种方案的逐句结果、阶段判断和工具轨迹 | `python -m bench.report` 由它生成全部表格 |
| `archive/round-1/` | 第一轮测试集与结果 | 看过结果后又改了判定，因此退役并保留 |
| `archive/development.json` | 各版本在校准集上的成绩、被放弃的做法、规则第一版的对抗结果 | 历史记录，当时的代码没有保留 |
| `archive/v1.0/`、`archive/v0/` | 更早版本的内部集结果 | 仅供对照 |

## 来源与许可

- **CFEVER**：Lin et al., *CFEVER: A Chinese Fact Extraction and VERification Dataset*, AAAI 2024，[数据仓库](https://github.com/IKMLab/CFEVER-data)，Apache-2.0，许可全文见 [LICENSE-CFEVER](LICENSE-CFEVER)。口播、标签和证据句由原作者标注。这里做了抽样、繁体转简体和格式转换，并为每句配 5 个页面，可判定的句子预先放入证据所在页面，见 [cfever.py](cfever.py)。证据页面来自中文维基百科，文字按 CC BY-SA 提供，页面名保留在每段的 `source` 字段。
- **统计公报**：国家统计局 [2023 年](https://www.stats.gov.cn/sj/zxfb/202402/t20240228_1947915.html)、[2024 年](https://www.stats.gov.cn/sj/zxfb/202502/t20250228_1958817.html) 国民经济和社会发展统计公报。`sources/` 中保留正文，去掉了表格、注释和注释编号。
- 其余样句为本项目自编的模拟材料。

## 重新生成

```bash
python -m bench.bulletin --fetch
python -m bench.lookup
uv run --with opencc-python-reimplemented python -m bench.cfever --cache .cache/cfever   # 约下载 1 GB
```

抽样种子固定。`tests/test_bench.py` 检查类别是否均衡、证据编号是否有效、两份数据是否重叠。
