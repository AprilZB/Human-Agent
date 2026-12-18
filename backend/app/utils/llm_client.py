from datetime import datetime
import time
import httpx
from typing import Dict, Any, List, Optional, Tuple
from app.services.llm_config_service import get_active_llm_config
from app.services.llm_prompt_service import (
    extract_json_from_llm_text,
    get_prompt_runtime_config,
    render_prompt_template,
    record_prompt_run,
)


def _extract_json_obj(raw_text: str) -> Optional[Dict[str, Any]]:
    return extract_json_from_llm_text(raw_text)


class LLMClient:
    def __init__(self):
        self.api_key = "EMPTY"

    async def _chat_json_tracked(
        self,
        system_prompt: str,
        user_prompt: str,
        temperature: float = 0.2,
        max_tokens: int = 600,
        timeout: float = 25.0,
    ) -> Tuple[Optional[Dict[str, Any]], str, int, Optional[str], Dict[str, Any]]:
        cfg = get_active_llm_config()
        api_base = cfg["api_base"]
        model_name = cfg["model_name"]

        headers = {"Authorization": f"Bearer {self.api_key}"}
        payload = {
            "model": model_name,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "temperature": temperature,
            "max_tokens": max_tokens,
        }
        t0 = time.time()
        try:
            async with httpx.AsyncClient(timeout=timeout, trust_env=False) as client:
                response = await client.post(f"{api_base}/chat/completions", json=payload, headers=headers)
                latency_ms = int((time.time() - t0) * 1000)
                if response.status_code == 200:
                    data = response.json()
                    msg = data["choices"][0]["message"]
                    content = (msg.get("content") or msg.get("reasoning") or "").strip()
                    return _extract_json_obj(content), content, latency_ms, None, cfg
                return None, response.text[:500], latency_ms, f"HTTP {response.status_code}", cfg
        except Exception as e:
            latency_ms = int((time.time() - t0) * 1000)
            return None, "", latency_ms, str(e), cfg

    async def select_best_candidates_for_work_order(
        self,
        wo_info: Dict[str, Any],
        candidates: List[Dict[str, Any]],
        required_count: int = 1,
    ) -> Optional[List[Dict[str, str]]]:
        """
        单工单多候选人择优排班：
        动态读取后台可调优的 DISPATCH_SINGLE 提示词模板并记录每次运行实绩。
        """
        if not candidates:
            return None

        month_label = wo_info.get("month_label") or f"{datetime.now().month}月"
        max_ot = wo_info.get("max_overtime_hours", 36)

        cand_lines = []
        valid_ids = set()
        for idx, c in enumerate(candidates, 1):
            eid = str(c["emp_id"])
            valid_ids.add(eid)
            cand_lines.append(
                f"{idx}. 工号:{eid} | 姓名:{c['name']} | 所属车间:{c.get('matched_workshop') or '本车间'} | "
                f"匹配岗位技能:{c.get('matched_skill') or '-'} | 岗位性质:{c.get('position_nature') or '一般工序'} | "
                f"健康证:{c.get('health_cert') or '无健康证'} | 上岗证:{c.get('work_cert') or '无上岗证'} | "
                f"当日排班:{c.get('shift_status') or '正常'} | 当月({month_label})加班:{round(float(c.get('overtime_hours', 0) or 0), 1)}H | "
                f"近期考评:{c.get('recent_score', 0)}分 | 当日已分配负载:{c.get('today_load', 0)}单"
            )

        p_cfg = get_prompt_runtime_config("DISPATCH_SINGLE")
        system_prompt = p_cfg["system_prompt"]
        user_prompt = render_prompt_template(
            p_cfg["user_prompt_template"],
            {
                "required_count": required_count,
                "work_order_code": wo_info.get("work_order_code") or "",
                "process_name": wo_info.get("process_name") or "",
                "work_center": wo_info.get("work_center") or "-",
                "factory_no": wo_info.get("factory_no") or "-",
                "target_quantity": wo_info.get("target_quantity") or 0,
                "unit": wo_info.get("unit") or "",
                "month_label": month_label,
                "max_ot": max_ot,
                "candidates_text": "\n".join(cand_lines),
            },
        )
        max_tokens = max(int(p_cfg["max_tokens"]), 220 * max(1, required_count))
        temp = float(p_cfg["temperature"])
        timeout_s = float(p_cfg["timeout_sec"])

        parsed, raw_out, latency_ms, err_msg, llm_cfg = await self._chat_json_tracked(
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            temperature=temp,
            max_tokens=max_tokens,
            timeout=timeout_s,
        )

        wo_code = str(wo_info.get("work_order_code") or "单工单匹配")
        if err_msg:
            record_prompt_run(
                prompt_code="DISPATCH_SINGLE",
                version_no=p_cfg["version_no"],
                model_name=llm_cfg["model_name"],
                api_base=llm_cfg["api_base"],
                status="ERROR",
                latency_ms=latency_ms,
                rendered_system_prompt=system_prompt,
                rendered_user_prompt=user_prompt,
                raw_output=raw_out,
                parsed_summary=f"接口异常: {err_msg}",
                biz_ref=f"{wo_code} ({wo_info.get('process_name') or ''})",
                temperature=temp,
                max_tokens=max_tokens,
            )
            return None

        if not parsed or not isinstance(parsed.get("selected"), list):
            record_prompt_run(
                prompt_code="DISPATCH_SINGLE",
                version_no=p_cfg["version_no"],
                model_name=llm_cfg["model_name"],
                api_base=llm_cfg["api_base"],
                status="PARSE_FAIL",
                latency_ms=latency_ms,
                rendered_system_prompt=system_prompt,
                rendered_user_prompt=user_prompt,
                raw_output=raw_out,
                parsed_summary="模型输出未能解析出 selected 数组",
                biz_ref=f"{wo_code} ({wo_info.get('process_name') or ''})",
                temperature=temp,
                max_tokens=max_tokens,
            )
            return None

        chosen = []
        seen = set()
        for item in parsed["selected"]:
            if not isinstance(item, dict):
                continue
            eid = str(item.get("emp_id") or "").strip()
            reason = str(item.get("reason") or "").strip()
            if eid in valid_ids and eid not in seen:
                seen.add(eid)
                chosen.append({"emp_id": eid, "reason": reason})
            if len(chosen) >= required_count:
                break

        if not chosen:
            record_prompt_run(
                prompt_code="DISPATCH_SINGLE",
                version_no=p_cfg["version_no"],
                model_name=llm_cfg["model_name"],
                api_base=llm_cfg["api_base"],
                status="PARSE_FAIL",
                latency_ms=latency_ms,
                rendered_system_prompt=system_prompt,
                rendered_user_prompt=user_prompt,
                raw_output=raw_out,
                parsed_summary="JSON 已解析，但输出的 emp_id 不在有效候选工号列表内",
                biz_ref=f"{wo_code} ({wo_info.get('process_name') or ''})",
                temperature=temp,
                max_tokens=max_tokens,
            )
            return None

        record_prompt_run(
            prompt_code="DISPATCH_SINGLE",
            version_no=p_cfg["version_no"],
            model_name=llm_cfg["model_name"],
            api_base=llm_cfg["api_base"],
            status="SUCCESS",
            latency_ms=latency_ms,
            rendered_system_prompt=system_prompt,
            rendered_user_prompt=user_prompt,
            raw_output=raw_out,
            parsed_summary=f"成功择优 {len(chosen)} 人: {', '.join(x['emp_id'] for x in chosen)}",
            biz_ref=f"{wo_code} ({wo_info.get('process_name') or ''})",
            temperature=temp,
            max_tokens=max_tokens,
        )
        return chosen

    async def batch_select_candidates_for_work_orders(
        self,
        wo_tasks: List[Dict[str, Any]],
        shared_candidates: List[Dict[str, Any]],
        month_label: str,
        max_overtime_hours: float = 36.0,
    ) -> Optional[Dict[str, List[Dict[str, str]]]]:
        """
        多工单联合多候选人择优排班：
        动态读取后台可调优的 DISPATCH_BATCH 提示词模板并记录每次运行实绩。
        """
        if not wo_tasks or not shared_candidates:
            return None

        valid_ids = {str(c["emp_id"]) for c in shared_candidates}
        wo_lines = []
        for idx, t in enumerate(wo_tasks, 1):
            wo_lines.append(
                f"{idx}. 工单号:{t['work_order_code']} | 工序:{t['process_name']} | 工作中心:{t.get('work_center') or '-'} | "
                f"需人数:{t.get('required_count', 1)} | 优先候选工号:{','.join(t.get('shortlist_ids', []))}"
            )

        cand_lines = []
        for c in shared_candidates:
            cand_lines.append(
                f"- 工号:{c['emp_id']} | 姓名:{c['name']} | 车间:{c.get('workshops') or '本车间'} | "
                f"持证技能:{c.get('skills_summary') or '-'} | 岗位性质:{c.get('position_nature') or '一般工序'} | "
                f"健康证:{c.get('health_cert') or '无'} | 上岗证:{c.get('work_cert') or '无'} | "
                f"当月({month_label})加班:{round(float(c.get('overtime_hours', 0) or 0), 1)}H | "
                f"考评:{c.get('recent_score', 0)}分 | 已有负载:{c.get('today_load', 0)}单"
            )

        first_wo = wo_tasks[0]["work_order_code"]
        p_cfg = get_prompt_runtime_config("DISPATCH_BATCH")
        system_prompt = p_cfg["system_prompt"]
        user_prompt = render_prompt_template(
            p_cfg["user_prompt_template"],
            {
                "month_label": month_label,
                "max_overtime_hours": int(max_overtime_hours),
                "wo_count": len(wo_tasks),
                "work_orders_text": "\n".join(wo_lines),
                "candidates_text": "\n".join(cand_lines),
                "first_wo": first_wo,
            },
        )
        max_tokens = max(int(p_cfg["max_tokens"]), min(1800, 170 * len(wo_tasks) + 120))
        temp = float(p_cfg["temperature"])
        timeout_s = float(p_cfg["timeout_sec"])

        parsed, raw_out, latency_ms, err_msg, llm_cfg = await self._chat_json_tracked(
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            temperature=temp,
            max_tokens=max_tokens,
            timeout=timeout_s,
        )

        biz_ref = f"批量联排 {len(wo_tasks)} 单 ({first_wo} 等)"
        if err_msg:
            record_prompt_run(
                prompt_code="DISPATCH_BATCH",
                version_no=p_cfg["version_no"],
                model_name=llm_cfg["model_name"],
                api_base=llm_cfg["api_base"],
                status="ERROR",
                latency_ms=latency_ms,
                rendered_system_prompt=system_prompt,
                rendered_user_prompt=user_prompt,
                raw_output=raw_out,
                parsed_summary=f"接口异常: {err_msg}",
                biz_ref=biz_ref,
                temperature=temp,
                max_tokens=max_tokens,
            )
            return None

        rows_raw = None
        if isinstance(parsed, dict):
            rows_raw = parsed.get("a") if isinstance(parsed.get("a"), list) else parsed.get("assignments")
        if not rows_raw:
            record_prompt_run(
                prompt_code="DISPATCH_BATCH",
                version_no=p_cfg["version_no"],
                model_name=llm_cfg["model_name"],
                api_base=llm_cfg["api_base"],
                status="PARSE_FAIL",
                latency_ms=latency_ms,
                rendered_system_prompt=system_prompt,
                rendered_user_prompt=user_prompt,
                raw_output=raw_out,
                parsed_summary="模型输出未能解析出 assignments 数组",
                biz_ref=biz_ref,
                temperature=temp,
                max_tokens=max_tokens,
            )
            return None

        result: Dict[str, List[Dict[str, str]]] = {}
        for row in rows_raw:
            if not isinstance(row, dict):
                continue
            wcode = str(row.get("w") or row.get("work_order_code") or "").strip()
            sel = row.get("s") if isinstance(row.get("s"), list) else row.get("selected")
            if not wcode or not isinstance(sel, list):
                continue
            cleaned = []
            seen = set()
            for item in sel:
                if not isinstance(item, dict):
                    continue
                eid = str(item.get("id") or item.get("emp_id") or "").strip()
                reason = str(item.get("r") or item.get("reason") or "").strip()
                if eid in valid_ids and eid not in seen:
                    seen.add(eid)
                    cleaned.append({"emp_id": eid, "reason": reason})
            if cleaned:
                result[wcode] = cleaned

        if not result:
            record_prompt_run(
                prompt_code="DISPATCH_BATCH",
                version_no=p_cfg["version_no"],
                model_name=llm_cfg["model_name"],
                api_base=llm_cfg["api_base"],
                status="PARSE_FAIL",
                latency_ms=latency_ms,
                rendered_system_prompt=system_prompt,
                rendered_user_prompt=user_prompt,
                raw_output=raw_out,
                parsed_summary="JSON 已解析，但未匹配到有效工单与合规候选工号",
                biz_ref=biz_ref,
                temperature=temp,
                max_tokens=max_tokens,
            )
            return None

        record_prompt_run(
            prompt_code="DISPATCH_BATCH",
            version_no=p_cfg["version_no"],
            model_name=llm_cfg["model_name"],
            api_base=llm_cfg["api_base"],
            status="SUCCESS",
            latency_ms=latency_ms,
            rendered_system_prompt=system_prompt,
            rendered_user_prompt=user_prompt,
            raw_output=raw_out,
            parsed_summary=f"成功匹配 {len(result)}/{len(wo_tasks)} 张工单人员",
            biz_ref=biz_ref,
            temperature=temp,
            max_tokens=max_tokens,
        )
        return result

    async def generate_recommendation_reason(self, work_order_code: str, process_name: str, candidate_info: Dict[str, Any]) -> Optional[str]:
        """兼容保留：单候选人理由润色"""
        res = await self.select_best_candidates_for_work_order(
            wo_info={
                "work_order_code": work_order_code,
                "process_name": process_name,
                "month_label": candidate_info.get("month_label"),
                "max_overtime_hours": candidate_info.get("max_overtime_hours", 36),
            },
            candidates=[candidate_info],
            required_count=1,
        )
        if res and res[0].get("reason"):
            return res[0]["reason"]
        return None


llm_client = LLMClient()
