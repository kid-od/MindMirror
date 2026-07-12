"""RAG 检索编排图。

流程是：初始检索 -> 相关性评分 -> 必要时重写查询 -> 扩展检索。
Agent 工具和前端 trace 都依赖这里产出的 rag_trace 字段来解释一次回答的证据链。
"""

from typing import Literal, TypedDict, List, Optional
import json
import os
import re
from dotenv import load_dotenv
from langchain.chat_models import init_chat_model
from langgraph.graph import StateGraph, END
from pydantic import BaseModel, Field
from config import (
    normalize_base_url,
    normalize_model_name,
    resolve_grade_model,
    resolve_model_api_key,
    validate_openai_compatible_base_url,
)

from rag_utils import retrieve_documents, step_back_expand, generate_hypothetical_document
from tools import emit_rag_step

load_dotenv()

API_KEY = resolve_model_api_key()
MODEL = normalize_model_name(os.getenv("MODEL"))
BASE_URL = normalize_base_url(os.getenv("BASE_URL"))
GRADE_MODEL = resolve_grade_model(MODEL, os.getenv("GRADE_MODEL"))

_grader_model = None
_router_model = None


def _get_grader_model():
    """相关性评分模型懒加载；缺少配置时允许降级到查询重写路径。"""
    global _grader_model
    if not API_KEY or not GRADE_MODEL:
        return None
    if _grader_model is None:
        base_url = validate_openai_compatible_base_url(BASE_URL)
        _grader_model = init_chat_model(
            model=GRADE_MODEL,
            model_provider="openai",
            api_key=API_KEY,
            base_url=base_url,
            temperature=0,
            stream_usage=True,
        )
    return _grader_model


def _get_router_model():
    global _router_model
    if not API_KEY or not MODEL:
        return None
    if _router_model is None:
        base_url = validate_openai_compatible_base_url(BASE_URL)
        _router_model = init_chat_model(
            model=MODEL,
            model_provider="openai",
            api_key=API_KEY,
            base_url=base_url,
            temperature=0,
            stream_usage=True,
        )
    return _router_model


GRADE_PROMPT = (
    "You are a grader assessing relevance of a retrieved document to a user question. \n "
    "Here is the retrieved document: \n\n {context} \n\n"
    "Here is the user question: {question} \n"
    "If the document contains keyword(s) or semantic meaning related to the user question, grade it as relevant. \n"
    "Give a binary score 'yes' or 'no' score to indicate whether the document is relevant to the question. \n"
    "Return the result as JSON with the field 'binary_score'."
)


class GradeDocuments(BaseModel):
    """Grade documents using a binary score for relevance check."""

    binary_score: str = Field(
        description="Relevance score: 'yes' if relevant, or 'no' if not relevant"
    )


class RewriteStrategy(BaseModel):
    """Choose a query expansion strategy."""

    strategy: Literal["step_back", "hyde", "complex"]


class RAGState(TypedDict):
    question: str
    user_id: Optional[str]
    session_context: Optional[dict]
    query: str
    context: str
    docs: List[dict]
    route: Optional[str]
    expansion_type: Optional[str]
    expanded_query: Optional[str]
    step_back_question: Optional[str]
    step_back_answer: Optional[str]
    hypothetical_doc: Optional[str]
    rag_trace: Optional[dict]


def _response_text(response: object) -> str:
    """兼容 LangChain 消息、字符串和结构化内容块，提取可解析文本。"""
    if response is None:
        return ""
    content = getattr(response, "content", response)
    if isinstance(content, list):
        parts = []
        for item in content:
            if isinstance(item, str):
                parts.append(item)
            elif isinstance(item, dict) and item.get("type") == "text":
                parts.append(item.get("text", ""))
        return "".join(parts).strip()
    if isinstance(content, str):
        return content.strip()
    return str(content).strip()


def _sanitize_model_response(response: object) -> object:
    """移除响应里不可 JSON 序列化的 parsed Pydantic 对象，避免 trace 保存失败。"""
    if response is None:
        return None

    sanitized = response
    if isinstance(response, BaseModel):
        updates = {}
        if "parsed" in response.__class__.model_fields and isinstance(getattr(response, "parsed", None), BaseModel):
            updates["parsed"] = None
        if updates:
            sanitized = response.model_copy(update=updates)

    parsed_value = getattr(sanitized, "parsed", None)
    if isinstance(parsed_value, BaseModel):
        try:
            setattr(sanitized, "parsed", None)
        except Exception:
            pass

    for field_name in ("additional_kwargs", "response_metadata"):
        payload = getattr(sanitized, field_name, None)
        if isinstance(payload, dict) and isinstance(payload.get("parsed"), BaseModel):
            payload = dict(payload)
            payload["parsed"] = None
            try:
                setattr(sanitized, field_name, payload)
            except Exception:
                original_payload = getattr(sanitized, field_name, None)
                if isinstance(original_payload, dict):
                    original_payload["parsed"] = None

    return sanitized


