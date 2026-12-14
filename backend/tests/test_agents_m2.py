import json
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage

from app.agents import interview_graph
from app.agents.base import BaseAgent
from app.agents.director import CLEAR_ENOUGH, DirectorAgent
from app.agents.evaluator import EvaluatorAgent
from app.core import llm as llm_mod
from app.core.config import settings
from app.services import interview_service


def test_base_agent_parse_json_layers():
    assert BaseAgent.parse_json('{"a": 1}') == {"a": 1}
    assert BaseAgent.parse_json('前导废话\n```json\n{"k": "v"}\n```\n尾部说明') == {"k": "v"}
    assert BaseAgent.parse_json('解释：[1, 2, 3] 结束') == [1, 2, 3]
    assert BaseAgent.parse_json("完全不是 JSON", default={"fallback": True}) == {"fallback": True}


async def test_evaluator_agent_clamps_and_fills_missing_dims(monkeypatch):
    payload = json.dumps(
        {
            "summary": "",
            "dimensions": [
                {"dimension": "技术深度", "score": 150, "comment": "过百截断"},
                {"dimension": "项目经验", "score": "不是数字", "comment": ""},
            ],
        },
        ensure_ascii=False,
    )
    fast = GenericFakeChatModel(messages=iter([AIMessage(content=payload)]))
    monkeypatch.setattr(llm_mod, "get_fast_model", lambda: fast)

    agent = EvaluatorAgent()
    res = await agent.evaluate("job", "tech", "讲讲缓存", "用 Redis")
    dims = {d["dimension"]: d for d in res["dimensions"]}
    assert dims["技术深度"]["score"] == 100.0
    assert dims["项目经验"]["score"] == 70.0
    assert dims["架构思维"]["score"] == 70.0
    assert "最强项" in res["summary"]


async def test_director_stop_signals_and_hard_cap(monkeypatch):
    assert DirectorAgent.tier == "fast"

    def make_fast(reply: dict):
        m = GenericFakeChatModel(messages=iter([AIMessage(content=json.dumps(reply, ensure_ascii=False))]))
        monkeypatch.setattr(llm_mod, "get_fast_model", lambda: m)

    agent = DirectorAgent()

    # 1. relaxed：沾上 1 项实质内容即停追问 -> next_question
    make_fast({"has_practice": True, "has_data": False, "has_tradeoff": False, "action": "followup", "focus": "技术深度", "angle": "继续挖"})
    d1 = await agent.decide(
        scene_key="job", current_round="hr", picked_rounds=["hr"], difficulty="relaxed",
        asked_in_round=1, followup_count=0, question="q", answer="a", latest_score=None,
    )
    assert d1["action"] == "next_question"

    # 2. standard：3 项齐全才停；只有 2 项时允许继续追问
    make_fast({"has_practice": True, "has_data": True, "has_tradeoff": False, "action": "followup", "focus": "技术深度", "angle": "问取舍"})
    d2 = await agent.decide(
        scene_key="job", current_round="tech", picked_rounds=["hr", "tech"], difficulty="standard",
        asked_in_round=1, followup_count=0, question="q", answer="a", latest_score=None,
    )
    assert d2["action"] == "followup"

    # 3. standard：各维度均 >= CLEAR_ENOUGH (78) 时直接换题
    make_fast({"has_practice": False, "has_data": False, "has_tradeoff": False, "action": "followup", "focus": "澄清", "angle": "追"})
    d3 = await agent.decide(
        scene_key="job", current_round="tech", picked_rounds=["hr", "tech"], difficulty="standard",
        asked_in_round=1, followup_count=0, question="q", answer="a",
        latest_score={"dimensions": [{"dimension": "技术深度", "score": CLEAR_ENOUGH}]},
    )
    assert d3["action"] == "next_question"

    # 4. intense：不因信号停，但撞 hard_cap=5 必须强停
    make_fast({"has_practice": True, "has_data": True, "has_tradeoff": True, "action": "followup", "focus": "技术深度", "angle": "继续压"})
    d4 = await agent.decide(
        scene_key="job", current_round="tech", picked_rounds=["hr", "tech"], difficulty="intense",
        asked_in_round=1, followup_count=5, question="q", answer="a", latest_score=None,
    )
    assert d4["action"] == "next_question"

    # 5. 已达 max_questions 且在末轮 -> 推进 next_round 再收敛为 finish
    make_fast({"has_practice": True, "has_data": True, "has_tradeoff": True, "action": "next_question"})
    d5 = await agent.decide(
        scene_key="job", current_round="tech", picked_rounds=["hr", "tech"], difficulty="standard",
        asked_in_round=4, followup_count=0, question="q", answer="a", latest_score=None,
    )
    assert d5["action"] == "finish"


