{# content/wechat/templates/article_template.md #}
# {{ strategy_name }}：{{ test_years }}年全A股实证研究

> 量化验证室 · 第{{ issue_num }}期 · {{ publish_date }}

## 摘要

{{ abstract }}

## 1. 策略定义

### 1.1 指标原理

{{ indicator_theory }}

### 1.2 交易规则

{{ trading_rules }}

### 1.3 参数选择

{{ param_rationale }}

## 2. 数据与方法论

### 2.1 数据来源

{{ data_source }}

### 2.2 成本模型

{{ cost_model }}

### 2.3 偏差处理

{{ bias_handling }}

### 2.4 验证框架

{{ validation_framework }}

## 3. 因子质量检验

### 3.1 IC分析

{{ ic_analysis }}

{% if ic_chart_path %}
![IC时序图]({{ ic_chart_path }})
{% endif %}

### 3.2 ICIR

{{ icir_analysis }}

### 3.3 分组回测

{{ quantile_analysis }}

{% if quantile_chart_path %}
![分组收益曲线]({{ quantile_chart_path }})
{% endif %}

## 4. 回测结果

### 4.1 三段市场验证

{{ results_table }}

### 4.2 NAV曲线

{% if nav_chart_path %}
![NAV对比曲线]({{ nav_chart_path }})
{% endif %}

### 4.3 月度收益热力图

{% if monthly_chart_path %}
![月度热力图]({{ monthly_chart_path }})
{% endif %}

### 4.4 回撤分析

{{ drawdown_analysis }}

## 5. 稳健性检验

### 5.1 Walk-Forward

{{ walk_forward }}

### 5.2 随机化检验

{{ permutation_test }}

### 5.3 Monte Carlo模拟

{{ monte_carlo }}

{% if mc_chart_path %}
![MC分布]({{ mc_chart_path }})
{% endif %}

### 5.4 参数稳健性检验

{{ robustness_check }}

### 5.5 Deflated Sharpe Ratio

{{ deflated_sharpe }}

## 6. 结论

{{ conclusion }}

## 附录

- 代码仓库：https://github.com/YIMINGJUSTICE/quant-a-shares
- 免责声明：以上是历史数据记录，不是操作建议，投资有风险自己判断

---
量化验证室 | 用数据验证每一个投资常识