def _parse_json_object(text: str) -> dict:
    raw = (text or "").strip()
    if not raw:
        return {}
    try:
        parsed = json.loads(raw)
        return parsed if isinstance(parsed, dict) else {}
    except json.JSONDecodeError:
        match = re.search(r"\{[\s\S]*\}", raw)
        if not match:
            return {}
        try:
            parsed = json.loads(match.group(0))
            return parsed if isinstance(parsed, dict) else {}
        except json.JSONDecodeError:
            return {}


def _extract_binary_score(response: object) -> str:
    if hasattr(response, "binary_score"):
        score = str(getattr(response, "binary_score", "") or "").strip().lower()
        if score in {"yes", "no"}:
            return score

    text = _response_text(response)
    payload = _parse_json_object(text)
    score = str(payload.get("binary_score", "") or "").strip().lower()
    if score in {"yes", "no"}:
        return score

    lowered = text.lower()
    if re.search(r'\bbinary_score\b[\s:=\'"]*yes\b', lowered) or re.search(r"\byes\b", lowered):
        return "yes"
    if re.search(r'\bbinary_score\b[\s:=\'"]*no\b', lowered) or re.search(r"\bno\b", lowered):
        return "no"
    return "no"


def _extract_rewrite_strategy(response: object) -> str:
    allowed = {"step_back", "hyde", "complex"}

    if hasattr(response, "strategy"):
        strategy = str(getattr(response, "strategy", "") or "").strip().lower()
        if strategy in allowed:
            return strategy

    text = _response_text(response)
    payload = _parse_json_object(text)
    strategy = str(payload.get("strategy", "") or "").strip().lower()
    if strategy in allowed:
        return strategy

    lowered = text.lower()
    for candidate in ("complex", "step_back", "hyde"):
        if re.search(rf"\b{candidate}\b", lowered):
            return candidate
    return "step_back"


def _format_docs(docs: List[dict]) -> str:
    if not docs:
        return ""
    chunks = []
    for i, doc in enumerate(docs, 1):
        source = doc.get("filename", "Unknown")
        page = doc.get("page_number", "N/A")
        text = doc.get("text", "")
        chunks.append(f"[{i}] {source} (Page {page}):\n{text}")
    return "\n\n---\n\n".join(chunks)


def retrieve_initial(state: RAGState) -> RAGState:
    """第一轮直接用用户原问题检索私密随笔与公共知识库。"""
    query = state["question"]
    emit_rag_step("🔍", "正在检索知识库...", f"查询: {query[:50]}")
    retrieved = retrieve_documents(
        query,
        top_k=5,
        user_id=state.get("user_id"),
        session_context=state.get("session_context"),
    )
    results = retrieved.get("docs", [])
    retrieve_meta = retrieved.get("meta", {})
    context = _format_docs(results)
    if retrieve_meta.get("knowledge_context", {}).get("found"):
        emit_rag_step(
            "🧱",
            "三级分块检索",
            (
                f"叶子层 L{retrieve_meta.get('leaf_retrieve_level', 3)} 召回，"
                f"候选 {retrieve_meta.get('candidate_k', 0)}"
            ),
        )
        emit_rag_step(
            "🧩",
            "Auto-merging 合并",
            (
                f"启用: {bool(retrieve_meta.get('auto_merge_enabled'))}，"
                f"应用: {bool(retrieve_meta.get('auto_merge_applied'))}，"
                f"替换片段: {retrieve_meta.get('auto_merge_replaced_chunks', 0)}"
            ),
        )
    emit_rag_step("✅", f"检索完成，找到 {len(results)} 个片段", f"模式: {retrieve_meta.get('retrieval_mode', 'hybrid')}")
    rag_trace = {
        "tool_used": True,
        "tool_name": "search_knowledge_base",
        "query": query,
        "expanded_query": query,
        "retrieved_chunks": results,
        "initial_retrieved_chunks": results,
        "retrieval_stage": "initial",
        "rerank_enabled": retrieve_meta.get("rerank_enabled"),
        "rerank_applied": retrieve_meta.get("rerank_applied"),
        "rerank_model": retrieve_meta.get("rerank_model"),
        "rerank_endpoint": retrieve_meta.get("rerank_endpoint"),
        "rerank_error": retrieve_meta.get("rerank_error"),
        "retrieval_mode": retrieve_meta.get("retrieval_mode"),
        "candidate_k": retrieve_meta.get("candidate_k"),
        "leaf_retrieve_level": retrieve_meta.get("leaf_retrieve_level"),
        "auto_merge_enabled": retrieve_meta.get("auto_merge_enabled"),
        "auto_merge_applied": retrieve_meta.get("auto_merge_applied"),
        "auto_merge_threshold": retrieve_meta.get("auto_merge_threshold"),
        "auto_merge_replaced_chunks": retrieve_meta.get("auto_merge_replaced_chunks"),
        "auto_merge_steps": retrieve_meta.get("auto_merge_steps"),
        "essay_context": retrieve_meta.get("essay_context"),
        "knowledge_context": retrieve_meta.get("knowledge_context"),
    }
    return {
        "query": query,
        "docs": results,
        "context": context,
        "rag_trace": rag_trace,
    }


