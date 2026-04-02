"""
自然语言查询Neo4j图数据库

使用Qwen LLM进行查询理解和Cypher生成，支持：
1. 自然语言理解 - 将用户问题转换为结构化查询意图
2. Cypher生成 - 自动生成Neo4j查询语句
3. 查询执行 - 执行查询并返回格式化结果
4. 结果解释 - 使用LLM解释查询结果

使用方法：
    from nl_query import MovieGraphQuery
    
    query = MovieGraphQuery()
    result = query.ask("2020年以后评分8分以上的动作片有哪些？")
    print(result)
"""

import os
import json
import re
from typing import Dict, List, Optional, Any, Tuple
from dataclasses import dataclass
from dotenv import load_dotenv
from neo4j import GraphDatabase
import openai

# 加载环境变量
load_dotenv()

# Neo4j配置
NEO4J_URI = os.getenv('NEO4J_URI', 'bolt://localhost:7688')
NEO4J_USER = os.getenv('NEO4J_USER', 'neo4j')
NEO4J_PASSWORD = os.getenv('NEO4J_PASSWORD', 'password')

# Qwen API配置
DASHSCOPE_API_KEY = os.getenv('DASHSCOPE_API_KEY', '')


@dataclass
class QueryIntent:
    """查询意图数据结构"""
    original_query: str
    intent_type: str  # search, recommend, compare, statistic
    filters: Dict[str, Any]  # 过滤条件
    return_fields: List[str]  # 返回字段
    sort_by: Optional[str]  # 排序字段
    limit: Optional[int]  # 限制数量


@dataclass
class QueryResult:
    """查询结果数据结构"""
    success: bool
    cypher_query: str
    data: List[Dict]
    summary: str
    error_message: Optional[str] = None


