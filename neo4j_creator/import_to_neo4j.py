"""
豆瓣电影数据导入Neo4j脚本

功能：
1. 从SQLite读取电影数据
2. 创建Movie、Person、Genre、Country、Language、Keyword、Scene节点
3. 创建各类关系（导演、演员、编剧、类型、国家、语言、关键词、记忆点）
4. 支持批量导入和断点续传

使用方法：
    python import_to_neo4j.py

环境变量（.env文件）：
    NEO4J_URI=bolt://localhost:7688
    NEO4J_USER=neo4j
    NEO4J_PASSWORD=your_password
    SQLITE_DB_PATH=../movie-data/movies.db
"""

import os
import sqlite3
import re
from typing import Dict, List, Set, Tuple, Optional
from dataclasses import dataclass
from dotenv import load_dotenv
from neo4j import GraphDatabase
from tqdm import tqdm

from utils import (
    split_multi_value, clean_person_name, extract_scene_category,
    deduplicate_items, chunk_list, DataStats
)

# 加载环境变量
load_dotenv()

# 配置
NEO4J_URI = os.getenv('NEO4J_URI', 'bolt://localhost:7688')
NEO4J_USER = os.getenv('NEO4J_USER', 'neo4j')
NEO4J_PASSWORD = os.getenv('NEO4J_PASSWORD', 'your_password_here')
SQLITE_DB_PATH = os.getenv('SQLITE_DB_PATH', '../movie-data/movies.db')
BATCH_SIZE = int(os.getenv('BATCH_SIZE', '100'))


@dataclass
class MovieData:
    """电影数据结构"""
    movie_id: int
    title: str
    rating: float
    total_ratings: int
    directors: List[str]
    actors: List[str]
    screenwriters: List[str]
    release_date: str
    release_year: Optional[int]
    release_month: Optional[int]
    release_day: Optional[int]
    genres: List[str]
    countries: List[str]
    languages: List[str]
    runtime: str
    runtime_minutes: Optional[int]
    summary: str
    summary_short: str
    link: str
    poster: str
    keywords: List[str]
    scenes: List[str]


def parse_release_date(date_str: str) -> Tuple[Optional[int], Optional[int], Optional[int]]:
    """
    解析上映日期，提取年、月、日
    
    支持格式：
    - 2023-05-20
    - 2023/05/20
    - 2023年05月20日
    - 2023-05
    - 2023
    
    Returns:
        (year, month, day) - 无法解析的部分为None
    """
    if not date_str or not isinstance(date_str, str):
        return None, None, None
    
    date_str = date_str.strip()
    
    # 尝试匹配完整日期 (2023-05-20, 2023/05/20, 2023年05月20日)
    patterns = [
        r'(\d{4})[-/年](\d{1,2})[-/月](\d{1,2})日?',
        r'(\d{4})-(\d{1,2})-(\d{1,2})',
        r'(\d{4})/(\d{1,2})/(\d{1,2})',
    ]
    
    for pattern in patterns:
        match = re.match(pattern, date_str)
        if match:
            year = int(match.group(1))
            month = int(match.group(2))
            day = int(match.group(3))
            # 验证日期合理性
            if 1900 <= year <= 2100 and 1 <= month <= 12 and 1 <= day <= 31:
                return year, month, day
    
    # 尝试匹配年月 (2023-05, 2023/05, 2023年05月)
    patterns_year_month = [
        r'(\d{4})[-/年](\d{1,2})月?',
        r'(\d{4})-(\d{1,2})',
        r'(\d{4})/(\d{1,2})',
    ]
    
    for pattern in patterns_year_month:
        match = re.match(pattern, date_str)
        if match:
            year = int(match.group(1))
            month = int(match.group(2))
            if 1900 <= year <= 2100 and 1 <= month <= 12:
                return year, month, None
    
    # 尝试匹配只有年份 (2023)
    match = re.match(r'(\d{4})', date_str)
    if match:
        year = int(match.group(1))
        if 1900 <= year <= 2100:
            return year, None, None
    
    return None, None, None


