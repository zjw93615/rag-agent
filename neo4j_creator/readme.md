# Neo4j 图数据库设计方案

## 📋 概述

基于豆瓣电影数据集构建的Neo4j图数据库，将关系型数据转换为图结构，便于进行复杂的关联查询和知识图谱分析。

---

## 🎯 数据来源

- **原始数据**: `movie-data/movies.db` (SQLite数据库)
- **电影数量**: 2,065 部
- **数据特点**: 包含AI处理后的摘要、关键词和记忆点

---

## 🧩 节点类型设计

### 1. Movie (电影节点)
核心实体，存储电影的基本信息。

| 属性名 | 类型 | 说明 | 来源字段 |
|--------|------|------|----------|
| movie_id | INTEGER | 电影唯一ID | movie_id |
| title | STRING | 电影标题 | title |
| rating | FLOAT | 豆瓣评分（支持范围查询） | rating |
| total_ratings | INTEGER | 评分人数 | total_ratings |
| release_date | STRING | 上映日期（原始格式） | release_date |
| release_year | INTEGER | 上映年份（支持范围查询） | release_date解析 |
| release_month | INTEGER | 上映月份（1-12） | release_date解析 |
| release_day | INTEGER | 上映日期（1-31） | release_date解析 |
| runtime | STRING | 片长（原始格式） | runtime |
| runtime_minutes | INTEGER | 片长分钟数（支持范围查询） | runtime解析 |
| summary | STRING | 剧情简介 | summary |
| summary_short | STRING | AI简短摘要 | summary_short |
| link | STRING | 豆瓣链接 | link |
| poster | STRING | 海报URL | poster |

**日期查询说明：**
- `release_year`, `release_month`, `release_day` 为整数类型，支持范围查询
- 例如：查询2023年5月的电影 `WHERE m.release_year = 2023 AND m.release_month = 5`
- 例如：查询2010-2020年的电影 `WHERE m.release_year >= 2010 AND m.release_year <= 2020`

**评分查询说明：**
- `rating` 为FLOAT类型，支持小数范围查询
- 例如：查询8分以上的电影 `WHERE m.rating >= 8.0`
- 例如：查询7-8分的电影 `WHERE m.rating >= 7.0 AND m.rating < 8.0`

**片长查询说明：**
- `runtime_minutes` 为整数类型，支持范围查询
- 例如：查询90-120分钟的电影 `WHERE m.runtime_minutes >= 90 AND m.runtime_minutes <= 120`

### 2. Person (人物节点)
包含导演、演员、编剧等电影从业人员。

| 属性名 | 类型 | 说明 |
|--------|------|------|
| name | STRING | 人物姓名 |
| type | STRING | 人物类型标记 (director/actor/screenwriter) |

### 3. Genre (类型节点)
电影类型/流派。

| 属性名 | 类型 | 说明 |
|--------|------|------|
| name | STRING | 类型名称 (如: 动作、喜剧、剧情) |

### 4. Country (国家/地区节点)
电影制作国家或地区。

| 属性名 | 类型 | 说明 |
|--------|------|------|
| name | STRING | 国家/地区名称 (如: 中国、美国、香港) |

### 5. Language (语言节点)
电影对白语言。

| 属性名 | 类型 | 说明 |
|--------|------|------|
| name | STRING | 语言名称 (如: 汉语普通话、英语、粤语) |

### 6. Keyword (关键词节点)
AI提取的电影主题关键词。

| 属性名 | 类型 | 说明 |
|--------|------|------|
| name | STRING | 关键词 (如: 军事、爱情、科幻) |

### 7. Scene (记忆点节点)
AI提取的电影特色元素（招式、道具、台词、地点等）。

| 属性名 | 类型 | 说明 |
|--------|------|------|
| name | STRING | 记忆点名称 (如: 如来神掌、龙门客栈) |
| category | STRING | 类别 (招式/道具/台词/地点/组织/人物) |

---

## 🔗 关系类型设计

### 1. DIRECTED (导演关系)
- **从**: Person (导演)
- **到**: Movie
- **属性**: 无
- **说明**: 表示导演执导了某部电影

### 2. ACTED_IN (出演关系)
- **从**: Person (演员)
- **到**: Movie
- **属性**: 无
- **说明**: 表示演员出演了某部电影

### 3. WROTE (编剧关系)
- **从**: Person (编剧)
- **到**: Movie
- **属性**: 无
- **说明**: 表示编剧编写了某部电影

### 4. BELONGS_TO (类型归属)
- **从**: Movie
- **到**: Genre
- **属性**: 无
- **说明**: 电影属于某个类型

### 5. PRODUCED_IN (制作国家)
- **从**: Movie
- **到**: Country
- **属性**: 无
- **说明**: 电影在某国家/地区制作