def grade_documents_node(state: RAGState) -> RAGState:
    """判断初始召回是否足够相关；命中私密随笔时直接进入生成。"""
    essay_context = (state.get("rag_trace") or {}).get("essay_context") or {}
    if essay_context.get("found"):
        rag_trace = state.get("rag_trace", {}) or {}
        rag_trace.update(
            {
                "grade_score": "essay_context_found",
                "grade_route": "generate_answer",
                "rewrite_needed": False,
            }
        )
        return {"route": "generate_answer", "rag_trace": rag_trace}

    grader = _get_grader_model()
    emit_rag_step("📊", "正在评估文档相关性...")
    if not grader:
        grade_update = {
            "grade_score": "unknown",
            "grade_route": "rewrite_question",
            "rewrite_needed": True,
        }
        rag_trace = state.get("rag_trace", {}) or {}
        rag_trace.update(grade_update)
        return {"route": "rewrite_question", "rag_trace": rag_trace}
    question = state["question"]
    context = state.get("context", "")
    prompt = GRADE_PROMPT.format(question=question, context=context)
    response = _sanitize_model_response(grader.invoke([{"role": "user", "content": prompt}]))
    score = _extract_binary_score(response)
    route = "generate_answer" if score == "yes" else "rewrite_question"
    if route == "generate_answer":
        emit_rag_step("✅", "文档相关性评估通过", f"评分: {score}")
    else:
        emit_rag_step("⚠️", "文档相关性不足，将重写查询", f"评分: {score}")
    grade_update = {
        "grade_score": score,
        "grade_route": route,
        "rewrite_needed": route == "rewrite_question",
    }
    rag_trace = state.get("rag_trace", {}) or {}
    rag_trace.update(grade_update)
    return {"route": route, "rag_trace": rag_trace}


def rewrite_question_node(state: RAGState) -> RAGState:
    """选择 step-back / HyDE / complex 策略来扩展检索问题。"""
    question = state["question"]
    emit_rag_step("✏️", "正在重写查询...")
    router = _get_router_model()
    strategy = "step_back"
    if router:
        prompt = (
            "请根据用户问题选择最合适的查询扩展策略，仅输出策略名。\n"
            "- step_back：包含具体名称、日期、代码等细节，需要先理解通用概念的问题。\n"
            "- hyde：模糊、概念性、需要解释或定义的问题。\n"
            "- complex：多步骤、需要分解或综合多种信息的复杂问题。\n"
            f"用户问题：{question}\n"
            "请以 JSON 形式返回结果，字段名必须为 strategy。"
        )
        try:
            decision = _sanitize_model_response(router.invoke([{"role": "user", "content": prompt}]))
            strategy = _extract_rewrite_strategy(decision)
        except Exception:
            strategy = "step_back"

    expanded_query = question
    step_back_question = ""
    step_back_answer = ""
    hypothetical_doc = ""

    if strategy in ("step_back", "complex"):
        emit_rag_step("🧠", f"使用策略: {strategy}", "生成退步问题")
        step_back = step_back_expand(question)
        step_back_question = step_back.get("step_back_question", "")
        step_back_answer = step_back.get("step_back_answer", "")
        expanded_query = step_back.get("expanded_query", question)

    if strategy in ("hyde", "complex"):
        emit_rag_step("📝", "HyDE 假设性文档生成中...")
        hypothetical_doc = generate_hypothetical_document(question)

    rag_trace = state.get("rag_trace", {}) or {}
    rag_trace.update({
        "rewrite_strategy": strategy,
        "rewrite_query": expanded_query,
    })

    return {
        "expansion_type": strategy,
        "expanded_query": expanded_query,
        "step_back_question": step_back_question,
        "step_back_answer": step_back_answer,
        "hypothetical_doc": hypothetical_doc,
        "rag_trace": rag_trace,
    }