async def test_multiturn_followup_next_round_and_question_scores_hidden_until_finish(client, monkeypatch):
    monkeypatch.setattr(settings, "max_rounds", 3)

    main_model = GenericFakeChatModel(
        messages=iter(
            [
                AIMessage(content="HR 第一题：为什么想加入我们？"),
                AIMessage(content="能具体说说你最看重团队哪一点吗？"),  # 追问
                AIMessage(content="欢迎来到技术面，请讲讲 Redis 持久化机制。"),  # 切轮新题
                AIMessage(content="总评：沟通清晰，技术扎实。"),  # 完赛总评
            ]
        )
    )
    fast_model = GenericFakeChatModel(
        messages=iter(
            [
                # 第 1 答：评价 + 导演决定追问
                AIMessage(content='{"summary": "动机偏泛", "dimensions": [{"dimension": "沟通表达", "score": 72, "comment": "较流畅"}]}'),
                AIMessage(content='{"has_practice": false, "has_data": false, "has_tradeoff": false, "action": "followup", "reason": "动机不够具体", "focus": "动机", "angle": "问清楚看重什么"}'),
                # 第 2 答：评价 + 导演决定切换下一轮 (tech)
                AIMessage(content='{"summary": "动机清晰", "dimensions": [{"dimension": "求职动机", "score": 85, "comment": "很明确"}]}'),
                AIMessage(content='{"has_practice": true, "has_data": true, "has_tradeoff": true, "action": "next_round", "reason": "HR轮考察足够", "focus": "无", "angle": ""}'),
                # 第 3 答：评价 + 触发 max_rounds=3 完赛
                AIMessage(content='{"summary": "原理清楚", "dimensions": [{"dimension": "技术深度", "score": 88, "comment": "理解到位"}]}'),
            ]
        )
    )
    monkeypatch.setattr(interview_service, "get_model", lambda: main_model)
    monkeypatch.setattr(interview_graph, "get_model", lambda: main_model)
    monkeypatch.setattr(llm_mod, "get_model", lambda: main_model)
    monkeypatch.setattr(llm_mod, "get_fast_model", lambda: fast_model)

    await client.post("/api/users", json={"username": "alice", "password": "password123"})
    login = await client.post("/api/users/login", json={"username": "alice", "password": "password123"})
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}

    start = await client.post(
        "/api/interview",
        json={"scene": "job", "company": "字节", "difficulty": "standard", "rounds": ["hr", "tech"]},
        headers=headers,
    )
    assert start.status_code == 201
    iid = start.json()["id"]
    assert start.json()["question_scores"] == []

    # 第 1 答：触发追问，过程不泄露逐题评分
    r1 = await client.post(f"/api/interview/{iid}/answer", json={"content": "我觉得贵司很好"}, headers=headers)
    assert r1.status_code == 200
    detail1 = (await client.get(f"/api/interview/{iid}", headers=headers)).json()
    assert detail1["current_round"] == "hr"
    assert detail1["messages"][-1]["is_followup"] is True
    assert detail1["messages"][-1]["probe_focus"] == "动机"
    assert detail1["question_scores"] == []

    # 第 2 答：推进到 tech 轮
    r2 = await client.post(f"/api/interview/{iid}/answer", json={"content": "我看重技术氛围和业务成长"}, headers=headers)
    assert r2.status_code == 200
    detail2 = (await client.get(f"/api/interview/{iid}", headers=headers)).json()
    assert detail2["current_round"] == "tech"
    assert detail2["messages"][-1]["round"] == "tech"
    assert detail2["messages"][-1]["is_followup"] is False
    assert detail2["question_scores"] == []

    # 第 3 答：完赛，统一返回全部 3 题的逐题评分明细
    r3 = await client.post(f"/api/interview/{iid}/answer", json={"content": "RDB 快照与 AOF 日志各有取舍"}, headers=headers)
    assert r3.status_code == 200
    detail3 = (await client.get(f"/api/interview/{iid}", headers=headers)).json()
    assert detail3["status"] == "completed"
    assert "综合得分" in detail3["evaluation"]
    assert detail3["report"] is not None
    assert len(detail3["question_scores"]) == 3
    assert [qs["round"] for qs in detail3["question_scores"]] == ["hr", "hr", "tech"]