### 6. SPOKEN_IN (语言关系)
- **从**: Movie
- **到**: Language
- **属性**: 无
- **说明**: 电影使用某语言

### 7. HAS_KEYWORD (关键词关系)
- **从**: Movie
- **到**: Keyword
- **属性**: 无
- **说明**: 电影包含某关键词主题

### 8. HAS_SCENE (记忆点关系)
- **从**: Movie
- **到**: Scene
- **属性**: 无
- **说明**: 电影包含某记忆点元素

---

## 📊 数据映射规则

### 多值字段处理
以下字段包含多个值（通常以逗号分隔），需要拆分创建独立节点：

| 字段名 | 分隔符 | 节点类型 |
|--------|--------|----------|
| directors | `/` 或 `,` | Person |
| actors | `/` 或 `,` | Person |
| screenwriters | `/` 或 `,` | Person |
| genres | `/` 或 `,` | Genre |
| countries | `/` 或 `,` | Country |
| languages | `/` 或 `,` | Language |
| keywords | `,` | Keyword |
| scenes | `,` | Scene |

### 数据清洗规则
1. **去除空白**: 去除字段值前后的空格
2. **去重**: 同名节点合并（如相同姓名的导演/演员）
3. **标准化**: 统一分隔符处理
4. **空值过滤**: 跳过空值或"未知"等无效数据

---

## 🗺️ 图模型可视化

```
┌─────────────┐      DIRECTED       ┌─────────────┐
│   Person    │◄───────────────────►│    Movie    │
│  (导演)     │                     │             │
└─────────────┘                     │  - movie_id │
                                    │  - title    │
┌─────────────┐      ACTED_IN       │  - rating   │
│   Person    │◄───────────────────►│  - summary  │
│  (演员)     │                     │  - poster   │
└─────────────┘                     └──────┬──────┘
                                           │
           ┌─────────────┐                 │ BELONGS_TO
           │    Genre    │◄────────────────┤
           │  - name     │                 │
           └─────────────┘                 │
                                           │
           ┌─────────────┐                 │ PRODUCED_IN
           │   Country   │◄────────────────┤
           │  - name     │                 │
           └─────────────┘                 │
                                           │
           ┌─────────────┐                 │ SPOKEN_IN
           │  Language   │◄────────────────┤
           │  - name     │                 │
           └─────────────┘                 │
                                           │
           ┌─────────────┐                 │ HAS_KEYWORD
           │   Keyword   │◄────────────────┤
           │  - name     │                 │
           └─────────────┘                 │
                                           │
           ┌─────────────┐                 │ HAS_SCENE
           │    Scene    │◄────────────────┘
           │  - name     │
           │  - category │
           └─────────────┘
```

---

## 🔍 典型查询场景

### 场景1: 查找某导演的所有电影
```cypher
MATCH (p:Person {name: "导演名"})-[:DIRECTED]->(m:Movie)
RETURN m.title, m.rating
ORDER BY m.rating DESC
```

### 场景2: 查找某演员的合作演员
```cypher
MATCH (a1:Person {name: "演员A"})-[:ACTED_IN]->(m:Movie)<-[:ACTED_IN]-(a2:Person)
WHERE a1 <> a2
RETURN a2.name, count(m) as cooperation_count
ORDER BY cooperation_count DESC
```

### 场景3: 按关键词推荐电影
```cypher
MATCH (k:Keyword {name: "军事"})<-[:HAS_KEYWORD]-(m:Movie)
WHERE m.rating > 8.0
RETURN m.title, m.rating, m.summary_short
ORDER BY m.rating DESC
LIMIT 10
```

### 场景4: 查找包含特定记忆点的电影
```cypher
MATCH (s:Scene {name: "如来神掌"})<-[:HAS_SCENE]-(m:Movie)
RETURN m.title, m.release_date
```

### 场景5: 多维度电影发现
```cypher
MATCH (m:Movie)-[:BELONGS_TO]->(g:Genre {name: "动作"}),
      (m)-[:HAS_KEYWORD]->(k:Keyword),
      (m)-[:HAS_SCENE]->(s:Scene)
WHERE m.rating > 7.5
RETURN m.title, m.rating, collect(DISTINCT k.name) as keywords, 
       collect(DISTINCT s.name) as scenes
LIMIT 20
```

---

## � 范围查询示例

### 按评分范围查询

**查询8分以上的电影：**
```cypher
MATCH (m:Movie)
WHERE m.rating >= 8.0
RETURN m.title, m.rating, m.release_year
ORDER BY m.rating DESC
LIMIT 20
```

**查询7-8分的动作电影：**
```cypher
MATCH (m:Movie)-[:BELONGS_TO]->(g:Genre {name: "动作"})
WHERE m.rating >= 7.0 AND m.rating < 8.0
RETURN m.title, m.rating, m.release_year
ORDER BY m.rating DESC
```