class MovieGraphQuery:
    """
    电影图数据库自然语言查询类
    
    使用Qwen LLM实现自然语言到Cypher的转换
    """
    
    # 图数据库Schema定义
    SCHEMA = """
    节点类型：
    - Movie: movie_id, title, rating(FLOAT), total_ratings(INT), 
             release_date, release_year(INT), release_month(INT), release_day(INT),
             runtime, runtime_minutes(INT), summary, summary_short, link, poster
    - Person: name
    - Genre: name
    - Country: name
    - Language: name
    - Keyword: name
    - Scene: name, category
    
    关系类型：
    - (Person)-[:DIRECTED]->(Movie) 导演
    - (Person)-[:ACTED_IN]->(Movie) 演员
    - (Person)-[:WROTE]->(Movie) 编剧
    - (Movie)-[:BELONGS_TO]->(Genre) 类型
    - (Movie)-[:PRODUCED_IN]->(Country) 国家
    - (Movie)-[:SPOKEN_IN]->(Language) 语言
    - (Movie)-[:HAS_KEYWORD]->(Keyword) 关键词
    - (Movie)-[:HAS_SCENE]->(Scene) 记忆点
    """
    
    def __init__(self, api_key: Optional[str] = None):
        """
        初始化查询器
        
        Args:
            api_key: Qwen API密钥，默认从环境变量DASHSCOPE_API_KEY获取
        """
        self.api_key = api_key or DASHSCOPE_API_KEY
        if not self.api_key:
            raise ValueError("请设置DASHSCOPE_API_KEY环境变量或传入api_key参数")
        
        # 初始化Neo4j连接
        self.driver = GraphDatabase.driver(
            NEO4J_URI, 
            auth=(NEO4J_USER, NEO4J_PASSWORD)
        )
        
        # 初始化OpenAI客户端（用于调用Qwen）
        self.client = openai.OpenAI(
            api_key=self.api_key,
            base_url="https://dashscope.aliyuncs.com/compatible-mode/v1"
        )
    
    def close(self):
        """关闭数据库连接"""
        self.driver.close()
    
    def _call_qwen(self, system_prompt: str, user_prompt: str, temperature: float = 0.1) -> str:
        """
        调用Qwen LLM
        
        Args:
            system_prompt: 系统提示词
            user_prompt: 用户提示词
            temperature: 温度参数
            
        Returns:
            LLM生成的文本
        """
        try:
            response = self.client.chat.completions.create(
                model="qwen-turbo",
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt}
                ],
                temperature=temperature,
                max_tokens=2000
            )
            return response.choices[0].message.content
        except Exception as e:
            print(f"LLM调用失败: {e}")
            return ""
    
    def _parse_intent(self, query: str) -> QueryIntent:
        """
        解析用户查询意图
        
        Args:
            query: 用户自然语言查询
            
        Returns:
            结构化查询意图
        """
        system_prompt = f"""你是一个电影数据库查询理解专家。请分析用户的自然语言查询，提取查询意图和过滤条件。

数据库Schema：
{self.SCHEMA}

重要：注意识别否定条件（"不是"、"不包括"、"没有"、"排除"等）

请提取以下信息并以JSON格式返回：
{{
    "intent_type": "search/recommend/compare/statistic",
    "filters": {{
        "rating_min": 最小评分（如8.0）,
        "rating_max": 最大评分,
        "year_min": 最小年份,
        "year_max": 最大年份,
        "month": 月份（1-12）,
        "genre": "类型名称",
        "country": "国家名称",
        "director": "导演姓名",
        "actor": "演员姓名",
        "keyword": "关键词",
        "scene": "记忆点",
        "language": "语言"
    }},
    "exclusions": {{
        "genres": ["排除的类型1", "排除的类型2"],
        "actors": ["排除的演员"],
        "directors": ["排除的导演"],
        "keywords": ["排除的关键词"],
        "countries": ["排除的国家"],
        "scenes": ["排除的记忆点"]
    }},
    "return_fields": ["title", "rating", "release_year"],
    "sort_by": "rating/release_year",
    "limit": 10
}}

否定条件示例：
- "不是喜剧" → "exclusions": {{"genres": ["喜剧"]}}
- "没有成龙参演" → "exclusions": {{"actors": ["成龙"]}}
- "周星驰导演的、不是喜剧" → "filters": {{"director": "周星驰"}}, "exclusions": {{"genres": ["喜剧"]}}
- "不是喜剧也不是动作片" → "exclusions": {{"genres": ["喜剧", "动作"]}}

只返回JSON，不要其他解释。"""

        user_prompt = f"用户查询: {query}"
        
        response = self._call_qwen(system_prompt, user_prompt)
        
        try:
            # 提取JSON
            json_match = re.search(r'\{.*\}', response, re.DOTALL)
            if json_match:
                intent_data = json.loads(json_match.group())
                # 合并filters和exclusions
                filters = intent_data.get('filters', {})
                exclusions = intent_data.get('exclusions', {})
                if exclusions:
                    filters['_exclusions'] = exclusions
                
                return QueryIntent(
                    original_query=query,
                    intent_type=intent_data.get('intent_type', 'search'),
                    filters=filters,
                    return_fields=intent_data.get('return_fields', ['title', 'rating']),
                    sort_by=intent_data.get('sort_by'),
                    limit=intent_data.get('limit', 10)
                )
        except Exception as e:
            print(f"意图解析失败: {e}")
        
        # 默认意图
        return QueryIntent(
            original_query=query,
            intent_type='search',
            filters={},
            return_fields=['title', 'rating'],
            sort_by='rating',
            limit=10
        )
    
    def _generate_cypher(self, intent: QueryIntent) -> str:
        """
        根据查询意图生成Cypher查询
        
        Args:
            intent: 查询意图
            
        Returns:
            Cypher查询语句
        """
        system_prompt = f"""你是一个Neo4j Cypher查询专家。请根据查询意图生成正确的Cypher查询语句。

数据库Schema：
{self.SCHEMA}

生成规则（重要）：
1. 使用MATCH进行节点和关系匹配
2. 使用WHERE进行条件过滤
3. 支持评分范围: m.rating >= min AND m.rating <= max
4. 支持年份范围: m.release_year >= min AND m.release_year <= max
5. 支持月份查询: m.release_month = month

关系匹配规则（必须在MATCH中完成）：
6. 类型查询: MATCH (m:Movie)-[:BELONGS_TO]->(g:Genre) WHERE g.name = "类型名"
7. 导演查询: MATCH (p:Person)-[:DIRECTED]->(m:Movie) WHERE p.name = "导演名"
8. 演员查询: MATCH (p:Person)-[:ACTED_IN]->(m:Movie) WHERE p.name = "演员名"
9. 关键词查询: MATCH (m:Movie)-[:HAS_KEYWORD]->(k:Keyword) WHERE k.name = "关键词"
10. 国家查询: MATCH (m:Movie)-[:PRODUCED_IN]->(c:Country) WHERE c.name = "国家名"
11. 记忆点查询: MATCH (m:Movie)-[:HAS_SCENE]->(s:Scene) WHERE s.name = "记忆点名"
12. 返回指定字段，支持排序和限制

否定查询规则（重要）：
13. 排除类型: WHERE NOT EXISTS {{ MATCH (m)-[:BELONGS_TO]->(g:Genre) WHERE g.name = "类型名" }}
14. 排除演员: WHERE NOT EXISTS {{ MATCH (p:Person)-[:ACTED_IN]->(m) WHERE p.name = "演员名" }}
15. 排除导演: WHERE NOT EXISTS {{ MATCH (p:Person)-[:DIRECTED]->(m) WHERE p.name = "导演名" }}
16. 排除关键词: WHERE NOT EXISTS {{ MATCH (m)-[:HAS_KEYWORD]->(k:Keyword) WHERE k.name = "关键词" }}
17. 排除国家: WHERE NOT EXISTS {{ MATCH (m)-[:PRODUCED_IN]->(c:Country) WHERE c.name = "国家名" }}
18. 排除记忆点: WHERE NOT EXISTS {{ MATCH (m)-[:HAS_SCENE]->(s:Scene) WHERE s.name = "记忆点名" }}
19. 多重否定: 使用多个NOT EXISTS子句用AND连接

肯定查询示例：
- 2020年以后的动作片：
  MATCH (m:Movie)-[:BELONGS_TO]->(g:Genre)
  WHERE m.release_year >= 2020 AND g.name = "动作"
  RETURN m.title, m.rating

- 周星驰导演的喜剧：
  MATCH (p:Person)-[:DIRECTED]->(m:Movie)-[:BELONGS_TO]->(g:Genre)
  WHERE p.name = "周星驰" AND g.name = "喜剧"
  RETURN m.title, m.rating

否定查询示例：
- 周星驰导演的、不是喜剧：
  MATCH (p:Person)-[:DIRECTED]->(m:Movie)
  WHERE p.name = "周星驰"
    AND NOT EXISTS {{ MATCH (m)-[:BELONGS_TO]->(g:Genre) WHERE g.name = "喜剧" }}
  RETURN m.title, m.rating

- 不是喜剧也不是动作片：
  MATCH (m:Movie)
  WHERE NOT EXISTS {{ MATCH (m)-[:BELONGS_TO]->(g:Genre) WHERE g.name = "喜剧" }}
    AND NOT EXISTS {{ MATCH (m)-[:BELONGS_TO]->(g:Genre) WHERE g.name = "动作" }}
  RETURN m.title, m.rating

- 没有成龙参演的高分电影：
  MATCH (m:Movie)
  WHERE m.rating >= 8.0
    AND NOT EXISTS {{ MATCH (p:Person)-[:ACTED_IN]->(m) WHERE p.name = "成龙" }}
  RETURN m.title, m.rating

- 混合查询示例：
  MATCH (p:Person)-[:DIRECTED]->(m:Movie)
  WHERE p.name = "周星驰" AND m.rating >= 8.0
    AND NOT EXISTS {{ MATCH (m)-[:BELONGS_TO]->(g:Genre) WHERE g.name = "喜剧" }}
  RETURN m.title, m.rating

只返回Cypher查询语句，不要其他解释。"""

        # 分离exclusions和filters
        filters = dict(intent.filters)
        exclusions = filters.pop('_exclusions', {})
        
        user_prompt = f"""查询意图：
- 类型: {intent.intent_type}
- 过滤条件: {json.dumps(filters, ensure_ascii=False)}
- 排除条件: {json.dumps(exclusions, ensure_ascii=False)}
- 返回字段: {intent.return_fields}
- 排序: {intent.sort_by}
- 限制: {intent.limit}

请生成Cypher查询："""

        cypher = self._call_qwen(system_prompt, user_prompt)
        
        # 清理Cypher语句
        cypher = cypher.strip()
        if cypher.startswith('```cypher'):
            cypher = cypher[9:]
        if cypher.startswith('```'):
            cypher = cypher[3:]
        if cypher.endswith('```'):
            cypher = cypher[:-3]
        
        return cypher.strip()
    
    def _execute_cypher(self, cypher: str) -> List[Dict]:
        """
        执行Cypher查询
        
        Args:
            cypher: Cypher查询语句
            
        Returns:
            查询结果列表
        """
        with self.driver.session() as session:
            result = session.run(cypher)
            return [record.data() for record in result]
    
    def _generate_summary(self, query: str, data: List[Dict], cypher: str) -> str:
        """
        生成结果摘要
        
        Args:
            query: 原始查询
            data: 查询结果
            cypher: 执行的Cypher
            
        Returns:
            自然语言摘要
        """
        if not data:
            return "没有找到符合条件的电影。"
        
        system_prompt = """你是一个电影数据库查询结果解释专家。请根据查询结果生成自然语言的回答。

要求：
1. 直接回答用户的问题
2. 包含关键信息（电影名称、评分、年份等）
3. 如果结果较多，总结主要特点
4. 语气友好自然"""

        user_prompt = f"""用户问题: {query}

查询结果（前5条）: {json.dumps(data[:5], ensure_ascii=False)}

共找到 {len(data)} 条结果。

请生成回答："""

        return self._call_qwen(system_prompt, user_prompt)
    
    def ask(self, query: str, explain: bool = True) -> QueryResult:
        """
        自然语言查询入口
        
        Args:
            query: 用户自然语言查询
            explain: 是否生成结果解释
            
        Returns:
            查询结果
        """
        try:
            # 1. 解析查询意图
            print(f"🤔 理解查询: {query}")
            intent = self._parse_intent(query)
            print(f"📋 意图类型: {intent.intent_type}")
            print(f"🔍 过滤条件: {intent.filters}")
            
            # 2. 生成Cypher
            print("⚙️  生成查询...")
            cypher = self._generate_cypher(intent)
            print(f"📜 Cypher: {cypher[:100]}...")
            
            # 3. 执行查询
            print("🔎 执行查询...")
            data = self._execute_cypher(cypher)
            print(f"✅ 找到 {len(data)} 条结果")
            
            # 4. 生成摘要
            summary = ""
            if explain:
                print("📝 生成回答...")
                summary = self._generate_summary(query, data, cypher)
            
            return QueryResult(
                success=True,
                cypher_query=cypher,
                data=data,
                summary=summary
            )
            
        except Exception as e:
            return QueryResult(
                success=False,
                cypher_query="",
                data=[],
                summary="",
                error_message=str(e)
            )
    
    def search(self, **kwargs) -> List[Dict]:
        """
        结构化搜索接口
        
        Args:
            title: 电影标题（模糊匹配）
            rating_min: 最小评分
            rating_max: 最大评分
            year_min: 最小年份
            year_max: 最大年份
            genre: 类型
            director: 导演
            actor: 演员
            keyword: 关键词
            limit: 限制数量
            
        Returns:
            电影列表
        """
        # 构建Cypher
        conditions = []
        params = {}
        
        match_clause = "MATCH (m:Movie)"
        
        # 类型过滤
        if kwargs.get('genre'):
            match_clause += "-[:BELONGS_TO]->(g:Genre)"
            conditions.append("g.name = $genre")
            params['genre'] = kwargs['genre']
        
        # 导演过滤
        if kwargs.get('director'):
            match_clause = f"MATCH (p:Person {{name: $director}})-[:DIRECTED]->(m)" + match_clause[11:]
            params['director'] = kwargs['director']
        
        # 演员过滤
        if kwargs.get('actor'):
            match_clause = f"MATCH (p:Person {{name: $actor}})-[:ACTED_IN]->(m)" + match_clause[11:]
            params['actor'] = kwargs['actor']
        
        # 评分范围
        if kwargs.get('rating_min') is not None:
            conditions.append("m.rating >= $rating_min")
            params['rating_min'] = kwargs['rating_min']
        if kwargs.get('rating_max') is not None:
            conditions.append("m.rating <= $rating_max")
            params['rating_max'] = kwargs['rating_max']
        
        # 年份范围
        if kwargs.get('year_min') is not None:
            conditions.append("m.release_year >= $year_min")
            params['year_min'] = kwargs['year_min']
        if kwargs.get('year_max') is not None:
            conditions.append("m.release_year <= $year_max")
            params['year_max'] = kwargs['year_max']
        
        # 标题模糊匹配
        if kwargs.get('title'):
            conditions.append("m.title CONTAINS $title")
            params['title'] = kwargs['title']
        
        # 构建WHERE
        where_clause = ""
        if conditions:
            where_clause = "WHERE " + " AND ".join(conditions)
        
        # 返回字段
        return_fields = "m.movie_id, m.title, m.rating, m.release_year, m.poster"
        
        # 排序
        order_clause = "ORDER BY m.rating DESC"
        if kwargs.get('sort_by') == 'year':
            order_clause = "ORDER BY m.release_year DESC"
        
        # 限制
        limit = kwargs.get('limit', 10)
        
        cypher = f"""
        {match_clause}
        {where_clause}
        RETURN {return_fields}
        {order_clause}
        LIMIT {limit}
        """
        
        return self._execute_cypher(cypher)