def parse_runtime(runtime_str: str) -> Optional[int]:
    """
    解析片长，提取分钟数
    
    支持格式：
    - 120分钟
    - 2小时30分钟
    - 120
    - 2h30m
    
    Returns:
        分钟数，无法解析返回None
    """
    if not runtime_str or not isinstance(runtime_str, str):
        return None
    
    runtime_str = runtime_str.strip()
    
    # 尝试匹配 "120分钟" 或 "120"
    match = re.search(r'(\d+)\s*分钟?', runtime_str)
    if match:
        minutes = int(match.group(1))
        if 0 < minutes < 1000:  # 合理的片长范围
            return minutes
    
    # 尝试匹配 "2小时30分钟" 或 "2h30m"
    match = re.search(r'(\d+)\s*[小时h]\s*(\d+)\s*[分钟m]?', runtime_str)
    if match:
        hours = int(match.group(1))
        minutes = int(match.group(2))
        total = hours * 60 + minutes
        if 0 < total < 1000:
            return total
    
    # 尝试只匹配数字
    match = re.match(r'^(\d+)$', runtime_str)
    if match:
        minutes = int(match.group(1))
        if 0 < minutes < 1000:
            return minutes
    
    return None


class Neo4jImporter:
    """Neo4j数据导入器"""
    
    def __init__(self, uri: str, user: str, password: str):
        self.driver = GraphDatabase.driver(uri, auth=(user, password))
        self.stats = DataStats()
    
    def close(self):
        """关闭数据库连接"""
        self.driver.close()
    
    def clear_database(self):
        """清空数据库（谨慎使用）"""
        with self.driver.session() as session:
            session.run("MATCH (n) DETACH DELETE n")
            print("✅ 数据库已清空")
    
    def create_constraints(self):
        """创建唯一约束和索引"""
        constraints = [
            ("Movie", "movie_id"),
            ("Person", "name"),
            ("Genre", "name"),
            ("Country", "name"),
            ("Language", "name"),
            ("Keyword", "name"),
            ("Scene", "name"),
        ]
        
        with self.driver.session() as session:
            for label, property_name in constraints:
                try:
                    # 创建唯一约束
                    session.run(f"""
                        CREATE CONSTRAINT {label.lower()}_{property_name} 
                        IF NOT EXISTS
                        FOR (n:{label}) REQUIRE n.{property_name} IS UNIQUE
                    """)
                    print(f"✅ 创建约束: {label}.{property_name}")
                except Exception as e:
                    print(f"⚠️  约束已存在或创建失败: {label}.{property_name} - {e}")
    
    def import_movies(self, movies: List[MovieData]):
        """批量导入电影节点"""
        with self.driver.session() as session:
            for chunk in chunk_list(movies, BATCH_SIZE):
                # 使用UNWIND批量创建
                query = """
                UNWIND $movies AS movie
                MERGE (m:Movie {movie_id: movie.movie_id})
                SET m.title = movie.title,
                    m.rating = movie.rating,
                    m.total_ratings = movie.total_ratings,
                    m.release_date = movie.release_date,
                    m.release_year = movie.release_year,
                    m.release_month = movie.release_month,
                    m.release_day = movie.release_day,
                    m.runtime = movie.runtime,
                    m.runtime_minutes = movie.runtime_minutes,
                    m.summary = movie.summary,
                    m.summary_short = movie.summary_short,
                    m.link = movie.link,
                    m.poster = movie.poster
                RETURN count(m) as count
                """
                result = session.run(query, movies=[{
                    'movie_id': m.movie_id,
                    'title': m.title,
                    'rating': m.rating,
                    'total_ratings': m.total_ratings,
                    'release_date': m.release_date,
                    'release_year': m.release_year,
                    'release_month': m.release_month,
                    'release_day': m.release_day,
                    'runtime': m.runtime,
                    'runtime_minutes': m.runtime_minutes,
                    'summary': m.summary,
                    'summary_short': m.summary_short,
                    'link': m.link,
                    'poster': m.poster
                } for m in chunk])
                count = result.single()["count"]
                self.stats.add_nodes('Movie', count)
    
    def import_persons(self, persons: Set[str]):
        """批量导入人物节点"""
        persons_list = [{'name': name} for name in persons]
        
        with self.driver.session() as session:
            for chunk in chunk_list(persons_list, BATCH_SIZE):
                query = """
                UNWIND $persons AS person
                MERGE (p:Person {name: person.name})
                RETURN count(p) as count
                """
                result = session.run(query, persons=chunk)
                count = result.single()["count"]
                self.stats.add_nodes('Person', count)
    
    def import_genres(self, genres: Set[str]):
        """批量导入类型节点"""
        genres_list = [{'name': name} for name in genres]
        
        with self.driver.session() as session:
            for chunk in chunk_list(genres_list, BATCH_SIZE):
                query = """
                UNWIND $genres AS genre
                MERGE (g:Genre {name: genre.name})
                RETURN count(g) as count
                """
                result = session.run(query, genres=chunk)
                count = result.single()["count"]
                self.stats.add_nodes('Genre', count)
    
    def import_countries(self, countries: Set[str]):
        """批量导入国家节点"""
        countries_list = [{'name': name} for name in countries]
        
        with self.driver.session() as session:
            for chunk in chunk_list(countries_list, BATCH_SIZE):
                query = """
                UNWIND $countries AS country
                MERGE (c:Country {name: country.name})
                RETURN count(c) as count
                """
                result = session.run(query, countries=chunk)
                count = result.single()["count"]
                self.stats.add_nodes('Country', count)
    
    def import_languages(self, languages: Set[str]):
        """批量导入语言节点"""
        languages_list = [{'name': name} for name in languages]
        
        with self.driver.session() as session:
            for chunk in chunk_list(languages_list, BATCH_SIZE):
                query = """
                UNWIND $languages AS language
                MERGE (l:Language {name: language.name})
                RETURN count(l) as count
                """
                result = session.run(query, languages=chunk)
                count = result.single()["count"]
                self.stats.add_nodes('Language', count)
    
    def import_keywords(self, keywords: Set[str]):
        """批量导入关键词节点"""
        keywords_list = [{'name': name} for name in keywords]
        
        with self.driver.session() as session:
            for chunk in chunk_list(keywords_list, BATCH_SIZE):
                query = """
                UNWIND $keywords AS keyword
                MERGE (k:Keyword {name: keyword.name})
                RETURN count(k) as count
                """
                result = session.run(query, keywords=chunk)
                count = result.single()["count"]
                self.stats.add_nodes('Keyword', count)
    
    def import_scenes(self, scenes: Set[Tuple[str, str]]):
        """批量导入记忆点节点"""
        scenes_list = [{'name': name, 'category': category} for name, category in scenes]
        
        with self.driver.session() as session:
            for chunk in chunk_list(scenes_list, BATCH_SIZE):
                query = """
                UNWIND $scenes AS scene
                MERGE (s:Scene {name: scene.name})
                SET s.category = scene.category
                RETURN count(s) as count
                """
                result = session.run(query, scenes=chunk)
                count = result.single()["count"]
                self.stats.add_nodes('Scene', count)
    
    def create_directed_relationships(self, movies: List[MovieData]):
        """创建导演关系"""
        relationships = []
        for movie in movies:
            for director in movie.directors:
                relationships.append({
                    'movie_id': movie.movie_id,
                    'person_name': director
                })
        
        with self.driver.session() as session:
            for chunk in chunk_list(relationships, BATCH_SIZE):
                query = """
                UNWIND $rels AS rel
                MATCH (p:Person {name: rel.person_name})
                MATCH (m:Movie {movie_id: rel.movie_id})
                MERGE (p)-[:DIRECTED]->(m)
                RETURN count(*) as count
                """
                result = session.run(query, rels=chunk)
                count = result.single()["count"]
                self.stats.add_relationships('DIRECTED', count)
    
    def create_acted_in_relationships(self, movies: List[MovieData]):
        """创建演员关系"""
        relationships = []
        for movie in movies:
            for actor in movie.actors:
                relationships.append({
                    'movie_id': movie.movie_id,
                    'person_name': actor
                })
        
        with self.driver.session() as session:
            for chunk in chunk_list(relationships, BATCH_SIZE):
                query = """
                UNWIND $rels AS rel
                MATCH (p:Person {name: rel.person_name})
                MATCH (m:Movie {movie_id: rel.movie_id})
                MERGE (p)-[:ACTED_IN]->(m)
                RETURN count(*) as count
                """
                result = session.run(query, rels=chunk)
                count = result.single()["count"]
                self.stats.add_relationships('ACTED_IN', count)
    
    def create_wrote_relationships(self, movies: List[MovieData]):
        """创建编剧关系"""
        relationships = []
        for movie in movies:
            for writer in movie.screenwriters:
                relationships.append({
                    'movie_id': movie.movie_id,
                    'person_name': writer
                })
        
        with self.driver.session() as session:
            for chunk in chunk_list(relationships, BATCH_SIZE):
                query = """
                UNWIND $rels AS rel
                MATCH (p:Person {name: rel.person_name})
                MATCH (m:Movie {movie_id: rel.movie_id})
                MERGE (p)-[:WROTE]->(m)
                RETURN count(*) as count
                """
                result = session.run(query, rels=chunk)
                count = result.single()["count"]
                self.stats.add_relationships('WROTE', count)
    
    def create_genre_relationships(self, movies: List[MovieData]):
        """创建类型关系"""
        relationships = []
        for movie in movies:
            for genre in movie.genres:
                relationships.append({
                    'movie_id': movie.movie_id,
                    'genre_name': genre
                })
        
        with self.driver.session() as session:
            for chunk in chunk_list(relationships, BATCH_SIZE):
                query = """
                UNWIND $rels AS rel
                MATCH (m:Movie {movie_id: rel.movie_id})
                MATCH (g:Genre {name: rel.genre_name})
                MERGE (m)-[:BELONGS_TO]->(g)
                RETURN count(*) as count
                """
                result = session.run(query, rels=chunk)
                count = result.single()["count"]
                self.stats.add_relationships('BELONGS_TO', count)
    
    def create_country_relationships(self, movies: List[MovieData]):
        """创建国家关系"""
        relationships = []
        for movie in movies:
            for country in movie.countries:
                relationships.append({
                    'movie_id': movie.movie_id,
                    'country_name': country
                })
        
        with self.driver.session() as session:
            for chunk in chunk_list(relationships, BATCH_SIZE):
                query = """
                UNWIND $rels AS rel
                MATCH (m:Movie {movie_id: rel.movie_id})
                MATCH (c:Country {name: rel.country_name})
                MERGE (m)-[:PRODUCED_IN]->(c)
                RETURN count(*) as count
                """
                result = session.run(query, rels=chunk)
                count = result.single()["count"]
                self.stats.add_relationships('PRODUCED_IN', count)
    
    def create_language_relationships(self, movies: List[MovieData]):
        """创建语言关系"""
        relationships = []
        for movie in movies:
            for language in movie.languages:
                relationships.append({
                    'movie_id': movie.movie_id,
                    'language_name': language
                })
        
        with self.driver.session() as session:
            for chunk in chunk_list(relationships, BATCH_SIZE):
                query = """
                UNWIND $rels AS rel
                MATCH (m:Movie {movie_id: rel.movie_id})
                MATCH (l:Language {name: rel.language_name})
                MERGE (m)-[:SPOKEN_IN]->(l)
                RETURN count(*) as count
                """
                result = session.run(query, rels=chunk)
                count = result.single()["count"]
                self.stats.add_relationships('SPOKEN_IN', count)
    
    def create_keyword_relationships(self, movies: List[MovieData]):
        """创建关键词关系"""
        relationships = []
        for movie in movies:
            for keyword in movie.keywords:
                relationships.append({
                    'movie_id': movie.movie_id,
                    'keyword_name': keyword
                })
        
        with self.driver.session() as session:
            for chunk in chunk_list(relationships, BATCH_SIZE):
                query = """
                UNWIND $rels AS rel
                MATCH (m:Movie {movie_id: rel.movie_id})
                MATCH (k:Keyword {name: rel.keyword_name})
                MERGE (m)-[:HAS_KEYWORD]->(k)
                RETURN count(*) as count
                """
                result = session.run(query, rels=chunk)
                count = result.single()["count"]
                self.stats.add_relationships('HAS_KEYWORD', count)
    
    def create_scene_relationships(self, movies: List[MovieData]):
        """创建记忆点关系"""
        relationships = []
        for movie in movies:
            for scene in movie.scenes:
                relationships.append({
                    'movie_id': movie.movie_id,
                    'scene_name': scene
                })
        
        with self.driver.session() as session:
            for chunk in chunk_list(relationships, BATCH_SIZE):
                query = """
                UNWIND $rels AS rel
                MATCH (m:Movie {movie_id: rel.movie_id})
                MATCH (s:Scene {name: rel.scene_name})
                MERGE (m)-[:HAS_SCENE]->(s)
                RETURN count(*) as count
                """
                result = session.run(query, rels=chunk)
                count = result.single()["count"]
                self.stats.add_relationships('HAS_SCENE', count)


