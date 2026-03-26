# M3b 盘面二次过滤设计文档

**日期：** 2026-03-26
**状态：** 设计完成，待实施
**范围：** 日线信号触发后的14:45盘面二次过滤（分时量价 + 盘中形态）

---

## 一、定位与范围

M3b 是信号层的第二道过滤器。M3a 产生日线信号后，M3b 基于14:45前的分钟数据判断是否满足买入条件。全部满足才在 14:45~14:55 执行买入。

**有意排除（不在 M3b 范围内）：**

| 排除项 | 原因 | 负责方 |
|--------|------|--------|
| 日线信号本身的条件判断 | 已由 M3a 完成 | M3a |
| 14:45 后的买入执行 | 属于回测引擎职责 | M5 |
| 出场逻辑（追踪止盈/止损） | 属于回测引擎职责 | M5 |

---

## 二、文件结构

```
signals/
├── intraday_filter.py       # 新建：IntradayFilter 主类
tests/signals/
├── test_intraday_filter.py  # 新建：单元测试 + 集成测试
```

---

## 三、接口定义

```python
class IntradayFilter:
    """
    盘面二次过滤器：在日线信号触发后，基于14:45前的分钟数据
    判断是否满足买入条件。无状态，可多次调用。
    """

    def apply(
        self,
        codes: List[str],
        query_date: date,
        min1_bars: pd.DataFrame,
        min5_bars: pd.DataFrame,
        prev_close: pd.Series,
    ) -> List[str]:
        """
        批量过滤：返回通过盘面条件的 code 列表。

        Args:
            codes:       待过滤的股票代码列表（已通过 M3a 日线信号）
            query_date:  信号触发日期
            min1_bars:   长格式1分钟K线，index 为 pd.Timestamp，
                         含列 code/open/high/low/close/volume/money，
                         时间范围为 query_date 及其前5个交易日
            min5_bars:   长格式5分钟K线，index 为 pd.Timestamp，
                         含列 code/open/high/low/close/volume/money，
                         仅需当日数据
            prev_close:  昨日收盘价，Series，index=code，值为元

        Returns:
            通过全部盘面条件的 code 列表（顺序与 codes 一致）
        """
```

**数据格式约定：**

- `min1_bars` / `min5_bars`：长格式 DataFrame，index 为 `pd.Timestamp`
- 列名：`code, open, high, low, close, volume（股）, money（元）`
- `min1_bars` 时间范围：query_date 前5个交易日（含当日），用于计算同时段均量基准
- `min5_bars` 时间范围：当日即可
- 评估时点：截取 query_date 当日 09:30~14:44 的已收盘K线（不含14:45正在进行的bar）

---

## 四、内部结构

```python
class IntradayFilter:

    def apply(self, codes, query_date, min1_bars, min5_bars, prev_close) -> List[str]:
        # 主逻辑：遍历 codes，两阶段过滤
        result = []
        for code in codes:
            m1_today = ...   # 当日该股1分钟K线（09:30~14:44）
            m1_hist  = ...   # 该股前5日1分钟K线
            m5_today = ...   # 当日该股5分钟K线（09:30~14:44）
            vwap = _calc_vwap(m1_today)  # A/B组共用

            if not self._check_volume_vwap(m1_today, m1_hist, vwap, current_price):
                continue
            if not self._check_pattern(m5_today, vwap, prev_close.get(code), open_price):
                continue
            result.append(code)
        return result

    def _check_volume_vwap(self, m1_today, m1_hist, vwap, current_price) -> bool:
        # A 组：分时量价三个条件

    def _check_pattern(self, m5_today, vwap, prev_close_price, open_price) -> bool:
        # B 组：盘中形态四个条件
```

---

## 五、A 组条件——分时量价（`_check_volume_vwap`）

评估时点：**14:45**（使用 09:30~14:44 的已收盘1分钟K线）。

### 条件 A1：截至14:00成交量不放量

```
当日 09:30~14:00 成交量之和
< 近5日同时段（09:30~14:00）平均成交量 × 1.1
```

**「近5日同时段均量」：** 取 min1_bars 中 query_date 前5个交易日（不含当日），
每日 09:30~14:00 区间成交量之和，再取均值。
若历史数据不足5日，取实际可用天数的均值（不因此直接拒绝）。

### 条件 A2：14:00~14:30 缩量

