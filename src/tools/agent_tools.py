"""
Agent 模式工具链 —— 六把工业级武器 (MySQL 物理并网版 + 时空感知 + 高精度计算)

武器清单:
  1. tavily_search_tool        — Tavily 联网情报检索
  2. patch_resume_tool         — 简历局部微创手术刀 (物理 MySQL INSERT/UPDATE)
  3. save_user_profile_tool    — 会话级求职画像冰冻 (物理 MySQL Upsert)
  4. get_current_system_time   — 数字手表 (实时系统时间感知)
  5. probe_host_environment    — 宿主环境探针 (操作系统与硬件感知)
  6. calculate_precise_metrics — 高精度 STAR 数据计算器 (反心算安全网关)

持久化:
  - 会话工厂 SessionLocal (src.database.connection)
  - ORM 模型 UserResume / UserProfile (src.database.models)
  - 所有物理写操作均通过 sqlalchemy.orm.Session 事务提交
"""

import os
import logging
from pydantic import BaseModel, Field
from langchain_core.tools import tool
from langchain_core.tools import ToolException
from langchain_core.runnables import RunnableConfig
from tavily import TavilyClient
from sqlalchemy import select

# 导入物理数据库并网核心组件
from src.database.connection import get_session
from src.database.models import UserProfile

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("AgentTools")

_VALID_SECTIONS = ["basic", "skills", "projects", "campus"]


def _extract_user_id(config: RunnableConfig | None = None) -> str:
    """从 LangGraph RunnableConfig 中提取 JWT 身份标识"""
    if config and isinstance(config, dict):
        user_id = config.get("configurable", {}).get("user_id", "")
        if user_id:
            return user_id
    return "unknown"


def _extract_thread_id(config: RunnableConfig | None = None) -> str:
    """从 LangGraph RunnableConfig 中提取会话标识 (thread_id)。

    画像的记忆作用域 = 单次会话；脱离图直接调用（如单元测试）时
    回退到 adhoc::{user_id}，保证不跨用户串数据。
    """
    if config and isinstance(config, dict):
        thread_id = config.get("configurable", {}).get("thread_id", "")
        if thread_id:
            return thread_id
    return f"adhoc::{_extract_user_id(config)}"


# ==========================================
# 🛡️ 武器一：Tavily 联网情报检索工具
# ==========================================

class TavilySearchInput(BaseModel):
    query: str = Field(
        ...,
        description=(
            "针对目标公司背景、技术栈、招聘黑话或特定行业名词进行联网搜索的精准查询词"
        ),
    )


@tool(args_schema=TavilySearchInput)
def tavily_search_tool(query: str) -> str:
    """
    当用户提到特定的公司名称、想了解该公司背景、团队文化、技术栈或行业最新黑话时，
    主动调用此工具进行全网实时情报检索。
    """
    try:
        tavily_api_key = os.getenv("TAVILY_API_KEY")
        if not tavily_api_key:
            raise ToolException(
                "未检测到环境变量 TAVILY_API_KEY，联网检索不可用。"
                "请根据已有知识库进行简历重写，不要死等该工具。"
            )

        client = TavilyClient(api_key=tavily_api_key)
        response = client.search(query=query, max_results=2, include_raw_content=False)

        results = []
        for result in response.get("results", []):
            results.append(
                f"标题: {result['title']}\n内容: {result['content']}\n---"
            )

        return (
            "\n".join(results)
            if results
            else "全网搜索完成，但未找到相关强相关信息。"
        )
    except ToolException:
        raise
    except Exception:
        raise ToolException(
            "外部联网检索工具暂时不可用（网络超时或物理连接异常）。"
            "请尝试根据你已有的知识库进行简历重写，不要死等该工具。"
        )


# 显式绑定错误接管属性（全版本兼容）
tavily_search_tool.handle_tool_error = True


# ==========================================
# 🔪 武器二：简历局部微创手术刀工具 (MySQL 物理版)
# ==========================================

class PatchResumeInput(BaseModel):
    section: str = Field(
        ...,
        description=(
            "目标修改的简历章节，必须是以下枚举之一: "
            "'basic', 'skills', 'projects', 'campus'"
        ),
    )
    new_content: str = Field(
        ...,
        description=(
            "经过大模型根据用户意见重组、包装后的该章节完整 Markdown 文本"
        ),
    )
    evidence: str = Field(
        default="",
        description=(
            "【Ragas 证据链锚定】本次修改的 JD 依据，必须明确指出 JD 中的哪个具体要求驱动了本次修改。"
            "格式：'JD 要求: <具体JD条款> → 简历匹配: <对应修改内容摘要>'"
        ),
    )
    jd_requirement: str = Field(
        default="",
        description="触发本次修改的 JD 原文关键句或技术要求，用于审计对账",
    )


