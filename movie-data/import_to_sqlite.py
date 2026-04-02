import sqlite3
import pandas as pd
import os
from pathlib import Path

# 配置
DATA_DIR = Path(__file__).parent / "archive"
DB_PATH = Path(__file__).parent / "movies.db"
CHUNK_SIZE = 1000  # 每次读取1000行，内存友好

# CSV文件列表（按优先级排序，all_movies最后处理，因为它包含其他文件的数据）
CSV_FILES = [
    "douban_top250_movies.csv",
    "douban_high_rating.csv",
    "douban_chinese_movies.csv",
    "douban_western_movies.csv",
    "douban_japanese_movies.csv",
    "douban_hongkong_movies.csv",
    "douban_all_movies.csv",
]


def create_table(conn):
    """创建movies表"""
    cursor = conn.cursor()
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS movies (
            movie_id INTEGER PRIMARY KEY,
            title TEXT NOT NULL,
            rating REAL,
            total_ratings INTEGER,
            directors TEXT,
            actors TEXT,
            screenwriters TEXT,
            release_date TEXT,
            genres TEXT,
            countries TEXT,
            languages TEXT,
            runtime TEXT,
            summary TEXT,
            link TEXT,
            poster TEXT,
            tags TEXT
        )
    ''')
    conn.commit()


def import_csv_to_sqlite(conn, csv_path, file_name):
    """流式导入CSV文件到SQLite，使用INSERT OR IGNORE去重"""
    total_rows = 0
    inserted_rows = 0
    skipped_rows = 0
    
    print(f"\n📄 正在处理: {file_name}")
    
    # 使用chunksize分批读取，添加quoting处理引号问题
    for chunk in pd.read_csv(csv_path, chunksize=CHUNK_SIZE, encoding='utf-8', 
                              on_bad_lines='skip', engine='python'):
        # 将DataFrame转换为记录列表
        records = chunk.to_dict('records')
        
        cursor = conn.cursor()
        for record in records:
            try:
                cursor.execute('''
                    INSERT OR IGNORE INTO movies (
                        movie_id, title, rating, total_ratings, directors, actors,
                        screenwriters, release_date, genres, countries, languages,
                        runtime, summary, link, poster, tags
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ''', (
                    record.get('movie_id'),
                    record.get('title'),
                    record.get('rating'),
                    record.get('total_ratings'),
                    record.get('directors'),
                    record.get('actors'),
                    record.get('screenwriters'),
                    record.get('release_date'),
                    record.get('genres'),
                    record.get('countries'),
                    record.get('languages'),
                    record.get('runtime'),
                    record.get('summary'),
                    record.get('link'),
                    record.get('poster'),
                    record.get('tags')
                ))
                
                if cursor.rowcount > 0:
                    inserted_rows += 1
                else:
                    skipped_rows += 1
                    
            except Exception as e:
                print(f"  ⚠️  跳过记录 movie_id={record.get('movie_id')}: {e}")
                skipped_rows += 1
        
        conn.commit()
        total_rows += len(records)
        print(f"  进度: {total_rows} 行已处理...", end='\r')
    
    print(f"\n  ✅ 完成: {file_name}")
    print(f"     总记录: {total_rows}, 新增: {inserted_rows}, 跳过(重复): {skipped_rows}")
    
    return total_rows, inserted_rows, skipped_rows


def main():
    print("=" * 60)
    print("🎬 豆瓣电影数据导入SQLite工具")
    print("=" * 60)
    
    # 删除旧数据库（如果存在）
    if DB_PATH.exists():
        print(f"\n🗑️  删除旧数据库: {DB_PATH}")
        DB_PATH.unlink()
    
    # 连接数据库
    conn = sqlite3.connect(DB_PATH)
    print(f"\n💾 创建数据库: {DB_PATH}")
    
    # 创建表
    create_table(conn)
    print("✅ 创建movies表完成")
    
    # 统计
    grand_total = 0
    grand_inserted = 0
    grand_skipped = 0
    
    # 处理每个CSV文件
    for csv_file in CSV_FILES:
        csv_path = DATA_DIR / csv_file
        if not csv_path.exists():
            print(f"\n⚠️  文件不存在，跳过: {csv_file}")
            continue
        
        total, inserted, skipped = import_csv_to_sqlite(conn, csv_path, csv_file)
        grand_total += total
        grand_inserted += inserted
        grand_skipped += skipped
    
    # 最终统计
    print("\n" + "=" * 60)
    print("📊 导入统计")
    print("=" * 60)
    print(f"总读取记录数: {grand_total}")
    print(f"成功导入记录: {grand_inserted}")
    print(f"跳过重复记录: {grand_skipped}")
    print(f"去重率: {(grand_skipped/grand_total*100):.2f}%" if grand_total > 0 else "N/A")
    
    # 验证数据库
    cursor = conn.cursor()
    cursor.execute("SELECT COUNT(*) FROM movies")
    db_count = cursor.fetchone()[0]
    print(f"\n✅ 数据库最终记录数: {db_count}")
    
    # 显示前5条记录示例
    print("\n📋 前5条记录示例:")
    cursor.execute("SELECT movie_id, title, rating, release_date FROM movies LIMIT 5")
    for row in cursor.fetchall():
        print(f"   {row[0]} | {row[1]} | 评分:{row[2]} | {row[3]}")
    
    conn.close()
    print(f"\n✅ 完成！数据库保存在: {DB_PATH}")


if __name__ == "__main__":
    main()
