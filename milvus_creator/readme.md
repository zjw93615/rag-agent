# 豆瓣电影数据集 Milvus RAG 设计方案

## 概述

本文档详细描述如何将豆瓣电影数据集存储到 Milvus 向量数据库中，实现高效的 RAG（检索增强生成）查询和召回。

---

## 一、数据特征分析

### 1.1 字段分类与向量化策略

| 字段 | 类型 | 是否向量化 | 策略说明 |
|------|------|-----------|---------|
| `title` | 文本 | ✅ | 电影标题语义向量，支持模糊搜索 |
| `summary` / `summary_short` | 长文本 | ✅ | 核心语义向量，剧情相似度检索 |
| `keywords` | 结构化文本 | ✅ | 关键词语义向量，主题匹配 |
| `scenes` | 结构化文本 | ✅ | 记忆点语义向量，特色元素检索 |
| `directors` / `actors` / `screenwriters` | 人名列表 | ❌ | 标量过滤条件 |
| `genres` / `countries` / `languages` | 分类标签 | ❌ | 标量过滤 + 枚举索引 |
| `rating` / `total_ratings` | 数值 | ❌ | 范围过滤 + 排序 |
| `release_date` | 时间 | ❌ | 范围过滤 |
| `tags` | 标签 | ⚠️ 可选 | 可作为标量或辅助向量 |

### 1.2 检索场景分析

```
用户查询类型：
├── 剧情描述类："讲一个程序员穿越到古代的故事"
├── 主题关键词类："科幻电影 人工智能"
├── 演员/导演类："周星驰主演的喜剧"
├── 情感/氛围类："温馨治愈的家庭电影"
├── 记忆点类："有如来神掌的电影"
└── 混合类："评分高的国产动作片"
```

---

## 二、Milvus 集合设计方案

### 2.1 推荐方案：单集合多向量字段

```yaml
Collection: movie_rag
```

| 字段名 | 类型 | 说明 |
|--------|------|------|
| `movie_id` | INT64 (Primary Key) | 电影唯一ID |
| `title_vector` | FLOAT_VECTOR (768d) | 标题语义向量 |
| `summary_vector` | FLOAT_VECTOR (768d) | 剧情语义向量 |
| `keyword_vector` | FLOAT_VECTOR (384d) | 关键词语义向量 |
| `scene_vector` | FLOAT_VECTOR (384d) | 记忆点语义向量 |
| `bm25_sparse_vector` | SPARSE_FLOAT_VECTOR | BM25 稀疏向量 |
| `title` | VARCHAR(200) | 电影标题（原始） |
| `rating` | FLOAT | 豆瓣评分 |
| `genres` | ARRAY<VARCHAR> | 类型标签数组 |
| `actors` | ARRAY<VARCHAR> | 演员数组 |
| `directors` | ARRAY<VARCHAR> | 导演数组 |
| `countries` | ARRAY<VARCHAR> | 国家数组 |
| `release_year` | INT32 | 上映年份（便于范围过滤） |

### 2.2 向量维度选择建议

| 向量字段 | 推荐维度 | 模型建议 | 理由 |
|---------|---------|---------|------|
| `title_vector` | 768d | BGE-M3 / GTE-large | 标题短文本，高精度语义 |
| `summary_vector` | 768d | BGE-M3 / GTE-large | 核心检索字段，需要强语义 |
| `keyword_vector` | 384d | BGE-small / GTE-base | 结构化关键词，适度维度 |
| `scene_vector` | 384d | BGE-small / GTE-base | 记忆点检索，轻量级 |
| `bm25_sparse_vector` | 稀疏 | Milvus BM25 | 精确词项匹配 |

> 💡 **维度差异理由**：剧情摘要是核心检索内容，需要高维度捕捉语义；关键词和记忆点相对结构化，低维度足够且节省存储。

### 2.3 索引配置方案（统一 HNSW）

```yaml
# 统一 HNSW 配置
hnsw_config:
  index_type: HNSW
  metric_type: COSINE
  params:
    M: 16
    efConstruction: 200

# 各字段具体配置
summary_vector:
  <<: *hnsw_config
  params:
    M: 20              # 核心字段，更高精度
    efConstruction: 300

title_vector:
  <<: *hnsw_config

keyword_vector:
  <<: *hnsw_config
  params:
    M: 12              # 辅助字段，降低开销

scene_vector:
  <<: *hnsw_config
  params:
    M: 12

# BM25 稀疏向量索引
bm25_sparse_vector:
  index_type: SPARSE_INVERTED_INDEX
  metric_type: IP      # Inner Product
```

