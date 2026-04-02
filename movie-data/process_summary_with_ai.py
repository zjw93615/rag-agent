"""
使用 qwen-turbo API 处理电影 summary，生成简短摘要和关键词
"""

import sqlite3
import os
import json
from pathlib import Path
from typing import Optional, Tuple, List
from concurrent.futures import ThreadPoolExecutor, as_completed
import threading

# 从 .env 文件加载环境变量
from dotenv import load_dotenv
load_dotenv()

# 尝试导入 OpenAI SDK
try:
    from openai import OpenAI
except ImportError:
    print("⚠️  未安装 openai 包，请先运行: pip install openai")
    raise

# 配置
DB_PATH = Path(__file__).parent / "movies.db"
BATCH_SIZE = 100  # 每批获取数量
MAX_WORKERS = 10  # 并发线程数

# 测试模式配置
TEST_MODE = False  # 设置为 True 只处理前 TEST_LIMIT 个电影
TEST_LIMIT = 20   # 测试模式限制处理数量

# API 配置 - 使用阿里云 DashScope
DASHSCOPE_API_KEY = os.getenv("DASHSCOPE_API_KEY", "")

# 线程本地存储，每个线程有自己的数据库连接
thread_local = threading.local()


def get_thread_db() -> sqlite3.Connection:
    """获取当前线程的数据库连接"""
    if not hasattr(thread_local, 'conn') or thread_local.conn is None:
        thread_local.conn = sqlite3.connect(DB_PATH)
    return thread_local.conn


def get_qwen_client() -> OpenAI:
    """创建 qwen-turbo 客户端"""
    if not DASHSCOPE_API_KEY:
        raise ValueError("请设置 DASHSCOPE_API_KEY 环境变量")

    return OpenAI(
        api_key=DASHSCOPE_API_KEY,
        base_url="https://dashscope.aliyuncs.com/compatible-mode/v1",
    )


def create_prompt(summary: str, title: str) -> str:
    """创建提示词"""
    return f"""请对以下电影简介进行处理，生成简短摘要、关键词和名场景/经典桥段。

电影名称：{title}

原始简介：
{summary}

请按以下格式输出（不要包含任何其他内容）：

简短摘要：[用一句话总结电影的核心内容，包含主要情节、主题等，50-100字]

关键词：[用逗号分隔的5-8个关键词，如：军事, 海外作战, 中国军队, 撤侨, 人质, 恐怖组织]

记忆点：[提取5-8个电影的特色记忆点，包括：经典招式/武功、标志性道具、经典台词/梗、特色地点、组织/帮派名称等。用逗号分隔。
示例：如来神掌, 从天而降的掌法, 狮吼功, 蛤蟆功, 棒棒糖, 斧头帮, 猪笼城寨, 包租婆, "还有谁", 一支穿云箭]

示例输出格式：
简短摘要：中国海军蛟龙突击队在海外政变地区执行撤侨任务，与恐怖组织交战，解救人质，改编自真实也门撤侨事件。
关键词：军事, 海外作战, 中国军队, 撤侨, 人质, 恐怖组织, 真实事件改编
记忆点：沙漠突围, 坦克追逐, 狙击手对决, 直升机救援, 废弃工厂激战"""


def parse_response(response_text: str) -> Tuple[Optional[str], Optional[str], Optional[str]]:
    """解析API响应，提取简短摘要、关键词和记忆点"""
    summary_short = None
    keywords = None
    scenes = None

    lines = response_text.strip().split("\n")

    for line in lines:
        line = line.strip()
        if line.startswith("简短摘要：") or line.startswith("简短摘要:"):
            summary_short = (
                line.split("：", 1)[1].strip()
                if "：" in line
                else line.split(":", 1)[1].strip()
            )
        elif line.startswith("关键词：") or line.startswith("关键词:"):
            keywords = (
                line.split("：", 1)[1].strip()
                if "：" in line
                else line.split(":", 1)[1].strip()
            )
        elif line.startswith("记忆点：") or line.startswith("记忆点:"):
            scenes = (
                line.split("：", 1)[1].strip()
                if "：" in line
                else line.split(":", 1)[1].strip()
            )

    return summary_short, keywords, scenes


def process_movie(
    client: OpenAI, movie_id: int, title: str, summary: str
) -> Tuple[Optional[str], Optional[str], Optional[str]]:
    """处理单部电影，调用 qwen-turbo API"""
    try:
        prompt = create_prompt(summary, title)

        response = client.chat.completions.create(
            model="qwen-turbo",
            messages=[
                {
                    "role": "system",
                    "content": "你是一个专业的电影内容分析助手，擅长提炼电影核心内容、关键词和名场景。",
                },
                {"role": "user", "content": prompt},
            ],
            temperature=0.7,
            max_tokens=600,
        )

        response_text = response.choices[0].message.content
        summary_short, keywords, scenes = parse_response(response_text)

        return summary_short, keywords, scenes

    except Exception as e:
        print(f"  ⚠️  处理 movie_id={movie_id} 时出错: {e}")
        return None, None, None


