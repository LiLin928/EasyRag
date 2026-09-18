"""
快速配置默认 Embedding 模型脚本

使用方法：
1. 设置环境变量 OPENAI_API_KEY（或其他提供商的 API Key）
2. 运行脚本：uv run python scripts/setup_default_embedding.py

注意：这个脚本会直接修改数据库，确保你有备份。
"""
import asyncio
import os
import sys
from pathlib import Path

# 添加项目根目录到 Python 路径
project_root = Path(__file__).parent.parent
sys.path.insert(0, str(project_root))

from sqlalchemy import select
from app.db.session import async_session
from app.models.model_config import ModelConfig
from app.security.crypto import encrypt_key


async def setup_default_embedding():
    """配置默认 Embedding 模型"""
    print("=" * 80)
    print("配置默认 Embedding 模型")
    print("=" * 80)
    print()

    # 从环境变量读取 API Key
    api_key = os.getenv("OPENAI_API_KEY") or os.getenv("DASHSCOPE_API_KEY") or os.getenv("SILICONFLOW_API_KEY")

    if not api_key:
        print("错误：未找到 API Key")
        print("请设置以下环境变量之一：")
        print("  - OPENAI_API_KEY")
        print("  - DASHSCOPE_API_KEY")
        print("  - SILICONFLOW_API_KEY")
        print()
        print("示例：")
        print("  export OPENAI_API_KEY=sk-your-api-key")
        print("  然后运行：uv run python scripts/setup_default_embedding.py")
        return

    # 检测提供商
    provider = None
    model_name = None
    if "OPENAI_API_KEY" in os.environ:
        provider = "openai"
        model_name = "text-embedding-3-small"
    elif "DASHSCOPE_API_KEY" in os.environ:
        provider = "dashscope"
        model_name = "text-embedding-v3"
    elif "SILICONFLOW_API_KEY" in os.environ:
        provider = "siliconflow"
        model_name = "BAAI/bge-large-zh-v1.5"

    print(f"检测到提供商: {provider}")
    print(f"将配置模型: {model_name}")
    print()

    # 加密 API Key
    encrypted_key = encrypt_key(api_key)

    async with async_session() as session:
        # 检查是否已存在
        existing = (await session.execute(
            select(ModelConfig).where(ModelConfig.grp == "embed", ModelConfig.def_ == True)
        )).scalar_one_or_none()

        if existing:
            print(f"已存在默认 Embedding 模型: {existing.name}")
            print("如需更新，请先删除现有配置或手动修改")
            return

        # 创建新配置
        config = ModelConfig(
            name=model_name,
            provider=provider,
            grp="embed",
            apikey=encrypted_key,
            def_=True,
            enabled=True,
            params={"dim": 1024}
        )

        session.add(config)
        await session.commit()
        await session.refresh(config)

        print("✓ 配置成功！")
        print()
        print(f"模型 ID: {config.id}")
        print(f"模型名称: {config.name}")
        print(f"提供商: {config.provider}")
        print(f"默认模型: 是")
        print()
        print("现在可以使用智能体知识库检索功能了！")


if __name__ == "__main__":
    asyncio.run(setup_default_embedding())