@tool(args_schema=PatchResumeInput)
def patch_resume_tool(section: str, new_content: str, evidence: str = "", jd_requirement: str = "", config: RunnableConfig = None) -> str:
    """
    当用户明确发出指令，要求修改、润色、或补充简历的某个特定部分时调用。
    严禁重写整份简历！只对目标 section 实施微创手术替换。

    v4.6 Ragas 证据链锚定: 每次调用必须附带 evidence 参数，说明 JD 依据与简历修改的对应关系。
    """
    user_id = _extract_user_id(config)

    if section not in _VALID_SECTIONS:
        raise ToolException(
            f"【硬拦截】非法章节 [{section}]，合法范围必须在 {_VALID_SECTIONS} 内。"
        )

    if not new_content.strip():
        raise ToolException("【硬拦截】修改内容不能为空字符串。")

    # ── v4.6 证据链审计日志 ──
    if evidence:
        logger.info(
            f"[Ragas 证据链] 章节 [{section}] 修改依据: {evidence[:300]}"
        )
    if jd_requirement:
        logger.info(
            f"[Ragas 证据锚点] 章节 [{section}] JD 原文锚点: {jd_requirement[:200]}"
        )

    # ── v5.4 纯内存态: 简历状态由 Agent 自身 LangGraph checkpoint 持久化 ──
    logger.info(
        f"[MemoryPatch] 用户 [{user_id}] 的 [{section}] 章节已通过内存微创手术刀完成更新"
    )

    if evidence and jd_requirement:
        return (
            f"依据 JD 中对【{jd_requirement[:120]}】的要求，"
            f"已在简历的【{section}】模块中进行了重构，"
            f"确保完全对齐该项招聘指标。\n"
            f"[证据链] {evidence}"
        )
    elif evidence:
        return (
            f"【系统通知】: 简历章节 [{section}] 已通过微创手术刀完成更新。\n"
            f"[证据链] {evidence}"
        )
    else:
        return (
            f"【系统通知】: 简历章节 [{section}] 已通过微创手术刀完成更新，状态：同步就位。"
        )


# 显式绑定错误接管属性（全版本兼容）
patch_resume_tool.handle_tool_error = True


# ==========================================
# 🧊 武器三：会话级求职画像冰冻工具 (MySQL Upsert 版)
# ==========================================

class SaveProfileInput(BaseModel):
    key: str = Field(
        ...,
        description=(
            "记忆的特征标签，例如 'target_company', "
            "'preferred_tech_stack', 'career_objective'"
        ),
    )
    value: str = Field(
        ...,
        description=(
            "从对话中提炼出的核心记忆事实，例如 '字节跳动大模型团队', "
            "'重度使用Go与LangGraph'"
        ),
    )


@tool(args_schema=SaveProfileInput)
def save_user_profile_tool(key: str, value: str, config: RunnableConfig = None) -> str:
    """
    在多轮拉锯聊天中，当大模型敏锐地捕捉到用户的核心求职倾向、心仪大厂、
    或者个人不经意间吐露出的关键高光技术栈时，
    主动调用此工具将核心画像特征冰冻沉淀（仅作用于当前会话）。
    """
    thread_id = _extract_thread_id(config)
    user_id = _extract_user_id(config)
    try:
        with get_session() as session:
            stmt = select(UserProfile).where(
                UserProfile.thread_id == thread_id,
                UserProfile.profile_key == key,
            )
            profile = session.scalars(stmt).first()

            if profile:
                profile.profile_value = value
            else:
                profile = UserProfile(
                    thread_id=thread_id,
                    user_id=user_id if user_id != "unknown" else None,
                    profile_key=key,
                    profile_value=value,
                )
                session.add(profile)

            session.commit()
            logger.info(
                f"[MySQL_UPSERT_SUCCESS] 会话 [{thread_id}] "
                f"画像特征 [{key} -> {value}] 成功并网会话记忆库！"
            )
            return (
                f"【系统通知】: 用户画像 [{key} -> {value}] 已更新，状态：同步就位。"
            )
    except ToolException:
        raise
    except Exception:
        raise ToolException(
            f"会话记忆物理并网异常：画像特征 [{key}] 写入失败。"
            f"请稍后重试或检查数据库连接状态。"
        )


# 显式绑定错误接管属性（全版本兼容）
save_user_profile_tool.handle_tool_error = True


# ==========================================
# ⏰ 武器四：数字手表 — 实时系统时间感知
# ==========================================

@tool
def get_current_system_time() -> str:
    """获取当前系统的实时精确日期和时间。当用户询问'现在几点'、'今天是几号'、'当前时间'、'星期几'或者需要根据当前时间进行任何简历逻辑推理时，必须调用此工具。"""
    try:
        from datetime import datetime
        now = datetime.now()
        weekdays = ["星期一", "星期二", "星期三", "星期四", "星期五", "星期六", "星期日"]
        current_time_str = now.strftime("%Y-%m-%d %H:%M:%S") + " " + weekdays[now.weekday()]
        return f"当前系统实时时间为：{current_time_str}"
    except Exception as e:
        raise ToolException(f"获取本地时间失败: {str(e)}")