### 2.4 标量索引设计

| 字段 | 索引类型 | 用途 |
|------|---------|------|
| `rating` | Range Index | 评分范围过滤（>8.0） |
| `release_year` | Range Index | 年代范围过滤 |
| `genres` | INVERTED Index | 类型精确匹配 |
| `countries` | INVERTED Index | 国家精确匹配 |
| `actors` | INVERTED Index | 演员精确匹配 |

---

## 三、多路召回策略设计

### 3.1 召回架构

```
用户查询
    │
    ├──► [查询理解] ──► 分词、实体提取、意图分类
    │
    ├──► [多路并行召回] ──────────────────────────────┐
    │   ├── 稠密语义召回 (Dense)                      │
    │   │   ├── 剧情语义向量 ──► summary_vector      │
    │   │   ├── 标题语义向量 ──► title_vector        │
    │   │   ├── 关键词语义向量 ──► keyword_vector    │
    │   │   └── 记忆点语义向量 ──► scene_vector      │
    │   │                                              │
    │   └── 稀疏文本召回 (Sparse)                     │
    │       └── BM25 倒排索引 ──► title/summary      │
    │                                                  │
    └──► [结果融合] ◄─────────────────────────────────┘
            │
            ├──► [精排/Rerank] ──► Cross-Encoder / 大模型
            │
            └──► [结果返回]
```

### 3.2 各路召回详解

#### ① 语义召回（核心）
- **目标**: `summary_vector`
- **场景**: "讲一个关于时间穿越的爱情故事"
- **策略**: 使用 BGE-M3 编码查询，ANN 检索 Top-100，结合标量过滤

#### ② 标题召回
- **目标**: `title_vector`
- **场景**: "霸王别姬"
- **策略**: 处理电影名模糊匹配，适合已知片名的快速定位

#### ③ 关键词召回
- **目标**: `keyword_vector`
- **场景**: "科幻 人工智能 机器人"
- **策略**: 提取查询中的主题词，与 AI 提取的 keywords 匹配

#### ④ 记忆点召回（特色）
- **目标**: `scene_vector`
- **场景**: "有如来神掌的电影"
- **策略**: 针对 scenes 字段的特殊检索，适合找特定元素的电影

#### ⑤ BM25 稀疏召回
- **目标**: `bm25_sparse_vector`
- **场景**: "周星驰主演的喜剧"、"无间道"
- **策略**: 精确词项匹配，擅长人名、电影名、专有名词

#### ⑥ 标量过滤召回
- **场景**: "评分8分以上的国产动作片"
- **策略**: `expr: "rating >= 8.0 && array_contains(genres, '动作')"`

### 3.3 召回路权重分配

| 召回通道 | 权重 | 召回数量 | 适用场景 |
|---------|------|---------|---------|
| `summary_vector` (Dense) | 0.35 | 100 | 剧情语义匹配（核心） |
| `title_vector` (Dense) | 0.15 | 50 | 标题相似度 |
| `keyword_vector` (Dense) | 0.15 | 50 | 主题关键词 |
| `scene_vector` (Dense) | 0.10 | 30 | 记忆点匹配 |
| `bm25_sparse` (Sparse) | 0.25 | 100 | 精确词项匹配 |

### 3.4 融合算法

**RRF (Reciprocal Rank Fusion)** - 推荐
```
score_rrf = Σ(1 / (k + rank_i)) * w_i
k = 60  # 平滑因子
```

**Hybrid Score 归一化融合**
```
score_final = Σ(normalize(score_i) * w_i)
```

### 3.5 重排序（Rerank）策略

```
初召回 Top-100 ──► Cross-Encoder 精排 ──► Top-10 返回

推荐模型：
├── BCEmbedding (中文优化)
├── BGE-Reranker-v2-m3
└── 自研领域模型（如有标注数据）
```

### 3.6 各召回通道职责

| 通道 | 优势 | 典型成功案例 |
|------|------|-------------|
| **summary_vector** | 语义泛化能力强 | "时间穿越的爱情片" → 《穿越时空的少女》 |
| **title_vector** | 处理标题变体、翻译 | "霸王别姬" ↔ "Farewell My Concubine" |
| **keyword_vector** | 主题精确匹配 | "人工智能" 匹配 AI 相关电影 |
| **scene_vector** | 特色元素召回 | "如来神掌" → 《功夫》 |
| **BM25** | 精确词项、人名、专有名词 | "周星驰" 精确匹配、"无间道" 精确匹配 |

