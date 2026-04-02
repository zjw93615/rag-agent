"""
数据清洗和工具函数
用于处理多值字段拆分、数据标准化等
"""

import re
from typing import List, Set, Optional


def split_multi_value(value: Optional[str], separators: List[str] = None) -> List[str]:
    """
    拆分多值字段
    
    Args:
        value: 原始字段值
        separators: 分隔符列表，默认为 ['/', ',', '，']
    
    Returns:
        拆分后的字符串列表
    """
    if not value or not isinstance(value, str):
        return []
    
    if separators is None:
        separators = ['/', ',', '，']
    
    # 统一替换所有分隔符为逗号
    result = value
    for sep in separators:
        result = result.replace(sep, ',')
    
    # 拆分并清洗
    items = []
    for item in result.split(','):
        # 去除空白和特殊字符
        cleaned = item.strip()
        # 过滤空值和无效数据
        if cleaned and cleaned not in ['未知', '暂无', 'N/A', '']:
            items.append(cleaned)
    
    return items


def clean_person_name(name: str) -> str:
    """
    清洗人物姓名
    
    Args:
        name: 原始姓名
    
    Returns:
        清洗后的姓名
    """
    if not name:
        return ""
    
    # 去除多余空白
    name = name.strip()
    
    # 去除常见的后缀说明
    name = re.sub(r'\s*\([^)]*\)', '', name)  # 去除括号内容
    name = re.sub(r'\s*[（(].*?[)）]', '', name)  # 去除中文括号
    
    return name.strip()


def extract_scene_category(scene_name: str) -> str:
    """
    根据记忆点名称推断类别
    
    Args:
        scene_name: 记忆点名称
    
    Returns:
        类别: 招式/道具/台词/地点/组织/人物/其他
    """
    # 招式关键词
    martial_keywords = ['掌', '拳', '功', '剑', '刀', '棍', '腿', '指', '手', '脚', 
                        '式', '招', '打', '击', '杀', '破', '诀', '法']
    
    # 道具关键词
    prop_keywords = ['剑', '刀', '枪', '棍', '棒', '鞭', '扇', '伞', '镜', '珠', 
                     '玉', '石', '瓶', '杯', '椅', '凳', '车', '船', '机']
    
    # 地点关键词
    location_keywords = ['城', '寨', '庄', '院', '寺', '庙', '宫', '殿', '阁', '楼',
                         '山', '谷', '峰', '岭', '洞', '岛', '湖', '河', '海', '江',
                         '街', '巷', '路', '店', '铺', '馆', '厅', '房', '门']
    
    # 组织关键词
    org_keywords = ['帮', '派', '门', '教', '会', '盟', '社', '团', '军', '队',
                    '府', '局', '司', '院', '所', '组', '党']
    
    # 台词特征（包含引号或常见台词词）
    if '「' in scene_name or '」' in scene_name or '"' in scene_name or '"' in scene_name:
        return '台词'
    
    # 检查各类别
    for keyword in martial_keywords:
        if keyword in scene_name:
            return '招式'
    
    for keyword in location_keywords:
        if keyword in scene_name:
            return '地点'
    
    for keyword in org_keywords:
        if keyword in scene_name[-1]:  # 组织通常在末尾
            return '组织'
    
    for keyword in prop_keywords:
        if keyword in scene_name:
            return '道具'
    
    # 默认
    return '其他'


def deduplicate_items(items: List[str]) -> List[str]:
    """
    去重列表，保持顺序
    
    Args:
        items: 原始列表
    
    Returns:
        去重后的列表
    """
    seen = set()
    result = []
    for item in items:
        item_lower = item.lower()
        if item_lower not in seen:
            seen.add(item_lower)
            result.append(item)
    return result


def format_cypher_value(value) -> str:
    """
    格式化值为Cypher安全字符串
    
    Args:
        value: 任意值
    
    Returns:
        格式化后的字符串
    """
    if value is None:
        return "null"
    elif isinstance(value, bool):
        return str(value).lower()
    elif isinstance(value, (int, float)):
        return str(value)
    elif isinstance(value, str):
        # 转义特殊字符
        escaped = value.replace('\\', '\\\\').replace('"', '\\"').replace("'", "\\'")
        return f'"{escaped}"'
    else:
        return f'"{str(value)}"'


def chunk_list(items: List, chunk_size: int):
    """
    将列表分块
    
    Args:
        items: 原始列表
        chunk_size: 每块大小
    
    Yields:
        分块后的列表
    """
    for i in range(0, len(items), chunk_size):
        yield items[i:i + chunk_size]


def sanitize_node_label(name: str) -> str:
    """
    将字符串转换为合法的节点标签
    
    Args:
        name: 原始字符串
    
    Returns:
        合法的标签名
    """
    # 移除非法字符，保留字母、数字、下划线
    sanitized = re.sub(r'[^\w]', '_', name)
    # 确保以字母开头
    if sanitized and sanitized[0].isdigit():
        sanitized = '_' + sanitized
    return sanitized


class DataStats:
    """数据统计类"""
    
    def __init__(self):
        self.node_counts = {}
        self.relationship_counts = {}
        self.errors = []
    
    def add_nodes(self, label: str, count: int = 1):
        """添加节点统计"""
        self.node_counts[label] = self.node_counts.get(label, 0) + count
    
    def add_relationships(self, rel_type: str, count: int = 1):
        """添加关系统计"""
        self.relationship_counts[rel_type] = self.relationship_counts.get(rel_type, 0) + count
    
    def add_error(self, error_msg: str):
        """添加错误记录"""
        self.errors.append(error_msg)
    
    def print_summary(self):
        """打印统计摘要"""
        print("\n" + "="*50)
        print("📊 导入统计")
        print("="*50)
        
        print("\n🟢 节点创建:")
        for label, count in sorted(self.node_counts.items()):
            print(f"  {label}: {count:,}")
        total_nodes = sum(self.node_counts.values())
        print(f"  总计: {total_nodes:,}")
        
        print("\n🔗 关系创建:")
        for rel_type, count in sorted(self.relationship_counts.items()):
            print(f"  {rel_type}: {count:,}")
        total_rels = sum(self.relationship_counts.values())
        print(f"  总计: {total_rels:,}")
        
        if self.errors:
            print(f"\n⚠️  错误数量: {len(self.errors)}")
            for err in self.errors[:10]:  # 只显示前10个错误
                print(f"  - {err}")
            if len(self.errors) > 10:
                print(f"  ... 还有 {len(self.errors) - 10} 个错误")
        
        print("="*50)