def retrieve_expanded(state: RAGState) -> RAGState:
    """执行扩展检索，并把多路召回结果去重后写回 trace。"""
    strategy = state.get("expansion_type") or "step_back"
    emit_rag_step("🔄", "使用扩展查询重新检索...", f"策略: {strategy}")
    results: List[dict] = []
    rerank_applied_any = False
    rerank_enabled_any = False
    rerank_model = None
    rerank_endpoint = None
    rerank_errors = []
    retrieval_mode = None
    candidate_k = None
    leaf_retrieve_level = None
    auto_merge_enabled = None
    auto_merge_applied = False
    auto_merge_threshold = None
    auto_merge_replaced_chunks = 0
    auto_merge_steps = 0

    if strategy in ("hyde", "complex"):
        hypothetical_doc = state.get("hypothetical_doc") or generate_hypothetical_document(state["question"])
        retrieved_hyde = retrieve_documents(
            hypothetical_doc,
            top_k=5,
            user_id=state.get("user_id"),
            title_hint_query=state["question"],
            session_context=state.get("session_context"),
        )
        results.extend(retrieved_hyde.get("docs", []))
        hyde_meta = retrieved_hyde.get("meta", {})
        emit_rag_step(
            "🧱",
            "HyDE 三级检索",
            (
                f"L{hyde_meta.get('leaf_retrieve_level', 3)} 召回，"
                f"候选 {hyde_meta.get('candidate_k', 0)}，"
                f"合并替换 {hyde_meta.get('auto_merge_replaced_chunks', 0)}"
            ),
        )
        rerank_applied_any = rerank_applied_any or bool(hyde_meta.get("rerank_applied"))
        rerank_enabled_any = rerank_enabled_any or bool(hyde_meta.get("rerank_enabled"))
        rerank_model = rerank_model or hyde_meta.get("rerank_model")
        rerank_endpoint = rerank_endpoint or hyde_meta.get("rerank_endpoint")
        if hyde_meta.get("rerank_error"):
            rerank_errors.append(f"hyde:{hyde_meta.get('rerank_error')}")
        retrieval_mode = retrieval_mode or hyde_meta.get("retrieval_mode")
        candidate_k = candidate_k or hyde_meta.get("candidate_k")
        leaf_retrieve_level = leaf_retrieve_level or hyde_meta.get("leaf_retrieve_level")
        auto_merge_enabled = auto_merge_enabled if auto_merge_enabled is not None else hyde_meta.get("auto_merge_enabled")
        auto_merge_applied = auto_merge_applied or bool(hyde_meta.get("auto_merge_applied"))
        auto_merge_threshold = auto_merge_threshold or hyde_meta.get("auto_merge_threshold")
        auto_merge_replaced_chunks += int(hyde_meta.get("auto_merge_replaced_chunks") or 0)
        auto_merge_steps += int(hyde_meta.get("auto_merge_steps") or 0)

    if strategy in ("step_back", "complex"):
        expanded_query = state.get("expanded_query") or state["question"]
        retrieved_stepback = retrieve_documents(
            expanded_query,
            top_k=5,
            user_id=state.get("user_id"),
            title_hint_query=state["question"],
            session_context=state.get("session_context"),
        )
        results.extend(retrieved_stepback.get("docs", []))
        step_meta = retrieved_stepback.get("meta", {})
        emit_rag_step(
            "🧱",
            "Step-back 三级检索",
            (
                f"L{step_meta.get('leaf_retrieve_level', 3)} 召回，"
                f"候选 {step_meta.get('candidate_k', 0)}，"
                f"合并替换 {step_meta.get('auto_merge_replaced_chunks', 0)}"
            ),
        )
        rerank_applied_any = rerank_applied_any or bool(step_meta.get("rerank_applied"))
        rerank_enabled_any = rerank_enabled_any or bool(step_meta.get("rerank_enabled"))
        rerank_model = rerank_model or step_meta.get("rerank_model")
        rerank_endpoint = rerank_endpoint or step_meta.get("rerank_endpoint")
        if step_meta.get("rerank_error"):
            rerank_errors.append(f"step_back:{step_meta.get('rerank_error')}")
        retrieval_mode = retrieval_mode or step_meta.get("retrieval_mode")
        candidate_k = candidate_k or step_meta.get("candidate_k")
        leaf_retrieve_level = leaf_retrieve_level or step_meta.get("leaf_retrieve_level")
        auto_merge_enabled = auto_merge_enabled if auto_merge_enabled is not None else step_meta.get("auto_merge_enabled")
        auto_merge_applied = auto_merge_applied or bool(step_meta.get("auto_merge_applied"))
        auto_merge_threshold = auto_merge_threshold or step_meta.get("auto_merge_threshold")
        auto_merge_replaced_chunks += int(step_meta.get("auto_merge_replaced_chunks") or 0)
        auto_merge_steps += int(step_meta.get("auto_merge_steps") or 0)

    deduped = []
    seen = set()
    for item in results:
        key = (item.get("filename"), item.get("page_number"), item.get("text"))
        if key in seen:
            continue
        seen.add(key)
        deduped.append(item)

    # 扩展阶段可能合并了多路召回（如 hyde + step_back），
    # 这里统一重排展示名次，避免出现 1,2,3,4,5,4,5 这类重复名次。
    for idx, item in enumerate(deduped, 1):
        item["rrf_rank"] = idx

    context = _format_docs(deduped)
    emit_rag_step("✅", f"扩展检索完成，共 {len(deduped)} 个片段")
    rag_trace = state.get("rag_trace", {}) or {}
    rag_trace.update({
        "expanded_query": state.get("expanded_query") or state["question"],
        "step_back_question": state.get("step_back_question", ""),
        "step_back_answer": state.get("step_back_answer", ""),
        "hypothetical_doc": state.get("hypothetical_doc", ""),
        "expansion_type": strategy,
        "retrieved_chunks": deduped,
        "expanded_retrieved_chunks": deduped,
        "retrieval_stage": "expanded",
        "rerank_enabled": rerank_enabled_any,
        "rerank_applied": rerank_applied_any,
        "rerank_model": rerank_model,
        "rerank_endpoint": rerank_endpoint,
        "rerank_error": "; ".join(rerank_errors) if rerank_errors else None,
        "retrieval_mode": retrieval_mode,
        "candidate_k": candidate_k,
        "leaf_retrieve_level": leaf_retrieve_level,
        "auto_merge_enabled": auto_merge_enabled,
        "auto_merge_applied": auto_merge_applied,
        "auto_merge_threshold": auto_merge_threshold,
        "auto_merge_replaced_chunks": auto_merge_replaced_chunks,
        "auto_merge_steps": auto_merge_steps,
        "essay_context": state.get("rag_trace", {}).get("essay_context"),
        "knowledge_context": state.get("rag_trace", {}).get("knowledge_context"),
    })
    return {"docs": deduped, "context": context, "rag_trace": rag_trace}