**查询评分人数超过10万的高分电影：**
```cypher
MATCH (m:Movie)
WHERE m.rating >= 8.5 AND m.total_ratings > 100000
RETURN m.title, m.rating, m.total_ratings
ORDER BY m.rating DESC
```

### 按日期范围查询

**查询2023年5月上映的电影：**
```cypher
MATCH (m:Movie)
WHERE m.release_year = 2023 AND m.release_month = 5
RETURN m.title, m.release_date, m.rating
ORDER BY m.rating DESC
```

**查询2010-2020年间的电影：**
```cypher
MATCH (m:Movie)
WHERE m.release_year >= 2010 AND m.release_year <= 2020
RETURN m.title, m.release_year, m.rating
ORDER BY m.release_year DESC
LIMIT 50
```

**查询每年5月上映的电影（历年五一档）：**
```cypher
MATCH (m:Movie)
WHERE m.release_month = 5
RETURN m.release_year, collect(m.title)[0..5] as movies
ORDER BY m.release_year DESC
```

**查询2020年以后上映的科幻电影：**
```cypher
MATCH (m:Movie)-[:BELONGS_TO]->(g:Genre {name: "科幻"})
WHERE m.release_year >= 2020
RETURN m.title, m.release_date, m.rating
ORDER BY m.rating DESC
```

### 按片长范围查询

**查询90-120分钟的电影：**
```cypher
MATCH (m:Movie)
WHERE m.runtime_minutes >= 90 AND m.runtime_minutes <= 120
RETURN m.title, m.runtime_minutes, m.rating
ORDER BY m.runtime_minutes
```

**查询超过150分钟的长片：**
```cypher
MATCH (m:Movie)
WHERE m.runtime_minutes > 150
RETURN m.title, m.runtime, m.rating
ORDER BY m.runtime_minutes DESC
```

### 组合查询

**查询2019年评分8.5以上的动作片：**
```cypher
MATCH (m:Movie)-[:BELONGS_TO]->(g:Genre {name: "动作"})
WHERE m.release_year = 2019 AND m.rating >= 8.5
RETURN m.title, m.rating, m.release_date
ORDER BY m.rating DESC
```

**查询近5年（2020-2024）评分最高的10部剧情片：**
```cypher
MATCH (m:Movie)-[:BELONGS_TO]->(g:Genre {name: "剧情"})
WHERE m.release_year >= 2020 AND m.release_year <= 2024
RETURN m.title, m.rating, m.release_year
ORDER BY m.rating DESC
LIMIT 10
```

**查询每年评分最高的电影：**
```cypher
MATCH (m:Movie)
WHERE m.release_year IS NOT NULL
WITH m.release_year as year, max(m.rating) as max_rating
MATCH (m:Movie)
WHERE m.release_year = year AND m.rating = max_rating
RETURN year, m.title, m.rating
ORDER BY year DESC
```

---

## �📈 预期数据规模

| 节点类型 | 预估数量 | 说明 |
|----------|----------|------|
| Movie | 2,065 | 电影总数 |
| Person | ~8,000 | 导演+演员+编剧（去重后） |
| Genre | ~50 | 常见电影类型 |
| Country | ~100 | 国家/地区 |
| Language | ~50 | 语言种类 |
| Keyword | ~10,000 | AI提取关键词（去重后） |
| Scene | ~12,000 | AI提取记忆点（去重后） |

| 关系类型 | 预估数量 |
|----------|----------|
| DIRECTED | ~3,000 |
| ACTED_IN | ~15,000 |
| WROTE | ~3,000 |
| BELONGS_TO | ~6,000 |
| PRODUCED_IN | ~4,000 |
| SPOKEN_IN | ~4,000 |
| HAS_KEYWORD | ~12,000 |
| HAS_SCENE | ~14,000 |

---

## 🚀 后续开发计划

### 阶段1: 数据导入脚本
- 读取SQLite数据库
- 解析多值字段
- 批量创建节点和关系
- 建立唯一约束和索引

### 阶段2: 查询接口
- 封装常用查询为函数
- 提供RESTful API
- 支持模糊搜索

### 阶段3: 可视化
- 集成Neo4j Browser
- 开发前端展示页面
- 图探索功能

---

## 📝 注意事项

1. **数据一致性**: 确保Person节点在导演、演员、编剧角色间正确关联
2. **性能优化**: 为高频查询字段建立索引（如movie_id、name）
3. **增量更新**: 支持后续新增电影的导入
4. **数据备份**: 定期导出图数据库备份

---

## 🚀 快速开始

### 前置要求

- Docker 和 Docker Compose
- Python 3.8+
- 豆瓣电影SQLite数据库（`movie-data/movies.db`）

