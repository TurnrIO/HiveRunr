"""Switch / multi-way routing action node.

Like `action.condition` but supports N branches instead of two.
Each case is matched in order; the first match wins.

Canvas wiring:
  Every case has its own path (see path_of), and there is one for no match.
  The executor skips the steps behind the other paths, the same way it handles
  the paths of a Condition. A connection without a path runs for every case.

Output:
  { value, matched_case, matched_index, no_match: bool }
"""
import json
import logging

logger = logging.getLogger(__name__)
from app.nodes._utils import StepError, _json_setting, _render, _safe_eval

NODE_TYPE = "action.switch"
LABEL = "Switch / Router"

NO_MATCH = "else"   # the path taken when no case matches


def path_of(name) -> str:
    """The path (sourceHandle) of the case with this name. switchPaths() in canvasHelpers.js does the same."""
    if isinstance(name, float) and name.is_integer():
        name = int(name)   # as JavaScript writes it
    return "case:" + (name if isinstance(name, str) else json.dumps(name, separators=(",", ":"), ensure_ascii=False))


def taken_path(result) -> str:
    """The path to follow, given the output of a Switch. One that failed matched nothing."""
    if not isinstance(result, dict) or result.get("no_match", True):
        return NO_MATCH
    return path_of(result.get("matched_case"))


def check_paths(config, used):
    """Fail if a connection leaves from a case that is not there."""
    cases = _json_setting(config.get("cases"), "Cases", [])
    known = {NO_MATCH, *(path_of(c.get("label") or c.get("match", "")) for c in cases)}
    for path in used:
        if path and path not in known:
            name = path.removeprefix("case:")
            raise StepError(f'A path leaves from the case "{name}", but there is no such case')


def run(config, inp, context, logger, creds=None, **kwargs):
    """Evaluate `value` expression and match it against ordered cases."""
    value_expr = _render(config.get("value", ""), context, creds)
    logger.info("Switch: evaluating value=%r", value_expr)

    try:
        value = _safe_eval(value_expr, {'input': inp, 'context': context})
    except (SyntaxError, ValueError, NameError, TypeError):
        # If expression fails, use raw string as the value
        value = value_expr

    # Parse cases — JSON array of {match, label} objects
    cases = _json_setting(config.get("cases"), "Cases", [])

    matched_case = None
    matched_index = -1

    for i, case in enumerate(cases):
        match_val = case.get("match", "")
        # Support Python expression matching: wrap in eval if it contains
        # operators, otherwise do simple equality / string comparison.
        try:
            case_result = _safe_eval(
                f"{repr(value)} == {repr(match_val)}",
                {}
            )
        except (ValueError, SyntaxError, NameError, TypeError) as e:
            case_result = str(value) == str(match_val)
            if case_result is False:
                logger.warning("Switch case %d: expression eval failed (%s), fell back to string compare", i, e)
            # If still False after fallback, keep False — don't match

        if case_result:
            matched_case = case.get("label") or match_val
            matched_index = i
            logger.info("Switch matched case %s: %r (value=%r)", i, matched_case, value)
            break

    no_match = matched_index < 0
    if no_match:
        logger.info("Switch: no case matched value=%r", value)

    return {
        "value": value,
        "matched_case": matched_case,
        "matched_index": matched_index,
        "no_match": no_match,
    }
