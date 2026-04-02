# 豆瓣电影数据集

## 📊 数据来源
https://www.kaggle.com/datasets/dengfuping/douban-movies-dataset

## 🗄️ 数据库结构

### movies 表

| 字段名 | 类型 | 说明 |
|--------|------|------|
| movie_id | INTEGER PRIMARY KEY | 电影唯一ID |
| title | TEXT | 电影标题 |
| rating | REAL | 豆瓣评分 |
| total_ratings | INTEGER | 评分人数 |
| directors | TEXT | 导演 |
| actors | TEXT | 演员 |
| screenwriters | TEXT | 编剧 |
| release_date | TEXT | 上映日期 |
| genres | TEXT | 类型 |
| countries | TEXT | 国家/地区 |
| languages | TEXT | 语言 |
| runtime | TEXT | 片长 |
| summary | TEXT | 剧情简介（原始） |
| link | TEXT | 豆瓣链接 |
| poster | TEXT | 海报URL |
| tags | TEXT | 标签 |
| **summary_short** | TEXT | AI生成的简短摘要 |
| **keywords** | TEXT | AI提取的关键词 |
| **scenes** | TEXT | AI提取的记忆点（招式/道具/台词等） |
| **ai_processed** | INTEGER | AI处理状态（0=未处理, 1=已处理） |

## 🛠️ 脚本说明

### 1. import_to_sqlite.py - 数据导入
将CSV文件导入SQLite数据库，自动去重。

```bash
python import_to_sqlite.py
```

**特点：**
- 流式读取CSV（chunksize=1000），内存友好
- 使用 movie_id 去重
- 支持多文件批量导入

### 2. migrate_db.py - 数据库迁移
添加AI处理所需字段。

```bash
python migrate_db.py
```

**添加字段：**
- `summary_short` - 简短摘要
- `keywords` - 关键词
- `scenes` - 记忆点
- `ai_processed` - 处理状态

### 3. process_summary_with_ai.py - AI处理
使用 qwen-turbo API 处理电影简介。

```bash
# 设置API密钥
set DASHSCOPE_API_KEY=your_api_key

# 运行处理
python process_summary_with_ai.py
```

**配置选项：**
```python
TEST_MODE = True      # True=只处理前20个，False=处理全部
TEST_LIMIT = 20       # 测试模式限制数量
MAX_WORKERS = 10      # 并发线程数
BATCH_SIZE = 100      # 每批处理数量
```

**AI提取内容：**
- **简短摘要**：一句话总结电影核心内容（50-100字）
- **关键词**：5-8个电影主题关键词
- **记忆点**：5-8个特色元素
  - 经典招式/武功（如来神掌、狮吼功）
  - 标志性道具（棒棒糖、折凳）
  - 经典台词/梗（"还有谁"、"一支穿云箭"）
  - 特色地点（猪笼城寨、龙门客栈）
  - 组织/人物名称（斧头帮、包租婆）

### 4. cleanup_ai_fields.py - 清理AI字段
清除AI处理生成的字段，恢复原始数据结构。

```bash
python cleanup_ai_fields.py
```

## 📦 依赖安装

```bash
pip install -r requirements.txt
```

依赖包：
- pandas >= 2.0.0
- openai >= 1.0.0
- python-dotenv >= 1.0.0

## 📈 数据统计

- **总电影数**：2,065 部（去重后）
- **数据来源**：7个CSV文件
- **去重率**：约56%（原始4,688条记录）

## 📝 处理示例

**输入（红海行动）：**
```
中东国家伊维亚共和国发生政变，武装冲突不断升级...
本片根据也门撤侨事件改编。
```

**输出：**
```
简短摘要：军事动作电影，中国海军蛟龙突击队在海外政变地区执行撤侨任务，
         与恐怖组织交战，解救人质，改编自真实也门撤侨事件。
关键词：军事, 海外作战, 中国军队, 撤侨, 人质, 恐怖组织, 真实事件改编
记忆点：沙漠突围, 坦克追逐, 狙击手对决, 直升机救援, 废弃工厂激战
```

## 🔧 技术特点

1. **流式处理**：分批读取大文件，内存占用低
2. **并发加速**：10线程并发调用API
3. **断点续传**：ai_processed 标记避免重复处理
4. **线程安全**：每个线程独立SQLite连接
5. **测试模式**：支持小批量测试验证效果

## ⚠️ 注意事项

1. 需要设置 `DASHSCOPE_API_KEY` 环境变量
2. AI处理需要消耗API额度
3. 建议先用 `TEST_MODE = True` 测试效果
4. 数据库文件 `movies.db` 已加入 .gitignore