def build_rag_graph():
    """构建 LangGraph 状态机，供 run_rag_graph 同步调用。"""
    graph = StateGraph(RAGState)
    graph.add_node("retrieve_initial", retrieve_initial)
    graph.add_node("grade_documents", grade_documents_node)
    graph.add_node("rewrite_question", rewrite_question_node)
    graph.add_node("retrieve_expanded", retrieve_expanded)

    graph.set_entry_point("retrieve_initial")
    graph.add_edge("retrieve_initial", "grade_documents")
    graph.add_conditional_edges(
        "grade_documents",
        lambda state: state.get("route"),
        {
            "generate_answer": END,
            "rewrite_question": "rewrite_question",
        },
    )
    graph.add_edge("rewrite_question", "retrieve_expanded")
    graph.add_edge("retrieve_expanded", END)
    return graph.compile()


rag_graph = build_rag_graph()


def run_rag_graph(question: str, user_id: str | None = None, session_context: dict | None = None) -> dict:
    """运行一次完整 RAG 图，返回 docs/context/rag_trace 等状态。"""
    return rag_graph.invoke({
        "question": question,
        "user_id": user_id,
        "session_context": session_context,
        "query": question,
        "context": "",
        "docs": [],
        "route": None,
        "expansion_type": None,
        "expanded_query": None,
        "step_back_question": None,
        "step_back_answer": None,
        "hypothetical_doc": None,
        "rag_trace": None,
    })