def load_movies_from_sqlite(db_path: str) -> List[MovieData]:
    """从SQLite加载电影数据"""
    print(f"📖 从SQLite加载数据: {db_path}")
    
    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()
    
    # 查询所有电影（按数据库实际字段顺序）
    cursor.execute("""
        SELECT movie_id, title, rating, total_ratings, directors, actors, 
               screenwriters, release_date, genres, countries, languages, 
               runtime, summary, link, poster, tags, summary_short, keywords, 
               ai_processed, scenes
        FROM movies
    """)
    
    rows = cursor.fetchall()
    conn.close()
    
    movies = []
    for row in tqdm(rows, desc="解析电影数据"):
        (movie_id, title, rating, total_ratings, directors, actors, 
         screenwriters, release_date, genres, countries, languages, 
         runtime, summary, link, poster, tags, summary_short, keywords, 
         ai_processed, scenes) = row
        
        # 解析多值字段
        directors_list = [clean_person_name(d) for d in split_multi_value(directors)]
        actors_list = [clean_person_name(a) for a in split_multi_value(actors)]
        writers_list = [clean_person_name(w) for w in split_multi_value(screenwriters)]
        genres_list = split_multi_value(genres)
        countries_list = split_multi_value(countries)
        languages_list = split_multi_value(languages)
        keywords_list = split_multi_value(keywords, [','])
        scenes_list = split_multi_value(scenes, [','])
        
        # 解析日期和片长
        release_year, release_month, release_day = parse_release_date(release_date)
        runtime_min = parse_runtime(runtime)
        
        # 安全转换数值类型
        try:
            rating_val = float(rating) if rating and str(rating).replace('.', '').isdigit() else 0.0
        except (ValueError, TypeError):
            rating_val = 0.0
        
        try:
            total_ratings_val = int(total_ratings) if total_ratings and str(total_ratings).isdigit() else 0
        except (ValueError, TypeError):
            total_ratings_val = 0
        
        movie = MovieData(
            movie_id=movie_id,
            title=title or "",
            rating=rating_val,
            total_ratings=total_ratings_val,
            directors=directors_list,
            actors=actors_list,
            screenwriters=writers_list,
            release_date=release_date or "",
            release_year=release_year,
            release_month=release_month,
            release_day=release_day,
            genres=genres_list,
            countries=countries_list,
            languages=languages_list,
            runtime=runtime or "",
            runtime_minutes=runtime_min,
            summary=summary or "",
            summary_short=summary_short or "",
            link=link or "",
            poster=poster or "",
            keywords=keywords_list,
            scenes=scenes_list
        )
        movies.append(movie)
    
    print(f"✅ 加载了 {len(movies)} 部电影")
    return movies