---

### 第一步：修改密码配置

**1. 修改 docker-compose.yml**

打开 `docker-compose.yml`，修改默认密码：

```yaml
environment:
  - NEO4J_AUTH=neo4j/your_secure_password  # 修改这里
```

**2. 修改 .env 文件**

确保 `.env` 文件中的密码与上面一致：

```bash
NEO4J_PASSWORD=your_secure_password
```

⚠️ **重要**：密码必须至少8位字符，否则Neo4j会启动失败！

---

### 第二步：启动Neo4j服务

```bash
cd neo4j_creator
docker-compose up -d
```

**检查服务状态：**
```bash
docker-compose ps
```

**查看日志（如果启动失败）：**
```bash
docker-compose logs -f neo4j-movies
```

服务启动后访问：
- 🌐 Neo4j Browser: http://localhost:7475
- 👤 用户名: `neo4j`
- 🔑 密码: 你在docker-compose.yml中设置的密码

---

### 第三步：安装Python依赖

```bash
pip install -r requirements.txt
```

依赖包包括：
- `neo4j==5.15.0` - Neo4j官方Python驱动
- `python-dotenv==1.0.0` - 环境变量管理
- `pandas==2.1.3` - 数据处理
- `tqdm==4.66.1` - 进度条显示

---

### 第四步：配置环境变量

编辑 `.env` 文件（已创建，直接修改即可）：

```bash
# ============================================
# Neo4j 数据库连接配置
# ============================================
NEO4J_URI=bolt://localhost:7688
NEO4J_USER=neo4j
NEO4J_PASSWORD=your_secure_password  # 必须与docker-compose.yml中的一致

# ============================================
# SQLite 数据源路径
# ============================================
# 相对路径（从neo4j_creator目录出发）
SQLITE_DB_PATH=../movie-data/movies.db

# 如果movies.db在其他位置，使用绝对路径：
# SQLITE_DB_PATH=F:/python/rag-agent2/movie-data/movies.db

# ============================================
# 导入配置（可选）
# ============================================
BATCH_SIZE=100      # 每批导入数量，根据内存调整
MAX_WORKERS=5       # 并发线程数
```

---

### 第五步：导入数据

```bash
python import_to_neo4j.py
```

**导入流程：**

1. **连接检查** - 验证Neo4j连接
2. **数据清理** - 询问是否清空现有数据（首次运行选y）
3. **创建约束** - 自动创建唯一约束和索引
4. **加载数据** - 从SQLite读取2,065部电影
5. **解析字段** - 解析日期、片长等多值字段
6. **创建节点** - 创建Movie、Person、Genre等节点
7. **创建关系** - 创建DIRECTED、ACTED_IN等关系
8. **统计报告** - 显示导入统计信息

**预期导入时间：** 1-3分钟（取决于机器性能）

**成功提示：**
```
✅ 导入完成!
🌐 访问Neo4j Browser: http://localhost:7475
```

---

### 第六步：验证数据

打开 http://localhost:7475，执行以下查询验证：

**1. 查看数据库概览：**
```cypher
MATCH (n) 
RETURN labels(n) as label, count(n) as count
ORDER BY count DESC
```

**2. 查看电影样例：**
```cypher
MATCH (m:Movie) 
RETURN m.title, m.rating, m.release_year 
ORDER BY m.rating DESC 
LIMIT 10
```

**3. 查看关系样例：**
```cypher
MATCH (m:Movie)-[r]->(n) 
RETURN m.title, type(r), labels(n) 
LIMIT 10
```

**4. 测试范围查询：**
```cypher
// 查询2020年后8分以上的电影
MATCH (m:Movie)
WHERE m.release_year >= 2020 AND m.rating >= 8.0
RETURN m.title, m.rating, m.release_year
ORDER BY m.rating DESC
```

### 5. 验证导入

打开 http://localhost:7475，使用以下Cypher查询验证：

```cypher
// 查看数据库概览
MATCH (n) RETURN labels(n) as label, count(n) as count

// 查看电影样例
MATCH (m:Movie) RETURN m.title, m.rating LIMIT 5

// 查看关系样例
MATCH (m:Movie)-[r]->(n) RETURN m.title, type(r), labels(n) LIMIT 10
```

---

## 📁 文件说明

| 文件 | 说明 |
|------|------|
| `docker-compose.yml` | Neo4j容器配置 |
| `.env` | 环境变量配置 |
| `requirements.txt` | Python依赖 |
| `import_to_neo4j.py` | 数据导入主脚本 |
| `utils.py` | 数据清洗工具函数 |
| `readme.md` | 设计文档（本文件） |

---

*设计日期: 2024年*
*基于: 豆瓣电影数据集 v1.0*
