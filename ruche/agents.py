"""Runs one role: builds its prompt, calls the router, executes tool calls."""
import json
import re

TOOL_RE = re.compile(r"^\s*TOOL:\s*([A-Za-z_]\w*)\s*(\{.*\})?\s*$", re.M)

TOOL_HELP = (
    "\n\nYou can use tools. To call one, reply with ONLY one line in exactly this form:\n"
    'TOOL: tool_name {"arg": "value"}\n'
    "You will receive the result and may call more tools. When you have what you need, "
    "reply with your final answer and no TOOL line.\nTools available:\n"
)


def build_system(cfg, plugins, role_name):
    role = cfg.roles.get(role_name, {})
    system = cfg.prompt(role_name)
    desc = plugins.describe(role.get("tools", []))
    if desc:
        system += TOOL_HELP + desc
    return system


def run_agent(router, cfg, plugins, role_name, instruction, context="", pin=None,
              approve=None, max_rounds=6, log=None):
    """Returns a Reply. Token counts are summed across tool rounds."""
    role = cfg.roles.get(role_name, {})
    allowed = role.get("tools", [])
    user = instruction if not context else f"{context}\n\n---\nYOUR TASK:\n{instruction}"
    messages = [
        {"role": "system", "content": build_system(cfg, plugins, role_name)},
        {"role": "user", "content": user},
    ]
    total = 0
    reply = None
    for _ in range(max_rounds):
        reply = router.call(role_name, messages, pin=pin)
        total += reply.tokens
        m = TOOL_RE.search(reply.text)
        if not m or not plugins.usable(allowed):
            break
        name = m.group(1)
        try:
            args = json.loads(m.group(2)) if m.group(2) else {}
        except ValueError:
            args = None
        if log:
            log(f"{role_name} -> tool {name}")
        result = (plugins.call(name, args, allowed, approve) if args is not None
                  else "Tool arguments must be valid JSON on one line.")
        messages.append({"role": "assistant", "content": reply.text})
        messages.append({"role": "user", "content": f"TOOL RESULT ({name}):\n{result}"})
    else:
        messages.append({"role": "user", "content": "Tool budget used up. Give your final answer now, with no TOOL line."})
        reply = router.call(role_name, messages, pin=pin)
        total += reply.tokens
    reply.tokens = total
    return reply