def extract_unique_values(movies: List[MovieData]) -> Dict[str, Set]:
    """提取所有唯一的节点值"""
    print("🔍 提取唯一值...")
    
    persons = set()
    genres = set()
    countries = set()
    languages = set()
    keywords = set()
    scenes = set()  # (name, category) tuples
    
    for movie in movies:
        persons.update(movie.directors)
        persons.update(movie.actors)
        persons.update(movie.screenwriters)
        genres.update(movie.genres)
        countries.update(movie.countries)
        languages.update(movie.languages)
        keywords.update(movie.keywords)
        
        # 场景需要推断类别
        for scene in movie.scenes:
            category = extract_scene_category(scene)
            scenes.add((scene, category))
    
    # 过滤空值
    persons = {p for p in persons if p}
    genres = {g for g in genres if g}
    countries = {c for c in countries if c}
    languages = {l for l in languages if l}
    keywords = {k for k in keywords if k}
    scenes = {(s, c) for s, c in scenes if s}
    
    print(f"  人物: {len(persons)}")
    print(f"  类型: {len(genres)}")
    print(f"  国家: {len(countries)}")
    print(f"  语言: {len(languages)}")
    print(f"  关键词: {len(keywords)}")
    print(f"  记忆点: {len(scenes)}")
    
    return {
        'persons': persons,
        'genres': genres,
        'countries': countries,
        'languages': languages,
        'keywords': keywords,
        'scenes': scenes
    }