def main():
    """测试示例"""
    # 检查API密钥
    if not DASHSCOPE_API_KEY:
        print("❌ 请设置DASHSCOPE_API_KEY环境变量")
        print("   示例: set DASHSCOPE_API_KEY=your_api_key")
        return
    
    # 创建查询器
    query = MovieGraphQuery()
    
    # 测试查询 - 包含肯定查询、否定查询、混合查询
    test_queries = [
        # 肯定查询
        ("2020年以后评分8分以上的动作片有哪些？", "肯定+范围查询"),
        ("周星驰演的喜剧电影", "肯定查询"),
        
        # 否定查询（单重否定）
        ("周星驰拍过哪些不是喜剧的电影？", "否定查询-排除类型"),
        ("没有成龙参演的高分电影", "否定查询-排除演员"),
        ("不是美国制作的科幻片", "否定查询-排除国家"),
        
        # 多重否定
        ("不是喜剧也不是动作片的剧情电影", "多重否定-排除多个类型"),
        ("没有成龙也没有李连杰参演的电影", "多重否定-排除多个演员"),
        
        # 混合查询（肯定+否定+范围）
        ("周星驰导演的、不是喜剧、评分8分以上的电影", "混合查询"),
        ("2020年以后、不是动作片、评分8分以上的中国电影", "混合查询-复杂条件"),
        
        # 其他查询
        ("评分9分以上的科幻电影推荐", "推荐查询"),
        ("2023年5月上映的电影", "日期查询"),
        ("包含'如来神掌'记忆点的电影", "记忆点查询"),
    ]
    
    print("="*60)
    print("🎬 电影图数据库自然语言查询测试")
    print("="*60)
    
    for q, desc in test_queries:
        print(f"\n❓ 查询 [{desc}]: {q}")
        print("-"*60)
        
        result = query.ask(q)
        
        if result.success:
            print(f"📜 生成Cypher:\n{result.cypher_query}\n")
            print(f"📊 结果数量: {len(result.data)}")
            print(f"💬 回答:\n{result.summary}\n")
        else:
            print(f"❌ 错误: {result.error_message}")
    
    query.close()


if __name__ == "__main__":
    main()