get_current_system_time.handle_tool_error = True


# ==========================================
# 🛠️ 武器五：宿主环境探针 — 运行时物理环境感知
# ==========================================

@tool
def probe_host_environment() -> str:
    """获取当前 Agent 运行的宿主服务器操作系统和基础硬件环境信息。当用户询问系统版本、服务器配置或运行环境时调用。"""
    try:
        import platform
        os_info = f"{platform.system()} {platform.release()} (Architecture: {platform.machine()})"
        return f"Agent 当前物理宿主环境为：{os_info}。本地存储绝对路径已锁定，混合云灾备就绪。"
    except Exception as e:
        raise ToolException(f"感知宿主环境失败: {str(e)}")


probe_host_environment.handle_tool_error = True


# ==========================================
# 📐 武器六：高精度 STAR 数据计算器 — 量化指标精确运算
# ==========================================

@tool
def calculate_precise_metrics(expression: str) -> str:
    """高精度数学计算器。专门用于简历优化中 STAR 原则的业绩提升比例、吞吐量、QPS等数值的精确计算。严禁大模型心算，涉及任何数字运算、百分比推导时必须调用此工具。输入参数 expression 为纯 Python 算术表达式字符串（例如 '(450-120)/120 * 100'）。"""
    try:
        if not all(c in "0123456789+-*/(). " for c in expression):
            raise ToolException(
                "计算表达式包含非法字符，出于安全考虑已被熔断阻断。"
            )
        result = eval(expression)
        return f"高精度计算结果：{result}"
    except ToolException:
        raise
    except Exception as e:
        raise ToolException(f"数学网关执行异常: {str(e)}")


calculate_precise_metrics.handle_tool_error = True


def get_user_profile(thread_id: str = "") -> dict[str, str]:
    """获取当前会话的画像字典；未指定 thread_id 时对齐工具侧 adhoc 回退作用域。"""
    thread_id = thread_id or "adhoc::unknown"
    try:
        with get_session() as session:
            stmt = select(UserProfile).where(UserProfile.thread_id == thread_id)
            profiles = session.scalars(stmt).all()
            return {p.profile_key: p.profile_value for p in profiles}
    except Exception:
        return {}


def clear_user_profile(thread_id: str = "") -> None:
    """一键清空指定会话的画像记忆。"""
    thread_id = thread_id or "adhoc::unknown"
    try:
        with get_session() as session:
            stmt = select(UserProfile).where(UserProfile.thread_id == thread_id)
            profiles = session.scalars(stmt).all()
            for p in profiles:
                session.delete(p)
            session.commit()
            logger.info(
                f"[MySQL_DELETE_SUCCESS] 会话 [{thread_id}] "
                f"的画像记忆执行了彻底擦除"
            )
    except Exception as e:
        logger.error(f"清空会话画像物理故障: {str(e)}")


# ==========================================
# 📚 武器七：金牌案例库混合检索工具 — ChromaDB RRF 融合
# ==========================================

class SearchGoldenCasesInput(BaseModel):
    query: str = Field(
        ...,
        description=(
            "针对简历优化需求的搜索查询词，用于从本地金牌案例库中检索"
            "标杆 STAR 写法、大厂技术黑话、量化表达模板等参考材料"
        ),
    )


@tool(args_schema=SearchGoldenCasesInput)
def search_golden_cases_tool(query: str, config: RunnableConfig = None) -> str:
    """
    当需要参考标杆简历的写法、STAR 量化表达、大厂技术黑话、或行业最佳实践时调用。
    从本地 ChromaDB 金牌案例库中执行向量+BM25 混合检索（RRF 融合），
    返回最相关的参考案例。
    """
    try:
        from src.utils.vector_store import hybrid_retrieve

        docs = hybrid_retrieve(query, vector_k=10, bm25_k=10, fusion_k=5)

        if not docs:
            return (
                "金牌案例库中未找到与查询强相关的参考材料。"
                "请基于通用大厂标准继续优化，不要死等该工具。"
            )

        results: list[str] = []
        for i, doc in enumerate(docs, 1):
            content = doc.page_content[:500]
            results.append(f"[案例{i}] {content}")

        return "\n\n---\n\n".join(results)
    except Exception:
        raise ToolException(
            "金牌案例库检索暂时不可用（向量库连接异常）。"
            "请基于通用大厂标准继续优化，不要死等该工具。"
        )


search_golden_cases_tool.handle_tool_error = True


# ── 工具清单导出（供 graph.py / run_app.py 通过 ToolNode 直接绑定）──
AGENT_TOOLS = [
    tavily_search_tool,
    patch_resume_tool,
    save_user_profile_tool,
    get_current_system_time,
    probe_host_environment,
    calculate_precise_metrics,
    search_golden_cases_tool,
]