def main():
    """主函数"""
    print("="*60)
    print("🎬 豆瓣电影数据导入Neo4j")
    print("="*60)
    
    # 检查配置
    if NEO4J_PASSWORD == '':
        print("⚠️  警告: 请先在.env文件中设置NEO4J_PASSWORD")
        return
    
    if not os.path.exists(SQLITE_DB_PATH):
        print(f"❌ 错误: SQLite数据库不存在: {SQLITE_DB_PATH}")
        return
    
    # 初始化导入器
    print(f"\n🔌 连接Neo4j: {NEO4J_URI}")
    importer = Neo4jImporter(NEO4J_URI, NEO4J_USER, NEO4J_PASSWORD)
    
    try:
        # 测试连接
        with importer.driver.session() as session:
            result = session.run("RETURN 1 as num")
            result.single()
            print("✅ Neo4j连接成功")
        
        # 询问是否清空数据库
        response = input("\n⚠️  是否清空现有数据? (y/N): ").strip().lower()
        if response == 'y':
            importer.clear_database()
        
        # 创建约束
        print("\n🔧 创建约束和索引...")
        importer.create_constraints()
        
        # 加载数据
        print("\n📥 加载数据...")
        movies = load_movies_from_sqlite(SQLITE_DB_PATH)
        unique_values = extract_unique_values(movies)
        
        # 导入节点
        print("\n🟢 导入节点...")
        
        print("  导入电影节点...")
        importer.import_movies(movies)
        
        print("  导入人物节点...")
        importer.import_persons(unique_values['persons'])
        
        print("  导入类型节点...")
        importer.import_genres(unique_values['genres'])
        
        print("  导入国家节点...")
        importer.import_countries(unique_values['countries'])
        
        print("  导入语言节点...")
        importer.import_languages(unique_values['languages'])
        
        print("  导入关键词节点...")
        importer.import_keywords(unique_values['keywords'])
        
        print("  导入记忆点节点...")
        importer.import_scenes(unique_values['scenes'])
        
        # 导入关系
        print("\n🔗 导入关系...")
        
        print("  创建导演关系...")
        importer.create_directed_relationships(movies)
        
        print("  创建演员关系...")
        importer.create_acted_in_relationships(movies)
        
        print("  创建编剧关系...")
        importer.create_wrote_relationships(movies)
        
        print("  创建类型关系...")
        importer.create_genre_relationships(movies)
        
        print("  创建国家关系...")
        importer.create_country_relationships(movies)
        
        print("  创建语言关系...")
        importer.create_language_relationships(movies)
        
        print("  创建关键词关系...")
        importer.create_keyword_relationships(movies)
        
        print("  创建记忆点关系...")
        importer.create_scene_relationships(movies)
        
        # 打印统计
        importer.stats.print_summary()
        
        print("\n✅ 导入完成!")
        print(f"\n🌐 访问Neo4j Browser: http://localhost:7475")
        print("   用户名: neo4j")
        print(f"   密码: {NEO4J_PASSWORD}")
        
    except Exception as e:
        print(f"\n❌ 错误: {e}")
        import traceback
        traceback.print_exc()
    finally:
        importer.close()


if __name__ == "__main__":
    main()
