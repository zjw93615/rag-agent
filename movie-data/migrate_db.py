"""
数据库迁移脚本：添加 summary_short 和 keywords 字段
"""
import sqlite3
from pathlib import Path

DB_PATH = Path(__file__).parent / "movies.db"


def migrate():
    """添加新字段到movies表"""
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    
    # 检查字段是否已存在
    cursor.execute("PRAGMA table_info(movies)")
    columns = [col[1] for col in cursor.fetchall()]
    
    # 添加 summary_short 字段
    if 'summary_short' not in columns:
        print("➕ 添加 summary_short 字段...")
        cursor.execute("ALTER TABLE movies ADD COLUMN summary_short TEXT")
    else:
        print("✓ summary_short 字段已存在")
    
    # 添加 keywords 字段
    if 'keywords' not in columns:
        print("➕ 添加 keywords 字段...")
        cursor.execute("ALTER TABLE movies ADD COLUMN keywords TEXT")
    else:
        print("✓ keywords 字段已存在")
    
    # 添加 processed 标记字段（用于追踪处理状态）
    if 'ai_processed' not in columns:
        print("➕ 添加 ai_processed 标记字段...")
        cursor.execute("ALTER TABLE movies ADD COLUMN ai_processed INTEGER DEFAULT 0")
    else:
        print("✓ ai_processed 字段已存在")
    
    # 添加 scenes 字段（名场景/经典桥段）
    if 'scenes' not in columns:
        print("➕ 添加 scenes 字段...")
        cursor.execute("ALTER TABLE movies ADD COLUMN scenes TEXT")
    else:
        print("✓ scenes 字段已存在")
    
    conn.commit()
    
    # 验证
    cursor.execute("PRAGMA table_info(movies)")
    print("\n📋 当前表结构:")
    for col in cursor.fetchall():
        print(f"   {col[1]}: {col[2]}")
    
    conn.close()
    print("\n✅ 数据库迁移完成！")


if __name__ == "__main__":
    migrate()