---

## 四、数据同步与更新机制

### 4.1 增量更新方案

```
SQLite (源数据) ──► Change Data Capture ──► Milvus
                         │
                         ├── 新增电影 ──► insert()
                         ├── 信息更新 ──► upsert()
                         └── AI字段更新 ──► 重新向量化
```

**实现建议**：
- 使用 `ai_processed` + `updated_at` 字段标记变更
- 定时任务（如每30分钟）同步增量数据
- 批量插入提升效率（batch_size=100）

### 4.2 版本控制策略

| 方案 | 说明 | 适用场景 |
|------|------|---------|
| **Collection 别名切换** | 重建新 Collection，完成后切换别名 | 全量重建场景 |
| **Partition 分区** | 按年份/批次分区，便于管理 | 时间序列数据 |
| **版本字段标记** | 增加 `version` 字段 | 简单版本追踪 |

**推荐**：使用 Collection 别名（Alias）实现无缝切换

### 4.3 运维监控要点

```
监控指标：
├── 向量检索延迟 (P99 < 100ms)
├── 召回率 (Recall@100 > 95%)
├── 索引构建时间
├── 存储容量增长
└── QPS 承载能力
```

---

## 五、实施路线图

```
Phase 1: 基础搭建
  ├── 部署 Milvus (Standalone 或 Cluster)
  ├── 创建 Collection Schema
  └── 导入初始数据（summary_vector 优先）

Phase 2: 多路召回
  ├── 实现各路召回逻辑
  ├── 部署 Rerank 服务
  └── A/B 测试调优权重

Phase 3: 高级功能
  ├── 增量同步机制
  ├── 多租户/权限控制
  └── 性能监控告警
```

---

## 六、关键设计决策总结

| 决策点 | 建议方案 | 理由 |
|--------|---------|------|
| **向量模型** | BGE-M3 (768d) | 中文优化、支持长文本 |
| **核心检索字段** | summary_vector | 剧情摘要是语义最丰富的 |
| **索引类型** | 统一 HNSW | 简化运维，平衡精度与效率 |
| **稀疏检索** | BM25 (Milvus Sparse) | 补充精确词项匹配 |
| **相似度度量** | COSINE | 归一化向量，适合语义匹配 |
| **召回融合** | RRF + 加权 | 简单有效，无需训练 |
| **精排模型** | BGE-Reranker | 开源可用，效果稳定 |

---

## 七、数据流架构

```
┌─────────────────────────────────────────────────────────────┐
│                      数据准备阶段                            │
├─────────────────────────────────────────────────────────────┤
│  SQLite movies                                              │
│       │                                                     │
│       ├──► Embedding Model (BGE-M3)                         │
│       │       ├──► summary_vector (768d dense)              │
│       │       ├──► title_vector (768d dense)                │
│       │       ├──► keyword_vector (384d dense)              │
│       │       └──► scene_vector (384d dense)                │
│       │                                                     │
│       └──► BM25 Tokenizer                                   │
│               ├──► 构建倒排索引 (title/summary/keywords)    │
│               └──► bm25_sparse_vector (Milvus Sparse)       │
│                                                             │
└─────────────────────────────────────────────────────────────┘
                              │
                              ▼
┌─────────────────────────────────────────────────────────────┐
│                      Milvus Collection                       │
│  ┌─────────────┐ ┌─────────────┐ ┌─────────────┐            │
│  │ Dense Vectors│ │ BM25 Sparse │ │ Scalar Fields│           │
│  │ (HNSW Index) │ │ (SPARSE_    │ │ (INVERTED)   │           │
│  │              │ │ INVERTED)    │ │              │           │
│  │ summary_v    │ │ bm25_sparse  │ │ rating       │           │
│  │ title_v      │ │              │ │ genres       │           │
│  │ keyword_v    │ │              │ │ actors       │           │
│  │ scene_v      │ │              │ │ ...          │           │
│  └─────────────┘ └─────────────┘ └─────────────┘            │
└─────────────────────────────────────────────────────────────┘
                              │
                              ▼
┌─────────────────────────────────────────────────────────────┐
│                      查询阶段                                │
│  用户查询 ──► 多路召回 ──► RRF融合 ──► Rerank ──► 结果      │
└─────────────────────────────────────────────────────────────┘
```

---

*本文档基于 Milvus 2.4+ 版本特性设计*
