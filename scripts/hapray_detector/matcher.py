from __future__ import annotations

from typing import Any, Dict, Iterable, List, Tuple

from .utils import compare, get_by_path


def step_matches_keywords(step: Dict[str, Any], keywords: List[str]) -> bool:
    text = step.get("step_name", "")
    return all(keyword in text for keyword in keywords)


def iter_absolute_contexts(
    scenario: Dict[str, Any], rule: Dict[str, Any]
) -> Iterable[Dict[str, Any]]:
    for step in scenario.get("steps", {}).values():
        keywords = rule.get("step_keywords", [])
        if keywords and not step_matches_keywords(step, keywords):
            continue
        yield step


def find_comparative_pairs(
    scenario: Dict[str, Any], rule: Dict[str, Any]
) -> Iterable[Tuple[Dict[str, Any], Dict[str, Any]]]:
    steps = list(scenario.get("steps", {}).values())
    targets = [step for step in steps if step_matches_keywords(step, rule.get("target_step_keywords", []))]
    baselines = [step for step in steps if step_matches_keywords(step, rule.get("baseline_step_keywords", []))]
    for target in targets:
        target_scale = target.get("ui", {}).get("component_scale_from_name")
        for baseline in baselines:
            baseline_scale = baseline.get("ui", {}).get("component_scale_from_name")
            if rule.get("same_component_scale") and target_scale and baseline_scale and target_scale != baseline_scale:
                continue
            yield target, baseline


def build_comparative_context(target: Dict[str, Any], baseline: Dict[str, Any]) -> Dict[str, Any]:
    target_app = get_by_path(target, "hiperf.app_count") or 0
    baseline_app = get_by_path(baseline, "hiperf.app_count") or 0
    ratio = None
    if baseline_app:
        ratio = round(float(target_app) / float(baseline_app), 4)

    return {
        "target": target,
        "baseline": baseline,
        "hiperf": {
            "app_count_ratio": ratio,
        },
    }


def evaluate_conditions(context: Dict[str, Any], conditions: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    evidence: List[Dict[str, Any]] = []
    for condition in conditions:
        metric = condition["metric"]
        actual = get_by_path(context, metric)
        operator = condition.get("operator", ">=")
        threshold = condition.get("threshold")
        evidence.append(
            {
                "metric": metric,
                "actual": actual,
                "operator": operator,
                "threshold": threshold,
                "passed": compare(actual, operator, threshold),
                "required": bool(condition.get("required")),
                "description": condition.get("description", ""),
            }
        )
    return evidence


def evidence_pass_count(evidence: List[Dict[str, Any]]) -> int:
    return sum(1 for item in evidence if item.get("passed"))


def required_evidence_passes(evidence: List[Dict[str, Any]]) -> bool:
    return all(item.get("passed") for item in evidence if item.get("required"))


def build_match(
    rule: Dict[str, Any],
    scenario: Dict[str, Any],
    target_step: Dict[str, Any],
    condition_evidence: List[Dict[str, Any]],
    supporting_evidence: List[Dict[str, Any]],
    baseline_step: Dict[str, Any] | None = None,
) -> Dict[str, Any]:
    match = {
        "rule_id": rule["rule_id"],
        "rule_name": rule["rule_name"],
        "problem_type": rule["problem_type"],
        "category": rule["category"],
        "severity": rule["severity"],
        "rule_type": rule.get("rule_type"),
        "scene": scenario["scene"],
        "target_step": {
            "step_id": target_step.get("step_id"),
            "step_name": target_step.get("step_name"),
        },
        "condition_evidence": condition_evidence,
        "supporting_evidence": supporting_evidence,
        "passed_conditions": evidence_pass_count(condition_evidence),
        "required_conditions": rule.get("min_passed_conditions", len(rule.get("conditions", []))),
        "passed_supporting_conditions": evidence_pass_count(supporting_evidence),
        "required_supporting_conditions": rule.get("min_passed_supporting_conditions", 0),
        "evidence": rule.get("evidence_template", []),
        "suggestion": rule.get("suggestion", ""),
    }
    if baseline_step is not None:
        match["baseline_step"] = {
            "step_id": baseline_step.get("step_id"),
            "step_name": baseline_step.get("step_name"),
        }
    return match


def rule_passes(rule: Dict[str, Any], condition_evidence: List[Dict[str, Any]], supporting_evidence: List[Dict[str, Any]]) -> bool:
    min_core = rule.get("min_passed_conditions", len(rule.get("conditions", [])))
    min_supporting = rule.get("min_passed_supporting_conditions", 0)
    return (
        required_evidence_passes(condition_evidence)
        and evidence_pass_count(condition_evidence) >= min_core
        and evidence_pass_count(supporting_evidence) >= min_supporting
    )


def match_rules(features: Dict[str, Any], rules: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    matches: List[Dict[str, Any]] = []
    for scenario in features.get("scenarios", {}).values():
        for rule in rules:
            if rule.get("rule_type") == "absolute":
                for step in iter_absolute_contexts(scenario, rule):
                    condition_evidence = evaluate_conditions(step, rule.get("conditions", []))
                    supporting_evidence = evaluate_conditions(step, rule.get("supporting_conditions", []))
                    if rule_passes(rule, condition_evidence, supporting_evidence):
                        matches.append(build_match(rule, scenario, step, condition_evidence, supporting_evidence))
            elif rule.get("rule_type") == "comparative":
                for target, baseline in find_comparative_pairs(scenario, rule):
                    context = build_comparative_context(target, baseline)
                    condition_evidence = evaluate_conditions(context, rule.get("conditions", []))
                    supporting_evidence = evaluate_conditions(context, rule.get("supporting_conditions", []))
                    if rule_passes(rule, condition_evidence, supporting_evidence):
                        matches.append(
                            build_match(rule, scenario, target, condition_evidence, supporting_evidence, baseline)
                        )
    return matches