async def test_default_max_rounds_allows_multi_round_progression(client, monkeypatch):
    """不覆盖 settings.max_rounds：默认上限应足以覆盖双轮多次追问并顺利切入第二轮。"""
    assert settings.max_rounds >= 20

    main_model = GenericFakeChatModel(
        messages=iter(
            [
                AIMessage(content="HR 第一题：请做自我介绍。"),
                AIMessage(content="能说说你上一份工作的核心产出吗？"),
                AIMessage(content="为什么考虑更换新的平台？"),
                AIMessage(content="好的，下面进入技术面：请介绍 Redis 的过期淘汰策略。"),
                AIMessage(content="那惰性删除和定期删除各有什么优缺点？"),
            ]
        )
    )
    fast_model = GenericFakeChatModel(
        messages=iter(
            [
                AIMessage(content='{"summary": "偏简略", "dimensions": [{"dimension": "沟通表达", "score": 74, "comment": "ok"}]}'),
                AIMessage(content='{"has_practice": false, "has_data": false, "has_tradeoff": false, "action": "followup", "reason": "追问产出", "focus": "项目细节", "angle": "问产出"}'),
                AIMessage(content='{"summary": "较清晰", "dimensions": [{"dimension": "沟通表达", "score": 76, "comment": "ok"}]}'),
                AIMessage(content='{"has_practice": true, "has_data": false, "has_tradeoff": false, "action": "next_question", "reason": "换一题", "focus": "无", "angle": ""}'),
                AIMessage(content='{"summary": "动机明确", "dimensions": [{"dimension": "求职动机", "score": 84, "comment": "ok"}]}'),
                AIMessage(content='{"has_practice": true, "has_data": true, "has_tradeoff": true, "action": "next_round", "reason": "进入技术面", "focus": "无", "angle": ""}'),
                AIMessage(content='{"summary": "回答准确", "dimensions": [{"dimension": "技术深度", "score": 82, "comment": "ok"}]}'),
                AIMessage(content='{"has_practice": true, "has_data": false, "has_tradeoff": false, "action": "followup", "reason": "深挖机制", "focus": "技术深度", "angle": "问删除策略"}'),
            ]
        )
    )
    monkeypatch.setattr(interview_service, "get_model", lambda: main_model)
    monkeypatch.setattr(interview_graph, "get_model", lambda: main_model)
    monkeypatch.setattr(llm_mod, "get_model", lambda: main_model)
    monkeypatch.setattr(llm_mod, "get_fast_model", lambda: fast_model)

    await client.post("/api/users", json={"username": "bob_multi", "password": "password123"})
    login = await client.post("/api/users/login", json={"username": "bob_multi", "password": "password123"})
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}

    start = await client.post(
        "/api/interview",
        json={"scene": "job", "company": "美团", "difficulty": "standard", "rounds": ["hr", "tech"]},
        headers=headers,
    )
    assert start.status_code == 201
    iid = start.json()["id"]

    for ans in [
        "我叫张三，做后端三年。",
        "主导了订单服务改造，吞吐提升一倍。",
        "希望在更大规模的系统上深耕。",
        "Redis 支持 volatile-lru、allkeys-lru 等策略。",
    ]:
        resp = await client.post(f"/api/interview/{iid}/answer", json={"content": ans}, headers=headers)
        assert resp.status_code == 200

    detail = (await client.get(f"/api/interview/{iid}", headers=headers)).json()
    assert detail["status"] == "ongoing"
    assert detail["current_round"] == "tech"
    assert detail["messages"][-1]["round"] == "tech"
    assert detail["messages"][-1]["is_followup"] is True