def get_pending_movies(conn: sqlite3.Connection, limit: int = BATCH_SIZE) -> list:
    """获取待处理的电影列表"""
    cursor = conn.cursor()
    cursor.execute(
        """
        SELECT movie_id, title, summary 
        FROM movies 
        WHERE ai_processed = 0 AND summary IS NOT NULL AND summary != ''
        LIMIT ?
    """,
        (limit,),
    )
    return cursor.fetchall()


def update_movie(
    conn: sqlite3.Connection, movie_id: int, summary_short: str, keywords: str, scenes: str
):
    """更新电影处理结果"""
    cursor = conn.cursor()
    cursor.execute(
        """
        UPDATE movies 
        SET summary_short = ?, keywords = ?, scenes = ?, ai_processed = 1
        WHERE movie_id = ?
    """,
        (summary_short, keywords, scenes, movie_id),
    )
    conn.commit()


def main():
    print("=" * 70)
    print("🤖 电影 Summary AI 处理工具 (qwen-turbo)")
    print("=" * 70)

    # 检查 API Key
    if not DASHSCOPE_API_KEY:
        print("\n⚠️  错误: 未设置 DASHSCOPE_API_KEY 环境变量")
        print("   请设置环境变量: set DASHSCOPE_API_KEY=your_api_key")
        return

    # 连接数据库
    conn = sqlite3.connect(DB_PATH)

    # 统计待处理数量
    cursor = conn.cursor()
    cursor.execute(
        "SELECT COUNT(*) FROM movies WHERE ai_processed = 0 AND summary IS NOT NULL"
    )
    pending_count = cursor.fetchone()[0]
    cursor.execute("SELECT COUNT(*) FROM movies WHERE ai_processed = 1")
    processed_count = cursor.fetchone()[0]

    print(f"\n📊 当前状态:")
    print(f"   已处理: {processed_count}")
    print(f"   待处理: {pending_count}")

    if pending_count == 0:
        print("\n✅ 所有电影已处理完成！")
        conn.close()
        return

    # 创建 API 客户端
    try:
        client = get_qwen_client()
        print("\n✅ API 客户端创建成功")
    except Exception as e:
        print(f"\n❌ API 客户端创建失败: {e}")
        conn.close()
        return

    # 测试模式：限制处理数量
    if TEST_MODE:
        print(f"\n🧪 测试模式已开启，只处理前 {TEST_LIMIT} 个电影")
        print("   如需处理全部电影，请将 TEST_MODE 设为 False")
        print("-" * 70)

    # 处理循环 - 并发处理
    total_processed = 0
    total_failed = 0
    remaining_limit = TEST_LIMIT if TEST_MODE else 10000  # 大数值表示无限制

    print(f"\n🚀 开始处理（并发 {MAX_WORKERS} 线程，每批 {BATCH_SIZE} 部）...")
    print("-" * 70)

    def process_single_movie(args):
        """处理单部电影的包装函数"""
        movie_id, title, summary = args
        try:
            summary_short, keywords, scenes = process_movie(client, movie_id, title, summary)
            if summary_short and keywords:
                # 获取当前线程的数据库连接并更新
                thread_conn = get_thread_db()
                update_movie(thread_conn, movie_id, summary_short, keywords, scenes)
                return (movie_id, title, True, summary_short, keywords, scenes)
            else:
                return (movie_id, title, False, None, None, None)
        except Exception as e:
            print(f"  ⚠️  处理 {title} 时出错: {e}")
            return (movie_id, title, False, None, None, None)

    while remaining_limit > 0:
        # 测试模式下限制每批数量
        batch_limit = min(BATCH_SIZE, int(remaining_limit))
        movies = get_pending_movies(conn, batch_limit)
        if not movies:
            break

        # 使用线程池并发处理
        with ThreadPoolExecutor(max_workers=MAX_WORKERS) as executor:
            futures = {executor.submit(process_single_movie, movie): movie for movie in movies}
            
            for future in as_completed(futures):
                movie_id, title, success, summary_short, keywords, scenes = future.result()
                
                if success:
                    total_processed += 1
                    remaining_limit -= 1  # 成功处理一个，减少剩余限额
                    print(f"✅ {title[:30]}...")
                    print(f"   短摘要: {summary_short[:50]}...")
                    print(f"   关键词: {keywords}")
                    print(f"   记忆点: {scenes}")
                else:
                    total_failed += 1
                    print(f"❌ {title[:30]}... | 处理失败")

        # 显示进度
        print(f"\n📈 进度: 已处理 {total_processed}, 失败 {total_failed}, 剩余限额: {int(remaining_limit)}")
        print("-" * 70)

    # 最终统计
    print("\n" + "=" * 70)
    print("📊 处理完成")
    print("=" * 70)
    print(f"本次处理成功: {total_processed}")
    print(f"本次处理失败: {total_failed}")

    cursor.execute("SELECT COUNT(*) FROM movies WHERE ai_processed = 1")
    final_processed = cursor.fetchone()[0]
    print(f"总计已处理: {final_processed}")

    conn.close()
    print("\n✅ 全部完成！")


if __name__ == "__main__":
    main()