```
当日 14:00~14:30 成交量之和
< 近5日同时段（14:00~14:30）平均成交量 × 0.8
```

均量计算方式同 A1。

### 条件 A3：价格在 VWAP 附近或上方

```
VWAP = 当日 09:30~14:44 累计成交额 ÷ 累计成交量
当前价格 = 14:44 分钟线的 close

条件满足：当前价格 ≥ VWAP × (1 - 0.005)
          即：price >= vwap × 0.995
          （VWAP 上方，或在 VWAP 下方 0.5% 以内均视为满足）
```

三个条件**全部满足**返回 `True`，任意一个不满足返回 `False`。

---

## 六、B 组条件——盘中形态（`_check_pattern`）

评估时点：**14:45**（使用当日已收盘5分钟K线，不含正在进行的bar）。

### 条件 B1：当日最低点已出现，且从低点有效反弹

```
当日5分钟K线的最低 low = min(所有已收盘bar的low)
当前价格（14:44分钟收盘价）与最低 low 相比：
  反弹幅度 = (current_price - day_low) / day_low > 0.003
```

### 条件 B2：14:00后至少一根阳线站上5分钟均线

```
取 14:00 之后的已收盘5分钟K线
至少一根满足：
  close > open（阳线）
  AND close > 该bar对应时点的5分钟均线
  5分钟均线 = 该bar之前5根已收盘5分钟K线的 close 均值
              （含该bar本身则取该bar的close均值，以已收盘为准）
```

### 条件 B3：近3根5分钟K线无两连跌

```
取14:45前最近3根已收盘5分钟K线（记为 bar[-3], bar[-2], bar[-1]）
不存在：bar[-2].close < bar[-3].close 且 bar[-1].close < bar[-2].close
（即不允许出现连续两根收低）
若可用bar不足3根，跳过本条件（视为满足）
```

### 条件 B4：当前价格高于任意一个支撑位

```
当前价格（14:44分钟收盘价）> 以下三者中任意一个：
  · 昨日收盘价（prev_close）
  · 当日VWAP（复用 A 组计算结果，通过参数传入，避免重复计算）
  · 当日开盘价（09:30分钟线的 open）
```

四个条件**全部满足**返回 `True`，任意一个不满足返回 `False`。

---

## 七、测试策略

### 单元测试（假数据，离线运行，~12个）

用 `conftest.py` 的 helper 函数构造 DataFrame，覆盖以下场景：

| 测试场景 | 验证点 |
|---------|--------|
| A1 成交量超标（> 1.1×均量） | 返回空列表 |
| A1 成交量恰好在临界值（= 1.1×均量 - 1股） | 通过 A1 |
| A2 14:00~14:30 缩量不足（≥ 0.8×均量） | 返回空列表 |
| A3 价格在 VWAP 下方超过 0.5% | 返回空列表 |
| A3 价格恰好在 VWAP 上方 | 通过 A3 |
| B1 从最低点反弹不足 0.3% | 返回空列表 |
| B2 14:00后无阳线站上5分钟均线 | 返回空列表 |
| B3 近3根有两连跌 | 返回空列表 |
| B4 价格低于所有三个支撑位 | 返回空列表 |
| 全部条件满足 | 返回该 code |
| 多股票，部分通过 | 只返回通过的 codes |
| 历史数据不足5日 | 用实际天数均值，不崩溃 |

### 集成测试（真实分钟数据，`@pytest.mark.integration`，1~2个）

用聚宽 API 拉取某一真实交易日的1分钟和5分钟数据，验证：
- 整个过滤流程端到端能跑通
- 返回值为 `List[str]`，每个元素是有效股票代码
- 不崩溃，不抛出意外异常

（不验证具体通过哪些股票，因为结果依赖市场行情）

---

## 八、与其他模块的接口关系

```
M3a: List[SignalResult]   →  codes（待过滤列表）
M1:  1分钟K线 DataFrame  →  min1_bars
M1:  5分钟K线 DataFrame  →  min5_bars
M1:  昨日收盘价 Series   →  prev_close
                               ↓
                    IntradayFilter.apply()
                               ↓
                    List[str]（通过盘面过滤的 codes）
                               ↓
                    M5 回测引擎（在14:45执行买入）
```

M3b 无状态，所有输入均由调用方（M5）准备并传入。
